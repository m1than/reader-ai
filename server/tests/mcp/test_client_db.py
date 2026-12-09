"""SRV-MCP through an in-process MCP client (protocol 2026-07-28): the catalog, every tool and
resource, the six ADR-0015 capabilities through brain/v1, argument and scope refusals, budgets, the
propose limit, and the invariants INV-MCP-1 (walk), -2 (owner isolation), -3 (scope, in-process),
-5 (unreviewed findings). [mcp]

@trace FR-MCP-4 FR-MCP-5 FR-MCP-8 INV-MCP-1 INV-MCP-2 INV-MCP-3 INV-MCP-5
"""

from __future__ import annotations

import json
import logging
import urllib.parse
from collections import deque
from pathlib import Path
from typing import Any

import pytest
from mcp_support import PERSONAL, client, need, payload, principal, world
from sqlalchemy import text

from kb.conftest import Pg
from kb.kbworld import SHA_A, SHA_B

pytestmark = pytest.mark.anyio
TOP = "top:"


async def _call(c: Any, tool: str, args: dict[str, Any] | None = None) -> tuple[bool, Any]:
    result = await c.call_tool(tool, args or {})
    return bool(result.is_error), payload(result)


async def test_catalog_tools_and_capabilities(
    pg: Pg, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="reader.mcp")
    w = await world(pg, tmp_path)
    who = await principal(w, "ivan", ["kb:read", "kb:write"])
    async with client(w, who) as c:
        tools = (await c.list_tools()).tools
        assert [t.name for t in tools] == ["brain_map", "find", "open", "propose"]
        assert [r.uri for r in (await c.list_resources()).resources] == ["reader://brain_map"]
        assert [t.uri_template for t in (await c.list_resource_templates()).resource_templates] == [
            "reader://card/{id}"
        ]
        # list_sectors -> brain_map
        err, m = await _call(c, "brain_map")
        assert not err
        assert m["root"] == TOP
        assert m["sectors"] == [{"id": "top:crypto", "title": "Crypto", "findings": 2, "children": 2}]
        assert m["sectors_total"] == 1
        assert {s["id"] for s in m["sources"]} == {f"src:{SHA_A}", f"src:{SHA_B}"}
        assert m["how"].startswith("This is the reader-ai knowledge base")
        # get_sector -> open(top:<id>); the root lists every top sector
        err, root = await _call(c, "open", {"id": TOP})
        assert not err
        assert root["cards"][0]["next"] == ["top:crypto"]
        err, sec = await _call(c, "open", {"id": "top:crypto"})
        card = sec["cards"][0]
        assert card["layer"] == "topic"
        assert card["title"] == "Crypto"
        assert card["next"][:2] == ["top:crypto/hash", "top:crypto/sig"]
        assert set(card["next"][2:]) == {f"fnd:{w.findings['hash']}", f"fnd:{w.findings['sig']}"}
        # get_finding -> open(fnd:)
        err, f = await _call(c, "open", {"id": f"fnd:{w.findings['hash']}"})
        assert not err
        assert f["cards"][0]["layer"] == "L4"
        assert f["cards"][0]["text"] == "Hash functions are one-way."
        # get_lesson_outline -> open(les:)
        err, les = await _call(c, "open", {"id": f"les:{w.lessons['ivan']}"})
        lc = les["cards"][0]
        assert lc["layer"] == "lesson"
        assert lc["next"] == ["top:crypto/hash", f"fnd:{w.findings['hash']}"]
        assert lc["text"].endswith("· 1 · draft")
        # search -> find (L4 from the port on the mcp routes)
        err, found = await _call(c, "find", {"query": "Hash functions"})
        assert not err
        assert f"fnd:{w.findings['hash']}" in [x["id"] for x in found["cards"]]
        assert found["budget"] == 4000
        assert found["judge_ran"] is False
        # propose_finding -> propose
        err, p = await _call(
            c,
            "propose",
            {
                "kind": "conclusion",
                "body": "Agent idea.",
                "citations": [w.shareable[0][0]],
                "sectors": ["crypto/agent"],
            },
        )
        assert not err
        assert p["status"] == "proposed"
        assert p["id"].startswith("fnd:")
        # other typed ids pass through to SRV-SEARCH's open on channel mcp
        for cid in (f"src:{SHA_B}", w.shareable[0][0]):
            err, o = await _call(c, "open", {"id": cid})
            assert not err, cid
            assert o["cards"], cid
        res = await c.read_resource("reader://card/" + urllib.parse.quote("top:crypto", safe=""))
        assert json.loads(res.contents[0].text)["cards"][0]["id"] == "top:crypto"
        res = await c.read_resource("reader://brain_map")
        assert json.loads(res.contents[0].text)["root"] == TOP
    lines = [r.getMessage() for r in caplog.records if r.name == "reader.mcp"]
    assert lines
    assert all(line.startswith("mcp.call tool=") and "Hash" not in line for line in lines)
    await w.engine.dispose()


