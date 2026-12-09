"""The owner's G2 routes over the concept registry (SRV-KB FR-KB-12), as data for SRV-AUTH's ROUTERS."""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

from starlette.responses import JSONResponse, Response

from reader.api.http import Ctx, Route, error
from reader.kb import findings, model, store
from reader.kb.registry import Drop

log = logging.getLogger("reader.kb")
STATUS = {"batch_not_found": 404, "batch_decided": 409}


def _drop(d: Drop) -> dict[str, Any]:
    return {"version": d.version, "kind": d.kind, "item": d.item if isinstance(d.item, str) else list(d.item),
            "reason": d.reason}


def _batch_id(ctx: Ctx) -> uuid.UUID | None:
    raw = str(ctx.request.path_params["batch_id"])
    try:
        parsed = uuid.UUID(raw)
    except ValueError:
        return None
    return parsed if str(parsed) == raw else None


def _owner(handler: Callable[[Ctx], Awaitable[Response]]) -> Callable[[Ctx], Awaitable[Response]]:
    """403 `owner_only` before any read; KbError codes as FR-KB-12's statuses."""

    async def guarded(ctx: Ctx) -> Response:
        if ctx.signed_in.role != "owner":
            return error(403, "owner_only")
        try:
            return await handler(ctx)
        except store.KbError as refused:
            return error(STATUS[refused.code], refused.code)

    return guarded


async def list_batches(ctx: Ctx) -> Response:
    async with ctx.engine.connect() as conn:
        version, batches = await store.pending(conn, ctx.signed_in.id)
    return JSONResponse(
        {
            "version": version,
            "batches": [
                {
                    "id": str(b.id),
                    "lesson_id": None if b.lesson_id is None else str(b.lesson_id),
                    "lesson_title": b.lesson_title,
                    "created_at": b.created_at.isoformat(),
                    "concepts": b.concepts,
                    "aliases": b.aliases,
                    "edges": b.edges,
                }
                for b in batches
            ],
        }
    )


async def review_batch(ctx: Ctx) -> Response:
    batch = _batch_id(ctx)
    if batch is None:
        return error(404, "batch_not_found")
    async with ctx.engine.connect() as conn:
        r = await store.review(conn, ctx.signed_in.id, batch)
    return JSONResponse(
        {
            "id": str(batch),
            "concepts": [{"id": i, "label": label} for i, label in r.concepts],
            "aliases": [{"alias": a, "concept_id": t} for a, t in r.aliases],
            "edges": [{"concept_id": a, "requires_id": b, "source": s} for a, b, s in r.edges],
            "dropped": [_drop(d) for d in r.dropped],
            "restored": [_drop(d) for d in r.restored],
        }
    )


def _decide(approve: bool) -> Callable[[Ctx], Awaitable[Response]]:
    async def decide(ctx: Ctx) -> Response:
        batch = _batch_id(ctx)
        if batch is None:
            return error(404, "batch_not_found")
        async with ctx.engine.begin() as conn:
            d = await store.decide(conn, ctx.signed_in.id, batch, approve=approve)
        # After the commit: ids and counts only (no label, alias, concept id or source).
        log.info(
            "kb.decide batch=%s approve=%s version=%d dropped=%d restored=%d",
            batch, "true" if approve else "false", d.version, len(d.dropped), len(d.restored),
        )
        dropped, restored = [_drop(x) for x in d.dropped], [_drop(x) for x in d.restored]
        return JSONResponse({"version": d.version, "dropped": dropped, "restored": restored})

    return decide


# ---- FR-KB-22: the knowledge-base routes (any signed-in user, own data) ----

RSTATUS = {"sector_invalid": 400, "finding_invalid": 400, "link_invalid": 400, "sector_not_found": 404,
           "finding_not_found": 404, "not_found": 404, "finding_decided": 409}
SHA = re.compile(r"[0-9a-f]{64}")
FINDING_KEYS = {"kind", "body", "citations", "sectors"}


def _guard(handler: Callable[[Ctx], Awaitable[Response]]) -> Callable[[Ctx], Awaitable[Response]]:
    async def guarded(ctx: Ctx) -> Response:
        try:
            return await handler(ctx)
        except store.KbError as refused:
            return error(RSTATUS[refused.code], refused.code)

    return guarded


