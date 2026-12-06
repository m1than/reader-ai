"""Shared fixtures for the SRV-GOAL tests (spec/modules/SRV-GOAL.yaml): the spec's vectors, a migrated database
with two learners who each own a course with four lessons and a study plan, a fake Provider port, fake jobs, a
controlled clock and an api client with a session.

@trace VEC-GOAL-1

The module under test (`reader.goal`) is imported only through `need()` inside tests, so in the Red phase every
test fails on its own with an assertion, not a collection error. No test makes a model call: the Provider is a
fake (SRV-AGENT's port), and nothing here holds book text or a real person's data.
"""

from __future__ import annotations

import datetime as dt
import importlib
import json
import os
import secrets
import shutil
import subprocess
import textwrap
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, nullcontext
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
import pytest
from ruamel.yaml import YAML

REPO = Path(__file__).resolve().parents[3]
FIXTURES = REPO / "spec" / "fixtures" / "SRV-GOAL"
SPEC = REPO / "spec" / "modules" / "SRV-GOAL.yaml"
ORIGIN = "https://localhost"
PG_IMAGE = (
    "pgvector/pgvector:0.8.7-pg18-trixie@sha256:ab49524d18df7200b74ac9a475e1db6297fc1eb57da4c214c63d10ecc4b754fa"
)
CONFIG = """\
version: 1
instance: { url: "https://localhost", data_dir: ./data }
users:
  - { handle: ivan, role: owner }
  - { handle: anna, role: learner }
sharing: {}
"""
T0 = dt.datetime(2026, 12, 1, 9, 0, tzinfo=dt.UTC)
GOAL_TABLES = ("learner_goals", "goal_intakes", "goal_turns", "goal_calls", "goal_reasks")


def load_yaml(path: Path) -> Any:
    return YAML(typ="safe", pure=True).load(path.read_text(encoding="utf-8"))


def fixture(name: str) -> Any:
    return load_yaml(FIXTURES / name)


def spec() -> dict[str, Any]:
    data: dict[str, Any] = load_yaml(SPEC)
    return data


def bounds() -> dict[str, Any]:
    value: dict[str, Any] = spec()["bounds"]
    return value


def need(name: str) -> ModuleType:
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as missing:
        if missing.name and (name == missing.name or name.startswith(missing.name + ".")):
            pytest.fail(f"{name} is not implemented yet (SRV-GOAL Red)")
        raise


def text_of(value: Any) -> Any:
    """Vector text notation: {fill, length} and {concat: [...]} (templates.yaml, outputs.yaml)."""
    if isinstance(value, dict) and "fill" in value:
        return value["fill"] * value["length"]
    if isinstance(value, dict) and "concat" in value:
        return "".join(text_of(p) for p in value["concat"])
    return value


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


# ---- database ----------------------------------------------------------------------------------------------------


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


def fresh_pg(pg_container: tuple[Pg, Any]) -> Pg:
    """A new empty database on the session's server (one per test, or per Hypothesis example)."""
    server, container = pg_container
    name = "t_" + secrets.token_hex(6)
    code, out = container.exec(["psql", "-U", "postgres", "-c", f"CREATE DATABASE {name}"])
    assert code == 0, out
    return Pg(server.host, server.port, server.user, server.password, name)


@pytest.fixture
def pg(pg_container: tuple[Pg, Any]) -> Iterator[Pg]:
    """A fresh database, dropped after the test (WITH (FORCE) also ends connections the test left open)."""
    db = fresh_pg(pg_container)
    yield db
    code, out = pg_container[1].exec(
        ["psql", "-U", "postgres", "-c", f"DROP DATABASE IF EXISTS {db.database} WITH (FORCE)"]
    )
    assert code == 0, out


@dataclass
class Clock:
    """The module clock (FR-GOAL-9 seams): `app.state.goal_clock` and `Deps.clock`."""

    now: dt.datetime = T0

    def __call__(self) -> dt.datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now = self.now + dt.timedelta(seconds=seconds)


@dataclass
class World:
    engine: Any
    settings: Any
    users: dict[str, uuid.UUID]
    courses: dict[str, uuid.UUID]
    lessons: dict[str, list[uuid.UUID]]
    clock: Clock = field(default_factory=Clock)