async def test_brain_map_cut_is_logged(
    pg: Pg, tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """FR-MCP-5 (a): a brain_map cut to its bound sets `truncated` and its log line adds truncated=sources."""
    caplog.set_level(logging.INFO, logger="reader.mcp")
    w = await world(pg, tmp_path)
    who = await principal(w, "ivan", ["kb:read"])
    async with client(w, who) as c:
        err, uncut = await _call(c, "brain_map")
        assert not err
        assert uncut["sources"], "the uncut map must list sources for the cut to mean anything"
        assert "truncated" not in uncut
    caplog.clear()
    monkeypatch.setattr(need("reader.mcp.server"), "BRAIN_MAP_TOKENS", 1)
    async with client(w, who) as c:
        err, m = await _call(c, "brain_map")
    assert not err
    assert m["truncated"] is True
    assert m["sources"] == []
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("mcp.call tool=brain_map")]
    assert lines
    assert all(line.endswith(" truncated=sources") for line in lines), lines
    await w.engine.dispose()


async def test_refusals_budget_and_rate_limit(pg: Pg, tmp_path: Path) -> None:
    w = await world(pg, tmp_path)
    who = await principal(w, "ivan", ["kb:read", "kb:write"])
    async with client(w, who) as c:
        for tool, args in [
            ("find", {"query": "x", "extra": 1}),
            ("find", {"query": 5}),
            ("find", {}),
            ("open", {"id": "fnd:x", "depth": "2"}),
            ("brain_map", {"x": 1}),
            ("propose", {"kind": "conclusion", "body": "b", "citations": "x", "sectors": []}),
        ]:
            err, body = await _call(c, tool, args)
            assert err, (tool, args)
            assert body == {"error": "arguments_invalid"}, (tool, args)
        for args, code in [
            ({"id": "nope"}, "id_invalid"),
            ({"id": "top:Bad"}, "id_invalid"),
            ({"id": "top:missing"}, "not_found"),
            ({"id": "fnd:" + "0" * 8}, "id_invalid"),
            ({"id": f"les:{w.lessons['anna']}"}, "not_found"),
            ({"id": TOP, "depth": 0}, "depth_invalid"),
            ({"id": TOP, "budget": 10}, "budget_invalid"),
        ]:
            err, body = await _call(c, "open", args)
            assert err, args
            assert body == {"error": code}, args
        err, body = await _call(c, "find", {"query": "   "})
        assert err
        assert body == {"error": "query_invalid"}
        err, small = await _call(c, "open", {"id": "top:crypto", "budget": 400})
        assert not err
        text_len = len(json.dumps(small, sort_keys=True, separators=(",", ":"), ensure_ascii=False))
        assert -(-text_len // 2) <= 400
        if small["cards"]:
            assert small["cards"][0].get("next_truncated") in (None, True)
    async with w.engine.begin() as conn:  # 199 mcp findings today: one more is allowed, then rate_limited
        await conn.execute(
            text(
                "INSERT INTO kb_findings (owner_id, kind, body, origin, status, cite_spn, cite_sha, sectors)"
                " SELECT :o, 'conclusion', 'b' || g, 'mcp', 'proposed', ARRAY[:s], ARRAY[:h], ARRAY['crypto']"
                " FROM generate_series(1, 198) g"
            ),
            {"o": w.users["ivan"], "s": w.shareable[0][0], "h": w.shareable[0][1]},
        )
    args = {"kind": "conclusion", "body": "b", "citations": [w.shareable[1][0]], "sectors": ["crypto"]}
    async with client(w, who) as c:
        assert not (await _call(c, "propose", args))[0]
        assert not (await _call(c, "propose", {**args, "body": "c"}))[0]
        err, body = await _call(c, "propose", {**args, "body": "d"})
        assert err
        assert body == {"error": "rate_limited"}
    await w.engine.dispose()


async def test_scope_isolation_and_unreviewed(pg: Pg, tmp_path: Path) -> None:
    w = await world(pg, tmp_path)
    reader_ = await principal(w, "ivan", ["kb:read"])
    writer = await principal(w, "ivan", ["kb:write"])
    anna = await principal(w, "anna", ["kb:read", "kb:write"])
    async with client(w, None) as c:
        assert await _call(c, "brain_map") == (True, {"error": "token_invalid"})
    async with client(w, reader_) as c:
        err, body = await _call(
            c,
            "propose",
            {"kind": "conclusion", "body": "b", "citations": [w.shareable[0][0]], "sectors": ["crypto"]},
        )
        assert err
        assert body == {"error": "scope_insufficient"}
    async with client(w, writer) as c:
        for tool, args in [("brain_map", {}), ("find", {"query": "hash"}), ("open", {"id": TOP})]:
            assert await _call(c, tool, args) == (True, {"error": "scope_insufficient"})
        from mcp.shared.exceptions import MCPError

        with pytest.raises(MCPError):
            await c.read_resource("reader://brain_map")
        err, p = await _call(
            c,
            "propose",
            {
                "kind": "conclusion",
                "body": "Hidden hash idea.",
                "citations": [w.shareable[0][0]],
                "sectors": ["crypto/hidden"],
            },
        )
        assert not err
    hidden = p["id"]
    async with client(w, reader_) as c:  # INV-MCP-5: not served until accepted
        _, found = await _call(c, "find", {"query": "Hidden hash idea"})
        assert hidden not in [x["id"] for x in found["cards"]]
        assert await _call(c, "open", {"id": hidden}) == (True, {"error": "not_found"})
        assert await _call(c, "open", {"id": "top:crypto/hidden"}) == (True, {"error": "not_found"})
        _, m = await _call(c, "brain_map")
        assert m["sectors"][0]["findings"] == 2
    kb = need("reader.kb.findings")
    async with w.engine.begin() as conn:
        await kb.decide_finding(conn, w.users["ivan"], __import__("uuid").UUID(hidden[4:]), accept=True)
    async with client(w, reader_) as c:
        assert not (await _call(c, "open", {"id": hidden}))[0]
    async with client(w, anna) as c:  # INV-MCP-2
        _, m = await _call(c, "brain_map")
        assert [s["id"] for s in m["sectors"]] == ["top:secret"]
        assert {s["id"] for s in m["sources"]} == {"src:" + "c" * 64}
        for cid in (
            f"fnd:{w.findings['hash']}",
            "top:crypto",
            f"les:{w.lessons['ivan']}",
            f"src:{SHA_A}",
            w.shareable[0][0],
        ):
            assert await _call(c, "open", {"id": cid}) == (True, {"error": "not_found"}), cid
        _, found = await _call(c, "find", {"query": "Hash functions"})
        assert all(x["id"] != f"fnd:{w.findings['hash']}" for x in found["cards"])
    await w.engine.dispose()


async def test_walk_personal_use_bound_and_shareable_reach(pg: Pg, tmp_path: Path) -> None:
    """INV-MCP-1 on the mixed fixture: no 301-character substring of a personal-use span leaves, no
    L1 card of it, its cited and guessed spans are refused, and every shareable span is reached."""
    w = await world(pg, tmp_path)
    who = await principal(w, "ivan", ["kb:read"])
    personal_texts = [t for _, t in PERSONAL]
    seen: set[str] = set()
    reached_spans: set[str] = set()
    out: list[str] = []
    async with client(w, who) as c:
        _, m = await _call(c, "brain_map")
        out.append(json.dumps(m, ensure_ascii=False))
        queue = deque([m["root"], *(s["id"] for s in m["sources"]), *(s["id"] for s in m["sectors"])])
        for words in ("Персональный текст книги", "Hash functions", "подпись", "Schnorr signatures"):
            _, found = await _call(c, "find", {"query": words})
            out.append(json.dumps(found, ensure_ascii=False))
            queue.extend(x["id"] for x in found["cards"])
        while queue and len(seen) < 300:
            cid = queue.popleft()
            if cid in seen:
                continue
            seen.add(cid)
            err, got = await _call(c, "open", {"id": cid, "depth": 4})
            out.append(json.dumps(got, ensure_ascii=False))
            if err:
                continue
            for card in got["cards"]:
                if card["id"].startswith("spn:"):
                    reached_spans.add(card["id"])
                    assert SHA_A not in card["id"] or card["layer"] != "L1"
                queue.extend(card.get("next", []))
                queue.append(card["id"])
                for cite in card.get("cite", []):
                    if SHA_A in cite["spn"]:
                        assert await _call(c, "open", {"id": cite["spn"]}) == (True, {"error": "not_found"})
        guessed = w.personal[0][0].rsplit(":", 1)[0] + ":0-5"
        assert (await _call(c, "open", {"id": guessed}))[0]
        res = await c.read_resource("reader://card/" + urllib.parse.quote(m["root"], safe=""))
        out.append(res.contents[0].text)
    blob = "\n".join(out)
    for t in personal_texts:
        for i in range(0, max(1, len(t) - 300)):
            assert t[i : i + 301] not in blob
    assert {loc for loc, _ in w.shareable} <= reached_spans
    await w.engine.dispose()
