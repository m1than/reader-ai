"""SRV-MCP tokens in the database: issue, list, revoke, limits and pruning, verification and recheck,
the migration's trigger, and the account delete (paired SRV-AUTH FR-AUTH-40/-43). [db]

@trace FR-MCP-1 FR-MCP-2 INV-MCP-4
"""

from __future__ import annotations

import secrets
import uuid
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp_support import need
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from kb.conftest import Pg
from kb.test_routes_db import make_world

pytestmark = pytest.mark.anyio


async def _issue(engine: Any, owner: uuid.UUID, scopes: list[str] | None = None) -> tuple[Any, str]:
    t = need("reader.mcp.tokens")
    async with engine.begin() as conn:
        row, secret = await t.issue(conn, owner, "label", scopes or ["kb:read"])
    return row, secret


async def test_issue_list_revoke_verify(pg: Pg, tmp_path: Path) -> None:
    t = need("reader.mcp.tokens")
    w = await make_world(pg, tmp_path)
    ivan, anna = w.users["ivan"], w.users["anna"]
    row, secret = await _issue(w.engine, ivan, ["kb:write", "kb:read"])
    assert row.scopes == ("kb:read", "kb:write")
    assert row.revoked_at is None
    async with w.engine.connect() as conn:
        stored = (await conn.execute(text("SELECT * FROM mcp_tokens"))).mappings().all()
        assert len(stored) == 1
        assert secret not in str(dict(stored[0]))
        assert stored[0]["secret_sha256"] == t.digest(secret)
        p = await t.verify(conn, secret)
        assert (p.token_id, p.owner_id, p.role, p.scopes) == (
            row.id,
            ivan,
            "owner",
            ("kb:read", "kb:write"),
        )
        assert await t.recheck(conn, row.id) == p
        listed = await t.tokens(conn, ivan)
        assert [x.id for x in listed] == [row.id]
        assert not hasattr(listed[0], "secret_sha256")
        assert await t.tokens(conn, anna) == []
        for bad in ("", secret[:-1], secret + "x", "rpat_" + "A" * 43, secret.upper()):
            assert await t.verify(conn, bad) is None
    store_error = t.McpError
    with pytest.raises(store_error) as e:
        async with w.engine.begin() as conn:
            await t.revoke(conn, anna, row.id)
    assert e.value.code == "token_not_found"
    async with w.engine.begin() as conn:
        first = await t.revoke(conn, ivan, row.id)
        again = await t.revoke(conn, ivan, row.id)
    assert first.revoked_at is not None
    assert again == first
    async with w.engine.connect() as conn:
        assert await t.verify(conn, secret) is None
        assert await t.recheck(conn, row.id) is None
    for label, scopes, code in [
        ("", ["kb:read"], "token_label_invalid"),
        ("x", [], "token_scopes_invalid"),
        ("x", ["kb:root"], "token_scopes_invalid"),
    ]:
        with pytest.raises(store_error) as e:
            async with w.engine.begin() as conn:
                await t.issue(conn, ivan, label, scopes)
        assert e.value.code == code
    await w.engine.dispose()


async def test_user_state_and_disable_stop_tokens(pg: Pg, tmp_path: Path) -> None:
    t = need("reader.mcp.tokens")
    w = await make_world(pg, tmp_path)
    anna = w.users["anna"]
    row, secret = await _issue(w.engine, anna)
    async with w.engine.begin() as conn:
        await conn.execute(text("UPDATE users SET disabled_at = now() WHERE id = :u"), {"u": anna})
    async with w.engine.connect() as conn:
        assert await t.verify(conn, secret) is None
        assert await t.recheck(conn, row.id) is None
    async with w.engine.begin() as conn:
        await conn.execute(
            text("UPDATE users SET disabled_at = NULL, state = 'pending' WHERE id = :u"), {"u": anna}
        )
    async with w.engine.connect() as conn:
        assert await t.verify(conn, secret) is None
        assert await t.recheck(conn, row.id) is None
    await w.engine.dispose()


