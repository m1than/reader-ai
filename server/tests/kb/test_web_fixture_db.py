"""VEC-KBUI-2 (WEB-KB revision B3): the route bodies of spec/fixtures/WEB-KB/knowledge.json have the
keys and JSON types of the real bodies, built through the knowledge-base routes. The values are
synthetic and not compared. A fixture entry that is not a route body (`many`, `long`,
`finding_body_max`, `finding_body_stress_chars`) is skipped; `long.row` is checked against the sectors
body's row and `long.sector` against the sector body.

The world holds one of each shape the fixture describes, so every list is compared at its first
item: a child sector and a link (sectors?parent, finding.links), an agent proposal and two decisions
(review.proposed, accept, reject), a finding on a deactivated material (review.orphaned), a passage
opened by the route (open), an empty passage (open_empty: a card that does not fit the budget), and
the injected materials source of GET /api/materials (SRV-INGEST app.state.ingest_materials).
`open_moved` has the body of `open`: the route answers the same shape for a moved span. [db]

@trace VEC-KBUI-2 FR-KBUI-12
"""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
import pytest

from reader.config.model import Material
from reader.kb import findings, model
from reader.search import policy as policy_mod

from .conftest import Pg
from .kbworld import SHA_A, SHA_B, add_material, deactivate
from .test_routes_db import ORIGIN, make_world

pytestmark = pytest.mark.anyio
FIXTURE = Path(__file__).resolve().parents[3] / "spec" / "fixtures" / "WEB-KB" / "knowledge.json"
SPANS = [(1, "Hash functions map data to digests."), (2, "Long passage. " * 300)]
SPANS_B = [(1, "A second book's passage, later deactivated.")]
OPTIONAL_CARD_KEYS = {"more", "context"}


def same(real: Any, fixture: Any, where: str) -> None:
    """The real value has the fixture's keys and JSON types, recursively; a null is nullable."""
    if real is None:
        return
    if isinstance(fixture, dict):
        assert isinstance(real, dict), f"{where}: not an object"
        # `more` and `context` are optional in an open card (cards.py to_json omits them when absent).
        # Only an open card may lack these keys: every other object must hold exactly the fixture's keys.
        optional = OPTIONAL_CARD_KEYS if where.startswith("open.cards") else set()
        differ = set(real) ^ set(fixture)
        assert differ <= optional, f"{where}: keys differ by {sorted(differ)}"
        fixture = {k: v for k, v in fixture.items() if k in real or k not in optional}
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


@asynccontextmanager
async def api_as(w: Any, handle: str, materials: tuple[Material, ...]) -> AsyncIterator[httpx.AsyncClient]:
    """The api as `handle`, with SRV-INGEST's materials injected (the route reads app.state)."""
    from reader.api.app import create_app
    from reader.auth.policy import SESSION_COOKIE
    from reader.auth.store import _start_session

    app = create_app(w.settings, w.engine, run_cleanup_task=False)
    app.state.ingest_materials = materials
    async with w.engine.begin() as conn:
        cookie = await _start_session(conn, w.users[handle], None)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url=ORIGIN, headers={"Origin": ORIGIN}, cookies={SESSION_COOKIE: cookie}
    ) as c:
        yield c


async def propose_by_agent(w: Any, text: str, span: str, sector: str) -> uuid.UUID:
    """An agent's proposal (the pipeline's origin): it waits in the review queue (FR-KB-15)."""
    new = model.NewFinding(
        kind="conclusion", body=text, origin="pipeline", citations=[span], sectors=[sector]
    )
    async with w.engine.begin() as conn:
        return await findings.create_finding(conn, w.users["ivan"], new)


