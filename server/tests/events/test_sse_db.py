"""SRV-EVENTS [db, in-process uvicorn]: `GET /api/events` (FR-EVENTS-44): authentication, Last-Event-ID
validation, the start message and resume, owner isolation, keepalive, the session re-check, the per-user
stream bound, the listener's restart, shutdown with an open stream (`timeout_graceful_shutdown`), the log
lines, the exactly-once reader of INV-EVENTS-11, and the latency print of NFR-EVENTS-1.

Interpretation: the session re-check interval is `reader.events.routes.SESSION_RECHECK_S` (spec: 60 s); the
revocation test monkeypatches it to 1 s. Revocation deletes the user's rows of SRV-AUTH's `sessions` table.
The stream is read with httpx over a uvicorn server task of this event loop (the engine's connections belong
to it).
A start message is an SSE message with only `id` (no `data`): the reader's helper returns it as `{"id": ...}`.

@trace FR-EVENTS-44 INV-EVENTS-11 NFR-EVENTS-1
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import random
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import text

from .conftest import ORIGIN, Pg, api_client, make_user, migrated_engine, require_events, scalar, served

pytestmark = pytest.mark.anyio


async def _read(
    client: httpx.AsyncClient,
    base: str,
    headers: dict[str, str] | None = None,
    count: int = 1,
    timeout: float = 20.0,  # noqa: ASYNC109 (the reader's own deadline)
) -> list[dict[str, str]]:
    """The first `count` SSE messages (a message ends at a blank line; comments are skipped). Checks the
    headers."""
    messages: list[dict[str, str]] = []
    current: dict[str, str] = {}
    async with asyncio.timeout(timeout):
        async with client.stream("GET", f"{base}/api/events", headers=headers or {}) as response:
            assert response.status_code == 200, response.status_code
            assert response.headers["cache-control"] == "no-store"
            assert response.headers["x-accel-buffering"] == "no"
            async for line in response.aiter_lines():
                if line == "":
                    if current:
                        messages.append(current)
                        current = {}
                    if len(messages) >= count:
                        break
                    continue
                if line.startswith(":"):
                    continue
                key, _, value = line.partition(": ")
                if key == "retry":  # the reconnect hint (FR-EVENTS-44), not a field of the message
                    continue
                current[key] = value
    return messages


def _client(api: httpx.AsyncClient) -> httpx.AsyncClient:
    """A client for the served app that carries `api`'s session cookie (the stream needs a session)."""
    return httpx.AsyncClient(timeout=30, headers={"Origin": ORIGIN}, cookies=api.cookies)


async def test_without_a_session_the_stream_answers_401(pg: Pg, tmp_path: Path) -> None:
    require_events()
    async with api_client(pg, tmp_path) as client:
        client.cookies.clear()
        response = await client.get("/api/events")
    assert response.status_code == 401
    assert response.json()["error"] == "unauthenticated"


@pytest.mark.parametrize("value", ["+5", "1_0", "\N{ARABIC-INDIC DIGIT ONE}", "1" * 20, str(2**63)])
async def test_last_event_id_refusals_answer_400_before_the_stream(
    pg: Pg, tmp_path: Path, value: str
) -> None:
    require_events()
    async with api_client(pg, tmp_path) as client:
        # httpx sends header values as ASCII text only: the value goes as the UTF-8 bytes a client would send.
        response = await client.get("/api/events", headers={"Last-Event-ID": value.encode("utf-8")})
    assert response.status_code == 400
    assert response.json()["error"] == "last_event_id_invalid"


async def test_the_start_message_then_events_after_the_head(pg: Pg, tmp_path: Path) -> None:
    events = require_events()
    async with migrated_engine(pg) as engine:
        owner = await make_user(engine)
        async with engine.begin() as conn:
            old = await events.append(conn, "dev.ping", {"nonce": "old"}, owner_id=owner)
        async with (
            api_client(pg, tmp_path, handle="ivan") as api,
            served(api._transport.app) as base,
            _client(api) as client,
        ):
            stream = asyncio.create_task(_read(client, base, count=2))
            await asyncio.sleep(1.0)
            async with engine.begin() as conn:
                new = await events.append(conn, "dev.ping", {"nonce": "new"}, owner_id=owner)
            got = await stream
    assert got[0] == {"id": str(old)}  # the start message: at the head, no data
    assert got[1]["id"] == str(new)
    assert got[1]["event"] == "dev.ping"