async def make_world(pg: Pg, tmp: Path) -> World:
    """ivan (owner) and anna (learner): each owns course 'Course <handle>' with lessons L1-L4 and a study plan
    (start 2026-12-01, 8 weeks, confirmed at T0 - 1 h) over a synthetic material."""
    from sqlalchemy import text

    from reader.auth.policy import settings_from_config
    from reader.auth.store import prepare
    from reader.config import Secret, load_config
    from reader.db import DbTarget, make_engine, migrate

    os.makedirs(tmp, exist_ok=True)
    path = tmp / "reader.yaml"
    path.write_text(textwrap.dedent(CONFIG), encoding="utf-8")
    settings = settings_from_config(load_config(path))
    engine = make_engine(DbTarget(pg.host, pg.port, pg.user, pg.database, Secret(pg.password)))
    await migrate(engine)
    await prepare(engine, settings)
    courses: dict[str, uuid.UUID] = {}
    lessons: dict[str, list[uuid.UUID]] = {}
    async with engine.begin() as conn:
        users = {r[0]: r[1] for r in await conn.execute(text("SELECT handle, id FROM users"))}
        for n, handle in enumerate(("ivan", "anna")):
            owner = users[handle]
            course = (
                await conn.execute(
                    text("INSERT INTO courses (owner_id, title, position) VALUES (:o, :t, 1) RETURNING id"),
                    {"o": owner, "t": f"Course {handle}"},
                )
            ).scalar_one()
            courses[handle] = course
            lessons[handle] = [
                (
                    await conn.execute(
                        text(
                            "INSERT INTO lessons (owner_id, course_id, ordinal, title) VALUES (:o, :c, :n, :t)"
                            " RETURNING id"
                        ),
                        {"o": owner, "c": course, "n": i, "t": f"L{i}"},
                    )
                ).scalar_one()
                for i in range(1, 5)
            ]
            sha = f"{n + 1:x}" * 64
            material = (
                await conn.execute(
                    text(
                        "INSERT INTO materials (owner_id, sha256, config_id, page_count) VALUES (:o, :s, :c, 10)"
                        " RETURNING id"
                    ),
                    {"o": owner, "s": sha, "c": f"synthetic-{handle}"},
                )
            ).scalar_one()
            ingest = (
                await conn.execute(
                    text(
                        "INSERT INTO ingests (owner_id, material_id, converter_version, artifact_id, span_count,"
                        " outline_count, outline_source, pages_without_text)"
                        " VALUES (:o, :m, 'v1', :a, 0, 0, 'bookmarks', '{}') RETURNING id"
                    ),
                    {"o": owner, "m": material, "a": "0" * 64},
                )
            ).scalar_one()
            await conn.execute(
                text(
                    "INSERT INTO study_plans (course_id, owner_id, plan_course_id, material_sha256, ingest_id,"
                    " total_weeks, minutes_per_day, rate_centi, start_date, plan_sha256, confirmed_at)"
                    " VALUES (:c, :o, :p, :s, :i, 8, 30, 100, DATE '2026-12-01', :h, :t)"
                ),
                {"c": course, "o": owner, "p": f"plan-{handle}", "s": sha, "i": ingest, "h": "e" * 64,
                 "t": T0 - dt.timedelta(hours=1)},
            )
    return World(engine, settings, users, courses, lessons)


@asynccontextmanager
async def world(pg: Pg, tmp: Path) -> AsyncIterator[World]:
    w = await make_world(pg, tmp)
    try:
        yield w
    finally:
        await w.engine.dispose()


async def scalar(engine: Any, sql: str, **params: Any) -> Any:
    from sqlalchemy import text

    async with engine.connect() as conn:
        return (await conn.execute(text(sql), params)).scalar()


async def rows(engine: Any, sql: str, **params: Any) -> list[Any]:
    from sqlalchemy import text

    async with engine.connect() as conn:
        return list(await conn.execute(text(sql), params))


async def execute(engine: Any, sql: str, **params: Any) -> None:
    from sqlalchemy import text

    async with engine.begin() as conn:
        await conn.execute(text(sql), params)


async def snapshot(engine: Any, tables: tuple[str, ...] = GOAL_TABLES) -> dict[str, list[Any]]:
    out: dict[str, list[Any]] = {}
    for table in tables:
        out[table] = sorted(
            (tuple(str(v) for v in r) for r in await rows(engine, f"SELECT * FROM {table}")),
        )
    return out


# ---- fakes --------------------------------------------------------------------------------------------------------


@dataclass
class Reply:
    """One scripted Provider result: text, or an SRV-AGENT error code to raise."""

    text: str = '{"done": true}'
    code: str | None = None
    stop_reason: str | None = "end_turn"
    sdk_usd: Decimal = Decimal("0.005")


@dataclass
class FakeProvider:
    """The SRV-AGENT Provider port (FR-AGENT-6): records every StageCall, returns scripted replies."""

    replies: list[Reply] = field(default_factory=list)
    calls: list[Any] = field(default_factory=list)

    async def run(self, call: Any) -> Any:
        from reader.agent.errors import agent_error
        from reader.agent.pricing import Usage
        from reader.agent.provider import StageResult

        self.calls.append(call)
        reply = self.replies.pop(0) if self.replies else Reply()
        if reply.code is not None:
            raise agent_error(reply.code)
        usage = Usage(input=2, output=80, cache_write_5m=0, cache_write_1h=900, cache_read=0)
        return StageResult(reply.text, usage, reply.sdk_usd, "claude-sonnet-5-5", reply.stop_reason)


@dataclass
class FakeJobs:
    """The api's SRV-EVENTS `Jobs`, recording enqueues; `fail` makes enqueue raise."""

    enqueued: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    fail: bool = False

    async def enqueue(self, kind_name: str, args: Any, schedule_in: int = 0) -> Any:
        if self.fail:
            raise RuntimeError("queue down")
        self.enqueued.append((kind_name, dict(args)))
        return type("Result", (), {"kind": "queued", "job_id": len(self.enqueued)})()

    async def job_status(self, kind_name: str, key: str) -> str:
        return "none"


