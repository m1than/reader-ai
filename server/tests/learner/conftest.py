"""Shared fixtures for the SRV-LEARNER tests: the spec's vectors, graded notebooks built from SRV-LESSON's own
fixtures, a migrated database with learners and courses, the ASGI app with a real `Jobs`.

The module under test (`reader.learner`) is imported only through `need()` inside tests, so in the Red
phase every test fails on its own with an assertion, not a collection error. Containers carry the
`learner-impl` name prefix and label (shared Docker host).
"""

from __future__ import annotations

import copy
import importlib
import json
import secrets
import shutil
import subprocess
import textwrap
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from ruamel.yaml import YAML

REPO = Path(__file__).resolve().parents[3]
FIXTURES = REPO / "spec" / "fixtures" / "SRV-LEARNER"
LESSON_FIXTURES = REPO / "spec" / "fixtures" / "SRV-LESSON"
RULES_RUNTIME = REPO / "server" / "src" / "reader" / "learner" / "rules.yaml"
PG_IMAGE = (
    "pgvector/pgvector:0.8.7-pg18-trixie"
    "@sha256:ab49524d18df7200b74ac9a475e1db6297fc1eb57da4c214c63d10ecc4b754fa"
)
ORIGIN = "https://localhost"
INSERT_LEARNER = (
    "INSERT INTO users (handle, role, webauthn_user_id, display_name, consent_evaluation, handle_skeleton)"
    " VALUES (:h, 'learner', :b, :h, false, :h) RETURNING id"
)
CONFIG = """\
version: 1
instance: { url: "https://localhost", data_dir: ./data }
users:
  - { handle: ivan, role: owner }
  - { handle: anna, role: learner }
"""


def fixture(name: str) -> Any:
    return YAML(typ="safe", pure=True).load((FIXTURES / name).read_text(encoding="utf-8"))


def need(name: str) -> ModuleType:
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as missing:
        if missing.name and (name == missing.name or name.startswith(missing.name + ".")):
            pytest.fail(f"{name} is not implemented yet (SRV-LEARNER Red)")
        raise


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def rules() -> Any:
    return need("reader.learner.rules").load()


def empty_registry() -> Any:
    return need("reader.kb.registry").view([])


def at_day(day: int, rules_obj: Any, hour: int = 12) -> datetime:
    """`hour`:00 local time of day `day` (2026-01-01 + day) in the rules' zone, as an aware datetime."""
    from zoneinfo import ZoneInfo

    local = datetime.combine(date(2026, 1, 1).fromordinal(date(2026, 1, 1).toordinal() + day), time(hour))
    return local.replace(tzinfo=ZoneInfo(rules_obj.day_zone)).astimezone(UTC)


def day_date(day: int) -> date:
    return date.fromordinal(date(2026, 1, 1).toordinal() + day)


# ---- graded notebooks (SRV-LESSON VEC-LESSON-2 F01 + VEC-LESSON-4 ops) -------------------------------------


def _add(doc: Any, pointer: str, value: Any) -> None:
    """RFC 6902 `add` (the only op VEC-LESSON-4 uses)."""
    parts = [p.replace("~1", "/").replace("~0", "~") for p in pointer.split("/")[1:]]
    node = doc
    for part in parts[:-1]:
        node = node[int(part)] if isinstance(node, list) else node[part]
    last = parts[-1]
    if isinstance(node, list):
        node.append(value) if last == "-" else node.insert(int(last), value)
    else:
        node[last] = value


def graded_notebook(
    check_items: list[dict[str, Any]] | None = None, language: str = "en", teaches: list[str] | None = None
) -> bytes:
    """F01 with VEC-LESSON-4's graded ops; `check_items` replaces the items of cell `f01-check`."""
    ops = YAML(typ="safe", pure=True).load((LESSON_FIXTURES / "graded.yaml").read_text(encoding="utf-8"))[
        "ops"
    ]
    doc = json.loads((LESSON_FIXTURES / "F01.ipynb").read_bytes())
    for op in ops:
        assert op["op"] == "add"
        _add(doc, op["path"], copy.deepcopy(op["value"]))
    doc["metadata"]["reader"]["language"] = language
    if teaches is not None:
        doc["metadata"]["reader"]["teaches"] = teaches
    if check_items is not None:
        cell = next(c for c in doc["cells"] if c["id"] == "f01-check")
        cell["metadata"]["reader"]["items"] = copy.deepcopy(check_items)
    return json.dumps(doc, ensure_ascii=False).encode("utf-8")


def choice_item(item_id: str, concept: str, correct: int = 0) -> dict[str, Any]:
    return {
        "id": item_id,
        "text": f"Question {item_id}?",
        "concepts": [concept],
        "answer": {"type": "choice", "options": ["A", "B", "C"], "correct": correct},
    }


