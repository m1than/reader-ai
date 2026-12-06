"""SRV-LEARNER the learner lock on every write path (FR-LEARNER-21). [db]

@trace FR-LEARNER-21
"""

from __future__ import annotations

import ast
import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest

from .conftest import (
    REPO,
    Pg,
    answer,
    client,
    make_world,
    need,
    new_id,
    open_lesson,
    post,
    scalar,
    seed_session,
)

pytestmark = pytest.mark.anyio
SRC = REPO / "server" / "src" / "reader"
WAITING = (
    "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted"
    " AND classid = CAST(:c AS oid) AND objsubid = 2"
)


def _two_int_namespaces() -> dict[str, int]:
    """Every integer module constant passed as the first of two arguments to a pg_advisory lock call, or
    named *NAMESPACE*, in server/src (outside reader.learner)."""
    found: dict[str, int] = {}
    for path in SRC.rglob("*.py"):
        if "learner" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Assign | ast.AnnAssign):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                value = node.value
                for t in targets:
                    if (
                        isinstance(t, ast.Name)
                        and isinstance(value, ast.Constant)
                        and isinstance(value.value, int)
                        and not isinstance(value.value, bool)
                        and ("NAMESPACE" in t.id or "LOCK" in t.id or "_NS" in t.id)
                    ):
                        found[f"{path.name}:{t.id}"] = value.value
    return found


def test_namespace_is_distinct() -> None:
    store = need("reader.learner.store")
    others = _two_int_namespaces()
    assert any("MIGRATION_LOCK_NAMESPACE" in k for k in others)
    assert any("POSITION_LOCK_NAMESPACE" in k for k in others)
    assert store.NS_LEARNER not in others.values()
    assert -(2**31) <= store.NS_LEARNER < 2**31


async def test_every_write_path_waits_for_the_lock(pg: Pg, tmp_path: Path) -> None:
    store = need("reader.learner.store")
    export = need("reader.learner.export")
    jobs = need("reader.learner.jobs")

    w = await make_world(pg, tmp_path)
    try:
        owner = w.users["anna"]
        ended = await seed_session(w, "anna", [("k2", "wrong"), ("k3", "wrong")])
        open_session = await seed_session(w, "anna", [], days_ago=0, end=False)
        async with client(w, "anna") as c:
            live = (await open_lesson(c, w.lessons["anna"]))["session_id"]

            async def open_route() -> Any:
                return await c.post(
                    "/api/learner/sessions",
                    json={"session_id": new_id(), "lesson_id": str(w.lessons["anna"])},
                )

            async def post_one() -> Any:
                return await post(c, answer(live, "k1", 0))

            async def end_route() -> Any:
                return await c.post(f"/api/learner/sessions/{open_session}/end")

            async def diagnose() -> Any:
                async with w.engine.begin() as conn:
                    return await jobs.diagnose(conn, w.blobs, owner, ended)

            async def idle() -> Any:
                later = await scalar(w, "SELECT now() + interval '1 day'")
                return await store.end_idle(w.engine, w.jobs, now=later)

            async def importing() -> Any:
                try:
                    async with w.engine.begin() as conn:
                        await export.import_events(conn, owner, b"")
                except store.LearnerError:
                    return None
                return None

            async def delete() -> Any:
                async with w.engine.begin() as conn:
                    await store.delete_learner_data(conn, owner)

            paths: list[Callable[[], Awaitable[Any]]] = [
                open_route,
                post_one,
                end_route,
                diagnose,
                idle,
                importing,
                delete,
            ]
            for path in paths:
                async with w.engine.connect() as holder:
                    tx = await holder.begin()
                    await store.lock(holder, owner)
                    task = asyncio.create_task(path())
                    for _ in range(50):
                        await asyncio.sleep(0.05)
                        if await scalar(w, WAITING, c=store.NS_LEARNER) >= 1:
                            break
                    assert await scalar(w, WAITING, c=store.NS_LEARNER) >= 1, path.__name__
                    assert not task.done(), path.__name__
                    await tx.rollback()
                    await asyncio.wait_for(task, 20)
    finally:
        await w.engine.dispose()
