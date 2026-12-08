"""SRV-NOTIFY [db]: the notify_0001 revision (FR-NOTIFY-4): its branch, its dependencies, the constraints of
its five tables, the downgrade, and the cascade from a deleted user (FR-NOTIFY-4's owner tables, SRV-AUTH
FR-AUTH-40).

@trace FR-NOTIFY-4
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.exc import IntegrityError

from .conftest import Pg, execute, make_user, migrated_engine, need, scalar

pytestmark = pytest.mark.anyio


def revision() -> Any:
    return need("reader.notify.migrations.notify_0001")


async def expect_refused(engine: Any, sql: str, **params: Any) -> None:
    with pytest.raises(IntegrityError):
        await execute(engine, sql, **params)


def test_the_revision_is_the_notify_branch_on_top_of_auth_and_events() -> None:
    module = revision()
    assert module.revision == "notify_0001"
    assert module.down_revision is None
    assert module.branch_labels == ("notify",)
    assert tuple(module.depends_on) == ("0001_auth", "events_0001")


async def test_a_channel_name_must_match_the_pattern(pg: Pg) -> None:
    async with migrated_engine(pg) as engine:
        owner = await make_user(engine)
        await expect_refused(
            engine,
            "INSERT INTO notify_links (owner_id, channel, address, linked_at)"
            " VALUES (:o, 'Bad-Name', 'x', now())",
            o=owner,
        )


async def test_an_address_is_one_to_512_characters(pg: Pg) -> None:
    async with migrated_engine(pg) as engine:
        owner = await make_user(engine)
        await expect_refused(
            engine,
            "INSERT INTO notify_links (owner_id, channel, address, linked_at)"
            " VALUES (:o, 'telegram', :a, now())",
            o=owner,
            a="x" * 513,
        )


async def test_quiet_hours_are_all_null_or_all_set_and_start_differs_from_end(pg: Pg) -> None:
    async with migrated_engine(pg) as engine:
        owner = await make_user(engine)
        await expect_refused(
            engine,
            "INSERT INTO notify_prefs (owner_id, quiet_start, quiet_end, timezone, updated_at)"
            " VALUES (:o, '22:00', NULL, NULL, now())",
            o=owner,
        )
        await expect_refused(
            engine,
            "INSERT INTO notify_prefs (owner_id, quiet_start, quiet_end, timezone, updated_at)"
            " VALUES (:o, '22:00', '22:00', 'Europe/Moscow', now())",
            o=owner,
        )


async def test_a_delivery_state_is_one_of_four_and_sent_at_and_error_code_follow_it(pg: Pg) -> None:
    async with migrated_engine(pg) as engine:
        owner = await make_user(engine)
        event = await scalar(
            engine,
            "INSERT INTO events (owner_id, kind, payload) VALUES (:o, 'notify.test', '{}') RETURNING id",
            o=owner,
        )
        base = (
            "INSERT INTO notify_deliveries"
            " (owner_id, event_id, channel, state, not_before, sent_at, error_code)"
        )
        await expect_refused(
            engine,
            base + " VALUES (:o, :e, 'telegram', 'queued', now(), NULL, NULL)",
            o=owner,
            e=event,
        )
        await expect_refused(
            engine,
            base + " VALUES (:o, :e, 'telegram', 'sent', now(), NULL, NULL)",
            o=owner,
            e=event,
        )
        await expect_refused(
            engine,
            base + " VALUES (:o, :e, 'telegram', 'failed', now(), NULL, NULL)",
            o=owner,
            e=event,
        )


async def test_the_telegram_state_holds_at_most_the_row_one(pg: Pg) -> None:
    async with migrated_engine(pg) as engine:
        await expect_refused(
            engine,
            "INSERT INTO notify_telegram_state (id, update_offset, updated_at) VALUES (2, 1, now())",
        )


async def test_the_downgrade_drops_only_the_notify_tables(pg: Pg) -> None:
    db = need("reader.db")
    if not hasattr(db, "downgrade"):
        pytest.fail("reader.db.downgrade does not exist yet (FR-NOTIFY-4's downgrade)")
    async with migrated_engine(pg) as engine:
        await db.downgrade(engine, "notify")
        remaining = await scalar(
            engine,
            "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'"
            " AND table_name IN ('notify_links', 'notify_prefs', 'notify_link_tokens', 'notify_deliveries',"
            " 'notify_telegram_state')",
        )
        assert remaining == 0
        assert await scalar(engine, "SELECT to_regclass('events') IS NOT NULL") is True


async def test_deleting_a_user_removes_its_notify_rows(pg: Pg) -> None:
    async with migrated_engine(pg) as engine:
        owner = await make_user(engine)
        await execute(
            engine,
            "INSERT INTO notify_links (owner_id, channel, address, linked_at)"
            " VALUES (:o, 'telegram', '1', now())",
            o=owner,
        )
        await execute(engine, "DELETE FROM users WHERE id = :o", o=owner)
        assert await scalar(engine, "SELECT count(*) FROM notify_links") == 0
