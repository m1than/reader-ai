"""SRV-MCP pure parts: the token format and checks (FR-MCP-1, -2), the declared catalog (FR-MCP-4)
and the fixed brain_map text (VEC-MCP-1). [unit]

@trace FR-MCP-1 FR-MCP-2 FR-MCP-4 VEC-MCP-1
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from mcp_support import need

REPO = Path(__file__).resolve().parents[3]


def test_token_format_and_hash() -> None:
    t = need("reader.mcp.tokens")
    seen = {t.new_token() for _ in range(200)}
    assert len(seen) == 200
    for token in seen:
        assert re.fullmatch(r"rpat_[A-Za-z0-9_-]{43}", token)
        assert t.shape_ok(token)
        assert t.digest(token) == hashlib.sha256(token.encode("ascii")).hexdigest()
    good = next(iter(seen))
    for bad in (
        "",
        good[:-1],
        good + "A",
        "xpat_" + good[5:],
        good.replace("_", "+", 1)[:5] + good[5:],
        good[:10] + "=" + good[11:],
        good[:10] + "é" + good[11:],
    ):
        assert not t.shape_ok(bad), bad


def test_label_and_scopes() -> None:
    t = need("reader.mcp.tokens")
    assert t.label_ok("Claude Code")
    assert t.label_ok("x" * 64)
    assert t.label_ok("  ноутбук ")
    for bad in ("", "   ", "x" * 65, "a\x00b", "a\nb", "a\ud800", "a͸b", 5, None):
        assert not t.label_ok(bad), bad
    assert t.scopes_ok(["kb:read"])
    assert t.scopes_ok(["kb:write", "kb:read"])
    for bad in ([], ["kb:admin"], ["kb:read", "kb:read"], "kb:read", None, [1]):
        assert not t.scopes_ok(bad), bad


def test_catalog_is_data_in_name_order_with_closed_schemas() -> None:
    s = need("reader.mcp.server")
    names = [tool["name"] for tool in s.TOOLS]
    assert names == ["brain_map", "find", "open", "propose"]
    assert {tool["name"]: tool["scope"] for tool in s.TOOLS} == {
        "brain_map": "kb:read",
        "find": "kb:read",
        "open": "kb:read",
        "propose": "kb:write",
    }

    def closed(schema: dict) -> bool:  # type: ignore[type-arg]
        if schema.get("type") == "object" and schema.get("additionalProperties") is not False:
            return False
        children = list(schema.get("properties", {}).values())
        if "items" in schema:
            children.append(schema["items"])
        return all(closed(c) for c in children)

    for tool in s.TOOLS:
        assert closed(tool["input_schema"]), tool["name"]
    required = {tool["name"]: sorted(tool["input_schema"].get("required", [])) for tool in s.TOOLS}
    assert required == {
        "brain_map": [],
        "find": ["query"],
        "open": ["id"],
        "propose": ["body", "citations", "kind", "sectors"],
    }


def test_how_text_is_the_fixture() -> None:
    s = need("reader.mcp.server")
    assert (REPO / "spec/fixtures/SRV-MCP/how.txt").read_text(encoding="utf-8").strip() == s.HOW
