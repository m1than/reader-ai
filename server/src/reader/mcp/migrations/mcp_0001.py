"""SRV-MCP migration: personal access tokens (`mcp_tokens`, FR-MCP-1).

Revision ID: mcp_0001
Revises: none (its own branch `mcp`); depends on 0001_auth (users).
"""

from __future__ import annotations

from alembic import op

revision = "mcp_0001"
down_revision: str | None = None
branch_labels = ("mcp",)
depends_on = "0001_auth"

# One statement per op.execute: asyncpg runs prepared statements, which hold a single command.
UPGRADE = (
    """CREATE TABLE mcp_tokens (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        owner_id uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
        label text NOT NULL CHECK (char_length(label) BETWEEN 1 AND 64),
        scopes text[] NOT NULL CHECK (cardinality(scopes) BETWEEN 1 AND 2
            AND scopes <@ ARRAY['kb:read', 'kb:write']::text[]
            AND scopes IN (ARRAY['kb:read']::text[], ARRAY['kb:write']::text[],
                ARRAY['kb:read', 'kb:write']::text[])),
        secret_sha256 text NOT NULL UNIQUE CHECK (secret_sha256 ~ '^[0-9a-f]{64}$'),
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        revoked_at timestamptz NULL
    )""",
    "CREATE INDEX mcp_tokens_owner ON mcp_tokens (owner_id, created_at)",
    """CREATE FUNCTION mcp_tokens_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF OLD.revoked_at IS NULL AND NEW.revoked_at IS NOT NULL
           AND (NEW.id, NEW.owner_id, NEW.label, NEW.scopes, NEW.secret_sha256, NEW.created_at)
               IS NOT DISTINCT FROM
               (OLD.id, OLD.owner_id, OLD.label, OLD.scopes, OLD.secret_sha256, OLD.created_at)
        THEN
            RETURN NEW;
        END IF;
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'mcp_tokens: an update only revokes';
    END
    $$""",
    "CREATE TRIGGER mcp_tokens_guard BEFORE UPDATE ON mcp_tokens "
    "FOR EACH ROW EXECUTE FUNCTION mcp_tokens_guard()",
)

DOWNGRADE = ("DROP TABLE mcp_tokens", "DROP FUNCTION mcp_tokens_guard()")


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
