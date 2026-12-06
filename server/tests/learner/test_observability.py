"""SRV-LEARNER observability: no learner content in logs, empty job_args, no rule reads `detail`.
[api]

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
    make_world,
    need,
    new_id,
    open_lesson,
    post,
    rows,
    run_diagnose,
    seed_session,
)

pytestmark = pytest.mark.anyio
CANARY = "canary7f3c"
LINE = re.compile(
    r"^learner\.diagnose events=\d+ statements=\d+ routes=\d+ rules_version=\d+ registry_version=\d+"
    r" duration_ms=\d+$"
)


async def test_no_canary_in_logs_and_the_diagnose_line(pg: Pg, tmp_path: Path, caplog: Any) -> None:
    need("reader.learner.routes")
    w = await make_world(pg, tmp_path)
    caplog.set_level(logging.DEBUG)
    try:
        s = await seed_session(w, "anna", [("k2", "wrong"), ("k3", "wrong")])
        await run_diagnose(w, "anna", s)
        statement = (await rows(w, "SELECT id FROM diagnoses"))[0]["id"]
        async with client(w, "anna") as c:
            opened = await open_lesson(c, w.lessons["anna"])
            sid = opened["session_id"]
            await post(
                c,
                answer(sid, "k3", CANARY),
                answer(sid, "k1", 0, client={"started_at": "2026-12-05T10:00:00Z"}),
                answer(sid, CANARY, 0),  # refused: unknown item
                answer(sid, "k1", 0, colour=CANARY),  # refused: unknown key
                {
                    "id": new_id(),
                    "kind": "dispute",
                    "session_id": sid,
                    "statement_id": statement,
                    "reason": CANARY,
                },
                {"id": new_id(), "kind": "decline", "session_id": sid, "route_id": CANARY},
            )
            await c.post("/api/learner/sessions", json={"session_id": new_id(), "lesson_id": CANARY})
            await c.post(
                "/api/learner/events", content=CANARY.encode(), headers={"content-type": "application/json"}
            )
            for path in ("state", "diagnoses", "routes"):
                await c.get(f"/api/learner/{path}", params={"course_id": str(w.courses["anna"])})
            await c.request("DELETE", "/api/learner/data", json={"confirm": CANARY})
            await c.post(f"/api/learner/sessions/{sid}/end")
        await run_diagnose(w, "anna", uuid.UUID(sid))
        text = "\n".join(r.getMessage() + " " + repr(r.args) for r in caplog.records)
        for secret in (CANARY, "con:catch-up-probability", "con:longest-chain", "k3", "Poisson"):
            assert secret not in text, secret
        lines = [r.getMessage() for r in caplog.records if r.name == "reader.learner"]
        assert lines
        assert all(LINE.match(line) for line in lines)
    finally:
        await w.engine.dispose()


def test_job_args_are_empty() -> None:
    from reader.obs.attributes import JOB_ARGS

    assert JOB_ARGS["learner.diagnose"] == {}
    assert JOB_ARGS["learner.idle"] == {}


def test_no_detail_read_outside_the_writer_and_export() -> None:
    package = REPO / "server" / "src" / "reader" / "learner"
    sources = sorted(package.rglob("*.py"))
    assert sources, "reader.learner has no source yet (Red)"
    for path in sources:
        if path.name in ("store.py", "export.py", "contract.py") or "migrations" in path.parts:
            continue
        assert "detail" not in path.read_text(encoding="utf-8"), path.name
