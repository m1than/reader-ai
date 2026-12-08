"""SRV-LEARNER observability of diagram events (diagram_revision FR-LEARNER-20): no diagram id, pair, role
or count in a log record; the `detail` source scan admits grading.py, which builds the graph counts. [api]

@trace FR-LEARNER-20
"""

from __future__ import annotations

import logging
import re
import uuid
from pathlib import Path
from typing import Any

import pytest

from .conftest import (
    REPO,
    Pg,
    answer,
    client,
    diagram_learner,
    drawn,
    make_world,
    need,
    open_lesson,
    post,
    run_diagnose,
    shown,
)

pytestmark = pytest.mark.anyio
CANARY = "canary7f3c"
GOOD_PAIRS = [["x", "y"], ["y", "x"], ["y", "z"]]
LINE = re.compile(
    r"^learner\.diagnose events=\d+ statements=\d+ routes=\d+ rules_version=\d+ registry_version=\d+"
    r" duration_ms=\d+$"
)
SECRETS = (CANARY, "dia:fork", "dia:graph", "con:longest-chain", "con:catch-up-probability", "Sunlight")


async def test_no_canary_or_diagram_content_in_any_log_record(pg: Pg, tmp_path: Path, caplog: Any) -> None:
    need("reader.learner.routes")
    w = await make_world(pg, tmp_path)
    caplog.set_level(logging.DEBUG)
    try:
        handle = await diagram_learner(w)
        async with client(w, handle) as c:
            sid = (await open_lesson(c, w.lessons[handle]))["session_id"]
            await post(
                c,
                shown(sid, "f01-explain", CANARY),  # unknown diagram: refused
                shown(sid, "f01-explain", "dia:fork", client={"revisions": 1}),
                drawn(sid, "f01-explain", "dia:fork", [[CANARY, "a"]]),  # refused: unknown node
                answer(sid, "g1", [["x", CANARY]], cell_id="f01-check"),  # refused: unknown node
                answer(sid, "g1", GOOD_PAIRS, cell_id="f01-check"),
            )
            await c.post(f"/api/learner/sessions/{sid}/end")
            for path in ("state", "diagnoses", "routes"):
                await c.get(f"/api/learner/{path}", params={"course_id": str(w.courses[handle])})
        await run_diagnose(w, handle, uuid.UUID(sid))
        text = "\n".join(r.getMessage() + " " + repr(r.args) for r in caplog.records)
        for secret in SECRETS:
            assert secret not in text, secret
        lines = [r.getMessage() for r in caplog.records if r.name == "reader.learner"]
        assert lines
        assert all(LINE.match(line) for line in lines)
    finally:
        await w.engine.dispose()


def test_detail_is_read_only_by_the_writer_export_contract_and_grading() -> None:
    package = REPO / "server" / "src" / "reader" / "learner"
    allowed = {"store.py", "export.py", "contract.py", "grading.py"}
    sources = sorted(package.rglob("*.py"))
    assert sources
    for path in sources:
        if path.name in allowed or "migrations" in path.parts:
            continue
        assert "detail" not in path.read_text(encoding="utf-8"), path.name
