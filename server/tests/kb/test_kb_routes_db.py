"""SRV-KB FR-KB-22: the knowledge-base routes through the ASGI app, their status map and log lines,
and owner isolation through them. [db]

@trace FR-KB-22 INV-KB-6
"""

from __future__ import annotations

import logging
import re
import uuid
from pathlib import Path

import pytest

from .conftest import Pg
from .kbworld import SHA_A, add_material, new, rows, sectors
from .test_routes_db import client, make_world

pytestmark = pytest.mark.anyio
SPANS = [(1, "Hash functions map data to digests."), (2, "Signatures prove key ownership.")]
LOGS = [
    re.compile(p)
    for p in (
        r"kb\.sector\.add n=[0-9]+",
        r"kb\.finding\.create id=[0-9a-f-]{36} origin=learner status=reviewed",
        r"kb\.finding\.decide id=[0-9a-f-]{36} status=(reviewed|rejected)",
        r"kb\.link id=[0-9a-f-]{36} type=[a-z_]+",
    )
]


async def test_routes(pg: Pg, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="reader.kb")
    w = await make_world(pg, tmp_path)
    ivan = w.users["ivan"]
    spans = await add_material(w.engine, ivan, SHA_A, SPANS, outline=[(1, "Part", 1)])
    async with client(w, "anna") as c:  # any role works on its own knowledge base
        r = await c.post("/api/kb/sectors", json={"id": "notes", "title": "Notes"})
        assert r.status_code == 201
    async with client(w, "ivan") as c:
        assert (await c.post("/api/kb/sectors", json={"id": "crypto", "title": "Crypto Секрет"})).json() == {
            "id": "crypto"
        }
        r = await c.post(
            "/api/kb/findings",
            json={
                "kind": "conclusion",
                "body": "Мой собственный вывод.",
                "citations": [spans[0][0]],
                "sectors": ["crypto/hash"],
            },
        )
        assert r.status_code == 201
        assert r.json()["status"] == "reviewed"
        fid = r.json()["id"]
        r = await c.get("/api/kb/sectors")
        assert r.json() == {
            "sectors": [
                {"id": "crypto", "title": "Crypto Секрет", "origin": "user", "children": 1, "findings": 1}
            ]
        }
        view = (await c.get("/api/kb/sector", params={"id": "crypto"})).json()
        assert view["id"] == "crypto"
        assert [f["id"] for f in view["findings"]] == [fid]
        assert set(view) == {
            "id",
            "title",
            "origin",
            "parent",
            "children",
            "related",
            "findings",
            "findings_total",
        }
        finding = (await c.get(f"/api/kb/findings/{fid}")).json()
        assert finding["citations"] == [{"spn": spans[0][0], "quote_sha256": spans[0][1], "live": True}]
        assert finding["author"] == "learner"
        assert finding["state"] == "active"
        other = await new(w.engine, ivan, origin="mcp", citations=[spans[1][0]], sectors=["crypto"])
        q = (await c.get("/api/kb/review")).json()
        assert [f["id"] for f in q["proposed"]] == [str(other)]
        assert q["proposed_total"] == 1
        assert (await c.post(f"/api/kb/findings/{other}/accept")).json() == {"status": "reviewed"}
        assert (await c.post(f"/api/kb/findings/{other}/reject")).status_code == 409
        r = await c.post(
            "/api/kb/links", json={"type": "supports", "from": f"fnd:{other}", "to": f"fnd:{fid}"}
        )
        assert r.status_code == 201
        r = await c.post(
            "/api/kb/links", json={"type": "depends_on", "from": "top:crypto", "to": "top:crypto"}
        )
        assert (r.status_code, r.json()) == (400, {"error": "link_invalid"})
        t = (await c.get("/api/kb/turned", params={"material": SHA_A})).json()
        assert t["material"] == SHA_A
        assert t["sections"][0]["mark"] == "no_concepts"
        assert t["sections"][0]["pages"] == [1, 2]
        assert t["sections"][0]["title"] == "Part"
        before = await rows(w.engine, "SELECT count(*) FROM kb_findings")
        for method, url, body, status, code in [
            (
                "post",
                "/api/kb/findings",
                {"kind": "x", "body": "b", "citations": [], "sectors": []},
                400,
                "finding_invalid",
            ),
            ("post", "/api/kb/findings", {"kind": "conclusion", "extra": 1}, 400, "finding_invalid"),
            ("post", "/api/kb/sectors", {"id": "a/b", "title": "t"}, 404, "sector_not_found"),
            ("post", "/api/kb/sectors", ["x"], 400, "sector_invalid"),
            ("get", f"/api/kb/findings/{str(uuid.uuid4()).upper()}", None, 404, "finding_not_found"),
            ("get", "/api/kb/findings/nope", None, 404, "finding_not_found"),
            ("get", "/api/kb/sector?id=Bad", None, 404, "sector_not_found"),
            ("get", "/api/kb/sectors?parent=nowhere", None, 404, "sector_not_found"),
            ("get", "/api/kb/turned?material=xyz", None, 404, "not_found"),
            ("post", f"/api/kb/findings/{uuid.uuid4()}/accept", None, 404, "finding_not_found"),
        ]:
            r = await (c.get(url) if method == "get" else c.post(url, json=body))
            assert (r.status_code, r.json()) == (status, {"error": code}), url
        assert await rows(w.engine, "SELECT count(*) FROM kb_findings") == before
    async with client(w, "anna") as c:  # INV-KB-6 through the routes
        assert (await c.get(f"/api/kb/findings/{fid}")).status_code == 404
        assert (await c.post(f"/api/kb/findings/{fid}/accept")).status_code == 404
        assert (await c.get("/api/kb/sector", params={"id": "crypto"})).status_code == 404
        assert (await c.get("/api/kb/turned", params={"material": SHA_A})).status_code == 404
        r = await c.post(
            "/api/kb/findings",
            json={"kind": "conclusion", "body": "b", "citations": [spans[0][0]], "sectors": ["notes"]},
        )
        assert (r.status_code, r.json()) == (400, {"error": "finding_invalid"})
    async with client(w, None) as c:
        assert (await c.get("/api/kb/sectors")).status_code == 401
    async with client(w, "ivan", origin=False) as c:
        assert (await c.post("/api/kb/sectors", json={"id": "x", "title": "x"})).status_code == 403
    texts = [r.getMessage() for r in caplog.records if r.name == "reader.kb"]
    assert texts, texts
    assert all(any(p.fullmatch(t) for p in LOGS) for t in texts), texts
    joined = "\n".join(texts)
    for secret in ("Секрет", "Мой", "crypto", "hash"):
        assert secret not in joined
    await sectors(w.engine, ivan, ("chain", "Chain"))
    await w.engine.dispose()
