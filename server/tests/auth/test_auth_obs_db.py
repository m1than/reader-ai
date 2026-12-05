"""SRV-AUTH [db]: the sign-out log line (FR-AUTH-49): one INFO record on `reader.auth`, the user id with a
valid session and `-` without one, and nothing from the request (no cookie, no session hash, no handle).

@trace FR-AUTH-49
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from auth_helpers import client, owner_with_passkey, ready_engine, scalar, settings_for
from conftest import Pg

pytestmark = pytest.mark.anyio
SESSION = "__Host-reader_session"


def _signouts(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [
        r for r in caplog.records if r.name == "reader.auth" and r.getMessage().startswith("auth signout")
    ]


async def test_signout_logs_the_user_id_or_a_dash(
    pg: Pg, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    from reader.auth.store import digest

    caplog.set_level(logging.DEBUG)
    settings = settings_for(tmp_path)
    engine = await ready_engine(pg, settings)
    try:
        async with client(settings, engine) as c:
            assert (await c.post("/api/auth/signout")).status_code == 204
            (anonymous,) = _signouts(caplog)
            assert (anonymous.levelno, anonymous.getMessage()) == (logging.INFO, "auth signout -")
            await owner_with_passkey(c, engine, settings)
            cookie = c.cookies.get(SESSION)
            assert cookie
            sql = "SELECT owner_id FROM sessions WHERE id_sha256 = :h"
            user = await scalar(engine, sql, h=digest(cookie))
            handle = await scalar(engine, "SELECT handle FROM users WHERE id = :u", u=user)
            caplog.clear()
            assert (await c.post("/api/auth/signout")).status_code == 204
        (record,) = _signouts(caplog)
        assert (record.levelno, record.getMessage()) == (logging.INFO, f"auth signout {user}")
        hashed = digest(cookie).hex()
        for value in (cookie, hashed, handle):
            assert value not in record.getMessage()
        for captured in caplog.records:
            assert cookie not in captured.getMessage()
            assert hashed not in captured.getMessage()
    finally:
        await engine.dispose()
