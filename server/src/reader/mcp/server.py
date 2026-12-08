"""SRV-MCP FR-MCP-4, -5, -8: the brain/v1 tools and resources on the SDK's low-level `Server`.

The catalog is data (`TOOLS`, in name order); arguments are validated by our own JSON Schema
check, never by the SDK. Every call: principal → scope → arguments → tool. Results are the JSON
object as structured content plus the same JSON as one text item; refusals are `{"error": code}`
with `isError`. Reads go through SRV-SEARCH on channel `mcp` and SRV-KB, always for the principal's
own rows.
"""

from __future__ import annotations

import asyncio
import json
import logging
import urllib.parse
import uuid
from collections.abc import Awaitable, Callable, Mapping
from typing import Any, Final

import jsonschema
from mcp_types import (
    CallToolRequestParams,
    CallToolResult,
    ListResourcesResult,
    ListResourceTemplatesResult,
    ListToolsResult,
    PaginatedRequestParams,
    ReadResourceRequestParams,
    ReadResourceResult,
    Resource,
    ResourceTemplate,
    TextContent,
    TextResourceContents,
    Tool,
)
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from mcp.server.lowlevel import Server
from mcp.shared.exceptions import MCPError
from reader.ingest import manifest, packs, views
from reader.kb import findings as kb
from reader.kb import model as kb_model
from reader.kb.model import NewFinding
from reader.kb.port import KbFindings
from reader.kb.port import card as kb_card
from reader.kb.store import KbError
from reader.mcp.tokens import Principal
from reader.search import cards as card_shape
from reader.search import policy as policy_mod
from reader.search.corpus import StoreCorpus
from reader.search.find import Caller, Deps, FindError, effective_budget, find
from reader.search.opening import open_
from reader.search.policy import Policy, PolicyError, estimate

log = logging.getLogger("reader.mcp")
CHANNEL: Final = "mcp"
BRAIN_MAP_TOKENS: Final = 1500
PROPOSE_PER_DAY: Final = 200
ROOT: Final = "top:"
HOW: Final = (
    "This is the reader-ai knowledge base of one user (brain/v1). Read this map once per session. "
    "Call find(query) for cards that answer a question, within a token budget. "
    "Call open(id) on any id a card or this map gives: "
    "src: a source, sec: a section of a source, spn: a span of a source you may read, "
    "top: a topic sector (top: alone lists every top sector), fnd: a reviewed finding, "
    "les: a lesson outline. Follow each card's next ids instead of planning new queries. "
    "Call propose(kind, body, citations, sectors) to suggest a finding; it waits in the "
    "owner's review queue and is not returned until accepted."
)
_STRINGS: Final = {"type": "array", "items": {"type": "string"}}
TOOLS: Final[tuple[dict[str, Any], ...]] = (
    {
        "name": "brain_map",
        "scope": "kb:read",
        "description": (
            "The top of this knowledge base: sources, top sectors, versions and how to search. Read once."
        ),
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "find",
        "scope": "kb:read",
        "description": "Cards (findings, sections, open spans) that answer a query, within a token budget.",
        "input_schema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["query"],
            "properties": {
                "query": {"type": "string"},
                "filters": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "role": {"type": "string"},
                        "form": {"type": "string"},
                        "as_of": {"type": "string"},
                    },
                },
                "k": {"type": "integer"},
                "budget": {"type": "integer"},
            },
        },
    },
    {
        "name": "open",
        "scope": "kb:read",
        "description": (
            "The card of a typed id (src:, sec:, spn:, top:, fnd:, les:) and its children, within a budget."
        ),
        "input_schema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["id"],
            "properties": {
                "id": {"type": "string"},
                "depth": {"type": "integer"},
                "budget": {"type": "integer"},
            },
        },
    },
    {
        "name": "propose",
        "scope": "kb:write",
        "description": (
            "Propose a finding (kind, body in your words, cited spn: ids, sectors); the owner reviews it."
        ),
        "input_schema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["kind", "body", "citations", "sectors"],
            "properties": {
                "kind": {"type": "string"},
                "body": {"type": "string"},
                "citations": _STRINGS,
                "sectors": _STRINGS,
                "concepts": _STRINGS,
            },
        },
    },
)
_BY_NAME: Final = {t["name"]: t for t in TOOLS}
PrincipalFn = Callable[[], Awaitable[Principal | None]]
PolicyFn = Callable[[], tuple[Policy, str]]