def deps(w: World, provider: Any, queue: FakeJobs | None = None) -> Any:
    """FR-GOAL-9 seams; `queue` records what the job enqueues (a throwaway recorder when not given)."""
    jobs = need("reader.goal.jobs")
    recorder = queue if queue is not None else FakeJobs()
    return jobs.Deps(provider=lambda _engine: nullcontext(provider), clock=w.clock, jobs=lambda: recorder)


async def run_turn(w: World, call_id: uuid.UUID | str, provider: Any, queue: FakeJobs | None = None) -> None:
    """Run the `goal.turn` handler once, as the SRV-EVENTS wrapper does (one connection, one transaction)."""
    jobs = need("reader.goal.jobs")
    from reader.jobs.model import JobContext

    turn, _sweep = jobs.make_kinds(deps(w, provider, queue))
    args = turn.args.model_validate({"call_id": str(call_id)})
    async with w.engine.connect() as conn, conn.begin():
        await turn.handler(args, conn, JobContext(job_id=1, key="test", attempts=0))


async def run_sweep(w: World) -> None:
    jobs = need("reader.goal.jobs")
    from reader.jobs.model import JobContext

    _turn, sweep = jobs.make_kinds(deps(w, FakeProvider()))
    args = sweep.args.model_validate({"slot": 1})
    async with w.engine.connect() as conn, conn.begin():
        await sweep.handler(args, conn, JobContext(job_id=2, key="test", attempts=0))


async def pending_calls(w: World) -> list[uuid.UUID]:
    return [r[0] for r in await rows(w.engine, "SELECT id FROM goal_calls WHERE state = 'pending' ORDER BY submitted_at")]


# ---- api ----------------------------------------------------------------------------------------------------------


async def session_for(w: World, handle: str) -> str:
    from reader.auth.store import _start_session

    async with w.engine.begin() as conn:
        return await _start_session(conn, w.users[handle], None)


@asynccontextmanager
async def client(
    w: World, handle: str | None = "ivan", jobs: Any = None, origin: bool = True
) -> AsyncIterator[httpx.AsyncClient]:
    from reader.api.app import create_app
    from reader.auth.policy import SESSION_COOKIE

    app = create_app(w.settings, w.engine, run_cleanup_task=False, jobs=jobs if jobs is not None else FakeJobs())
    app.state.goal_clock = w.clock
    cookies = {SESSION_COOKIE: await session_for(w, handle)} if handle else {}
    headers = {"Origin": ORIGIN} if origin else {}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=ORIGIN, headers=headers, cookies=cookies
    ) as c:
        yield c


async def start_intake(
    c: httpx.AsyncClient, w: World, handle: str = "ivan", *, consent: bool = False, material: str | None = None,
    language: str = "ru",
) -> dict[str, Any]:
    body: dict[str, Any] = {"course_title": "Синтетический курс", "language": language, "consent_intake": consent}
    if material is None:
        body["course_id"] = str(w.courses[handle])
    else:
        body["material_id"] = material
    r = await c.post("/api/goal/intakes", json=body)
    assert r.status_code in (200, 201), r.text
    view: dict[str, Any] = r.json()
    return view


async def step(c: httpx.AsyncClient, view: dict[str, Any], **action: Any) -> dict[str, Any]:
    r = await c.post(f"/api/goal/intakes/{view['intake_id']}/steps", json={"step": view["step"], **action})
    assert r.status_code == 200, r.text
    out: dict[str, Any] = r.json()
    return out


async def i1_to_summary(c: httpx.AsyncClient, w: World, handle: str = "ivan") -> dict[str, Any]:
    """A course intake with consent off: Q1-Q3 answered with their probes, Q4 skipped, Q5 passed, Q6 picks L1 as
    focus and L4 as not needed, Q7 skipped; ends in the template summary."""
    v = await start_intake(c, w, handle)
    for slot, n in (("Q1", 3), ("Q2", 2), ("Q3", 2)):
        for k in range(n):
            assert v["slot"] == slot
            v = await step(c, v, answer=f"Ответ {slot}.{k}")
    v = await step(c, v, skip=True)  # Q4
    v = await step(c, v, form=True)  # Q5
    v = await step(
        c, v, focus_lessons=[str(w.lessons[handle][0])], skip_lessons=[str(w.lessons[handle][3])]
    )  # Q6
    v = await step(c, v, skip=True)  # Q7
    assert v["phase"] == "summary"
    return v


async def approve(c: httpx.AsyncClient, view: dict[str, Any], **values: Any) -> dict[str, Any]:
    body = {"statement": "Я хочу проверять подписи сам.", **values}
    r = await c.post(f"/api/goal/intakes/{view['intake_id']}/approve", json=body)
    assert r.status_code == 201, r.text
    out: dict[str, Any] = r.json()
    return out


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)
