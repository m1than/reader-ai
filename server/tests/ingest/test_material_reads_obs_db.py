"""SRV-INGEST [db]: the material read log lines (FR-INGEST-51) and no material text in read logs or spans
(INV-INGEST-18), through the app factory with SRV-OBS's tracing on an in-memory exporter behind the real
allow-list exporter.

@trace FR-INGEST-51 INV-INGEST-18
"""

from __future__ import annotations

import io
import json
import logging
from pathlib import Path
from typing import Any

import pytest

from obs.conftest import finished, obs_setup

from .conftest import ARTIFACT_OK, Pg, World, build_artifact, client, need, tar_of, world

pytestmark = pytest.mark.anyio
CANARY = "spancanary-3f7b"


def _tar() -> io.BytesIO:
    spans = [json.loads(x) for x in build_artifact()["spans.jsonl"].splitlines()]
    spans[1]["text"] = f"Абзац {CANARY}"  # page 1
    outline = json.loads((ARTIFACT_OK / "outline.json").read_text(encoding="utf-8"))
    outline[1]["title"] = f"Раздел {CANARY}"
    return io.BytesIO(tar_of(build_artifact(spans=spans, outline=outline)))


async def _imported(w: World) -> Any:
    receive = need("reader.ingest.receive")
    await receive.receive(_tar(), config=w.config, engine=w.engine, jobs=w.jobs, blobs_root=w.blobs)
    await w.work()
    return await w.scalar("SELECT id FROM ingests")


def _no_canary(caplog: pytest.LogCaptureFixture, spans: list[Any]) -> None:
    for record in caplog.records:
        assert CANARY not in record.getMessage(), record.name
        assert CANARY not in repr(record.args), record.name
        assert CANARY not in (record.exc_text or ""), record.name
    for span in spans:
        assert CANARY not in span.to_json(), span.name


async def test_reads_log_ids_and_counts_and_no_material_text(
    pg: Pg, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    from reader.api.app import ROUTES

    caplog.set_level(logging.DEBUG)
    async with world(pg, tmp_path) as w:
        ingest = await _imported(w)
        caplog.clear()
        with obs_setup("api", route_templates=frozenset(r.path for r in ROUTES)) as (handle, memory):
            async with client(w) as c:
                assert (await c.get("/api/materials")).status_code == 200
                assert (await c.get("/api/materials", params={"state": "deleted"})).status_code == 200
                assert (await c.get("/api/materials", params={"state": "x"})).status_code == 400
                outline = await c.get("/api/materials/synthetic/outline")
                assert outline.status_code == 200 and CANARY in outline.text  # the canary is really served
                page = await c.get("/api/materials/synthetic/spans", params={"page": 1})
                assert page.status_code == 200 and CANARY in page.text
                served = len(page.json()["spans"])
                assert (await c.get("/api/materials/synthetic/spans", params={"page": 9})).status_code == 400
                assert (await c.get("/api/materials/nope/outline")).status_code == 404
            async with client(w, "anna") as c:
                assert (await c.get("/api/materials")).status_code == 403
            spans = finished(handle, memory)
    messages = [r.getMessage() for r in caplog.records if r.name == "reader.ingest"]
    lines = [m for m in messages if m.startswith("material_")]
    assert lines == [
        "material_list state=active count=2",
        "material_list state=deleted count=0",
        f"material_outline ingest={ingest} entries=2",
        f"material_spans ingest={ingest} page=1 spans={served}",
    ]  # refusals add no line of their own (FR-OBS-4's request line has them)
    assert all(r.levelno == logging.INFO for r in caplog.records if r.getMessage().startswith("material_"))
    for line in lines:
        assert "synthetic" not in line  # no material id
    assert {s.name for s in spans} >= {"GET /api/materials", "GET /api/materials/{material_id}/spans"}
    _no_canary(caplog, spans)