class Refused(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _closed_check(schema: Mapping[str, Any], args: Any) -> None:
    try:
        jsonschema.Draft202012Validator(schema).validate(args)
    except jsonschema.ValidationError:
        raise Refused("arguments_invalid") from None


def _fits(response: Mapping[str, Any], budget: int) -> bool:
    return estimate(card_shape.text_of(response)) <= budget


def _canonical_uuid(raw: str) -> uuid.UUID | None:
    try:
        parsed = uuid.UUID(raw)
    except ValueError:
        return None
    return parsed if str(parsed) == raw else None


class Brain:
    """The tool implementations for one principal and connection."""

    def __init__(self, conn: AsyncConnection, who: Principal, policy: Policy, version: str) -> None:
        self.conn, self.who, self.policy, self.version = conn, who, policy, version

    @property
    def caller(self) -> Caller:
        return Caller(self.who.owner_id, (self.who.role,), False)

    async def _brain_version(self) -> str:
        return (await manifest.active_view(self.conn, self.who.owner_id)).brain_version

    async def brain_map(self) -> dict[str, Any]:
        owner = self.who.owner_id
        heads = await views.active_packs(self.conn, owner)
        sources = []
        for sha in sorted(heads):
            values = await packs.profile_for_pack(self.conn, owner, heads[sha].pack_id) or {}
            sources.append(
                {
                    "id": f"src:{sha}",
                    "role": values.get("role"),
                    "license": str(values.get("license") or "personal-use"),
                    "as_of": values.get("as_of"),
                    "reliability": values.get("reliability"),
                }
            )
        tops = await kb.sectors(self.conn, owner)
        sectors = [
            {"id": f"top:{s.id}", "title": s.title, "findings": s.findings, "children": s.children}
            for s in tops
        ]
        out: dict[str, Any] = {
            "brain_version": await self._brain_version(),
            "policy_version": self.version,
            "sources": sources,
            "sectors": sectors,
            "sectors_total": len(tops),
            "root": ROOT,
            "how": HOW,
        }
        while out["sectors"] and not _fits(out, BRAIN_MAP_TOKENS):
            out["sectors"] = out["sectors"][:-1]
        if not _fits(out, BRAIN_MAP_TOKENS):
            while out["sources"] and not _fits(out, BRAIN_MAP_TOKENS):
                out["sources"] = out["sources"][:-1]
        if len(out["sources"]) < len(sources):
            out["truncated"] = True
        return out

    async def find(self, args: Mapping[str, Any]) -> dict[str, Any]:
        deps = Deps(
            corpus=StoreCorpus(self.conn, self.policy),
            judge=None,
            policy=self.policy,
            policy_version=lambda: self.version,
            findings=KbFindings(self.conn, self.policy),
        )
        try:
            return await find(
                self.caller,
                CHANNEL,
                args["query"],
                deps=deps,
                filters=args.get("filters"),
                k=args.get("k"),
                budget=args.get("budget"),
            )
        except FindError as refused:
            raise Refused(refused.code) from None

    async def _single(self, head: dict[str, Any], budget: int) -> dict[str, Any]:
        """One card within the budget: `next` cut from the end (then `next_truncated`), else no card."""
        response: dict[str, Any] = {
            "brain_version": await self._brain_version(),
            "policy_version": self.version,
            "budget": budget,
            "cards": [head],
        }
        if _fits(response, budget):
            return response
        head["next_truncated"] = True
        while head["next"] and not _fits(response, budget):
            head["next"] = head["next"][:-1]
        if not _fits(response, budget):
            response["cards"] = []
        return response

    @staticmethod
    def _plain(card_id: str, layer: str, title: str, body: str, nxt: list[str]) -> dict[str, Any]:
        return {
            "id": card_id,
            "layer": layer,
            "title": title,
            "text": body,
            "cite": [],
            "source": None,
            "next": nxt,
            "judged": False,
        }

    async def _topic(self, card_id: str) -> dict[str, Any]:
        owner = self.who.owner_id
        sid = card_id[4:]
        if sid == "":
            return self._plain(
                ROOT, "topic", "", "", [f"top:{s.id}" for s in await kb.sectors(self.conn, owner)]
            )
        if not kb_model.is_sector_id(sid):
            raise Refused("id_invalid")
        try:
            view = await kb.sector(self.conn, owner, sid)
        except KbError:
            raise Refused("not_found") from None
        nxt = [f"top:{c.id}" for c in view.children] + [f"top:{r}" for r in view.related]
        nxt += [f"fnd:{f.id}" for f in view.findings]
        return self._plain(card_id, "topic", view.title, "", nxt)

    async def _lesson(self, card_id: str) -> dict[str, Any]:
        lid = _canonical_uuid(card_id[4:])
        if lid is None:
            raise Refused("id_invalid")
        row = (
            await self.conn.execute(
                text(
                    "SELECT l.title, l.ordinal, l.published_sha256, c.title"
                    " FROM lessons l JOIN courses c ON c.id = l.course_id"
                    " WHERE l.id = :l AND l.owner_id = :o AND c.owner_id = :o AND l.deleted_at IS NULL"
                    " AND c.deleted_at IS NULL"
                ),
                {"l": lid, "o": self.who.owner_id},
            )
        ).first()
        if row is None:
            raise Refused("not_found")
        found = await kb.lesson_findings(self.conn, self.who.owner_id, lid)
        sectors = sorted({s for f in found for s in f.sectors})
        status = "published" if row[2] is not None else "draft"
        return self._plain(
            card_id,
            "lesson",
            str(row[0]),
            f"{row[3]} · {row[1]} · {status}",
            [f"top:{s}" for s in sectors] + [f"fnd:{f.id}" for f in found],
        )

    async def open(self, args: Mapping[str, Any]) -> dict[str, Any]:
        card_id, depth = args["id"], args.get("depth", 1)
        if not 1 <= depth <= int(self.policy.data["open_depth_max"]):
            raise Refused("depth_invalid")
        try:
            budget = effective_budget(self.policy, CHANNEL, args.get("budget"))
        except FindError as refused:
            raise Refused(refused.code) from None
        if card_id.startswith("fnd:"):
            if _canonical_uuid(card_id[4:]) is None:
                raise Refused("id_invalid")
            try:
                found = await kb_card(self.conn, self.who.owner_id, card_id)
            except KbError:
                raise Refused("not_found") from None
            return await self._single(card_shape.to_json(found, False), budget)
        if card_id.startswith("top:"):
            return await self._single(await self._topic(card_id), budget)
        if card_id.startswith("les:"):
            return await self._single(await self._lesson(card_id), budget)
        try:
            return await open_(
                self.conn,
                self.caller,
                CHANNEL,
                card_id,
                depth=depth,
                budget=args.get("budget"),
                policy=self.policy,
                policy_version=self.version,
            )
        except FindError as refused:
            raise Refused(refused.code) from None

    async def propose(self, args: Mapping[str, Any]) -> dict[str, Any]:
        owner = self.who.owner_id
        await self.conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _propose_lock(owner)})
        today = (
            await self.conn.execute(
                text(
                    "SELECT count(*) FROM kb_findings WHERE owner_id = :o AND origin = 'mcp'"
                    " AND created_at >= (date_trunc('day', now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC')"
                ),
                {"o": owner},
            )
        ).scalar_one()
        if int(today) >= PROPOSE_PER_DAY:
            raise Refused("rate_limited")
        new = NewFinding(
            kind=args["kind"],
            body=args["body"],
            origin="mcp",
            citations=args["citations"],
            sectors=args["sectors"],
            concepts=args.get("concepts", []),
        )
        try:
            fid = await kb.create_finding(self.conn, owner, new)
        except KbError as refused:
            raise Refused(refused.code) from None
        return {"id": f"fnd:{fid}", "status": "proposed"}


