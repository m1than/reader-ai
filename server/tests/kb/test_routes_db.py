"""SRV-KB FR-KB-12: the owner's G2 routes through the ASGI app, and their log line. [db]

@trace FR-KB-12
"""

from __future__ import annotations

import logging
import re
import textwrap
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest

from .conftest import Pg, need

pytestmark = pytest.mark.anyio
ORIGIN = "https://localhost"
CONFIG = """\
version: 1
instance: { url: "https://localhost", data_dir: ./data }
users:
  - { handle: ivan, role: owner }
  - { handle: anna, role: learner }
sharing: {}
"""
LOG = re.compile(
    r"kb\.decide batch=[0-9a-f-]{36} approve=(true|false) version=[0-9]+ dropped=[0-9]+ restored=[0-9]+"
)
TABLES = ("kb_batches", "kb_concepts", "kb_aliases", "kb_edges", "kb_registries")


@dataclass
class World:
    engine: Any
    settings: Any
    users: dict[str, uuid.UUID]
    lessons: dict[str, uuid.UUID]


async def make_world(pg: Pg, tmp: Path) -> World:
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
    lessons: dict[str, uuid.UUID] = {}
    async with engine.begin() as conn:
        users = {r[0]: r[1] for r in await conn.execute(text("SELECT handle, id FROM users"))}
        for handle, title in (("ivan", "Урок 1"), ("anna", "Lesson A")):
            course = (
                await conn.execute(
                    text("INSERT INTO courses (owner_id, title, position) VALUES (:o, 'C', 1) RETURNING id"),
                    {"o": users[handle]},
                )
            ).scalar_one()
            lessons[handle] = (
                await conn.execute(
                    text(
                        "INSERT INTO lessons (owner_id, course_id, ordinal, title) VALUES (:o, :c, 1, :t)"
                        " RETURNING id"
                    ),
                    {"o": users[handle], "c": course, "t": title},
                )
            ).scalar_one()
    return World(engine, settings, users, lessons)


@asynccontextmanager
async def client(w: World, handle: str | None, origin: bool = True) -> AsyncIterator[httpx.AsyncClient]:
    from reader.api.app import create_app
    from reader.auth.policy import SESSION_COOKIE
    from reader.auth.store import _start_session

    app = create_app(w.settings, w.engine, run_cleanup_task=False)
    cookies: dict[str, str] = {}
    if handle:
        async with w.engine.begin() as conn:
            cookies[SESSION_COOKIE] = await _start_session(conn, w.users[handle], None)
    headers = {"Origin": ORIGIN} if origin else {}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=ORIGIN, headers=headers, cookies=cookies
    ) as c:
        yield c


async def propose(w: World, handle: str, lesson: bool, **items: Any) -> uuid.UUID:
    store = need("reader.kb.store")
    args: dict[str, Any] = {"concepts": [], "aliases": [], "edges": [], **items}
    async with w.engine.begin() as conn:
        batch: uuid.UUID = await store.propose(
            conn, w.users[handle], lesson_id=w.lessons[handle] if lesson else None, **args
        )
    return batch


async def snapshot(w: World) -> list[Any]:
    from sqlalchemy import text

    out = []
    async with w.engine.connect() as conn:
        for table in TABLES:
            sql = "SELECT * FROM " + table + " ORDER BY 1, 2"  # noqa: S608 - a name from TABLES
            out.append([tuple(r) for r in await conn.execute(text(sql))])
    return out


def drop_json(d: Any) -> dict[str, Any]:
    return {
        "version": d.version,
        "kind": d.kind,
        "item": d.item if isinstance(d.item, str) else list(d.item),
        "reason": d.reason,
    }


async def test_a_learner_and_a_stranger_are_refused(pg: Pg, tmp_path: Path) -> None:
    need("reader.kb.routes")
    w = await make_world(pg, tmp_path)
    try:
        batch = await propose(w, "ivan", True, concepts=[("con:a", "A")])
        before = await snapshot(w)
        paths = [
            ("GET", "/api/kb/batches"),
            ("GET", f"/api/kb/batches/{batch}"),
            ("POST", f"/api/kb/batches/{batch}/approve"),
            ("POST", f"/api/kb/batches/{batch}/reject"),
        ]
        async with client(w, "anna") as c:
            for method, path in paths:
                r = await c.request(method, path, json={} if method == "POST" else None)
                assert (r.status_code, r.json()) == (403, {"error": "owner_only"}), path
        async with client(w, None) as c:
            for method, path in paths:
                r = await c.request(method, path, json={} if method == "POST" else None)
                assert r.status_code == 401, path
        async with client(w, "ivan", origin=False) as c:
            for action in ("approve", "reject"):
                r = await c.post(f"/api/kb/batches/{batch}/{action}", json={})
                assert (r.status_code, r.json()) == (403, {"error": "origin"})
        assert await snapshot(w) == before
    finally:
        await w.engine.dispose()


