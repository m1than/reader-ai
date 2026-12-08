"""Shared fixtures for the SRV-EXPORT tests: a migrated database per test (and a second one, the scratch
instance), the users, the seed of FR-EXPORT-12's round trip, the ASGI app, and archive helpers.

The module under test (`reader.export`) is imported only through `need()` inside tests, so in the Red phase
every test fails on its own with an assertion, not a collection error. Containers carry the `export-impl` name
prefix and label (shared Docker host). No test calls a model.
"""

from __future__ import annotations

import copy
import hashlib
import importlib
import io
import json
import secrets
import shutil
import subprocess
import textwrap
import uuid
import zipfile
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from ruamel.yaml import YAML

REPO = Path(__file__).resolve().parents[3]
FIXTURES = REPO / "spec" / "fixtures" / "SRV-EXPORT"
LESSON_FIXTURES = REPO / "spec" / "fixtures" / "SRV-LESSON"
PG_IMAGE = (
    "pgvector/pgvector:0.8.7-pg18-trixie"
    "@sha256:ab49524d18df7200b74ac9a475e1db6297fc1eb57da4c214c63d10ecc4b754fa"
)
ORIGIN = "https://localhost"
CONFIG = """\
version: 1
instance: { url: "https://localhost", data_dir: ./data }
users:
  - { handle: ivan, role: owner }
  - { handle: anna, role: learner }
"""
CANARY = "kanareyka-7f3a9c"
# The three line breaks of str.splitlines() that json.dumps(ensure_ascii=False) leaves raw (FR-EXPORT-4).
LS, PS, NEL = chr(0x2028), chr(0x2029), chr(0x85)


def fixture(name: str) -> Any:
    return YAML(typ="safe", pure=True).load((FIXTURES / name).read_text(encoding="utf-8"))


def need(name: str) -> ModuleType:
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as missing:
        if missing.name and (name == missing.name or name.startswith(missing.name + ".")):
            pytest.fail(f"{name} is not implemented yet (SRV-EXPORT Red)")
        raise


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


# ---- notebooks ---------------------------------------------------------------------------------------------


def notebook(variant: str = "") -> bytes:
    """SRV-LESSON's F01 fixture with `variant` appended to the first cell: each variant is a new revision."""
    doc = copy.deepcopy(json.loads((LESSON_FIXTURES / "F01.ipynb").read_bytes()))
    if variant:
        doc["cells"][0]["source"] = [*doc["cells"][0]["source"], "\n\n" + variant]
    return json.dumps(doc, ensure_ascii=False).encode("utf-8")


# ---- database ----------------------------------------------------------------------------------------------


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
    container.with_name("export-impl-pg-" + secrets.token_hex(4)).with_kwargs(labels={"export-impl": "tests"})
    with container as c:
        yield (
            Pg(c.get_container_host_ip(), int(c.get_exposed_port(5432)), "postgres", password, "postgres"),
            c,
        )