def _propose_lock(owner_id: uuid.UUID) -> int:
    import hashlib

    raw = hashlib.sha256(b"reader.mcp.propose\0" + str(owner_id).encode("ascii")).digest()
    return int.from_bytes(raw[:8], "big", signed=True)


async def _token_label(principal: PrincipalFn) -> str:
    """FR-MCP-8: the token id for a log line; `-` when there is no valid principal or it cannot be read."""
    try:
        who = await principal()
    except Exception:
        return "-"
    return str(who.token_id) if who else "-"


def _cards(payload: Mapping[str, Any]) -> int:
    cards = payload.get("cards")
    return len(cards) if isinstance(cards, list) else 0


def build(engine: AsyncEngine, *, principal: PrincipalFn, policy: PolicyFn | None = None) -> Server[Any]:
    """FR-MCP-4: the server for one engine; `principal` gives the request's Principal (None: no token)."""
    logging.getLogger("mcp").setLevel(logging.WARNING)  # FR-MCP-8: no SDK record carries a URI
    versions = policy or policy_mod.current

    async def run(name: str, args: Any, writes: bool, who: Principal | None) -> dict[str, Any]:
        if who is None:
            raise Refused("token_invalid")
        if _BY_NAME[name]["scope"] not in who.scopes:
            raise Refused("scope_insufficient")
        _closed_check(_BY_NAME[name]["input_schema"], args)
        try:
            loaded, version = versions()
        except PolicyError:
            raise Refused("internal") from None
        connect = engine.begin() if writes else engine.connect()
        async with connect as conn:
            brain = Brain(conn, who, loaded, version)
            if name == "brain_map":
                return await brain.brain_map()
            if name == "find":
                return await brain.find(args)
            if name == "open":
                return await brain.open(args)
            return await brain.propose(args)

    async def guarded(name: str, args: Any) -> tuple[str, dict[str, Any] | None]:
        tid = "-"
        try:
            who = await principal()
            tid = str(who.token_id) if who else "-"
            payload = await run(name, args, writes=name == "propose", who=who)
            # FR-MCP-5 (a): a brain_map whose sources were cut says so in the log line
            cut = name == "brain_map" and bool(payload and payload.get("truncated"))
            log.info(
                "mcp.call tool=%s token=%s outcome=ok cards=%d%s",
                name,
                tid,
                _cards(payload),
                " truncated=sources" if cut else "",
            )
            return "ok", payload
        except Refused as refused:
            log.info("mcp.call tool=%s token=%s outcome=%s cards=0", name, tid, refused.code)
            return refused.code, None
        except Exception as failure:  # FR-MCP-8: a bug answers `internal`, logging the type only
            log.warning(
                "mcp.call tool=%s token=%s outcome=internal cards=0 error=%s",
                name,
                tid,
                type(failure).__name__,
            )
            return "internal", None
        except asyncio.CancelledError:  # FR-MCP-8: a stop cancels the call; log it, then propagate
            log.info("mcp.call tool=%s token=%s outcome=cancelled cards=0", name, tid)
            raise

    async def list_tools(ctx: Any, params: PaginatedRequestParams | None) -> ListToolsResult:
        return ListToolsResult(
            tools=[
                Tool(name=t["name"], description=t["description"], input_schema=t["input_schema"])
                for t in TOOLS
            ]
        )

    async def call_tool(ctx: Any, params: CallToolRequestParams) -> CallToolResult:
        name = params.name
        if name not in _BY_NAME:
            log.info("mcp.call tool=- token=%s outcome=not_found cards=0", await _token_label(principal))
            body = json.dumps({"error": "not_found"})
            return CallToolResult(content=[TextContent(text=body)], is_error=True)
        outcome, payload = await guarded(name, params.arguments if params.arguments is not None else {})
        if payload is None:
            return CallToolResult(content=[TextContent(text=json.dumps({"error": outcome}))], is_error=True)
        body = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        return CallToolResult(content=[TextContent(text=body)], structured_content=payload)

    async def list_resources(ctx: Any, params: PaginatedRequestParams | None) -> ListResourcesResult:
        return ListResourcesResult(
            resources=[Resource(name="brain_map", uri="reader://brain_map", mime_type="application/json")]
        )

    async def list_templates(ctx: Any, params: PaginatedRequestParams | None) -> ListResourceTemplatesResult:
        return ListResourceTemplatesResult(
            resource_templates=[
                ResourceTemplate(name="card", uri_template="reader://card/{id}", mime_type="application/json")
            ]
        )

    async def read_resource(ctx: Any, params: ReadResourceRequestParams) -> ReadResourceResult:
        uri = str(params.uri)
        if uri == "reader://brain_map":
            outcome, payload = await guarded("brain_map", {})
        elif uri.startswith("reader://card/") and "/" not in uri[len("reader://card/") :]:
            outcome, payload = await guarded(
                "open", {"id": urllib.parse.unquote(uri[len("reader://card/") :])}
            )
        else:
            log.info("mcp.call tool=- token=%s outcome=not_found cards=0", await _token_label(principal))
            outcome, payload = "not_found", None
        if payload is None:
            raise MCPError(-32002 if outcome == "not_found" else -32602, outcome)
        body = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        return ReadResourceResult(
            contents=[TextResourceContents(uri=uri, mime_type="application/json", text=body)]
        )

    return Server(
        "reader",
        on_list_tools=list_tools,
        on_call_tool=call_tool,
        on_list_resources=list_resources,
        on_list_resource_templates=list_templates,
        on_read_resource=read_resource,
    )


