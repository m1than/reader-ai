"""SRV-MCP FR-MCP-6: the Streamable HTTP app with the bearer middleware, driven through httpx's ASGI
transport: 401 before any MCP processing for missing, malformed, revoked, disabled and not-active
tokens; a tools/call with
the 2026-07-28 headers; the Host allow-list; secrets in no log record. [mcp]

@trace FR-MCP-6 FR-MCP-2 INV-MCP-3 INV-MCP-4
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
import pytest
from mcp_support import need, shipped_policy, token, world
from sqlalchemy import text

from kb.conftest import Pg

pytestmark = pytest.mark.anyio
ORIGIN = "https://localhost"
HEADERS = {
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
    "MCP-Protocol-Version": "2026-07-28",
}
# The 2026-07-28 per-request envelope in params._meta (the SDK's modern era; its keys are the SDK's constants)
ENVELOPE = {
    "_meta": {
        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientCapabilities": {},
        "io.modelcontextprotocol/clientInfo": {"name": "reader-tests", "version": "0"},
    }
}


@asynccontextmanager
async def http(w: Any) -> AsyncIterator[httpx.AsyncClient]:
    app = need("reader.mcp.http").app(w.engine, w.settings, policy=shipped_policy)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=ORIGIN) as c,
    ):
        yield c


def _call(tool: str, args: dict[str, Any]) -> tuple[dict[str, str], dict[str, Any]]:
    headers = {**HEADERS, "Mcp-Method": "tools/call", "Mcp-Name": tool}
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": tool, "arguments": args, **ENVELOPE},
    }
    return headers, body


async def test_http_auth_and_call(pg: Pg, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    w = await world(pg, tmp_path)
    good, row = await token(w, "ivan", ["kb:read"])
    revoked, rrow = await token(w, "ivan", ["kb:read"])
    anna_secret, _ = await token(w, "anna", ["kb:read"])
    tokens = need("reader.mcp.tokens")
    async with w.engine.begin() as conn:
        await tokens.revoke(conn, w.users["ivan"], rrow.id)
    headers, body = _call("brain_map", {})
    async with http(w) as c:
        for auth in (None, "Bearer", "Bearer rpat_short", f"Bearer {revoked}", f"Basic {good}"):
            h = dict(headers) if auth is None else {**headers, "Authorization": auth}
            r = await c.post("/mcp", headers=h, json=body)
            assert r.status_code == 401, auth
            assert r.headers["www-authenticate"].startswith('Bearer error="invalid_token"')
            assert "resource_metadata" not in r.headers["www-authenticate"]
        r = await c.post("/mcp", headers={**headers, "Authorization": f"Bearer {good}"}, json=body)
        assert r.status_code == 200, r.text
        result = r.json()["result"]
        assert not result.get("isError")
        assert json.loads(result["content"][0]["text"])["root"] == "top:"
        h2, b2 = _call("find", {"query": "Hash functions"})
        r = await c.post("/mcp", headers={**h2, "Authorization": f"Bearer {good}"}, json=b2)
        assert r.status_code == 200
        assert not r.json()["result"].get("isError")
        r = await c.post(
            "/mcp", headers={**headers, "Authorization": f"Bearer {good}", "Host": "evil.example"}, json=body
        )
        assert r.status_code in (400, 421)
        assert (await c.get("/.well-known/oauth-protected-resource/mcp")).status_code == 404
    async with w.engine.begin() as conn:
        await conn.execute(text("UPDATE users SET disabled_at = now() WHERE id = :u"), {"u": w.users["anna"]})
    async with http(w) as c:
        r = await c.post("/mcp", headers={**headers, "Authorization": f"Bearer {anna_secret}"}, json=body)
        assert r.status_code == 401
    every = "\n".join(f"{r.name} {r.getMessage()}" for r in caplog.records)
    for secret in (good, revoked, anna_secret, tokens.digest(good)):
        assert secret not in every
    assert any(
        r.name == "reader.mcp" and r.getMessage().startswith("mcp.call tool=brain_map token=")
        for r in caplog.records
    )
    assert row.id
    await w.engine.dispose()
