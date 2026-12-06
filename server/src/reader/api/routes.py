"""Core api routes: health and the signed-in user (SRV-AUTH FR-AUTH-9, FR-AUTH-10, FR-AUTH-50)."""

from __future__ import annotations

import asyncio
from typing import Final, Literal

from sqlalchemy import text
from starlette.responses import JSONResponse, Response

from reader.api.http import Ctx, Route, error
from reader.auth import store

# FR-AUTH-50: the bound on the one control read (structural, not measured).
HEALTH_KERNEL_TIMEOUT_S: Final = 3.0
_NO_STORE: Final = {"Cache-Control": "no-store"}


async def healthz(ctx: Ctx) -> Response:
    try:
        async with ctx.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:
        return error(503, "unhealthy")
    return JSONResponse({"status": "ok"})


async def _kernel(ctx: Ctx, handle: str) -> Literal["ok", "unavailable"]:
    """The caller's kernel: one `/control/state` read; no session, reset or per-user entry (FR-AUTH-50)."""
    from reader.kernels.routes import service_of

    svc = service_of(ctx.request.app)
    st = svc.users.get(handle)
    if st is not None and not st.usable:
        return "unavailable"
    try:
        state = await asyncio.wait_for(svc.state(handle), HEALTH_KERNEL_TIMEOUT_S)
    except Exception:
        return "unavailable"
    return "ok" if state.gateway == "up" else "unavailable"


async def health(ctx: Ctx) -> Response:
    try:
        async with ctx.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse({"status": "unhealthy"}, status_code=503, headers=_NO_STORE)
    user = await store.session_user(ctx.engine, ctx.session)
    if user is None:
        return JSONResponse({"status": "ok"}, headers=_NO_STORE)
    return JSONResponse({"status": "ok", "kernel": await _kernel(ctx, user.handle)}, headers=_NO_STORE)


async def me(ctx: Ctx) -> Response:
    user = ctx.user
    if user is None:
        return error(401, "unauthenticated")
    return JSONResponse(
        {
            "id": str(user.id),
            "handle": user.handle,
            "role": user.role,
            "display_name": user.display_name,
            "consent": {"evaluation": user.consent_evaluation, "tuning": user.consent_tuning},
        }
    )


ROUTES: tuple[Route, ...] = (
    Route("GET", "/api/healthz", "public", healthz),
    Route("GET", "/api/health", "public", health),
    Route("GET", "/api/me", "session", me),
)
