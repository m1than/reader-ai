"""SRV-GOAL FR-GOAL-22: the learner lock on every write path. [db]

@trace FR-GOAL-22
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from .conftest import Pg, client, need, scalar, start_intake, world

pytestmark = pytest.mark.anyio


def test_the_namespace_is_distinct() -> None:
    """Every two-key advisory namespace the server declares (`<NAME>: Final = 0x…`) differs from NS_GOAL."""
    import re

    from .conftest import REPO

    store = need("reader.goal.store")
    declared = set()
    for path in (REPO / "server" / "src" / "reader").rglob("*.py"):
        if "goal" in path.parts:
            continue
        declared |= {int(h, 16) for h in re.findall(r"^\w+: Final = (0x[0-9A-Fa-f]+)", path.read_text(), re.M)}
    assert declared, "the scan found the other namespaces"
    assert store.NS_GOAL not in declared


async def test_writes_wait_for_the_lock(pg: Pg, tmp_path: Path) -> None:
    store = need("reader.goal.store")
    async with world(pg, tmp_path) as w, client(w) as c:
        v = await start_intake(c, w)
        async with w.engine.connect() as holder:
            await holder.begin()
            await store.lock(holder, w.users["ivan"])
            task = asyncio.create_task(c.post(f"/api/goal/intakes/{v['intake_id']}/steps",
                                              json={"step": v["step"], "answer": "a"}))
            for _ in range(50):
                waiting = await scalar(w.engine, "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory'"
                                                 " AND NOT granted")
                if waiting:
                    break
                await asyncio.sleep(0.05)
            assert waiting == 1
            assert not task.done()
            await holder.rollback()
        r = await task
        assert r.status_code == 200