async def test_resume_after_n_and_above_the_head(pg: Pg, tmp_path: Path) -> None:
    events = require_events()
    async with migrated_engine(pg) as engine:
        owner = await make_user(engine)
        ids = []
        async with engine.begin() as conn:
            for n in range(3):
                ids.append(await events.append(conn, "dev.ping", {"nonce": f"r{n}"}, owner_id=owner))
    async with (
        api_client(pg, tmp_path) as api,
        served(api._transport.app) as base,
        _client(api) as client,
    ):
        resumed = await _read(client, base, {"Last-Event-ID": str(ids[0])}, count=3)
        above = await _read(client, base, {"Last-Event-ID": str(10**12)}, count=1)
    assert [m["id"] for m in resumed[1:]] == [str(ids[1]), str(ids[2])]
    assert above == [{"id": str(ids[-1])}]  # resumes at the head, not beyond it


async def test_a_stream_carries_only_the_callers_events(pg: Pg, tmp_path: Path) -> None:
    events = require_events()
    async with migrated_engine(pg) as engine:
        ivan = await make_user(engine)
        anna = await make_user(engine, handle="anna", role="learner")
        async with engine.begin() as conn:
            await events.append(conn, "dev.ping", {"nonce": "anna-only"}, owner_id=anna)
        async with (
            api_client(pg, tmp_path, handle="ivan") as api,
            served(api._transport.app) as base,
            _client(api) as client,
        ):
            stream = asyncio.create_task(_read(client, base, {"Last-Event-ID": "0"}, count=2, timeout=8))
            await asyncio.sleep(0.5)
            async with engine.begin() as conn:
                mine = await events.append(conn, "dev.ping", {"nonce": "ivan-own"}, owner_id=ivan)
            got = await stream
    assert [m.get("id") for m in got[1:]] == [str(mine)]


async def test_a_keepalive_comment_arrives_every_fifteen_seconds(pg: Pg, tmp_path: Path) -> None:
    require_events()
    async with (
        api_client(pg, tmp_path) as api,
        served(api._transport.app) as base,
        _client(api) as client,
        client.stream("GET", f"{base}/api/events") as response,
        asyncio.timeout(25),
    ):
        async for line in response.aiter_lines():
            if line.startswith(":"):
                assert line == ": keepalive"
                break
        else:
            pytest.fail("no keepalive comment")


