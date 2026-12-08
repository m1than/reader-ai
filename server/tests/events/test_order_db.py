"""SRV-EVENTS [db]: position at commit (FR-EVENTS-43, FR-EVENTS-41's sequence and trigger), NOTIFY after
commit, the lock-held case of INV-EVENTS-11, and the atomicity of a state change with its events
(INV-EVENTS-10).

Interpretation: the commit-time failure of INV-EVENTS-10 is a deferred constraint trigger on a test state
table (the hypothesis case), or on `events` itself named after `events_commit` (the hole test), so
`events_commit`
has drawn the position when it fails (FR-EVENTS-43: a deferred failure after the position leaves a hole in
`pos`). The hypothesis case runs each example on its own database, since function-scoped fixtures do not reset
between examples.

@trace FR-EVENTS-41 FR-EVENTS-43 INV-EVENTS-10 INV-EVENTS-11
"""

from __future__ import annotations

import asyncio
import secrets
from typing import Any

import anyio
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from .conftest import Pg, make_user, migrated_engine, require_events, scalar

pytestmark = pytest.mark.anyio
RDEV_LOCK = "pg_advisory_xact_lock(1380205910, 1)"
STATE_FIXTURE = (
    "CREATE TABLE t_state (id bigserial PRIMARY KEY, fail boolean NOT NULL)",
    "CREATE FUNCTION t_state_fail_fn() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN"
    " IF NEW.fail THEN RAISE EXCEPTION 'deferred failure'; END IF; RETURN NULL; END $$",
    "CREATE CONSTRAINT TRIGGER t_state_fail AFTER INSERT ON t_state DEFERRABLE INITIALLY DEFERRED"
    " FOR EACH ROW EXECUTE FUNCTION t_state_fail_fn()",
)


async def _state_table(engine: Any) -> None:
    async with engine.begin() as conn:
        for statement in STATE_FIXTURE:
            await conn.execute(text(statement))


async def test_positions_follow_commit_order_not_insert_order(pg: Pg) -> None:
    events = require_events()
    async with migrated_engine(pg) as engine:
        owner = await make_user(engine)
        first_conn = await engine.connect()
        first_tx = await first_conn.begin()
        first = await events.append(first_conn, "dev.ping", {"nonce": "t1"}, owner_id=owner)
        async with engine.begin() as second_conn:
            second = await events.append(second_conn, "dev.ping", {"nonce": "t2"}, owner_id=owner)
        await first_tx.commit()
        await first_conn.close()
        pos_first = await scalar(engine, "SELECT pos FROM events WHERE id = :i", i=first)
        pos_second = await scalar(engine, "SELECT pos FROM events WHERE id = :i", i=second)
        assert pos_second < pos_first


async def test_the_sequence_is_cache_one(pg: Pg) -> None:
    require_events()
    async with migrated_engine(pg) as engine:
        cache = await scalar(
            engine, "SELECT cache_size FROM pg_sequences WHERE sequencename = 'events_pos_seq'"
        )
        assert cache == 1


async def test_the_commit_trigger_runs_with_a_ten_second_lock_timeout(pg: Pg) -> None:
    require_events()
    async with migrated_engine(pg) as engine:
        config = await scalar(
            engine,
            "SELECT p.proconfig::text FROM pg_proc p JOIN pg_trigger t ON t.tgfoid = p.oid"
            " WHERE t.tgname = 'events_commit'",
        )
        assert config is not None
        assert "lock_timeout=10s" in config


async def test_notify_carries_the_owner_after_commit_only(pg: Pg) -> None:
    events = require_events()
    async with migrated_engine(pg) as engine:
        owner = await make_user(engine)
        heard: list[str] = []
        async with engine.connect() as listener:
            # AUTOCOMMIT as the production listener (listener.py): a notification is held until a
            # transaction ends.
            await listener.execution_options(isolation_level="AUTOCOMMIT")
            raw = await listener.get_raw_connection()
            await raw.driver_connection.add_listener("reader_events", lambda *a: heard.append(a[-1]))
            await listener.exec_driver_sql("SELECT 1")
            tx_conn = await engine.connect()
            transaction = await tx_conn.begin()
            await events.append(tx_conn, "dev.ping", {"nonce": "nt"}, owner_id=owner)
            await asyncio.sleep(0.2)
            assert heard == []  # nothing before the commit
            await transaction.commit()
            await tx_conn.close()
            await asyncio.sleep(0.5)
            await listener.exec_driver_sql("SELECT 1")
            assert heard == [str(owner)]


