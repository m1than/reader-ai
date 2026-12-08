"""VEC-KBUI-2 (WEB-KB revision B3): the route bodies of spec/fixtures/WEB-KB/knowledge.json have the keys and JSON types
of the real bodies, built through the knowledge-base routes. The values are synthetic and not compared; a fixture
entry that is not a route body (`many`, `long`, `finding_body_max`, `finding_body_stress_chars`) is skipped, and
`long.row` is checked against the sectors body's row, `long.sector` against the sector body. Where the real list is
empty its items are not compared (the first items of both lists are, when both have one). [db]

@trace VEC-KBUI-2 FR-KBUI-12
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from .conftest import Pg
from .kbworld import SHA_A, add_material
from .test_routes_db import client, make_world

pytestmark = pytest.mark.anyio
FIXTURE = Path(__file__).resolve().parents[3] / "spec" / "fixtures" / "WEB-KB" / "knowledge.json"
SPANS = [(1, "Hash functions map data to digests."), (2, "Signatures prove key ownership.")]


def same(real: Any, fixture: Any, where: str) -> None:
    """The real value has the fixture's keys and JSON types, recursively; a null in the real body is nullable."""
    if real is None:
        return
    if isinstance(fixture, dict):
        assert isinstance(real, dict), f"{where}: not an object"
        assert set(real) == set(fixture), f"{where}: keys differ by {sorted(set(real) ^ set(fixture))}"
        for key in fixture:
            same(real[key], fixture[key], f"{where}.{key}")
    elif isinstance(fixture, list):
        assert isinstance(real, list), f"{where}: not a list"
        if fixture and real:
            same(real[0], fixture[0], f"{where}[0]")
    elif fixture is None:
        return
    else:
        assert type(real) is type(fixture), f"{where}: {type(real).__name__} is not {type(fixture).__name__}"


async def test_route_bodies_match_the_fixture(pg: Pg, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
    w = await make_world(pg, tmp_path)
    # GET /api/materials reads the instance's reader.yaml (SRV-INGEST, as tests/ingest does with the world's file). The
    # world has no config materials, so the list is empty and its entries' keys are not compared.
    monkeypatch.setenv("READER_CONFIG", str(tmp_path / "reader.yaml"))
    spans = await add_material(w.engine, w.users["ivan"], SHA_A, SPANS, outline=[(1, "Part", 1)])
    async with client(w, "ivan") as c:
        assert (await c.post("/api/kb/sectors", json={"id": "crypto", "title": "Crypto"})).status_code in (200, 201)
        created = await c.post(
            "/api/kb/findings",
            json={"kind": "conclusion", "body": "Мой собственный вывод.", "citations": [spans[0][0]], "sectors": ["crypto"]},
        )
        assert created.status_code == 201
        finding_id = created.json()["id"]

        top = (await c.get("/api/kb/sectors")).json()
        same(top, fx["sectors_top"], "sectors")
        same(top["sectors"][0], fx["long"]["row"], "long.row")
        same((await c.get("/api/kb/sectors", params={"parent": "crypto"})).json(), fx["sectors_children"], "sectors.children")
        sector = (await c.get("/api/kb/sector", params={"id": "crypto"})).json()
        same(sector, fx["sector"], "sector")
        same(sector, fx["long"]["sector"], "long.sector")
        same((await c.get(f"/api/kb/findings/{finding_id}")).json(), fx["finding"], "finding")
        same((await c.get("/api/kb/review")).json(), fx["review"], "review")
        same((await c.get("/api/kb/turned", params={"material": SHA_A})).json(), fx["turned"], "turned")
        same((await c.get("/api/materials")).json(), fx["materials"], "materials")
