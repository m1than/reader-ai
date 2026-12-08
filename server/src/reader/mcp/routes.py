"""SRV-MCP FR-MCP-3: the token routes, declared as data for SRV-AUTH's ROUTERS (own tokens only)."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from starlette.responses import JSONResponse, Response

from reader.api.http import Ctx, Route, error
from reader.mcp import tokens

log = logging.getLogger("reader.mcp")
STATUS = {"token_label_invalid": 400, "token_scopes_invalid": 400, "token_limit": 409, "token_not_found": 404}


def _guard(handler: Callable[[Ctx], Awaitable[Response]]) -> Callable[[Ctx], Awaitable[Response]]:
    async def guarded(ctx: Ctx) -> Response:
        try:
            return await handler(ctx)
        except tokens.McpError as refused:
            return error(STATUS[refused.code], refused.code)

    return guarded


def _json(row: tokens.TokenRow) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "label": row.label,
        "scopes": list(row.scopes),
        "created_at": row.created_at.isoformat(),
        "revoked_at": None if row.revoked_at is None else row.revoked_at.isoformat(),
    }


async def issue(ctx: Ctx) -> Response:
    body = await ctx.json()
    if not isinstance(body, dict) or set(body) != {"label", "scopes"}:
        raise tokens.McpError("token_label_invalid")
    async with ctx.engine.begin() as conn:
        row, token = await tokens.issue(conn, ctx.signed_in.id, body["label"], body["scopes"])
    log.info("mcp.token.issue id=%s scopes=%s", row.id, ",".join(row.scopes))
    out = _json(row)
    out.pop("revoked_at")
    out["token"] = token
    return JSONResponse(out, status_code=201, headers={"Cache-Control": "no-store"})


async def listing(ctx: Ctx) -> Response:
    async with ctx.engine.connect() as conn:
        rows = await tokens.tokens(conn, ctx.signed_in.id)
    return JSONResponse({"tokens": [_json(r) for r in rows]})


async def revoke(ctx: Ctx) -> Response:
    raw = str(ctx.request.path_params["token_id"])
    try:
        tid = uuid.UUID(raw)
    except ValueError:
        raise tokens.McpError("token_not_found") from None
    if str(tid) != raw:
        raise tokens.McpError("token_not_found")
    async with ctx.engine.begin() as conn:
        row = await tokens.revoke(conn, ctx.signed_in.id, tid)
    log.info("mcp.token.revoke id=%s", row.id)
    return JSONResponse(_json(row))


ROUTES: tuple[Route, ...] = (
    Route("POST", "/api/mcp/tokens", "recent_session", _guard(issue)),
    Route("GET", "/api/mcp/tokens", "session", _guard(listing)),
    Route("POST", "/api/mcp/tokens/{token_id}/revoke", "session", _guard(revoke)),
)
