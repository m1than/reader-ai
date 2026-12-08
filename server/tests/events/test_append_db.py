"""SRV-EVENTS [db]: the `events` table (FR-EVENTS-41), `append` on the caller's transaction (FR-EVENTS-42),
the payload bound (FR-EVENTS-40) and the refusals that execute no statement (INV-EVENTS-12).

Interpretation: "a registered secret value" is registered through a `Jobs` built with `secret_values` (the
jobs test fixture `jobs_env`), as FR-EVENTS-42 says every `Jobs` adds its values to the process set. The
strict-mode UUID case needs a kind with a UUID field, which the integrated registry lacks: that case swaps the
registry that `append` reads through `monkeypatch.setattr(reader.events, "registry", ...)`.

@trace FR-EVENTS-40 FR-EVENTS-41 FR-EVENTS-42 INV-EVENTS-12
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import event as sa_event
from sqlalchemy.exc import DBAPIError

from .conftest import Pg, jobs_env, make_user, migrated_engine, require_events, rows, scalar

pytestmark = pytest.mark.anyio


async def test_append_returns_the_id_and_commits_with_the_caller(pg: Pg) -> None:
    events = require_events()
    async with migrated_engine(pg) as engine:
        owner = await make_user(engine)
        async with engine.begin() as conn:
            event_id = await events.append(conn, "dev.slept", {"nonce": "n1", "attempts": 2}, owner_id=owner)
        stored = await rows(engine, "SELECT owner_id, kind, payload FROM events WHERE id = :i", i=event_id)
        assert stored == [(owner, "dev.slept", {"nonce": "n1", "attempts": 2})]


async def test_a_rolled_back_caller_takes_its_event(pg: Pg) -> None:
    events = require_events()
    async with migrated_engine(pg) as engine:
        owner = await make_user(engine)
        async def failing_caller() -> None:
            async with engine.begin() as conn:
                await events.append(conn, "dev.ping", {"nonce": "n2"}, owner_id=owner)
                raise RuntimeError("the caller's state change fails")

        with pytest.raises(RuntimeError):
            await failing_caller()
        assert await scalar(engine, "SELECT count(*) FROM events") == 0


async def test_stored_payload_is_the_full_model_dump_with_defaults(pg: Pg) -> None:
    events = require_events()
    async with migrated_engine(pg) as engine:
        owner = await make_user(engine)
        async with engine.begin() as conn:
            event_id = await events.append(conn, "dev.ping", {"nonce": "abc"}, owner_id=owner)
        payload = await scalar(engine, "SELECT payload FROM events WHERE id = :i", i=event_id)
        assert payload == {"nonce": "abc"}


async def test_a_trace_is_recorded_inside_a_span_and_null_outside(pg: Pg) -> None:
    trace_sdk = pytest.importorskip("opentelemetry.sdk.trace")
    from opentelemetry import trace as otel_trace

    events = require_events()
    provider = trace_sdk.TracerProvider()
    tracer = provider.get_tracer("test-events")
    async with migrated_engine(pg) as engine:
        owner = await make_user(engine)
        async with engine.begin() as conn:
            outside = await events.append(conn, "dev.ping", {"nonce": "o"}, owner_id=owner)
        with tracer.start_as_current_span("request"):
            async with engine.begin() as conn:
                inside = await events.append(conn, "dev.ping", {"nonce": "i"}, owner_id=owner)
        assert await scalar(engine, "SELECT trace FROM events WHERE id = :i", i=outside) is None
        trace_text = await scalar(engine, "SELECT trace FROM events WHERE id = :i", i=inside)
        assert trace_text is not None
        assert otel_trace  # the span API is the one SRV-OBS wraps


@pytest.mark.parametrize(
    ("kind", "payload", "code"),
    [
        ("dev.nope", {}, "event_kind_unknown"),
        ("dev.slept", {"nonce": "n", "attempts": "2"}, "event_payload_invalid"),  # lax '2' is not an int
        ("dev.slept", {"nonce": "n", "attempts": 2**53}, "event_payload_invalid"),  # above 2^53 - 1
        ("dev.ping", {"nonce": "a\x00b"}, "event_payload_invalid"),  # NUL
        ("dev.ping", {"nonce": "\ud800"}, "event_payload_invalid"),  # a lone surrogate
        ("dev.ping", {"nonce": "x" * 5000}, "event_payload_too_large"),  # stored form above 4,096 bytes
        ("dev.ping", {"nonce": "n", "extra": 1}, "event_payload_invalid"),  # extra="forbid"
    ],
    ids=["unknown kind", "lax int", "int above 2^53", "nul", "lone surrogate", "too large", "extra key"],
)
async def test_each_refusal_executes_no_statement_and_the_caller_still_commits(
    pg: Pg, kind: str, payload: dict[str, Any], code: str
) -> None:
    events = require_events()
    async with migrated_engine(pg) as engine:
        owner = await make_user(engine)
        statements: list[str] = []

        def count(_conn: Any, _cursor: Any, statement: str, *_args: Any) -> None:
            statements.append(statement)

        sa_event.listen(engine.sync_engine, "before_cursor_execute", count)
        try:
            async with engine.begin() as conn:
                with pytest.raises(events.EventError) as caught:
                    await events.append(conn, kind, payload, owner_id=owner)
                assert caught.value.code == code
                assert statements == []
                await conn.exec_driver_sql("SELECT 1")  # the transaction is still usable
        finally:
            sa_event.remove(engine.sync_engine, "before_cursor_execute", count)


async def test_a_secret_instance_and_a_registered_secret_value_are_refused(pg: Pg) -> None:
    from reader.config import Secret

    events = require_events()
    secret_value = "sv-canary-" + "7" * 12
    async with jobs_env(pg, secret_values=(secret_value,)) as env:
        owner = await make_user(env.engine)
        async with env.engine.begin() as conn:
            with pytest.raises(events.EventError) as instance:
                await events.append(conn, "dev.ping", {"nonce": Secret(secret_value)}, owner_id=owner)
            assert instance.value.code == "secret_in_payload"
            with pytest.raises(events.EventError) as value:
                await events.append(conn, "dev.ping", {"nonce": f"x {secret_value} y"}, owner_id=owner)
            assert value.value.code == "secret_in_payload"


async def test_a_uuid_given_as_a_string_is_accepted_and_strict_mode_refuses_numeric_strings(
    pg: Pg, monkeypatch: pytest.MonkeyPatch
) -> None:
    import uuid as uuid_module
    from types import ModuleType

    from pydantic import BaseModel, ConfigDict

    events = require_events()

    class WithUuid(BaseModel):
        model_config = ConfigDict(extra="forbid")
        ref: uuid_module.UUID
        count: int

    module = ModuleType("fake_uuid_kind")
    kind = events.EventKind(name="test.with_uuid", payload=WithUuid, notify=False)
    module.EVENT_KINDS = (kind,)  # type: ignore[attr-defined]
    monkeypatch.setattr(events, "registry", lambda: events.load_registry(modules=[module]))
    async with migrated_engine(pg) as engine:
        owner = await make_user(engine)
        ref = str(uuid_module.uuid4())
        async with engine.begin() as conn:
            event_id = await events.append(conn, "test.with_uuid", {"ref": ref, "count": 3}, owner_id=owner)
            with pytest.raises(events.EventError) as caught:
                await events.append(conn, "test.with_uuid", {"ref": ref, "count": "2"}, owner_id=owner)
            assert caught.value.code == "event_payload_invalid"
        assert await scalar(engine, "SELECT payload->>'ref' FROM events WHERE id = :i", i=event_id) == ref


async def test_a_savepoint_rolled_back_by_a_handler_keeps_the_outer_append(pg: Pg) -> None:
    events = require_events()
    async with migrated_engine(pg) as engine:
        owner = await make_user(engine)
        async with engine.begin() as conn:
            outer = await events.append(conn, "dev.ping", {"nonce": "outer"}, owner_id=owner)
            async def inner_failure() -> None:
                async with conn.begin_nested():
                    await events.append(conn, "dev.ping", {"nonce": "inner"}, owner_id=owner)
                    raise RuntimeError("handler savepoint rolled back")

            with pytest.raises(RuntimeError):
                await inner_failure()
        assert await scalar(engine, "SELECT count(*) FROM events WHERE id = :i", i=outer) == 1
        assert await scalar(engine, "SELECT count(*) FROM events") == 1


async def test_the_update_guard_refuses_every_change_but_the_position(pg: Pg) -> None:
    events = require_events()
    async with migrated_engine(pg) as engine:
        owner = await make_user(engine)
        other = await make_user(engine, handle="anna", role="learner")
        async with engine.begin() as conn:
            event_id = await events.append(conn, "dev.ping", {"nonce": "g"}, owner_id=owner)
        for sql in (
            "UPDATE events SET kind = 'dev.slept' WHERE id = :i",
            "UPDATE events SET payload = '{\"nonce\": \"z\"}' WHERE id = :i",
            "UPDATE events SET owner_id = :other WHERE id = :i",
            "UPDATE events SET pos = 999 WHERE id = :i",
        ):
            with pytest.raises(DBAPIError):
                await _run(engine, sql, i=event_id, other=other)


async def _run(engine: Any, sql: str, **params: Any) -> None:
    from sqlalchemy import text

    async with engine.begin() as conn:
        await conn.execute(text(sql), params)


async def test_deleting_a_user_removes_its_events(pg: Pg) -> None:
    events = require_events()
    async with migrated_engine(pg) as engine:
        owner = await make_user(engine)
        async with engine.begin() as conn:
            await events.append(conn, "dev.ping", {"nonce": "d"}, owner_id=owner)
        await _run(engine, "DELETE FROM users WHERE id = :o", o=owner)
        assert await scalar(engine, "SELECT count(*) FROM events") == 0


async def test_event_of_and_newest_of(pg: Pg) -> None:
    events = require_events()
    async with migrated_engine(pg) as engine:
        owner = await make_user(engine)
        async with engine.begin() as conn:
            first = await events.append(conn, "dev.ping", {"nonce": "a"}, owner_id=owner)
            second = await events.append(conn, "dev.ping", {"nonce": "b"}, owner_id=owner)
        row = await _published(engine, "event_of", first)
        assert row.id == first
        assert row.kind == "dev.ping"
        assert row.payload == {"nonce": "a"}
        assert (await _published(engine, "newest_of", owner, "dev.ping")).id == second
        assert await _published(engine, "newest_of", owner, "dev.slept") is None


async def test_event_of_uncommitted_reads_only_on_the_callers_own_connection(pg: Pg) -> None:
    """FR-EVENTS-42 (A1 round 2, item 5): `committed=False` reads the caller's own uncommitted row (pos None);
    the committed default and any other connection do not see it."""
    events = require_events()
    async with migrated_engine(pg) as engine:
        owner = await make_user(engine)
        async with engine.begin() as conn:
            event_id = await events.append(conn, "dev.ping", {"nonce": "own"}, owner_id=owner)
            own = await events.event_of(conn, event_id, committed=False)
            assert own is not None
            assert own.pos is None
            assert own.kind == "dev.ping"
            assert await events.event_of(conn, event_id) is None  # the default reads committed rows only
            async with engine.connect() as other:
                assert await events.event_of(other, event_id, committed=False) is None
                assert await events.event_of(other, event_id) is None
        committed = await _published(engine, "event_of", event_id)
        assert committed is not None
        assert committed.pos is not None


async def _published(engine: Any, name: str, *args: Any) -> Any:
    events = require_events()
    async with engine.connect() as conn:
        function = getattr(events, name)
        return await function(conn, *args)


async def test_migration_heads_include_events_and_the_downgrade_drops_only_its_objects(pg: Pg) -> None:
    from reader.db import at_heads, downgrade, make_engine, migrate

    require_events()

    engine = make_engine(target_of(pg))
    try:
        await migrate(engine)
        assert await at_heads(engine) is True
        await downgrade(engine, "events")
        assert await scalar(engine, "SELECT to_regclass('public.events')::text") is None
        assert await scalar(engine, "SELECT to_regclass('public.users')::text") == "users"
    finally:
        await engine.dispose()


def target_of(pg: Pg) -> Any:
    from reader.config import Secret
    from reader.db import DbTarget

    return DbTarget(pg.host, pg.port, pg.user, pg.database, Secret(pg.password))


def test_no_source_file_sets_constraints_immediate() -> None:
    from pathlib import Path

    src = Path(__file__).resolve().parents[2] / "src"
    hits = [p for p in src.rglob("*.py") if "SET CONSTRAINTS" in p.read_text(encoding="utf-8")]
    assert hits == []
