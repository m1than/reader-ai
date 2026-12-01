"""SRV-INGEST FR-INGEST-47 and FR-INGEST-36-prefixes (kl_prefixes_revision): the context-prefix tables.

Revision ID: ingest_0005_prefixes (branch `ingest`), down_revision ingest_0004_packs. Retires the overlay kind
`summaries` (FR-INGEST-48 retired; refused when a row of it exists), adds `span_prefixes` (one row per span of
a prefixes overlay; text null = two failed calls) under the shared overlay-row guard, and `prefix_builds` (a
build's next batch, resume counter and stop reason; ids and numbers only).
"""

from __future__ import annotations

from typing import Any

from alembic import op
from sqlalchemy import text

revision = "ingest_0005_prefixes"
down_revision: str | None = "ingest_0004_packs"
branch_labels = None
depends_on = None

_OWNER = "owner_id uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT"
_OVERLAY_FK = (
    "FOREIGN KEY (owner_id, overlay_id) REFERENCES overlays (owner_id, overlay_id) ON DELETE RESTRICT"
)
STOPS = ("budget", "failures", "cache_miss", "transient", "superseded", "not_configured")

UPGRADE = (
    "ALTER TABLE overlays DROP CONSTRAINT overlays_kind_check",
    "ALTER TABLE overlays ADD CONSTRAINT overlays_kind_check"
    " CHECK (kind IN ('profile', 'tags', 'vectors', 'prefixes'))",
    f"""CREATE TABLE span_prefixes (
        {_OWNER},
        overlay_id text NOT NULL,
        pack_id text NOT NULL,
        locator text NOT NULL,
        text text NULL,
        unit_no integer NOT NULL CHECK (unit_no >= 0),
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (owner_id, overlay_id, locator),
        {_OVERLAY_FK}
    )""",
    "CREATE TRIGGER span_prefixes_guard BEFORE INSERT OR UPDATE OR DELETE ON span_prefixes"
    " FOR EACH ROW EXECUTE FUNCTION ingest_overlay_rows_guard()",
    f"""CREATE TABLE prefix_builds (
        {_OWNER},
        overlay_id text NOT NULL,
        next_batch integer NOT NULL CHECK (next_batch >= 0),
        resume integer NOT NULL CHECK (resume >= 0),
        stopped text NULL CHECK (stopped IN ({", ".join(f"'{s}'" for s in STOPS)})),
        updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (owner_id, overlay_id),
        {_OVERLAY_FK}
    )""",
)

DOWNGRADE = (
    "DROP TABLE prefix_builds, span_prefixes",
    "ALTER TABLE overlays DROP CONSTRAINT overlays_kind_check",
    "ALTER TABLE overlays ADD CONSTRAINT overlays_kind_check"
    " CHECK (kind IN ('profile', 'tags', 'vectors', 'prefixes', 'summaries'))",
)


def refuse_summaries(bind: Any) -> None:
    """No `summaries` overlay was ever built (FR-INGEST-48 retired); refuse rather than drop one."""
    if bind.execute(text("SELECT count(*) FROM overlays WHERE kind = 'summaries'")).scalar():
        raise RuntimeError("ingest_0005_prefixes refused: a summaries overlay exists")


def upgrade() -> None:
    refuse_summaries(op.get_bind())
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
