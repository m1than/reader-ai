"""SRV-RECALL FR-RECALL-7: no concept id, cell id, rating or retention value reaches a log record. [api]

@trace FR-RECALL-7
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from .conftest import Pg, backdated_rating, client, make_world, notebook_with_cards, write

pytestmark = pytest.mark.anyio
CELL = "canary-cell-7f3a"
CONCEPT = "con:canary-concept-7f3a"


async def test_routes_leave_no_canary_in_logs(pg: Pg, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    w = await make_world(pg, tmp_path)
    try:
        w.shas["anna"] = await write(w, "anna", w.lessons["anna"], notebook_with_cards([(CELL, [CONCEPT])]))
        await backdated_rating(w, "anna", CELL, "again", days_ago=3)
        course = str(w.courses["anna"])
        caplog.set_level(logging.DEBUG)
        async with client(w, "anna") as c:
            for path in ("due", "next", "cards", "settings"):
                assert (await c.get(f"/api/recall/{path}", params={"course_id": course})).status_code == 200
            assert (await c.post("/api/recall/settings", json={"course_id": course, "retention_percent": 77})).status_code == 200
            assert (await c.post("/api/recall/settings", json={"course_id": course, "retention_percent": 99})).status_code == 400
            assert (await c.delete("/api/recall/settings", params={"course_id": course})).status_code == 204
            assert (await c.get("/api/recall/due", params={"course_id": "not-a-course"})).status_code == 400
        text = "\n".join(f"{r.getMessage()} {r.args!r} {getattr(r, '__dict__', {})!r}" for r in caplog.records)
        for canary in (CELL, CONCEPT, "canary", "retention_percent"):
            assert canary not in text, canary
    finally:
        await w.engine.dispose()