# ---- database -----------------------------------------------------------------------------------------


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
    container = PostgresContainer(
        PG_IMAGE, username="postgres", password=password, dbname="postgres", driver=None
    )
    container.with_name("learner-impl-pg-" + secrets.token_hex(4)).with_kwargs(
        labels={"learner-impl": "tests"}
    )
    with container as c:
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


@dataclass
class World:
    engine: Any
    settings: Any
    blobs: Path
    users: dict[str, uuid.UUID]
    jobs: Any
    courses: dict[str, uuid.UUID] = field(default_factory=dict)
    lessons: dict[str, uuid.UUID] = field(default_factory=dict)
    shas: dict[str, str] = field(default_factory=dict)


def make_jobs(engine: Any) -> Any:
    """A real SRV-EVENTS `Jobs` over an in-memory procrastinate connector, with the learner kinds."""
    import procrastinate
    import procrastinate.testing

    from reader.jobs.catalog import Catalog
    from reader.jobs.queue import Jobs

    kinds = need("reader.learner.jobs").JOB_KINDS
    app = procrastinate.App(connector=procrastinate.testing.InMemoryConnector())
    return Jobs(engine, app, Catalog(kinds))


async def make_world(pg: Pg, tmp: Path, extra_users: tuple[str, ...] = ()) -> World:
    """Migrated database; ivan (owner), anna (learner) and `extra_users` (learners); one course per user with
    lesson 1 holding the graded notebook (`courses[h]`, `lessons[h]`, `shas[h]`)."""
    from sqlalchemy import text

    from reader.auth.policy import settings_from_config
    from reader.auth.store import prepare
    from reader.config import Secret, load_config
    from reader.db import DbTarget, make_engine, migrate

    path = tmp / "reader.yaml"
    path.write_text(textwrap.dedent(CONFIG), encoding="utf-8")
    settings = settings_from_config(load_config(path))
    engine = make_engine(DbTarget(pg.host, pg.port, pg.user, pg.database, Secret(pg.password)))
    await migrate(engine)
    await prepare(engine, settings)
    async with engine.begin() as conn:
        for handle in extra_users:
            await conn.execute(
                text(
                    "INSERT INTO users (handle, role, webauthn_user_id, display_name, consent_evaluation,"
                    " handle_skeleton) VALUES (:h, 'learner', :w, :h, false, :h)"
                ),
                {"h": handle, "w": secrets.token_bytes(64)},
            )
        users = {r[0]: r[1] for r in await conn.execute(text("SELECT handle, id FROM users"))}
    blobs = tmp / "blobs"
    blobs.mkdir()
    w = World(engine, settings, blobs, users, make_jobs(engine))
    for handle in users:
        course, lesson = await add_lesson(w, handle)
        w.courses[handle], w.lessons[handle] = course, lesson
        w.shas[handle] = await write(w, handle, lesson, graded_notebook())
    return w


async def add_lesson(
    w: World, handle: str, course: uuid.UUID | None = None, ordinal: int = 1
) -> tuple[uuid.UUID, uuid.UUID]:
    from reader.lessons import store

    async with w.engine.begin() as conn:
        if course is None:
            course = await store.create_course(conn, w.users[handle], f"Course {secrets.token_hex(3)}", None)
        lesson = await store.ensure_lesson(conn, w.users[handle], course, ordinal, f"Lesson {ordinal}")
    return course, lesson


async def fresh_learner(w: World, prefix: str = "u") -> str:
    """A new learner with their own course and graded lesson 1 (v1: a learner opens only own lessons)."""
    from sqlalchemy import text

    handle = prefix + secrets.token_hex(3)
    async with w.engine.begin() as conn:
        w.users[handle] = (
            await conn.execute(
                text(INSERT_LEARNER),
                {"h": handle, "b": secrets.token_bytes(64)},
            )
        ).scalar_one()
    course, lesson = await add_lesson(w, handle)
    w.courses[handle], w.lessons[handle] = course, lesson
    w.shas[handle] = await write(w, handle, lesson, graded_notebook())
    return handle


async def write(w: World, handle: str, lesson: uuid.UUID, data: bytes) -> str:
    from reader.lessons import store

    async with w.engine.begin() as conn:
        sha, _ = await store.write_revision(conn, w.blobs, w.users[handle], lesson, data, "draft", {})
    return sha


async def rows(w: World, sql: str, **params: Any) -> list[Any]:
    from sqlalchemy import text

    async with w.engine.connect() as conn:
        return list((await conn.execute(text(sql), params)).mappings().all())