async def test_list_detail_and_decisions(pg: Pg, tmp_path: Path, caplog: Any) -> None:
    need("reader.kb.routes")
    store = need("reader.kb.store")
    w = await make_world(pg, tmp_path)
    try:
        first = await propose(
            w,
            "ivan",
            False,
            concepts=[("con:a", "A <b>x</b>"), ("con:b", "B")],
            aliases=[("Альфа", "con:a")],
            edges=[("con:a", "con:b", "BIP-32 § 2"), ("con:b", "con:a", None)],
        )
        second = await propose(w, "ivan", True, concepts=[("con:a", "A again"), ("con:c", "C")])
        async with client(w, "ivan") as c:
            listed = await c.get("/api/kb/batches")
            assert listed.status_code == 200
            async with w.engine.connect() as conn:
                version, rows = await store.pending(conn, w.users["ivan"])
                review = await store.review(conn, w.users["ivan"], first)
            assert listed.json() == {
                "version": version,
                "batches": [
                    {
                        "id": str(r.id),
                        "lesson_id": None if r.lesson_id is None else str(r.lesson_id),
                        "lesson_title": r.lesson_title,
                        "created_at": r.created_at.isoformat(),
                        "concepts": r.concepts,
                        "aliases": r.aliases,
                        "edges": r.edges,
                    }
                    for r in rows
                ],
            }
            assert [b["lesson_title"] for b in listed.json()["batches"]] == [None, "Урок 1"]
            detail = await c.get(f"/api/kb/batches/{first}")
            assert detail.status_code == 200
            assert detail.json() == {
                "id": str(first),
                "concepts": [{"id": i, "label": label} for i, label in review.concepts],
                "aliases": [{"alias": a, "concept_id": t} for a, t in review.aliases],
                "edges": [{"concept_id": a, "requires_id": b, "source": s} for a, b, s in review.edges],
                "dropped": [drop_json(d) for d in review.dropped],
                "restored": [],
            }
            cycle = {"version": 1, "kind": "edge", "item": ["con:b", "con:a"], "reason": "cycle"}
            assert cycle in detail.json()["dropped"]
            caplog.clear()
            caplog.set_level(logging.INFO, logger="reader.kb")
            approved = await c.post(f"/api/kb/batches/{first}/approve", json={})
            assert approved.status_code == 200
            body = approved.json()
            assert (body["version"], body["restored"]) == (1, [])
            assert cycle in body["dropped"]
            records = [r.getMessage() for r in caplog.records if r.name == "reader.kb"]
            n = len(body["dropped"])
            assert records == [f"kb.decide batch={first} approve=true version=1 dropped={n} restored=0"]
            assert all(LOG.fullmatch(m) for m in records)
            assert not any(s in records[0] for s in ("con:", "Альфа", "альфа", "BIP-32", "<b>"))
            assert [b["id"] for b in (await c.get("/api/kb/batches")).json()["batches"]] == [str(second)]
            # the second batch now proposes a duplicate of con:a
            again = (await c.get(f"/api/kb/batches/{second}")).json()
            duplicate = {"version": 2, "kind": "concept", "item": "con:a", "reason": "duplicate"}
            assert duplicate in again["dropped"]
            caplog.clear()
            for action in ("approve", "reject"):
                r = await c.post(f"/api/kb/batches/{first}/{action}", json={})
                assert (r.status_code, r.json()) == (409, {"error": "batch_decided"})
            assert (await c.get(f"/api/kb/batches/{first}")).status_code == 409
            assert [r for r in caplog.records if r.name == "reader.kb"] == []
            rejected = await c.post(f"/api/kb/batches/{second}/reject", json={})
            empty = {"version": 1, "dropped": [], "restored": []}
            assert (rejected.status_code, rejected.json()) == (200, empty)
            assert [r.getMessage() for r in caplog.records if r.name == "reader.kb"] == [
                f"kb.decide batch={second} approve=false version=1 dropped=0 restored=0"
            ]
            assert (await c.get("/api/kb/batches")).json() == {"version": 1, "batches": []}
    finally:
        await w.engine.dispose()


async def test_a_failed_decision_logs_nothing_and_writes_nothing(
    pg: Pg, tmp_path: Path, caplog: Any, monkeypatch: Any
) -> None:
    need("reader.kb.routes")
    store = need("reader.kb.store")
    w = await make_world(pg, tmp_path)
    try:
        batch = await propose(w, "ivan", True, concepts=[("con:a", "A")])
        before = await snapshot(w)
        decide = store.decide

        async def decide_then_fail(*args: Any, **kwargs: Any) -> Any:
            await decide(*args, **kwargs)  # the UPDATE ran; the transaction must not commit
            raise RuntimeError("after the update")

        monkeypatch.setattr(store, "decide", decide_then_fail)
        caplog.set_level(logging.INFO, logger="reader.kb")
        async with client(w, "ivan") as c:
            with pytest.raises(RuntimeError, match="after the update"):
                await c.post(f"/api/kb/batches/{batch}/approve", json={})
        assert [r for r in caplog.records if r.name == "reader.kb"] == []
        assert await snapshot(w) == before
    finally:
        await w.engine.dispose()


async def test_unknown_malformed_and_foreign_ids_are_not_found(pg: Pg, tmp_path: Path, caplog: Any) -> None:
    need("reader.kb.routes")
    w = await make_world(pg, tmp_path)
    try:
        mine = await propose(w, "ivan", True, concepts=[("con:a", "A")])
        foreign = await propose(w, "anna", True, concepts=[("con:x", "X")])
        before = await snapshot(w)
        caplog.set_level(logging.INFO, logger="reader.kb")
        ids = ["not-a-uuid", str(mine).upper(), str(uuid.uuid4()), str(foreign), "{batch_id}"]
        async with client(w, "ivan") as c:
            for batch_id in ids:
                for method, suffix in (("GET", ""), ("POST", "/approve"), ("POST", "/reject")):
                    path = f"/api/kb/batches/{batch_id}{suffix}"
                    r = await c.request(method, path, json={} if method == "POST" else None)
                    assert (r.status_code, r.json()) == (404, {"error": "batch_not_found"}), path
        assert await snapshot(w) == before
        assert [r for r in caplog.records if r.name == "reader.kb"] == []
    finally:
        await w.engine.dispose()
