"""SRV-RECALL retention per course (FR-RECALL-5). [api]

@trace FR-RECALL-5
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from .conftest import ZONE, Pg, backdated_rating, client, execute, make_world, scalar

pytestmark = pytest.mark.anyio
PATH = "/api/recall/settings"


async def test_default_set_read_delete(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    try:
        course = str(w.courses["anna"])
        async with client(w, "anna") as c:
            r = await c.get(PATH, params={"course_id": course})
            assert r.status_code == 200 and r.json() == {"course_id": course, "retention_percent": 90, "is_default": True}
            r = await c.post(PATH, json={"course_id": course, "retention_percent": 80})
            assert r.status_code == 200 and r.json() == {"course_id": course, "retention_percent": 80, "is_default": False}
            r = await c.get(PATH, params={"course_id": course})
            assert r.json() == {"course_id": course, "retention_percent": 80, "is_default": False}
            for _ in range(2):
                r = await c.delete(PATH, params={"course_id": course})
                assert r.status_code == 204
            r = await c.get(PATH, params={"course_id": course})
            assert r.json()["is_default"] is True and r.json()["retention_percent"] == 90
    finally:
        await w.engine.dispose()


async def test_due_days_follow_the_retention(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    try:
        course = str(w.courses["anna"])
        await backdated_rating(w, "anna", "f01-recall", "good", days_ago=0)
        today = (await scalar(w, "SELECT now()")).astimezone(ZONE).date()
        async with client(w, "anna") as c:
            card = (await c.get("/api/recall/cards", params={"course_id": course})).json()["cards"][0]
            assert card["due"] == (today + timedelta(days=2)).isoformat()
            await c.post(PATH, json={"course_id": course, "retention_percent": 80})
            card = (await c.get("/api/recall/cards", params={"course_id": course})).json()["cards"][0]
            assert card["due"] == (today + timedelta(days=8)).isoformat()  # VEC-RECALL-2 retention-80
    finally:
        await w.engine.dispose()


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"retention_percent": 69}, 400),
        ({"retention_percent": 98}, 400),
        ({"retention_percent": 70}, 200),
        ({"retention_percent": 97}, 200),
        ({"retention_percent": 90.0}, 400),
        ({"retention_percent": True}, 400),
        ({"retention_percent": "90"}, 400),
        ({"retention_percent": 90, "extra": 1}, 400),
        ({}, 400),
    ],
)
async def test_body_validation(pg: Pg, tmp_path: Path, body: dict[str, Any], status: int) -> None:
    w = await make_world(pg, tmp_path)
    try:
        async with client(w, "anna") as c:
            r = await c.post(PATH, json={"course_id": str(w.courses["anna"]), **body})
            assert r.status_code == status, r.text
            if status == 400:
                assert r.json()["error"] == "body_invalid"
            r = await c.post(PATH, json={"course_id": "not-a-uuid", "retention_percent": 90})
            assert r.status_code == 400
    finally:
        await w.engine.dispose()


async def test_foreign_or_deleted_course(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    try:
        async with client(w, "ivan") as c:
            foreign = str(w.courses["anna"])
            assert (await c.get(PATH, params={"course_id": foreign})).status_code == 404
            r = await c.post(PATH, json={"course_id": foreign, "retention_percent": 80})
            assert r.status_code == 404 and r.json()["error"] == "course_unknown"
            assert (await c.get(PATH, params={"course_id": "nope"})).json()["error"] == "course_invalid"
            assert (await c.delete(PATH, params={"course_id": "nope"})).status_code == 400
        async with client(w, "anna") as c:
            own = str(w.courses["anna"])
            assert (await c.post(PATH, json={"course_id": own, "retention_percent": 80})).status_code == 200
            await execute(w, "UPDATE courses SET deleted_at = now(), position = NULL WHERE id = :c", c=w.courses["anna"])
            assert (await c.get(PATH, params={"course_id": own})).status_code == 404
            assert (await c.post(PATH, json={"course_id": own, "retention_percent": 85})).status_code == 404
            assert (await c.delete(PATH, params={"course_id": own})).status_code == 204
        count = await scalar(w, "SELECT count(*) FROM recall_settings WHERE owner_id = :u", u=w.users["anna"])
        assert count == 0
    finally:
        await w.engine.dispose()
