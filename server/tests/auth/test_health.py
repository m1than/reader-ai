"""SRV-AUTH FR-AUTH-50: `GET /api/health` with the caller's kernel, through the ASGI app against Postgres.

@trace FR-AUTH-50 FR-AUTH-10

The kernel service's upstream is faked (SRV-KERNEL's injectable `http` and resolver): the route may read only
`/control/state` of the caller's own kernel, and its body may say only `ok` or `unavailable` about it.
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from auth_helpers import ORIGIN, client, execute, ready_engine, scalar, settings_for
from conftest import Pg

pytestmark = pytest.mark.anyio

COOKIE = "__Host-reader_session"
NONCE = "f00dfeedcafe0123456789abcdef0123"
TOKEN_ID = "a1b2c3d4e5f60718"  # noqa: S105 (a planted token id, checked absent from every body)
HOST = "kernel-user-live-check"


class Upstream:
    """A fake kernel upstream: every call recorded; `/control/state` answers what `mode` says."""

    def __init__(self, mode: str = "up") -> None:
        self.mode = mode
        self.calls: list[tuple[str, str, int, str]] = []
        self.resolved: list[str] = []

    def resolve(self, handle: str) -> Any:
        from reader.kernels.upstream import Endpoint

        self.resolved.append(handle)
        return Endpoint(f"kernel-user-{handle}", 8888, 8889)

    async def http(self, method: str, host: str, port: int, path: str, body: Any = None) -> Any:
        from reader.kernels.upstream import Reply, UpstreamError, UpstreamUnresolvable

        self.calls.append((method, host, port, path))
        if self.mode == "unresolvable":
            raise UpstreamUnresolvable(f"{host} does not resolve")
        if self.mode == "refused":
            raise UpstreamError(f"ConnectionRefusedError {host}:{port}")
        if self.mode == "slow":
            await asyncio.sleep(30)
        if self.mode == "malformed":
            return Reply(200, b"<html>" + NONCE.encode(), token_id=TOKEN_ID)
        if self.mode == "status500":
            return Reply(500, json.dumps({"nonce": NONCE, "gateway": "up"}).encode(), token_id=TOKEN_ID)
        gateway = {"up": "up", "starting": "starting", "exiting": "exiting"}[self.mode]
        return Reply(200, json.dumps({"nonce": NONCE, "gateway": gateway}).encode(), token_id=TOKEN_ID)


async def _session(engine: Any, handle: str) -> str:
    from sqlalchemy import text

    from reader.auth import store

    async with engine.begin() as conn:
        uid = (await conn.execute(text("SELECT id FROM users WHERE handle = :h"), {"h": handle})).scalar()
        return str(await store._start_session(conn, uid, None))


async def _row_counts(engine: Any) -> dict[str, int]:
    from sqlalchemy import text

    async with engine.connect() as conn:
        tables = (
            await conn.execute(
                text(
                    "SELECT schemaname || '.' || tablename FROM pg_tables "
                    "WHERE schemaname NOT IN ('pg_catalog', 'information_schema') ORDER BY 1"
                )
            )
        ).scalars().all()
        counts = {
            t: int((await conn.execute(text(f"SELECT count(*) FROM {t}"))).scalar() or 0) for t in tables
        }
        # Row content too, for the tables a request could touch: an UPDATE keeps the count (review round 1).
        for t in ("sessions", "users"):
            rows = (await conn.execute(text(f"SELECT {t}::text, xmin::text FROM {t} ORDER BY 1"))).all()
            counts.update({f"{t}:{i}:{row[0]}:{row[1]}": 1 for i, row in enumerate(rows)})
        return counts


def _install(c: httpx.AsyncClient, up: Upstream) -> Any:
    from reader.kernels.service import KernelService

    app = c._transport.app  # type: ignore[attr-defined]
    svc = KernelService(up.resolve, http=up.http)
    app.state.kernel_service = svc
    return svc


def _assert_no_leak(r: httpx.Response) -> None:
    for planted in (NONCE, TOKEN_ID, HOST, "live-check", "8889", "control", "ConnectionRefused", "resolve"):
        assert planted not in r.text, planted


async def _get(c: httpx.AsyncClient, cookie: str | None) -> httpx.Response:
    headers = {"cookie": f"{COOKIE}={cookie}"} if cookie is not None else {}
    return await c.get("/api/health", headers=headers)


FOUR = (("ivan", "owner"), ("live-check", "learner"), ("anna", "learner"), ("bob", "learner"))
OWNER_OF = "(SELECT id FROM users WHERE handle = :h)"


async def test_anonymous_callers_get_the_status_only(pg: Pg, tmp_path: Path) -> None:
    settings = settings_for(tmp_path, users=FOUR)
    engine = await ready_engine(pg, settings)
    revoked, expired = await _session(engine, "live-check"), await _session(engine, "anna")
    disabled, pending = await _session(engine, "ivan"), await _session(engine, "bob")
    revoke = f"UPDATE sessions SET revoked_at = now() WHERE owner_id = {OWNER_OF}"
    await execute(engine, revoke, h="live-check")
    await execute(engine, f"UPDATE sessions SET expires_at = now() WHERE owner_id = {OWNER_OF}", h="anna")
    await execute(engine, "UPDATE users SET disabled_at = now() WHERE handle = 'ivan'")
    await execute(engine, "UPDATE users SET state = 'pending' WHERE handle = 'bob'")
    up = Upstream()
    async with client(settings, engine) as c:
        _install(c, up)
        for cookie in (None, "not-a-session", revoked, expired, disabled, pending):
            r = await _get(c, cookie)
            assert (r.status_code, r.json()) == (200, {"status": "ok"}), cookie
            assert r.headers["cache-control"] == "no-store"
    assert up.calls == [] and up.resolved == []
    await engine.dispose()


@pytest.mark.parametrize(
    ("mode", "kernel"),
    [
        ("up", "ok"),
        ("starting", "unavailable"),
        ("exiting", "unavailable"),
        ("refused", "unavailable"),
        ("unresolvable", "unavailable"),
        ("malformed", "unavailable"),
        ("status500", "unavailable"),
    ],
)
async def test_signed_in_caller_gets_their_kernel(pg: Pg, tmp_path: Path, mode: str, kernel: str) -> None:
    settings = settings_for(tmp_path)
    engine = await ready_engine(pg, settings)
    cookie = await _session(engine, "live-check")
    up = Upstream(mode)
    async with client(settings, engine) as c:
        svc = _install(c, up)
        before = await _row_counts(engine)
        r = await _get(c, cookie)
        assert (r.status_code, r.json()) == (200, {"status": "ok", "kernel": kernel})
        assert r.headers["cache-control"] == "no-store"
        _assert_no_leak(r)
        # One control read of the caller's own kernel, nothing else; no session, no reset, no per-user state.
        assert up.resolved == ["live-check"]
        assert up.calls == [("GET", HOST, 8889, "/control/state")]
        assert svc.users == {}
        assert await _row_counts(engine) == before
    await engine.dispose()


async def test_a_slow_kernel_is_unavailable_within_the_bound(
    pg: Pg, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import reader.api.routes as routes

    assert routes.HEALTH_KERNEL_TIMEOUT_S == 3.0
    monkeypatch.setattr(routes, "HEALTH_KERNEL_TIMEOUT_S", 0.2)
    settings = settings_for(tmp_path)
    engine = await ready_engine(pg, settings)
    cookie = await _session(engine, "live-check")
    up = Upstream("slow")
    async with client(settings, engine) as c:
        _install(c, up)
        t0 = time.monotonic()
        r = await _get(c, cookie)
        assert time.monotonic() - t0 < 2.0
        assert (r.status_code, r.json()) == (200, {"status": "ok", "kernel": "unavailable"})
    await engine.dispose()


async def test_an_unusable_caller_is_unavailable_without_an_upstream_call(pg: Pg, tmp_path: Path) -> None:
    settings = settings_for(tmp_path)
    engine = await ready_engine(pg, settings)
    cookie = await _session(engine, "live-check")
    up = Upstream("up")
    async with client(settings, engine) as c:
        svc = _install(c, up)
        svc.user("live-check").usable = False  # FR-KERNEL-11: a failed reset
        r = await _get(c, cookie)
        assert (r.status_code, r.json()) == (200, {"status": "ok", "kernel": "unavailable"})
        assert up.calls == []
        assert set(svc.users) == {"live-check"}
    await engine.dispose()


async def test_each_caller_reads_only_their_own_kernel(pg: Pg, tmp_path: Path) -> None:
    settings = settings_for(tmp_path)
    engine = await ready_engine(pg, settings)
    ivan, learner = await _session(engine, "ivan"), await _session(engine, "live-check")
    up = Upstream("up")
    async with client(settings, engine) as c:
        _install(c, up)
        assert (await _get(c, ivan)).json() == {"status": "ok", "kernel": "ok"}
        assert (await _get(c, learner)).json() == {"status": "ok", "kernel": "ok"}
    assert up.resolved == ["ivan", "live-check"]
    assert [call[1] for call in up.calls] == ["kernel-user-ivan", HOST]
    await engine.dispose()


async def test_a_database_that_refuses_answers_unhealthy(tmp_path: Path) -> None:
    from reader.config import Secret
    from reader.db import DbTarget, make_engine

    settings = settings_for(tmp_path)
    engine = make_engine(DbTarget("127.0.0.1", 1, "postgres", "reader", Secret("x")))
    up = Upstream("up")
    async with client(settings, engine) as c:
        _install(c, up)
        r = await c.get("/api/health", headers={"cookie": f"{COOKIE}=anything"})
        assert (r.status_code, r.json()) == (503, {"status": "unhealthy"})
        assert r.headers["cache-control"] == "no-store"
    assert up.calls == [] and up.resolved == []
    await engine.dispose()


async def test_health_is_public_and_get_only(pg: Pg, tmp_path: Path) -> None:
    from reader.api.app import ROUTES

    assert [(r.method, r.auth) for r in ROUTES if r.path == "/api/health"] == [("GET", "public")]
    settings = settings_for(tmp_path)
    engine = await ready_engine(pg, settings)
    async with client(settings, engine) as c:
        r = await c.post("/api/health", json={}, headers={"Origin": ORIGIN})
        assert r.status_code == 405
    assert await scalar(engine, "SELECT count(*) FROM sessions") == 0
    await engine.dispose()