async def test_route_bodies_match_the_fixture(
    pg: Pg, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
    w = await make_world(pg, tmp_path)
    ivan = w.users["ivan"]
    spans = await add_material(w.engine, ivan, SHA_A, SPANS, outline=[(1, "Part", 1)])
    spans_b = await add_material(w.engine, ivan, SHA_B, SPANS_B, outline=[(1, "Part B", 1)])
    materials = (
        Material(id="fixture-book", file="./b.pdf", sha256=SHA_A, license="personal-use", language="ru"),
    )
    # GET /api/materials reads the world's reader.yaml, not the process's environment.
    monkeypatch.setenv("READER_CONFIG", str(tmp_path / "reader.yaml"))

    async with api_as(w, "ivan", materials) as c:
        for sid, title in (("crypto", "Crypto"), ("crypto/hash", "Hash")):
            made = await c.post("/api/kb/sectors", json={"id": sid, "title": title})
            assert made.status_code in (200, 201)
        first = spans[0][0]
        body_a = {"kind": "conclusion", "body": "Мой собственный вывод.", "citations": [first]}
        a = (await c.post("/api/kb/findings", json={**body_a, "sectors": ["crypto"]})).json()["id"]
        body_b = {"kind": "definition", "body": "Подпись доказывает владение.", "citations": [first]}
        b = (await c.post("/api/kb/findings", json={**body_b, "sectors": ["crypto/hash"]})).json()["id"]
        link_body = {"type": "supports", "from": f"fnd:{a}", "to": f"fnd:{b}"}
        link = await c.post("/api/kb/links", json=link_body)
        assert link.status_code == 201
        # A sector link (depends_on, SRV-KB FR-KB-22 (b)): crypto's `related` lists crypto/hash.
        sector_link = {"type": "depends_on", "from": "top:crypto", "to": "top:crypto/hash"}
        assert (await c.post("/api/kb/links", json=sector_link)).status_code == 201
        # A finding on the second book, which is deactivated below: it becomes orphaned (FR-KB-15).
        orphan_body = {"kind": "measurement", "body": "Измерение.", "citations": [spans_b[0][0]]}
        orphan = await c.post("/api/kb/findings", json={**orphan_body, "sectors": ["crypto"]})
        assert orphan.status_code == 201

    proposed = await propose_by_agent(w, "Агент предлагает вывод.", spans[0][0], "crypto")
    rejected = await propose_by_agent(w, "Агент предлагает второй вывод.", spans[0][0], "crypto")
    await deactivate(w.engine, ivan, SHA_B)

    async with api_as(w, "ivan", materials) as c:
        top = (await c.get("/api/kb/sectors")).json()
        same(top, fx["sectors_top"], "sectors")
        assert top["sectors"]
        same(top["sectors"][0], fx["long"]["row"], "long.row")
        children = (await c.get("/api/kb/sectors", params={"parent": "crypto"})).json()
        same(children, fx["sectors_children"], "sectors.children")
        assert children["sectors"]
        sector = (await c.get("/api/kb/sector", params={"id": "crypto"})).json()
        same(sector, fx["sector"], "sector")
        same(sector, fx["long"]["sector"], "long.sector")
        assert sector["children"]
        assert sector["findings"]
        assert sector["related"] == ["crypto/hash"]
        finding = (await c.get(f"/api/kb/findings/{a}")).json()
        same(finding, fx["finding"], "finding")
        assert finding["links"]
        queue = (await c.get("/api/kb/review")).json()
        same(queue, fx["review"], "review")
        assert queue["proposed"]
        assert queue["orphaned"]
        turned = await c.get("/api/kb/turned", params={"material": SHA_A})
        same(turned.json(), fx["turned"], "turned")
        same((await c.get("/api/materials")).json(), fx["materials"], "materials")

        opened = await c.post("/api/open", json={"id": spans[0][0]})
        assert opened.status_code == 200
        same(opened.json(), fx["open"], "open")
        # A card that does not fit the budget leaves `cards` empty (FR-SEARCH-31): 200 with no card.
        # The smallest budget the policy allows (below it the route answers budget_invalid) is the floor.
        floor = policy_mod.current()[0].data["budget_min"]
        empty = await c.post("/api/open", json={"id": spans[1][0], "budget": floor})
        assert empty.status_code == 200
        same(empty.json(), fx["open_empty"], "open_empty")
        assert empty.json()["cards"] == []

        accepted = await c.post(f"/api/kb/findings/{proposed}/accept", json={})
        assert accepted.status_code == 200
        same(accepted.json(), fx["accept"], "accept")
        refused = await c.post(f"/api/kb/findings/{rejected}/reject", json={})
        assert refused.status_code == 200
        same(refused.json(), fx["reject"], "reject")