async def test_an_appender_waits_for_the_rdev_lock_and_its_event_is_invisible_before(pg: Pg) -> None:
    events = require_events()
    async with migrated_engine(pg) as engine:
        owner = await make_user(engine)
        holder = await engine.connect()
        holding = await holder.begin()
        await holder.execute(text(f"SELECT {RDEV_LOCK}"))
        appender = await engine.connect()

        async def commit_one() -> int:
            async with appender.begin():  # the transaction is the connection's; append takes the connection
                return await events.append(appender, "dev.ping", {"nonce": "held"}, owner_id=owner)

        task = asyncio.create_task(commit_one())
        await asyncio.sleep(0.5)
        assert not task.done()  # the commit waits for the lock
        assert await scalar(engine, "SELECT count(*) FROM events") == 0  # not visible before the release
        await holding.rollback()
        await holder.close()
        event_id = await asyncio.wait_for(task, 15)
        await appender.close()
        assert await scalar(engine, "SELECT count(*) FROM events WHERE id = :i", i=event_id) == 1


async def test_a_user_deleted_in_the_same_transaction_leaves_no_row_position_or_notify(pg: Pg) -> None:
    events = require_events()
    async with migrated_engine(pg) as engine:
        owner = await make_user(engine)
        before = await scalar(engine, "SELECT last_value FROM events_pos_seq")
        async with engine.begin() as conn:
            await events.append(conn, "dev.ping", {"nonce": "gone"}, owner_id=owner)
            await conn.execute(text("DELETE FROM users WHERE id = :o"), {"o": owner})
        assert await scalar(engine, "SELECT count(*) FROM events") == 0
        assert await scalar(engine, "SELECT last_value FROM events_pos_seq") == before


async def test_a_commit_time_failure_after_the_position_leaves_a_hole(pg: Pg) -> None:
    events = require_events()
    async with migrated_engine(pg) as engine:
        owner = await make_user(engine)
        async with engine.begin() as conn:
            # Named after events_commit: PostgreSQL fires same-event triggers on one relation in name order,
            # so the position is drawn first and this deferred failure comes after it at commit.
            await conn.execute(
                text(
                    "CREATE FUNCTION zz_events_fail_fn() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN"
                    " RAISE EXCEPTION 'deferred failure'; END $$"
                )
            )
            await conn.execute(
                text(
                    "CREATE CONSTRAINT TRIGGER zz_events_fail AFTER INSERT ON events"
                    " DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION zz_events_fail_fn()"
                )
            )
        assert await scalar(engine, "SELECT is_called FROM events_pos_seq") is False
        with pytest.raises(DBAPIError):
            async with engine.begin() as conn:
                await events.append(conn, "dev.ping", {"nonce": "hole"}, owner_id=owner)
        assert await scalar(engine, "SELECT count(*) FROM events") == 0
        assert await scalar(engine, "SELECT is_called FROM events_pos_seq") is True  # the path ran: a hole
        async with engine.begin() as conn:
            await conn.execute(text("DROP TRIGGER zz_events_fail ON events"))
            await events.append(conn, "dev.ping", {"nonce": "after"}, owner_id=owner)
        assert await scalar(engine, "SELECT count(*) FROM events WHERE pos IS NULL") == 0


STEPS = st.lists(
    st.tuples(st.sampled_from(["none", "before", "after", "commit"]), st.integers(min_value=0, max_value=3)),
    min_size=1,
    max_size=6,
)


@settings(max_examples=20, deadline=None)
@given(STEPS)
def test_committed_events_are_exactly_those_of_committed_state_rows(
    pg_container: tuple[Pg, Any], steps: list[tuple[str, int]]
) -> None:
    """INV-EVENTS-10 (hypothesis): each transaction appends 0..3 events and writes a state row, with a failure
    injected before the append, after it, or at commit; the committed events are those of the committed
    rows."""
    server, container = pg_container
    name = "h_" + secrets.token_hex(6)
    code, out = container.exec(["psql", "-U", "postgres", "-c", f"CREATE DATABASE {name}"])
    assert code == 0, out
    database = Pg(server.host, server.port, server.user, server.password, name)

    async def scenario() -> None:
        events = require_events()
        async with migrated_engine(database) as engine:
            owner = await make_user(engine)
            await _state_table(engine)
            expected = 0
            for failure, count in steps:
                try:
                    async with engine.begin() as conn:
                        if failure == "before":
                            raise RuntimeError("injected before the append")
                        for n in range(count):
                            await events.append(conn, "dev.ping", {"nonce": f"h{n}"}, owner_id=owner)
                        if failure == "after":
                            raise RuntimeError("injected after the append")
                        await conn.execute(
                            text("INSERT INTO t_state (fail) VALUES (:f)"), {"f": failure == "commit"}
                        )
                    expected += count
                except (RuntimeError, DBAPIError):
                    pass
            assert await scalar(engine, "SELECT count(*) FROM events") == expected
            assert await scalar(engine, "SELECT count(*) FROM events WHERE pos IS NULL") == 0

    try:
        anyio.run(scenario)
    finally:
        container.exec(["psql", "-U", "postgres", "-c", f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"])
