"""SRV-MCP personal access tokens: issue, list, revoke (FR-MCP-1) and verify, recheck (FR-MCP-2).

Only sha256(token) is stored; the token string is returned once by `issue` and never logged.
"""

from __future__ import annotations

import base64
import hashlib
import re
import secrets
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

PREFIX: Final = "rpat_"
SECRET_BYTES: Final = 32
LABEL_CHARS: Final = 64
TOKENS_PER_USER: Final = 20
ROWS_PER_USER: Final = 200
SCOPES: Final = ("kb:read", "kb:write")
SHAPE: Final = re.compile(r"rpat_[A-Za-z0-9_-]{43}")


class McpError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class TokenRow:
    id: uuid.UUID
    label: str
    scopes: tuple[str, ...]
    created_at: datetime
    revoked_at: datetime | None


@dataclass(frozen=True)
class Principal:
    token_id: uuid.UUID
    owner_id: uuid.UUID
    role: str
    scopes: tuple[str, ...]


def new_token() -> str:
    return PREFIX + base64.urlsafe_b64encode(secrets.token_bytes(SECRET_BYTES)).decode("ascii").rstrip("=")


def shape_ok(token: Any) -> bool:
    return isinstance(token, str) and SHAPE.fullmatch(token) is not None


def digest(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def label_ok(label: Any) -> bool:
    if not isinstance(label, str):
        return False
    trimmed = label.strip()
    return 0 < len(trimmed) <= LABEL_CHARS and all(
        unicodedata.category(c) not in ("Cc", "Cs", "Cn") for c in trimmed
    )


def scopes_ok(scopes: Any) -> bool:
    return (
        isinstance(scopes, list)
        and len(scopes) > 0
        and all(isinstance(s, str) and s in SCOPES for s in scopes)
        and len(set(scopes)) == len(scopes)
    )


def _lock_key(owner_id: uuid.UUID) -> int:
    raw = hashlib.sha256(b"reader.mcp.tokens\0" + str(owner_id).encode("ascii")).digest()
    return int.from_bytes(raw[:8], "big", signed=True)


def _row(r: Any) -> TokenRow:
    return TokenRow(r[0], str(r[1]), tuple(r[2]), r[3], r[4])


_COLUMNS = "id, label, scopes, created_at, revoked_at"


async def issue(conn: AsyncConnection, owner_id: uuid.UUID, label: Any, scopes: Any) -> tuple[TokenRow, str]:
    if not label_ok(label):
        raise McpError("token_label_invalid")
    if not scopes_ok(scopes):
        raise McpError("token_scopes_invalid")
    await conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _lock_key(owner_id)})
    active = (
        await conn.execute(
            text("SELECT count(*) FROM mcp_tokens WHERE owner_id = :o AND revoked_at IS NULL"),
            {"o": owner_id},
        )
    ).scalar_one()
    if int(active) >= TOKENS_PER_USER:
        raise McpError("token_limit")
    total = int(
        (
            await conn.execute(text("SELECT count(*) FROM mcp_tokens WHERE owner_id = :o"), {"o": owner_id})
        ).scalar_one()
    )
    if total >= ROWS_PER_USER:
        await conn.execute(
            text(
                "DELETE FROM mcp_tokens WHERE id IN (SELECT id FROM mcp_tokens"
                " WHERE owner_id = :o AND revoked_at IS NOT NULL ORDER BY created_at, id LIMIT :n)"
            ),
            {"o": owner_id, "n": total - ROWS_PER_USER + 1},
        )
    token = new_token()
    row = (
        await conn.execute(
            text(
                f"INSERT INTO mcp_tokens (owner_id, label, scopes, secret_sha256)"  # noqa: S608
                f" VALUES (:o, :l, :s, :h) RETURNING {_COLUMNS}"
            ),
            {"o": owner_id, "l": label.strip(), "s": sorted(scopes), "h": digest(token)},
        )
    ).one()
    return _row(row), token


async def tokens(conn: AsyncConnection, owner_id: uuid.UUID) -> list[TokenRow]:
    rows = await conn.execute(
        text(
            f"SELECT {_COLUMNS} FROM mcp_tokens WHERE owner_id = :o"  # noqa: S608
            " ORDER BY created_at DESC, id"
        ),
        {"o": owner_id},
    )
    return [_row(r) for r in rows]


async def revoke(conn: AsyncConnection, owner_id: uuid.UUID, token_id: uuid.UUID) -> TokenRow:
    await conn.execute(
        text(
            "UPDATE mcp_tokens SET revoked_at = clock_timestamp()"
            " WHERE id = :i AND owner_id = :o AND revoked_at IS NULL"
        ),
        {"i": token_id, "o": owner_id},
    )
    row = (
        await conn.execute(
            text(f"SELECT {_COLUMNS} FROM mcp_tokens WHERE id = :i AND owner_id = :o"),  # noqa: S608
            {"i": token_id, "o": owner_id},
        )
    ).first()
    if row is None:
        raise McpError("token_not_found")
    return _row(row)


_PRINCIPAL = (
    "SELECT t.id, t.owner_id, u.role, t.scopes FROM mcp_tokens t JOIN users u ON u.id = t.owner_id"
    " WHERE t.revoked_at IS NULL AND u.disabled_at IS NULL AND u.state = 'active' AND "
)


async def verify(conn: AsyncConnection, token: Any) -> Principal | None:
    if not shape_ok(token):
        return None
    return await verify_digest(conn, digest(token))


async def verify_digest(conn: AsyncConnection, token_digest: str) -> Principal | None:
    """The principal of the token whose sha256 is `token_digest`. Callers pass only a digest that this
    process took from the token itself at startup (FR-MCP-7); a digest from outside must never reach here."""
    row = (await conn.execute(text(_PRINCIPAL + "t.secret_sha256 = :h"), {"h": token_digest})).first()
    return None if row is None else Principal(row[0], row[1], str(row[2]), tuple(row[3]))


async def recheck(conn: AsyncConnection, token_id: uuid.UUID) -> Principal | None:
    row = (await conn.execute(text(_PRINCIPAL + "t.id = :i"), {"i": token_id})).first()
    return None if row is None else Principal(row[0], row[1], str(row[2]), tuple(row[3]))
