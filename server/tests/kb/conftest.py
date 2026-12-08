"""Shared fixtures for the SRV-KB tests: the spec's vector, a migrated database with two owners and
a lesson each.

The module under test (`reader.kb`) is imported only through `need()` inside tests, so in the Red phase
every test fails on its own with an assertion, not a collection error.
"""

from __future__ import annotations

import importlib
import secrets
import shutil
import subprocess
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from ruamel.yaml import YAML

REPO = Path(__file__).resolve().parents[3]
FIXTURES = REPO / "spec" / "fixtures" / "SRV-KB"
PG_IMAGE = (
    "pgvector/pgvector:0.8.7-pg18-trixie"
    "@sha256:ab49524d18df7200b74ac9a475e1db6297fc1eb57da4c214c63d10ecc4b754fa"
)


def fixture(name: str) -> Any:
    return YAML(typ="safe", pure=True).load((FIXTURES / name).read_text(encoding="utf-8"))


def need(name: str) -> ModuleType:
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as missing:
        if missing.name and (name == missing.name or name.startswith(missing.name + ".")):
            pytest.fail(f"{name} is not implemented yet (SRV-KB Red)")
        raise


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@dataclass(frozen=True)
class Pg:
    host: str
    port: int
    user: str
    password: str
    database: str


def _daemon_up() -> bool:
    if shutil.which("docker") is None:
        return False
    return subprocess.run(["docker", "info"], capture_output=True, check=False, timeout=20).returncode == 0  # noqa: S607


@pytest.fixture(scope="session")
def pg_container() -> Iterator[tuple[Pg, Any]]:
    if not _daemon_up():
        pytest.skip("docker daemon not reachable (Postgres via testcontainers)")
    from testcontainers.community.postgres import PostgresContainer

    password = "pw-" + secrets.token_hex(8)
    with PostgresContainer(
        PG_IMAGE, username="postgres", password=password, dbname="postgres", driver=None
    ) as c:
        yield (
            Pg(c.get_container_host_ip(), int(c.get_exposed_port(5432)), "postgres", password, "postgres"),
            c,
        )


@pytest.fixture
def pg(pg_container: tuple[Pg, Any]) -> Iterator[Pg]:
    """A fresh database, dropped after the test (WITH (FORCE) also ends connections the test left open)."""
    server, container = pg_container
    name = "t_" + secrets.token_hex(6)
    code, out = container.exec(["psql", "-U", "postgres", "-c", f"CREATE DATABASE {name}"])
    assert code == 0, out
    yield Pg(server.host, server.port, server.user, server.password, name)
    code, out = container.exec(
        ["psql", "-U", "postgres", "-c", f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"]
    )
    assert code == 0, out


@dataclass(frozen=True)
class World:
    engine: Any
    users: dict[str, uuid.UUID]
    lessons: dict[str, uuid.UUID]


@asynccontextmanager
async def world(pg: Pg) -> AsyncIterator[World]:
    """Migrated database; owners ivan and anna, each with one course and one lesson."""
    from sqlalchemy import text

    from reader.config import Secret
    from reader.db import DbTarget, make_engine, migrate

    engine = make_engine(DbTarget(pg.host, pg.port, pg.user, pg.database, Secret(pg.password)))
    await migrate(engine)
    users: dict[str, uuid.UUID] = {}
    lessons: dict[str, uuid.UUID] = {}
    async with engine.begin() as conn:
        for handle, role in (("ivan", "owner"), ("anna", "learner")):
            users[handle] = (
                await conn.execute(
                    text(
                        "INSERT INTO users (handle, role, webauthn_user_id, display_name, consent_evaluation,"
                        " handle_skeleton) VALUES (:h, :r, :w, :h, false, :h) RETURNING id"
                    ),
                    {"h": handle, "r": role, "w": secrets.token_bytes(64)},
                )
            ).scalar_one()
            course = (
                await conn.execute(
                    text("INSERT INTO courses (owner_id, title, position) VALUES (:o, :t, 1) RETURNING id"),
                    {"o": users[handle], "t": f"Course {handle}"},
                )
            ).scalar_one()
            lessons[handle] = (
                await conn.execute(
                    text(
                        "INSERT INTO lessons (owner_id, course_id, ordinal, title) VALUES (:o, :c, 1, 'L1')"
                        " RETURNING id"
                    ),
                    {"o": users[handle], "c": course},
                )
            ).scalar_one()
    try:
        yield World(engine, users, lessons)
    finally:
        await engine.dispose()