async def test_a_revoked_session_ends_the_stream_within_the_recheck(
    pg: Pg, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    require_events()
    from reader.events import routes

    monkeypatch.setattr(routes, "SESSION_RECHECK_S", 1.0)
    async with (
        api_client(pg, tmp_path, handle="ivan") as api,
        served(api._transport.app) as base,
        _client(api) as client,
    ):
        started = time.monotonic()
        stream = asyncio.create_task(_read(client, base, count=99, timeout=20))
        await asyncio.sleep(0.5)
        async with migrated_engine(pg) as engine:
            await execute_revoke(engine)
        messages = await stream
    assert time.monotonic() - started < 20
    assert len(messages) >= 1  # the start message arrived before the session ended


async def execute_revoke(engine: Any) -> None:
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM sessions"))


async def test_the_ninth_stream_of_one_user_answers_429_and_a_closed_one_frees_its_slot(
    pg: Pg, tmp_path: Path
) -> None:
    require_events()
    async with (
        api_client(pg, tmp_path) as api,
        served(api._transport.app) as base,
        _client(api) as client,
    ):
        holders = [asyncio.create_task(_read(client, base, count=99, timeout=10)) for _ in range(8)]
        await asyncio.sleep(1.0)
        ninth = await client.get(f"{base}/api/events")
        assert ninth.status_code == 429
        assert ninth.json()["error"] == "too_many_streams"
        holders[0].cancel()
        await asyncio.sleep(1.0)
        # a stream answers 200 at once but never ends: read the status and close, do not wait for the body
        async with client.stream("GET", f"{base}/api/events", timeout=5) as again:
            assert again.status_code == 200
        for task in holders[1:]:
            task.cancel()


async def test_the_listener_is_restarted_and_events_still_arrive(pg: Pg, tmp_path: Path) -> None:
    events = require_events()
    async with migrated_engine(pg) as engine:
        owner = await make_user(engine)
        async with (
            api_client(pg, tmp_path) as api,
            served(api._transport.app) as base,
            _client(api) as client,
        ):
            stream = asyncio.create_task(_read(client, base, {"Last-Event-ID": "0"}, count=2, timeout=40))
            await asyncio.sleep(1.0)
            listening = "SELECT pid FROM pg_stat_activity WHERE query LIKE 'LISTEN reader_events%' LIMIT 1"
            pid = await scalar(engine, listening)
            async with engine.begin() as conn:
                await conn.execute(text("SELECT pg_terminate_backend(:p)"), {"p": pid})
            async with engine.begin() as conn:
                event_id = await events.append(
                    conn, "dev.ping", {"nonce": "after-kill"}, owner_id=owner
                )
            started = time.monotonic()
            got = await stream
    assert got[1]["id"] == str(event_id)
    assert time.monotonic() - started < 15


async def test_a_stream_ends_when_the_server_stops_and_the_listener_closes(pg: Pg, tmp_path: Path) -> None:
    require_events()
    async with api_client(pg, tmp_path) as api:
        ctx = served(api._transport.app, timeout_graceful_shutdown=5)
        base = await ctx.__aenter__()
        client = _client(api)
        open_stream = asyncio.create_task(_read(client, base, count=99, timeout=60))
        await asyncio.sleep(1.0)
        stopped = time.monotonic()
        await ctx.__aexit__(None, None, None)
        assert time.monotonic() - stopped < 7
        with contextlib.suppress(httpx.HTTPError):
            await asyncio.wait_for(open_stream, 10)
        await client.aclose()
    assert open_stream.done()


async def test_logs_name_the_user_and_never_a_payload(
    pg: Pg, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    events = require_events()
    async with migrated_engine(pg) as engine:
        owner = await make_user(engine)
        async with engine.begin() as conn:
            await events.append(conn, "dev.ping", {"nonce": "PAYLOAD-CANARY-31"}, owner_id=owner)
    caplog.set_level(logging.DEBUG)
    async with (
        api_client(pg, tmp_path) as api,
        served(api._transport.app) as base,
        _client(api) as client,
    ):
        await _read(client, base, {"Last-Event-ID": "0"}, count=2)
    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert "PAYLOAD-CANARY-31" not in logged
    assert str(owner) in logged


async def test_two_appenders_and_random_reconnects_deliver_each_event_once_in_order(
    pg: Pg, tmp_path: Path
) -> None:
    """INV-EVENTS-11: 4 appenders x 100 events over 2 owners; the reader (ivan) reconnects at 10 random
    points. Ivan's events are the appenders' even-numbered ones, 200 in all."""
    events = require_events()
    rng = random.Random(11)  # noqa: S311 (a seeded test schedule, not a secret)
    async with migrated_engine(pg) as engine:
        ivan = await make_user(engine, handle="ivan")
        anna = await make_user(engine, handle="anna", role="learner")
        owners = [ivan, anna]

        async def appender(seed: int) -> None:
            local = random.Random(seed)  # noqa: S311 (a seeded test schedule, not a secret)
            for n in range(100):
                async with engine.begin() as conn:
                    await events.append(
                        conn, "dev.ping", {"nonce": f"a{seed}-{n}"}, owner_id=owners[seed % 2]
                    )
                await asyncio.sleep(local.random() * 0.01)

        async with (
            api_client(pg, tmp_path, handle="ivan") as api,
            served(api._transport.app) as base,
            _client(api) as client,
        ):
            writers = [asyncio.create_task(appender(s)) for s in range(4)]
            cuts = sorted(rng.sample(range(1, 200), 10))
            received: list[int] = []
            last = "0"
            while len(received) < 200:
                # each cut is an absolute position in the reader's stream: a connection reads up to it
                cut = cuts.pop(0) if cuts else 200
                take = (cut - len(received)) + 1  # + the start message
                for message in await _read(client, base, {"Last-Event-ID": last}, count=take, timeout=60):
                    if "data" in message:
                        received.append(int(message["id"]))
                        last = message["id"]
            await asyncio.gather(*writers)
        expected = await scalar(engine, "SELECT count(*) FROM events WHERE owner_id = :o", o=ivan)
    assert expected == 200
    assert received == sorted(received)
    assert len(received) == len(set(received)) == 200


async def test_a_latency_print_over_two_hundred_events(pg: Pg, tmp_path: Path) -> None:
    """NFR-EVENTS-1: p50 and p95 from an append's commit to the SSE client receiving it, printed; the
    threshold is checked on the owner's Mac at the stage-2 live check."""
    events = require_events()
    async with migrated_engine(pg) as engine:
        owner = await make_user(engine)
        committed: dict[str, float] = {}
        async with (
            api_client(pg, tmp_path) as api,
            served(api._transport.app) as base,
            _client(api) as client,
        ):
            reader = asyncio.create_task(
                _read(client, base, {"Last-Event-ID": "0"}, count=201, timeout=120)
            )
            await asyncio.sleep(1.0)
            for n in range(200):
                async with engine.begin() as conn:
                    event_id = await events.append(conn, "dev.ping", {"nonce": f"l{n}"}, owner_id=owner)
                committed[str(event_id)] = time.monotonic()
            messages = await reader
    latencies = sorted(
        (time.monotonic() - committed[m["id"]]) * 1000 for m in messages[1:] if m["id"] in committed
    )
    assert len(latencies) == 200
    p50 = latencies[len(latencies) // 2]
    p95 = latencies[int(len(latencies) * 0.95) - 1]
    print(f"NFR-EVENTS-1 p50={p50:.1f} ms p95={p95:.1f} ms over {len(latencies)} events")


async def test_a_disconnect_before_the_first_chunk_leaves_the_slot_count_unchanged(pg: Pg) -> None:
    """FR-EVENTS-44 (A1 item 4): the response fails its first send (the client is gone before the body),
    so the body never runs; the stream's slot is still given back."""
    from types import SimpleNamespace

    from starlette.requests import Request

    from reader.api.http import Ctx
    from reader.events.routes import events as events_route

    require_events()
    async with migrated_engine(pg) as engine:
        owner = await make_user(engine)
        app = SimpleNamespace(state=SimpleNamespace())
        scope: dict[str, Any] = {
            "type": "http",
            "method": "GET",
            "path": "/api/events",
            "query_string": b"",
            "headers": [],
            "app": app,
        }
        ctx = Ctx(request=Request(scope), settings=None, engine=engine, user=SimpleNamespace(id=owner))
        response = await events_route(ctx)
        hub = app.state.events_hub
        key = str(owner)
        assert hub.streams[key] == 1

        async def receive() -> dict[str, str]:
            return {"type": "http.disconnect"}

        async def send(message: Any) -> None:
            raise OSError("client gone before the first chunk")

        with pytest.raises(OSError, match="client gone"):
            await response(scope, receive, send)
        assert hub.streams[key] == 0
        assert key not in hub.streams


async def test_a_normal_close_releases_once_while_the_other_stream_keeps_its_slot(
    pg: Pg, monkeypatch: pytest.MonkeyPatch
) -> None:
    """FR-EVENTS-44 (A1 round 2, blocker 1): a normal close runs both release paths (the body's finally and
    `_Stream.__call__`'s); the idempotent guard makes that one release. With a second stream still open, the
    count
    is 1 and the listener, held by that stream, stays open."""
    from types import SimpleNamespace

    from starlette.requests import Request

    from reader.api.http import Ctx
    from reader.events import routes
    from reader.events.routes import events as events_route

    require_events()
    monkeypatch.setattr(routes, "KEEPALIVE_S", 0.05)  # the body reaches its session re-check quickly
    monkeypatch.setattr(routes, "SESSION_RECHECK_S", 0.0)
    async with migrated_engine(pg) as engine:
        owner = await make_user(engine)
        app = SimpleNamespace(state=SimpleNamespace())

        def scope_for_stream() -> dict[str, Any]:
            return {
                "type": "http",
                "method": "GET",
                "path": "/api/events",
                "query_string": b"",
                "headers": [],
                "app": app,
            }

        def ctx_for(scope: dict[str, Any]) -> Ctx:
            # no session cookie: the re-check finds no session and the body ends normally (session_ended)
            return Ctx(request=Request(scope), settings=None, engine=engine, user=SimpleNamespace(id=owner))

        first_scope = scope_for_stream()
        first = await events_route(ctx_for(first_scope))
        second = await events_route(ctx_for(scope_for_stream()))
        hub = app.state.events_hub
        key = str(owner)
        assert hub.streams[key] == 2

        messages: list[dict[str, Any]] = []

        async def receive() -> dict[str, Any]:
            await asyncio.Event().wait()  # the request stays open; the response cancels this when it ends
            raise AssertionError("unreachable")

        async def send(message: dict[str, Any]) -> None:
            messages.append(message)

        async with asyncio.timeout(15):
            await first(first_scope, receive, send)  # the body ends by itself: a normal close
        ended = [m for m in messages if m.get("type") == "http.response.body" and m.get("more_body") is False]
        assert ended
        assert hub.streams[key] == 1  # one slot released, once
        assert hub.listener.alive()  # the other stream still holds the listener
        assert second.status_code == 200
        await hub.listener.close()  # the second stream is never served here; close what it would have held
