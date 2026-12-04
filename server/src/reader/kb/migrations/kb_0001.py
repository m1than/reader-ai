"""SRV-KB migration: concept batches, concepts, aliases, requires edges and the per-owner version (FR-KB-8).

Revision ID: kb_0001
Revises: none (its own branch `kb`); depends on lessons_0001 (lessons; users through 0001_auth).
"""

from __future__ import annotations

from alembic import op

revision = "kb_0001"
down_revision: str | None = None
branch_labels = ("kb",)
depends_on = "lessons_0001"

_OWNER = "owner_id uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT"
_BATCH = "FOREIGN KEY (batch_id, owner_id) REFERENCES kb_batches (id, owner_id) ON DELETE RESTRICT"
_ID = "CHECK (char_length({0}) <= 64 AND {0} ~ '^con:[a-z0-9]+(-[a-z0-9]+)*$')"
_ITEMS = ("kb_concepts", "kb_aliases", "kb_edges")

# One statement per op.execute: asyncpg runs prepared statements, which hold a single command.
UPGRADE = (
    f"""CREATE TABLE kb_batches (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        {_OWNER},
        lesson_id uuid NULL,
        status text NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed', 'approved', 'rejected')),
        version integer NULL CHECK (version >= 1),
        created_at timestamptz NOT NULL DEFAULT now(),
        decided_at timestamptz NULL,
        UNIQUE (id, owner_id),
        CONSTRAINT kb_batches_version_iff_approved CHECK ((version IS NOT NULL) = (status = 'approved')),
        CONSTRAINT kb_batches_decided CHECK ((decided_at IS NOT NULL) = (status <> 'proposed')),
        CONSTRAINT kb_batches_lesson FOREIGN KEY (lesson_id, owner_id)
            REFERENCES lessons (id, owner_id) ON DELETE RESTRICT
    )""",
    "CREATE UNIQUE INDEX kb_batches_owner_version ON kb_batches (owner_id, version)"
    " WHERE version IS NOT NULL",
    f"""CREATE TABLE kb_concepts (
        batch_id uuid NOT NULL,
        {_OWNER},
        id text NOT NULL {_ID.format("id")},
        label text NOT NULL CHECK (char_length(label) BETWEEN 1 AND 200),
        PRIMARY KEY (batch_id, id),
        {_BATCH}
    )""",
    f"""CREATE TABLE kb_aliases (
        batch_id uuid NOT NULL,
        {_OWNER},
        alias text NOT NULL CHECK (char_length(alias) BETWEEN 1 AND 200),
        concept_id text NOT NULL {_ID.format("concept_id")},
        PRIMARY KEY (batch_id, alias),
        {_BATCH}
    )""",
    f"""CREATE TABLE kb_edges (
        batch_id uuid NOT NULL,
        {_OWNER},
        concept_id text NOT NULL {_ID.format("concept_id")},
        requires_id text NOT NULL {_ID.format("requires_id")},
        source text NULL CHECK (char_length(source) <= 500),
        PRIMARY KEY (batch_id, concept_id, requires_id),
        {_BATCH}
    )""",
    """CREATE TABLE kb_registries (
        owner_id uuid PRIMARY KEY REFERENCES users (id) ON DELETE RESTRICT,
        version integer NOT NULL CHECK (version >= 1)
    )""",
    """CREATE FUNCTION kb_items_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF TG_OP = 'INSERT' THEN
            -- FOR KEY SHARE waits for a deciding transaction's FOR UPDATE, then re-checks the status.
            PERFORM 1 FROM kb_batches WHERE id = NEW.batch_id AND status = 'proposed' FOR KEY SHARE;
            IF NOT FOUND THEN
                RAISE EXCEPTION '% rows join only a proposed batch', TG_TABLE_NAME;
            END IF;
            RETURN NEW;
        END IF;
        RAISE EXCEPTION '% rows are append-only', TG_TABLE_NAME;
    END
    $$""",
    """CREATE FUNCTION kb_batches_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF TG_OP = 'TRUNCATE' THEN
            RAISE EXCEPTION 'kb_batches is append-only';
        END IF;
        IF OLD.status <> 'proposed' THEN
            RAISE EXCEPTION 'a decided kb_batches row is immutable';
        END IF;
        IF TG_OP = 'UPDATE' AND NEW.status = 'proposed' THEN
            RAISE EXCEPTION 'a kb_batches update only decides the batch';
        END IF;
        IF TG_OP = 'DELETE' THEN
            RETURN OLD;
        END IF;
        RETURN NEW;
    END
    $$""",
    *(
        f"CREATE TRIGGER {t}_guard BEFORE INSERT OR UPDATE OR DELETE ON {t}"
        " FOR EACH ROW EXECUTE FUNCTION kb_items_guard()"
        for t in _ITEMS
    ),
    *(
        f"CREATE TRIGGER {t}_truncate BEFORE TRUNCATE ON {t} EXECUTE FUNCTION kb_items_guard()"
        for t in _ITEMS
    ),
    "CREATE TRIGGER kb_batches_guard BEFORE UPDATE OR DELETE ON kb_batches"
    " FOR EACH ROW EXECUTE FUNCTION kb_batches_guard()",
    "CREATE TRIGGER kb_batches_truncate BEFORE TRUNCATE ON kb_batches EXECUTE FUNCTION kb_batches_guard()",
)

DOWNGRADE = (
    "DROP TABLE kb_edges, kb_aliases, kb_concepts, kb_registries, kb_batches",
    "DROP FUNCTION kb_items_guard(), kb_batches_guard()",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
