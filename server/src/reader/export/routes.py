"""`GET /api/export` as data for SRV-AUTH's ROUTERS (SRV-EXPORT FR-EXPORT-1, FR-EXPORT-14): the signed-in
user's archive, streamed. No role, plan, quota or consent check, and no write (INV-EXPORT-3)."""

from __future__ import annotations

import contextlib
import logging
import re
import uuid
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Final

from starlette.responses import Response, StreamingResponse

from reader import blobs
from reader.api.http import Ctx, Route, error

from . import archive

log = logging.getLogger(__name__)
_HANDLE: Final = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")


def _blobs_root(ctx: Ctx) -> Path:
    root: Path = getattr(ctx.request.app.state, "blobs_root", blobs.DEFAULT_ROOT)
    return root


async def body(snap: archive.Snapshot, blobs_root: Path, owner_id: uuid.UUID) -> AsyncGenerator[bytes]:
    """The response body: the archive's chunks, with FR-EXPORT-14's one line at the end."""
    sent, code = 0, "aborted"
    try:
        async with contextlib.aclosing(archive.stream(snap, blobs_root)) as chunks:
            async for chunk in chunks:
                sent += len(chunk)
                yield chunk
        code = ""
    except archive.ExportFailed as failed:
        code = failed.code
        raise
    except Exception:
        code = "internal"
        raise archive.ExportFailed("internal") from None  # the server's own log line carries no detail
    finally:
        if code:
            log.warning("export failed owner=%s code=%s", owner_id, code)
    log.info("export done owner=%s files=%d bytes=%d", owner_id, len(snap.members) + 1, sent)


async def export(ctx: Ctx) -> Response:
    user = ctx.signed_in
    root = _blobs_root(ctx)
    try:
        snap = await archive.snapshot(ctx.engine, root, user.id)
    except archive.ExportFailed as failed:
        log.warning("export failed owner=%s code=%s", user.id, failed.code)
        return error(500, failed.code)
    handle = user.handle if _HANDLE.fullmatch(user.handle) else "user"
    name = f"reader-export-{handle}-{snap.exported_at.date().isoformat()}.zip"
    headers = {"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"}
    return StreamingResponse(body(snap, root, user.id), media_type="application/zip", headers=headers)


ROUTES: Final = (Route("GET", "/api/export", "session", export),)