async def scalar(w: World, sql: str, **params: Any) -> Any:
    from sqlalchemy import text

    async with w.engine.begin() as conn:  # begin: an INSERT ... RETURNING commits
        return (await conn.execute(text(sql), params)).scalar()


async def execute(w: World, sql: str, **params: Any) -> None:
    from sqlalchemy import text

    async with w.engine.begin() as conn:
        await conn.execute(text(sql), params)


@asynccontextmanager
async def client(w: World, handle: str | None, origin: bool = True) -> AsyncIterator[Any]:
    import httpx

    from reader.api.app import create_app
    from reader.auth.policy import SESSION_COOKIE
    from reader.auth.store import _start_session

    app = create_app(w.settings, w.engine, run_cleanup_task=False, jobs=w.jobs)
    app.state.blobs_root = w.blobs
    cookies: dict[str, str] = {}
    if handle:
        async with w.engine.begin() as conn:
            cookies[SESSION_COOKIE] = await _start_session(conn, w.users[handle], None)
    headers = {"Origin": ORIGIN} if origin else {}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=ORIGIN, headers=headers, cookies=cookies
    ) as c:
        yield c


def new_id() -> str:
    return str(uuid.uuid4())


async def open_lesson(c: Any, lesson: uuid.UUID, session_id: str | None = None) -> dict[str, Any]:
    r = await c.post(
        "/api/learner/sessions", json={"session_id": session_id or new_id(), "lesson_id": str(lesson)}
    )
    assert r.status_code in (200, 201), r.text
    body: dict[str, Any] = r.json()
    return body


async def post(c: Any, *events: dict[str, Any]) -> list[dict[str, Any]]:
    r = await c.post("/api/learner/events", json={"events": list(events)})
    assert r.status_code == 200, r.text
    results: list[dict[str, Any]] = r.json()["results"]
    return results


# The default graded notebook's items (VEC-LESSON-4): item id -> (cell id, cell kind, answer type, concept).
ITEMS = {
    "q2": ("f01-diagnostic", "diagnostic", "choice", "con:catch-up-probability"),
    "f01-recall": ("f01-recall", "recall", None, "con:catch-up-probability"),
    "k1": ("f01-check", "check", "choice", "con:longest-chain"),
    "k2": ("f01-check", "check", "number", "con:catch-up-probability"),
    "k3": ("f01-check", "check", "exact", "con:catch-up-probability"),
    "k4": ("f01-check", "check", "self", "con:longest-chain"),
    "g1": ("f01-check", "check", "graph", "con:catch-up-probability"),
    "c1": ("f01-check", "check", "choice", "con:second"),
    "c2": ("f01-check", "check", "choice", "con:second"),
    "g": ("f01-check", "check", "graph", "con:second"),
}
CORRECT = {"k1": 0, "k2": 0.628, "k3": "Poisson", "q2": 1}
WRONG = {"k1": 1, "k2": 0.7, "k3": "Gauss", "q2": 0}


async def seed_session(
    w: World,
    handle: str,
    answers: list[tuple[str, str]],
    days_ago: int = 1,
    end: bool = True,
    served_as: str = "in_lesson",
) -> uuid.UUID:
    """A lesson session written straight into the log `days_ago` days back (the server writes recorded_at
    itself, so a past day needs a direct insert): session_start, counted first-attempt answers, optionally
    session_end."""
    session = uuid.uuid4()
    base = {
        "o": w.users[handle],
        "s": session,
        "c": w.courses[handle],
        "l": w.lessons[handle],
        "r": w.shas[handle],
        "d": days_ago,
    }
    columns = (
        "INSERT INTO learner_events (id, owner_id, recorded_at, kind, session_id, course_id, lesson_id,"
        " revision_sha256, session_kind, cell_id, item_id, cell_kind, answer_type, concepts, outcome,"
        " attempt, served_as) VALUES (:id, :o, now() - make_interval(days => :d) + make_interval(secs => :n),"
        " :kind, :s, :c, :l, :r, :sk, :cell, :item, :ck, :at, CAST(:cs AS text[]), :out, :att, :sa)"
    )
    empty = {
        "sk": None,
        "cell": None,
        "item": None,
        "ck": None,
        "at": None,
        "cs": [],
        "out": None,
        "att": None,
        "sa": None,
    }
    await execute(w, columns, **base, **(empty | {"sk": "lesson"}), id=session, kind="session_start", n=0)
    for n, (item, outcome) in enumerate(answers, start=1):
        cell, kind, atype, concept = ITEMS[item]
        await execute(
            w,
            columns,
            **base,
            **(
                empty
                | {
                    "cell": cell,
                    "item": item,
                    "ck": kind,
                    "at": atype,
                    "cs": [concept],
                    "out": outcome,
                    "att": 1,
                    "sa": served_as,
                }
            ),
            id=uuid.uuid4(),
            kind="answer",
            n=n,
        )
    if end:
        ids = need("reader.learner.ids")
        await execute(
            w,
            columns,
            **base,
            **empty,
            id=ids.session_end_id(w.users[handle], session),
            kind="session_end",
            n=len(answers) + 1,
        )
    return session