async def test_limits_pruning_and_concurrency(pg: Pg, tmp_path: Path) -> None:
    t = need("reader.mcp.tokens")
    w = await make_world(pg, tmp_path)
    ivan = w.users["ivan"]
    codes: list[str] = []

    async def one() -> None:
        try:
            await _issue(w.engine, ivan)
            codes.append("ok")
        except t.McpError as e:
            codes.append(e.code)

    async with anyio.create_task_group() as tg:
        for _ in range(50):
            tg.start_soon(one)
    assert codes.count("ok") == 20
    assert codes.count("token_limit") == 30
    async with w.engine.begin() as conn:  # revoke all, then fill to the row bound and beyond
        for row in await t.tokens(conn, ivan):
            await t.revoke(conn, ivan, row.id)
    for _ in range(9):
        async with w.engine.begin() as conn:
            for row in await t.tokens(conn, ivan):
                if row.revoked_at is None:
                    await t.revoke(conn, ivan, row.id)
        for _ in range(20):
            await _issue(w.engine, ivan)
    async with w.engine.connect() as conn:
        count = (
            await conn.execute(text("SELECT count(*) FROM mcp_tokens WHERE owner_id = :o"), {"o": ivan})
        ).scalar()
    assert count == 200
    async with w.engine.begin() as conn:
        for row in await t.tokens(conn, ivan):
            if row.revoked_at is None:
                await t.revoke(conn, ivan, row.id)
    await _issue(w.engine, ivan)
    async with w.engine.connect() as conn:
        count = (
            await conn.execute(text("SELECT count(*) FROM mcp_tokens WHERE owner_id = :o"), {"o": ivan})
        ).scalar()
    assert count == 200  # the oldest revoked row was pruned
    await w.engine.dispose()


async def test_trigger_and_account_delete(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    anna = w.users["anna"]
    row, _ = await _issue(w.engine, anna)
    for sql in (
        "UPDATE mcp_tokens SET label = 'x'",
        "UPDATE mcp_tokens SET scopes = ARRAY['kb:write']",
        "UPDATE mcp_tokens SET secret_sha256 = repeat('0', 64)",
    ):
        with pytest.raises(DBAPIError):
            async with w.engine.begin() as conn:
                await conn.execute(text(sql))
    from reader.auth.manage import OWN_TABLES, owns_data

    assert "mcp_tokens" in OWN_TABLES
    async with w.engine.connect() as conn:
        # her course and lesson; the token is a credential, listed in OWN_TABLES
        assert await owns_data(conn, anna)
    from reader.auth.manage import _DELETE_ACCOUNT

    assert any("mcp_tokens" in str(s) for s in _DELETE_ACCOUNT)
    assert row.id
    await w.engine.dispose()


async def test_a_token_alone_is_not_user_data(pg: Pg, tmp_path: Path) -> None:
    """A fresh account holding only a PAT owns no data (owns_data is false) and its deletion succeeds."""
    from reader.auth.manage import _DELETE_ACCOUNT, owns_data

    w = await make_world(pg, tmp_path)
    async with w.engine.begin() as conn:
        fresh = (
            await conn.execute(
                text(
                    "INSERT INTO users (handle, role, webauthn_user_id, display_name, consent_evaluation,"
                    " handle_skeleton) VALUES ('lone', 'learner', :w, 'lone', false, 'lone') RETURNING id"
                ),
                {"w": secrets.token_bytes(64)},
            )
        ).scalar_one()
    await _issue(w.engine, fresh)
    async with w.engine.connect() as conn:
        assert await owns_data(conn, fresh) is False
    async with w.engine.begin() as conn, conn.begin_nested():
        for statement in _DELETE_ACCOUNT:
            await conn.execute(statement, {"u": fresh, "h": "lone"})
    async with w.engine.connect() as conn:
        gone = (await conn.execute(text("SELECT count(*) FROM users WHERE id = :u"), {"u": fresh})).scalar()
    assert gone == 0
    await w.engine.dispose()
