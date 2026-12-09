"""SRV-MCP FR-MCP-3: the token routes through the ASGI app, their gates, status map and log lines.
[db]

@trace FR-MCP-3 INV-MCP-4
"""

from __future__ import annotations

import logging
import re
import uuid
from pathlib import Path

import pytest
from sqlalchemy import text

from kb.conftest import Pg
from kb.test_routes_db import client, make_world

pytestmark = pytest.mark.anyio
LOGS = (
    re.compile(r"mcp\.token\.issue id=[0-9a-f-]{36} scopes=kb:read(,kb:write)?"),
    re.compile(r"mcp\.token\.revoke id=[0-9a-f-]{36}"),
)


async def test_token_routes(pg: Pg, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    w = await make_world(pg, tmp_path)
    async with client(w, "anna") as c:
        r = await c.post(
            "/api/mcp/tokens", json={"label": "Секретный ноутбук", "scopes": ["kb:read", "kb:write"]}
        )
        assert r.status_code == 201
        assert r.headers["cache-control"] == "no-store"
        body = r.json()
        assert set(body) == {"id", "label", "scopes", "created_at", "token"}
        token, tid = body["token"], body["id"]
        assert body["scopes"] == ["kb:read", "kb:write"]
        assert token.startswith("rpat_")
        listed = (await c.get("/api/mcp/tokens")).json()["tokens"]
        assert [x["id"] for x in listed] == [tid]
        assert set(listed[0]) == {
            "id",
            "label",
            "scopes",
            "created_at",
            "revoked_at",
        }
        assert token not in (await c.get("/api/mcp/tokens")).text
        for body_, code in [
            ({"label": "", "scopes": ["kb:read"]}, "token_label_invalid"),
            ({"label": "x", "scopes": ["kb:admin"]}, "token_scopes_invalid"),
            ({"label": "x"}, "token_label_invalid"),
            (["x"], "token_label_invalid"),
            ({"label": "x", "scopes": ["kb:read"], "extra": 1}, "token_label_invalid"),
        ]:
            r = await c.post("/api/mcp/tokens", json=body_)
            assert (r.status_code, r.json()) == (400, {"error": code})
        for bad in (str(uuid.uuid4()), tid.upper(), "nope"):
            r = await c.post(f"/api/mcp/tokens/{bad}/revoke")
            assert (r.status_code, r.json()) == (404, {"error": "token_not_found"})
        r = await c.post(f"/api/mcp/tokens/{tid}/revoke")
        assert r.status_code == 200
        assert r.json()["revoked_at"] is not None
    async with client(w, "ivan") as c:  # another user's token
        assert (await c.post(f"/api/mcp/tokens/{tid}/revoke")).status_code == 404
        for _ in range(20):
            assert (
                await c.post("/api/mcp/tokens", json={"label": "x", "scopes": ["kb:read"]})
            ).status_code == 201
        r = await c.post("/api/mcp/tokens", json={"label": "x", "scopes": ["kb:read"]})
        assert (r.status_code, r.json()) == (409, {"error": "token_limit"})
    async with client(w, "ivan", origin=False) as c:
        assert (
            await c.post("/api/mcp/tokens", json={"label": "x", "scopes": ["kb:read"]})
        ).status_code == 403
    async with client(w, None) as c:
        assert (await c.get("/api/mcp/tokens")).status_code == 401
    async with client(
        w, "anna"
    ) as c:  # a stale session: issuing needs a recent one; listing and revoking do not
        async with w.engine.begin() as conn:
            await conn.execute(text("UPDATE sessions SET created_at = now() - interval '1 hour'"))
        r = await c.post("/api/mcp/tokens", json={"label": "x", "scopes": ["kb:read"]})
        assert (r.status_code, r.json()) == (401, {"error": "reauth_required"})
        assert (await c.get("/api/mcp/tokens")).status_code == 200
        assert (await c.post(f"/api/mcp/tokens/{tid}/revoke")).status_code == 200
    messages = [r.getMessage() for r in caplog.records if r.name == "reader.mcp"]
    assert messages, messages
    assert all(any(p.fullmatch(m) for p in LOGS) for m in messages), messages
    every = "\n".join(r.getMessage() for r in caplog.records)
    assert token not in every
    assert "Секретный" not in every
    await w.engine.dispose()