async def run_diagnose(w: World, handle: str, session: uuid.UUID, **kwargs: Any) -> Any:
    jobs = need("reader.learner.jobs")
    async with w.engine.begin() as conn:
        return await jobs.diagnose(conn, w.blobs, w.users[handle], session, **kwargs)


def answer(
    session: str, item_id: str, response: Any, cell_id: str = "f01-check", **extra: Any
) -> dict[str, Any]:
    event = {"id": new_id(), "kind": "answer", "session_id": session, "cell_id": cell_id, "item_id": item_id}
    if response is not None:
        event["response"] = response
    event.update(extra)
    return event


def shown(session: str, cell: str, diagram: str, **extra: Any) -> dict[str, Any]:
    return {"kind": "diagram_shown", "session_id": session, "cell_id": cell, "diagram_id": diagram, **extra}


def drawn(session: str, cell: str, diagram: str, pairs: list[list[str]], **extra: Any) -> dict[str, Any]:
    return {
        "kind": "diagram_drawn",
        "session_id": session,
        "cell_id": cell,
        "diagram_id": diagram,
        "pairs": pairs,
        **extra,
    }


# ---- diagrams (SRV-LESSON VEC-LESSON-5's base diagrams on F01's graded notebook; ADR-0047) -----------------


def diagram_specs() -> list[dict[str, Any]]:
    """VEC-LESSON-5's base diagrams: dia:fork (concept con:longest-chain, shown by f01-explain, blank e2) and
    dia:graph (named by a graph item, shown by no cell)."""
    base = YAML(typ="safe", pure=True).load((LESSON_FIXTURES / "diagrams.yaml").read_text(encoding="utf-8"))
    return copy.deepcopy(base["base_ops"][0]["value"])


GRAPH_ITEM: dict[str, Any] = {
    "id": "g1",
    "text": "Draw every causes arrow between these.",
    "concepts": ["con:catch-up-probability"],
    "answer": {"type": "graph", "diagram": "dia:graph", "rel": "causes"},
}


def diagram_notebook(fork_concept: str | None = None) -> bytes:
    """F01 with VEC-LESSON-4's graded ops, dia:fork shown by f01-explain (its concept `fork_concept` when given),
    and the graph item g1 of f01-check naming dia:graph (causes; key (x,y), (y,x), (y,z))."""
    doc = json.loads(graded_notebook())
    doc["metadata"]["reader"]["diagrams"] = diagram_specs()
    if fork_concept is not None:
        fork = next(d for d in doc["metadata"]["reader"]["diagrams"] if d["id"] == "dia:fork")
        fork["concept"] = fork_concept
    cell = {c["id"]: c for c in doc["cells"]}
    cell["f01-explain"]["metadata"]["reader"]["diagram"] = "dia:fork"
    cell["f01-check"]["metadata"]["reader"]["items"].append(copy.deepcopy(GRAPH_ITEM))
    return json.dumps(doc, ensure_ascii=False).encode("utf-8")


def route_notebook() -> bytes:
    """A check cell of g (graph, dia:graph), c1 (choice) and c2 (choice), all on con:second, and no recall
    card: the review pool of con:second is [g, c1, c2], and its route list is [c1, g, c2] (FR-LEARNER-13)."""
    graph = {**GRAPH_ITEM, "id": "g", "concepts": ["con:second"]}
    items = [graph, choice_item("c1", "con:second"), choice_item("c2", "con:second")]
    doc = json.loads(graded_notebook(items))
    doc["metadata"]["reader"]["diagrams"] = [s for s in diagram_specs() if s["id"] == "dia:graph"]
    doc["cells"] = [c for c in doc["cells"] if c["id"] != "f01-recall"]
    return json.dumps(doc, ensure_ascii=False).encode("utf-8")


async def diagram_learner(w: World, prefix: str = "d", fork_concept: str | None = None) -> str:
    """A learner whose current lesson 1 is diagram_notebook(fork_concept)."""
    handle = await fresh_learner(w, prefix)
    w.shas[handle] = await write(w, handle, w.lessons[handle], diagram_notebook(fork_concept))
    return handle


async def route_learner(w: World, prefix: str = "r") -> str:
    """A learner whose current lesson 1 is route_notebook()."""
    handle = await fresh_learner(w, prefix)
    w.shas[handle] = await write(w, handle, w.lessons[handle], route_notebook())
    return handle