def _canonical_uuid(raw: str) -> uuid.UUID | None:
    try:
        parsed = uuid.UUID(raw)
    except ValueError:
        return None
    return parsed if str(parsed) == raw else None


def _when(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat()


def _row(r: findings.FindingRow) -> dict[str, Any]:
    return {"id": str(r.id), "kind": r.kind, "body": r.body, "origin": r.origin, "author": r.author,
            "status": r.status, "state": r.state, "verified": r.verified, "credibility": r.credibility,
            "lesson_id": None if r.lesson_id is None else str(r.lesson_id), "cell_id": r.cell_id,
            "sectors": list(r.sectors), "concepts": list(r.concepts), "created_at": _when(r.created_at),
            "decided_at": _when(r.decided_at)}


def _sector_row(s: findings.SectorRow) -> dict[str, Any]:
    return {"id": s.id, "title": s.title, "origin": s.origin, "children": s.children, "findings": s.findings}


def _finding_id(ctx: Ctx) -> uuid.UUID:
    fid = _canonical_uuid(str(ctx.request.path_params["finding_id"]))
    if fid is None:
        raise store.KbError("finding_not_found")
    return fid


async def get_sectors(ctx: Ctx) -> Response:
    parent = ctx.request.query_params.get("parent")
    if parent is not None and not model.is_sector_id(parent):
        raise store.KbError("sector_not_found")
    async with ctx.engine.connect() as conn:
        rows = await findings.sectors(conn, ctx.signed_in.id, parent)
    return JSONResponse({"sectors": [_sector_row(s) for s in rows]})


async def get_sector(ctx: Ctx) -> Response:
    sid = ctx.request.query_params.get("id") or ""
    if not model.is_sector_id(sid):
        raise store.KbError("sector_not_found")
    async with ctx.engine.connect() as conn:
        v = await findings.sector(conn, ctx.signed_in.id, sid)
    return JSONResponse({"id": v.id, "title": v.title, "origin": v.origin, "parent": v.parent,
                         "children": [_sector_row(s) for s in v.children], "related": list(v.related),
                         "findings": [_row(r) for r in v.findings], "findings_total": v.findings_total})


async def post_sector(ctx: Ctx) -> Response:
    body = await ctx.json()
    if (not isinstance(body, dict) or set(body) != {"id", "title"} or not isinstance(body["id"], str)
            or not isinstance(body["title"], str)):
        raise store.KbError("sector_invalid")
    async with ctx.engine.begin() as conn:
        added = await findings.add_sectors(
            conn, ctx.signed_in.id, [(body["id"], body["title"])], origin="user"
        )
    log.info("kb.sector.add n=%d", added)
    return JSONResponse({"id": body["id"]}, status_code=201)


async def get_finding(ctx: Ctx) -> Response:
    fid = _finding_id(ctx)
    async with ctx.engine.connect() as conn:
        v = await findings.finding(conn, ctx.signed_in.id, fid)
    out = _row(v)
    out["superseded_by"] = [str(x) for x in v.superseded_by]
    out["citations"] = [{"spn": c.spn, "quote_sha256": c.quote_sha256, "live": c.live} for c in v.citations]
    out["links"] = [{"id": str(x.id), "type": x.type, "direction": x.direction, "other": dict(x.other)}
                    for x in v.links]
    return JSONResponse(out)


def _strings(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(x, str) for x in value)


async def post_finding(ctx: Ctx) -> Response:
    body = await ctx.json()
    if (not isinstance(body, dict) or not FINDING_KEYS <= set(body) <= FINDING_KEYS | {"concepts"}
            or not isinstance(body["kind"], str) or not isinstance(body["body"], str)
            or not all(_strings(body.get(k, [])) for k in ("citations", "sectors", "concepts"))):
        raise store.KbError("finding_invalid")
    new = model.NewFinding(
        kind=body["kind"],
        body=body["body"],
        origin="learner",
        citations=body["citations"],
        sectors=body["sectors"],
        concepts=body.get("concepts", []),
    )
    async with ctx.engine.begin() as conn:
        fid = await findings.create_finding(conn, ctx.signed_in.id, new)
    status = model.INITIAL_STATUS["learner"]
    log.info("kb.finding.create id=%s origin=learner status=%s", fid, status)
    return JSONResponse({"id": str(fid), "status": status}, status_code=201)


async def get_review(ctx: Ctx) -> Response:
    async with ctx.engine.connect() as conn:
        q = await findings.queue(conn, ctx.signed_in.id)
    return JSONResponse({"proposed": [_row(r) for r in q.proposed], "orphaned": [_row(r) for r in q.orphaned],
                         "proposed_total": q.proposed_total, "orphaned_total": q.orphaned_total})


def _review(accept: bool) -> Callable[[Ctx], Awaitable[Response]]:
    async def decide(ctx: Ctx) -> Response:
        fid = _finding_id(ctx)
        async with ctx.engine.begin() as conn:
            status = await findings.decide_finding(conn, ctx.signed_in.id, fid, accept=accept)
        log.info("kb.finding.decide id=%s status=%s", fid, status)
        return JSONResponse({"status": status})

    return decide


def _end(value: Any) -> tuple[str, Any] | None:
    if not isinstance(value, str):
        return None
    if value.startswith("fnd:"):
        fid = _canonical_uuid(value[4:])
        return None if fid is None else ("finding", fid)
    if value.startswith("top:") and model.is_sector_id(value[4:]):
        return ("sector", value[4:])
    return None


async def post_link(ctx: Ctx) -> Response:
    body = await ctx.json()
    if not isinstance(body, dict) or set(body) != {"type", "from", "to"} or not isinstance(body["type"], str):
        raise store.KbError("link_invalid")
    a, b = _end(body["from"]), _end(body["to"])
    if a is None or b is None or a[0] != b[0]:
        raise store.KbError("link_invalid")
    ends = ({"from_finding": a[1], "to_finding": b[1]} if a[0] == "finding"
            else {"from_sector": a[1], "to_sector": b[1]})
    async with ctx.engine.begin() as conn:
        lid = await findings.link(conn, ctx.signed_in.id, body["type"], **ends)
    log.info("kb.link id=%s type=%s", lid, body["type"])
    return JSONResponse({"id": str(lid)}, status_code=201)


async def get_turned(ctx: Ctx) -> Response:
    material = ctx.request.query_params.get("material") or ""
    if not SHA.fullmatch(material):
        raise store.KbError("not_found")
    async with ctx.engine.connect() as conn:
        t = await findings.turned(conn, ctx.signed_in.id, material)
    return JSONResponse({"material": t["material"], "registry_version": t["registry_version"], "sections": [
        {"seq": s.seq, "level": s.level, "title": s.title,
         "pages": None if s.pages is None else list(s.pages),
         "findings": s.findings, "sectors": list(s.sectors), "concepts": list(s.concepts), "mark": s.mark,
         "missing": [{"concept": m.concept, "sectors": list(m.sectors)} for m in s.missing]}
        for s in t["sections"]]})


ROUTES: tuple[Route, ...] = (
    Route("GET", "/api/kb/sectors", "session", _guard(get_sectors)),
    Route("GET", "/api/kb/sector", "session", _guard(get_sector)),
    Route("POST", "/api/kb/sectors", "session", _guard(post_sector)),
    Route("GET", "/api/kb/findings/{finding_id}", "session", _guard(get_finding)),
    Route("POST", "/api/kb/findings", "session", _guard(post_finding)),
    Route("GET", "/api/kb/review", "session", _guard(get_review)),
    Route("POST", "/api/kb/findings/{finding_id}/accept", "session", _guard(_review(True))),
    Route("POST", "/api/kb/findings/{finding_id}/reject", "session", _guard(_review(False))),
    Route("POST", "/api/kb/links", "session", _guard(post_link)),
    Route("GET", "/api/kb/turned", "session", _guard(get_turned)),
    Route("GET", "/api/kb/batches", "session", _owner(list_batches)),
    Route("GET", "/api/kb/batches/{batch_id}", "session", _owner(review_batch)),
    Route("POST", "/api/kb/batches/{batch_id}/approve", "session", _owner(_decide(True))),
    Route("POST", "/api/kb/batches/{batch_id}/reject", "session", _owner(_decide(False))),
)
