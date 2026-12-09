"""Fixtures and helpers for the SRV-EVENTS event half (spec/modules/SRV-EVENTS.yaml: FR-EVENTS-40..49,
INV-EVENTS-10..12) and for the SRV-NOTIFY tests that run on it (tests/notify imports from here).

@trace FR-EVENTS-41

The database fixtures (`pg`, `jobs_env`) are the jobs tests' own (tests/jobs/conftest.py), re-exported, so the
[db] tests here use the same OPS-DEPLOY Postgres and skip without a Docker daemon. The module under test
(`reader.events`) is reached only through `need()` and `require_events()` inside test bodies: in the Red phase
each test fails on its own assertion ("does not exist yet"), never at collection.
"""

from __future__ import annotations

import asyncio
import importlib
import socket
import time
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from jobs.conftest import (  # noqa: F401 (re-exported fixtures and helpers)
    Env,
    Pg,
    anyio_backend,
    effect_kind,
    jobs_env,
    judge_stub_kind,
    pg,
    pg_container,
    require_jobs,
    target,
)

REPO = Path(__file__).resolve().parents[3]
SPEC = REPO / "spec" / "modules" / "SRV-EVENTS.yaml"
FIXTURES = REPO / "spec" / "fixtures" / "SRV-EVENTS"
ORIGIN = "https://localhost"
CONFIG = """\
version: 1
instance: { url: "https://localhost", data_dir: ./data }
users:
  - { handle: ivan, role: owner }
  - { handle: anna, role: learner }
sharing: {}
"""


def need(name: str) -> ModuleType:
    """Import a module of the spec. A module that does not exist yet fails the calling test by name."""
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as missing:
        if missing.name and (name == missing.name or name.startswith(missing.name + ".")):
            pytest.fail(f"{name} does not exist yet (SRV-EVENTS Red)")
        raise


def require_events() -> ModuleType:
    return need("reader.events")


@pytest.fixture(autouse=True)
def _clear_secret_values() -> Iterator[None]:
    """FR-EVENTS-42: the process-wide secret set is cleared after each test (tests clear it themselves
    too)."""
    yield
    try:
        payload = importlib.import_module("reader.events.payload")
    except ModuleNotFoundError:
        return
    payload.reset_secret_values()


@asynccontextmanager
async def migrated_engine(pg: Pg) -> AsyncIterator[Any]:  # noqa: F811
    """An engine on a fresh database, migrated to all heads (`reader.db.migrate`, as the api does)."""
    from reader.db import make_engine, migrate

    engine = make_engine(target(pg))
    await migrate(engine)
    try:
        yield engine
    finally:
        await engine.dispose()


async def make_user(engine: Any, handle: str = "ivan", role: str = "owner") -> uuid.UUID:
    """A committed user row (SRV-AUTH's users); the webauthn id is derived from the handle, so it is
    unique."""
    from sqlalchemy import text

    async with engine.begin() as conn:
        value = (
            await conn.execute(
                text(
                    "INSERT INTO users (handle, handle_skeleton, role, webauthn_user_id, display_name,"
                    " consent_evaluation) VALUES (:h, :h, :r, decode(repeat(md5(:h), 4), 'hex'), 'U', false)"
                    " RETURNING id"
                ),
                {"h": handle, "r": role},
            )
        ).scalar_one()
    return uuid.UUID(str(value))


async def scalar(engine: Any, sql: str, **params: Any) -> Any:
    from sqlalchemy import text

    async with engine.connect() as conn:
        return (await conn.execute(text(sql), params)).scalar()


async def rows(engine: Any, sql: str, **params: Any) -> list[Any]:
    from sqlalchemy import text

    async with engine.connect() as conn:
        return list((await conn.execute(text(sql), params)).all())


async def execute(engine: Any, sql: str, **params: Any) -> None:
    from sqlalchemy import text

    async with engine.begin() as conn:
        await conn.execute(text(sql), params)


@asynccontextmanager
async def api_client(
    pg: Pg,  # noqa: F811
    tmp: Path,
    handle: str = "ivan",
    jobs: Any = None,
    config_extra: str = "",
    url: str = ORIGIN,
) -> AsyncIterator[Any]:
    """The api app (`reader.api.app.create_app`) over a migrated database, with `handle`'s session cookie.
    `config_extra` is appended to reader.yaml (a `notifications:` block, for SRV-NOTIFY); `url` is the
    instance
    URL (a non-localhost one for the dev-route refusal, SRV-EVENTS FR-EVENTS-45)."""
    import httpx
    from sqlalchemy import text

    from reader.api.app import create_app
    from reader.auth.policy import SESSION_COOKIE, settings_from_config
    from reader.auth.store import _start_session, prepare
    from reader.config import load_config

    tmp.mkdir(parents=True, exist_ok=True)  # noqa: ASYNC240
    text_config = CONFIG.replace("https://localhost", url) + config_extra
    (tmp / "reader.yaml").write_text(text_config, encoding="utf-8")
    settings = settings_from_config(load_config(tmp / "reader.yaml"))
    async with migrated_engine(pg) as engine:
        await prepare(engine, settings)
        async with engine.begin() as conn:
            query = text("SELECT id FROM users WHERE handle = :h")
            user = (await conn.execute(query, {"h": handle})).scalar_one()
            cookie = await _start_session(conn, user, None)
        app = create_app(settings, engine, run_cleanup_task=False, jobs=jobs)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url=url,
            headers={"Origin": url},
            cookies={SESSION_COOKIE: cookie},
        ) as client:
            yield client


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@asynccontextmanager
async def served(app: Any, timeout_graceful_shutdown: float = 5) -> AsyncIterator[str]:
    """`app` on 127.0.0.1 in a uvicorn server task of this event loop (the engine's connections belong to
    it), with SRV-AUTH's `timeout_graceful_shutdown`. Yields the base URL; on exit sets should_exit and
    awaits the server."""
    import uvicorn

    port = free_port()
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        timeout_graceful_shutdown=timeout_graceful_shutdown,
        log_level="warning",
        # uvicorn's default log_config dictConfig()s `uvicorn` with propagate=False for the whole process, so
        # uvicorn.error records would stop reaching the root handler for every later test (SRV-AUTH's
        # serving_logs test then loses its line). The level above is still applied.
        log_config=None,
    )
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:  # noqa: ASYNC110
        await asyncio.sleep(0.05)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await asyncio.wait_for(task, 30)
