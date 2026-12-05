"""SRV-LESSON [db]: the read log lines (FR-LESSON-35) and no lesson text in logs or spans (INV-LESSON-24),
through the app factory with SRV-OBS's tracing on an in-memory exporter behind the real allow-list exporter.

@trace FR-LESSON-35 INV-LESSON-24
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from typing import Any

import pytest

from obs.conftest import finished, obs_setup

from .conftest import F01, Pg, client, need, world, write

pytestmark = pytest.mark.anyio
CANARY = "lessoncanary-5d1e"
NOTEBOOK = F01.replace(b"Before you start", CANARY.encode())


def _lines(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == "reader.lessons"]


def _no_canary(caplog: pytest.LogCaptureFixture, spans: list[Any]) -> None:
    for record in caplog.records:
        assert CANARY not in record.getMessage(), record.name
        assert CANARY not in repr(record.args), record.name
        assert CANARY not in (record.exc_text or ""), record.name
    for span in spans:
        assert CANARY not in span.to_json(), span.name


async def test_reads_log_ids_and_counts_and_no_lesson_text(
    pg: Pg, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    from reader.api.app import ROUTES

    store = need("reader.lessons.store")
    assert CANARY.encode() in NOTEBOOK
    w = await world(pg, tmp_path)
    try:
        owner = w.users["ivan"]
        async with w.engine.begin() as conn:
            course = await store.create_course(conn, owner, f"Course {CANARY}", None)
            lesson = await store.ensure_lesson(conn, owner, course, 1, f"Lesson {CANARY}")
        sha, _ = await write(w, "ivan", lesson, NOTEBOOK)
        assert sha == hashlib.sha256(NOTEBOOK).hexdigest()
        caplog.set_level(logging.DEBUG)
        with obs_setup("api", route_templates=frozenset(r.path for r in ROUTES)) as (handle, memory):
            async with client(w) as c:
                listed = await c.get("/api/lessons")
                assert listed.status_code == 200
                assert CANARY in listed.text  # the canary is really served
                assert (await c.get("/api/lessons", params={"archived": "1"})).status_code == 200
                opened = await c.get(f"/api/lessons/{lesson}")
                assert opened.status_code == 200
                assert CANARY in opened.text
                path = f"/api/lessons/{lesson}/revisions/{sha}"
                body = await c.get(path)
                assert body.status_code == 200
                assert CANARY.encode() in body.content
                cached = await c.get(path, headers={"If-None-Match": f'"{sha}"'})
                assert cached.status_code == 304
                unknown = await c.get(f"/api/lessons/{lesson}/revisions/{'0' * 64}")
                assert unknown.status_code == 404
            spans = finished(handle, memory)
        assert _lines(caplog) == [
            f"lesson_list user={owner} count=1 archived=0",
            f"lesson_list user={owner} count=1 archived=1",
            f"lesson_open lesson={lesson} revisions=1",
            f"lesson_revision lesson={lesson} sha256={sha} status=200",
            f"lesson_revision lesson={lesson} sha256={sha} status=304",
        ]  # the 404 adds no line of its own (FR-OBS-4's request line has it)
        assert all(r.levelno == logging.INFO for r in caplog.records if r.name == "reader.lessons")
        assert {s.name for s in spans} >= {"GET /api/lessons", "GET /api/lessons/{lesson_id}"}
        _no_canary(caplog, spans)
    finally:
        await w.engine.dispose()