class Databases:
    """Fresh databases on the session's server, dropped at the end of the test."""

    def __init__(self, server: Pg, container: Any) -> None:
        self.server, self.container, self.names = server, container, list[str]()

    def new(self) -> Pg:
        name = "t_" + secrets.token_hex(6)
        code, out = self.container.exec(["psql", "-U", "postgres", "-c", f"CREATE DATABASE {name}"])
        assert code == 0, out
        self.names.append(name)
        s = self.server
        return Pg(s.host, s.port, s.user, s.password, name)

    def drop(self) -> None:
        for name in self.names:
            self.container.exec(
                ["psql", "-U", "postgres", "-c", f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"]
            )


@pytest.fixture
def dbs(pg_container: tuple[Pg, Any]) -> Iterator[Databases]:
    d = Databases(*pg_container)
    yield d
    d.drop()


@dataclass
class World:
    pg: Pg
    engine: Any
    settings: Any
    blobs: Path
    users: dict[str, uuid.UUID]
    jobs: Any
    seeds: dict[str, Seed] = field(default_factory=dict)


@dataclass
class Seed:
    courses: dict[str, uuid.UUID] = field(default_factory=dict)
    lessons: dict[str, uuid.UUID] = field(default_factory=dict)
    shas: dict[str, str] = field(default_factory=dict)
    upload_with_file: str = ""
    upload_without_file: str = ""
    texts: list[str] = field(default_factory=list)


def make_jobs(engine: Any) -> Any:
    """A real SRV-EVENTS `Jobs` over an in-memory procrastinate connector, with the learner kinds."""
    import procrastinate
    import procrastinate.testing

    from reader.jobs.catalog import Catalog
    from reader.jobs.queue import Jobs

    kinds = importlib.import_module("reader.learner.jobs").JOB_KINDS
    app = procrastinate.App(connector=procrastinate.testing.InMemoryConnector())
    return Jobs(engine, app, Catalog(kinds))


def _instance_files(tmp: Path) -> tuple[Any, Path]:
    """The instance's reader.yaml (its settings) and an empty blob store under `tmp`."""
    from reader.auth.policy import settings_from_config
    from reader.config import load_config

    tmp.mkdir(parents=True, exist_ok=True)
    path = tmp / "reader.yaml"
    path.write_text(textwrap.dedent(CONFIG), encoding="utf-8")
    blobs = tmp / "blobs"
    blobs.mkdir()
    return settings_from_config(load_config(path)), blobs


async def make_world(pg: Pg, tmp: Path) -> World:
    """Migrated database with ivan (owner) and anna (learner) from reader.yaml; an empty blob store."""
    from sqlalchemy import text

    from reader.auth.store import prepare
    from reader.config import Secret
    from reader.db import DbTarget, make_engine, migrate

    settings, blobs = _instance_files(tmp)
    engine = make_engine(DbTarget(pg.host, pg.port, pg.user, pg.database, Secret(pg.password)))
    await migrate(engine)
    await prepare(engine, settings)
    async with engine.begin() as conn:
        users = {r[0]: r[1] for r in await conn.execute(text("SELECT handle, id FROM users"))}
    return World(pg, engine, settings, blobs, users, make_jobs(engine))


async def execute(w: World, sql: str, **params: Any) -> None:
    from sqlalchemy import text

    async with w.engine.begin() as conn:
        await conn.execute(text(sql), params)


async def rows(w: World, sql: str, **params: Any) -> list[Any]:
    from sqlalchemy import text

    async with w.engine.connect() as conn:
        return list((await conn.execute(text(sql), params)).mappings().all())


async def scalar(w: World, sql: str, **params: Any) -> Any:
    from sqlalchemy import text

    async with w.engine.begin() as conn:
        return (await conn.execute(text(sql), params)).scalar()


async def write(w: World, handle: str, lesson: uuid.UUID, data: bytes, stage: str = "draft") -> str:
    from reader.lessons import store

    async with w.engine.begin() as conn:
        sha, _ = await store.write_revision(conn, w.blobs, w.users[handle], lesson, data, stage, {})
    return sha


async def course(w: World, handle: str, title: str) -> uuid.UUID:
    from reader.lessons import store

    async with w.engine.begin() as conn:
        return await store.create_course(conn, w.users[handle], title, None)


async def lesson(w: World, handle: str, course_id: uuid.UUID, ordinal: int, title: str) -> uuid.UUID:
    from reader.lessons import store

    async with w.engine.begin() as conn:
        return await store.ensure_lesson(conn, w.users[handle], course_id, ordinal, title)


_EVENT = (
    "INSERT INTO learner_events (id, owner_id, recorded_at, kind, session_id, course_id, lesson_id,"
    " revision_sha256, session_kind, cell_id, item_id, cell_kind, answer_type, concepts, outcome,"
    " attempt, served_as) VALUES (:id, :o, now() - make_interval(days => 1) + make_interval(secs => :n),"
    " :kind, :s, :c, :l, :r, :sk, :cell, :item, :ck, :at, CAST(:cs AS text[]), :out, :att, :sa)"
)


async def events(w: World, handle: str, course_id: uuid.UUID, lesson_id: uuid.UUID, sha: str) -> None:
    """A lesson session written straight into the log: session_start and two counted answers."""
    session = uuid.uuid4()
    base = {"o": w.users[handle], "s": session, "c": course_id, "l": lesson_id, "r": sha}
    empty: dict[str, Any] = {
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
    await execute(w, _EVENT, **base, **(empty | {"sk": "lesson"}), id=session, kind="session_start", n=0)
    for n, (item, outcome) in enumerate((("k1", "correct"), ("k2", "wrong")), start=1):
        answer = {
            "cell": "f01-check",
            "item": item,
            "ck": "check",
            "at": "choice",
            "cs": ["con:longest-chain"],
            "out": outcome,
            "att": 1,
            "sa": "in_lesson",
        }
        await execute(w, _EVENT, **base, **(empty | answer), id=uuid.uuid4(), kind="answer", n=n)


async def goal(w: World, handle: str, course_id: uuid.UUID, statement: str, focus: list[uuid.UUID]) -> None:
    await execute(
        w,
        "INSERT INTO learner_goals (owner_id, course_id, version, state, source, statement, focus_lessons,"
        " approved_at) VALUES (:o, :c, 1, 'approved', 'intake', :s, CAST(:f AS uuid[]), now())",
        o=w.users[handle],
        c=course_id,
        s=statement,
        f=[str(f) for f in focus],
    )


async def tutor(
    w: World, handle: str, lesson_id: uuid.UUID, sha: str, question: str, answer_text: str
) -> None:
    answer = {
        "blocks": [
            {
                "text": answer_text,
                "supported": True,
                "quote": "QUOTE-" + question,
                "citations": [
                    {"span": "loc:SPANID", "page": 12, "material_title": "Book", "quote_sha256": "ab" * 32}
                ],
            }
        ],
        "gaps": [],
    }
    await execute(
        w,
        "INSERT INTO tutor_questions (owner_id, lesson_id, revision_sha256, question, state, answer,"
        " grounded,"
        " model, created_at, finished_at) VALUES (:o, :l, :r, :q, 'answered', CAST(:a AS jsonb), true,"
        " 'MODEL-NAME', now(), now())",
        o=w.users[handle],
        l=lesson_id,
        r=sha,
        q=question,
        a=json.dumps(answer),
    )


async def upload(w: World, handle: str, data: bytes | None, filename: str) -> str:
    """An upload row; `data` None leaves no inbox file. Returns the sha256 (of `data`, or random)."""
    sha = hashlib.sha256(data).hexdigest() if data is not None else secrets.token_hex(32)
    await execute(
        w,
        "INSERT INTO uploads (owner_id, sha256, size, filename, language, state) VALUES"
        " (:o, :s, :n, :f, 'en', 'received')",
        o=w.users[handle],
        s=sha,
        n=len(data) if data is not None else 1,
        f=filename,
    )
    if data is not None:
        inbox = w.blobs / "inbox"
        inbox.mkdir(exist_ok=True)
        (inbox / f"{sha}.pdf").write_bytes(data)
    return sha


async def seed_full(w: World, handle: str) -> Seed:
    """FR-EXPORT-12's round-trip seed for one user."""
    s = Seed()
    u = w.users[handle]
    s.courses["main"] = await course(w, handle, "Main course: hashes")
    s.courses["archived"] = await course(w, handle, "Archived course")
    s.courses["gone"] = await course(w, handle, "Same title")
    s.lessons["l1"] = await lesson(w, handle, s.courses["main"], 1, "Хеш-функции")
    s.lessons["l2"] = await lesson(w, handle, s.courses["main"], 2, "Published lesson")
    s.lessons["skipped"] = await lesson(w, handle, s.courses["main"], 3, "Skipped lesson")
    s.lessons["tomb"] = await lesson(w, handle, s.courses["main"], 4, "Tombstoned lesson")
    s.lessons["arch"] = await lesson(w, handle, s.courses["archived"], 1, "In archived course")
    s.lessons["gone1"] = await lesson(w, handle, s.courses["gone"], 1, "In tombstoned course")
    s.shas["v1"] = await write(w, handle, s.lessons["l1"], notebook("v1"))
    s.shas["v2"] = await write(w, handle, s.lessons["l1"], notebook("v2"))
    await write(w, handle, s.lessons["l1"], notebook("v1"))  # the revert: v1 is current again
    s.shas["l2"] = await write(w, handle, s.lessons["l2"], notebook("l2"))
    s.shas["l2b"] = await write(w, handle, s.lessons["l2"], notebook("l2b"))
    await execute(
        w, "UPDATE lessons SET published_sha256 = :s WHERE id = :l", s=s.shas["l2"], l=s.lessons["l2"]
    )
    s.shas["skipped"] = await write(w, handle, s.lessons["skipped"], notebook("skipped"))
    s.shas["tomb"] = await write(w, handle, s.lessons["tomb"], notebook("tomb"))
    s.shas["arch"] = await write(w, handle, s.lessons["arch"], notebook("arch"))
    s.shas["gone1"] = await write(w, handle, s.lessons["gone1"], notebook("gone1"))
    await execute(w, "UPDATE lessons SET skipped_at = now() WHERE id = :l", l=s.lessons["skipped"])
    await execute(w, "UPDATE lessons SET deleted_at = now() WHERE id = :l", l=s.lessons["tomb"])
    # Archive and tombstone through the position rule: a course without a position is archived or deleted.
    for key, column in (("archived", "archived_at"), ("gone", "deleted_at")):
        sql = f"UPDATE courses SET {column} = now(), position = NULL WHERE id = :c"  # noqa: S608
        await execute(w, sql, c=s.courses[key])
    await execute(
        w,
        "UPDATE courses SET position = r.n FROM (SELECT id, row_number() OVER (ORDER BY position) AS n"
        " FROM courses WHERE owner_id = :o AND position IS NOT NULL) r WHERE courses.id = r.id",
        o=u,
    )
    s.courses["same"] = await course(w, handle, "Same title")  # unsourced, same title as the tombstoned one
    for key, cell, body in (
        ("l1", "f01-explain", "Note on a cell"),
        ("l1", None, "Lesson note"),
        ("l2", None, "Published note"),
        ("tomb", None, "Note on a tombstoned lesson"),
    ):
        await execute(
            w,
            "INSERT INTO lesson_notes (owner_id, user_id, lesson_id, cell_id, body)"
            " VALUES (:o, :o, :l, :c, :b)",
            o=u,
            l=s.lessons[key],
            c=cell,
            b=body,
        )
    await execute(
        w,
        "INSERT INTO lesson_bookmarks (owner_id, user_id, lesson_id, cell_id) VALUES (:o, :o, :l, 'f01-lab')",
        o=u,
        l=s.lessons["l1"],
    )
    await execute(
        w,
        "INSERT INTO lesson_progress (owner_id, user_id, lesson_id) VALUES (:o, :o, :l)",
        o=u,
        l=s.lessons["l2"],
    )
    await events(w, handle, s.courses["main"], s.lessons["l1"], s.shas["v1"])
    await events(w, handle, s.courses["main"], s.lessons["tomb"], s.shas["tomb"])
    await execute(  # free learner text with the three line breaks JSON leaves raw (FR-EXPORT-4)
        w,
        "INSERT INTO learner_events (id, owner_id, kind, session_id, course_id, lesson_id, revision_sha256,"
        " cell_id, item_id, cell_kind, answer_type, concepts, outcome, attempt, served_as, detail)"
        " SELECT gen_random_uuid(), owner_id, 'answer', session_id, course_id, lesson_id, revision_sha256,"
        " 'f01-check', 'k3', 'check', 'exact', ARRAY['con:catch-up-probability'], 'wrong', 1, 'in_lesson',"
        " CAST(:d AS jsonb)"
        " FROM learner_events WHERE owner_id = :o AND kind = 'session_start' AND lesson_id = :l",
        o=u,
        l=s.lessons["l1"],
        d=json.dumps({"response": f"a{LS}b{PS}c{NEL}d"}),
    )
    await goal(w, handle, s.courses["main"], f"Understand hash{LS}functions{NEL}well", [s.lessons["l1"]])
    await tutor(
        w, handle, s.lessons["l1"], s.shas["v1"], "Why is SHA-256 one-way?", "Because inversion is hard."
    )
    await tutor(w, handle, s.lessons["l1"], s.shas["v1"], "cleared question", "cleared answer")
    await execute(
        w,
        "UPDATE tutor_questions SET cleared_at = now(), question = '', answer = NULL"
        " WHERE question = 'cleared question' AND owner_id = :o",
        o=u,
    )
    s.upload_with_file = await upload(w, handle, b"%PDF-1.7 own upload " + secrets.token_bytes(16), "own.pdf")
    s.upload_without_file = await upload(w, handle, None, "gone.pdf")
    w.seeds[handle] = s
    return s


async def seed_canary(w: World, handle: str) -> Seed:
    """A second user whose every exported kind of row and file carries CANARY."""
    s = Seed()
    u = w.users[handle]
    s.courses["c"] = await course(w, handle, f"{CANARY} course")
    s.lessons["l"] = await lesson(w, handle, s.courses["c"], 1, f"{CANARY} lesson")
    s.shas["v"] = await write(w, handle, s.lessons["l"], notebook(f"{CANARY} notebook"))
    await execute(
        w,
        "INSERT INTO lesson_notes (owner_id, user_id, lesson_id, cell_id, body)"
        " VALUES (:o, :o, :l, NULL, :b)",
        o=u,
        l=s.lessons["l"],
        b=f"{CANARY} note",
    )
    await execute(
        w,
        "INSERT INTO lesson_bookmarks (owner_id, user_id, lesson_id, cell_id) VALUES (:o, :o, :l, :c)",
        o=u,
        l=s.lessons["l"],
        c=f"{CANARY}-cell",
    )
    await events(w, handle, s.courses["c"], s.lessons["l"], s.shas["v"])
    await execute(  # the canary in an event's detail (the log is append-only) and in a diagnosis
        w,
        "INSERT INTO learner_events (id, owner_id, kind, session_id, course_id, lesson_id, revision_sha256,"
        " cell_id, item_id, cell_kind, answer_type, concepts, outcome, attempt, served_as, detail)"
        " SELECT gen_random_uuid(), owner_id, 'answer', session_id, course_id, lesson_id, revision_sha256,"
        " 'f01-check', 'k3', 'check', 'exact', ARRAY['con:catch-up-probability'], 'wrong', 1, 'in_lesson',"
        " CAST(:d AS jsonb) FROM learner_events WHERE owner_id = :o AND kind = 'session_start'",
        o=u,
        d=json.dumps({"response": f"{CANARY} response"}),
    )
    await execute(
        w,
        "INSERT INTO diagnoses (owner_id, id, session_id, course_id, rule, concept, events, rules_version,"
        " registry_version, language, text) SELECT owner_id, :id, session_id, course_id, 'gap.error_run',"
        " 'con:longest-chain', ARRAY[id], 1, 1, 'en', :t FROM learner_events"
        " WHERE owner_id = :o AND kind = 'answer' LIMIT 1",
        o=u,
        id="c" * 64,
        t=f"{CANARY} diagnosis",
    )
    await goal(w, handle, s.courses["c"], f"{CANARY} goal", [])
    await tutor(w, handle, s.lessons["l"], s.shas["v"], f"{CANARY} question", f"{CANARY} answer")
    s.upload_with_file = await upload(w, handle, f"%PDF {CANARY} file".encode(), f"{CANARY}.pdf")
    w.seeds[handle] = s
    return s


async def note_by_another(w: World, lesson_owner: str, author: str) -> None:
    """A note on `lesson_owner`'s lesson written by `author` (owner_id differs from user_id), carrying CANARY:
    FR-EXPORT-2's `user_id` filter keeps it out of the lesson owner's archive."""
    lesson_id = w.seeds[lesson_owner].lessons["l1"]
    await execute(
        w,
        "INSERT INTO lesson_notes (owner_id, user_id, lesson_id, cell_id, body)"
        " VALUES (:o, :a, :l, NULL, :b)",
        o=w.users[lesson_owner],
        a=w.users[author],
        l=lesson_id,
        b=f"{CANARY} foreign note",
    )


# ---- app and archives --------------------------------------------------------------------------------------


@asynccontextmanager
async def client(w: World, handle: str | None) -> AsyncIterator[Any]:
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
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=ORIGIN, headers={"Origin": ORIGIN}, cookies=cookies
    ) as c:
        yield c


async def export(w: World, handle: str) -> bytes:
    need("reader.export.routes")
    async with client(w, handle) as c:
        r = await c.get("/api/export")
    assert r.status_code == 200, r.text
    return bytes(r.content)


def members(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert z.testzip() is None
        return {i.filename: z.read(i) for i in z.infolist()}


def manifest(data: bytes) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(members(data)["manifest.json"])
    return loaded


def rezip(files: dict[str, bytes], path: Path) -> Path:
    """Write `files` (name -> bytes, in order) as a plain zip at `path`."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return path


def relist(files: dict[str, bytes]) -> dict[str, bytes]:
    """`files` with manifest.json's `files` recomputed for every other member (a self-consistent archive)."""
    m = json.loads(files["manifest.json"])
    m["files"] = {
        name: {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}
        for name, data in files.items()
        if name != "manifest.json"
    }
    out = {k: v for k, v in files.items() if k != "manifest.json"}
    out["manifest.json"] = json.dumps(m, sort_keys=True, indent=2).encode("utf-8")
    return out


async def counts(w: World, handle: str) -> dict[str, int]:
    mod = need("reader.export.counts")
    async with w.engine.connect() as conn:
        found: dict[str, int] = dict(await mod.of(conn, w.users[handle]))
    return found


async def restore(w: World, handle: str, archive: Path) -> dict[str, int]:
    mod = need("reader.export.restore")
    async with w.engine.begin() as conn:
        restored: dict[str, int] = dict(await mod.restore(conn, w.blobs, w.users[handle], archive))
    return restored


async def refused(w: World, handle: str, archive: Path) -> str:
    """The code of an import that must be refused; asserts nothing was written."""
    mod = need("reader.export.restore")
    core = need("reader.export.counts").RESTORED
    with pytest.raises(mod.ImportRefused) as caught:
        async with w.engine.begin() as conn:
            await mod.restore(conn, w.blobs, w.users[handle], archive)
    after = await counts(w, handle)
    assert all(after[k] == 0 for k in core), after
    code: str = caught.value.code
    assert str(caught.value) == code
    return code
