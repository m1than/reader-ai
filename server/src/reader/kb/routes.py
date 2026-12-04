"""The owner's G2 routes over the concept registry (SRV-KB FR-KB-12), as data for SRV-AUTH's ROUTERS."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from starlette.responses import JSONResponse, Response

from reader.api.http import Ctx, Route, error
from reader.kb import store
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


ROUTES: tuple[Route, ...] = (
    Route("GET", "/api/kb/batches", "session", _owner(list_batches)),
    Route("GET", "/api/kb/batches/{batch_id}", "session", _owner(review_batch)),
    Route("POST", "/api/kb/batches/{batch_id}/approve", "session", _owner(_decide(True))),
    Route("POST", "/api/kb/batches/{batch_id}/reject", "session", _owner(_decide(False))),
)
