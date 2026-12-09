"""SRV-PIPELINE FR-PIPELINE-34..35: the G1 sector proposal and the approved taxonomy of a course.

`sector_proposals`: at most one row per course in `drafting` or `proposed` (a partial unique index); the
terminal statuses are `approved`, `rejected`, `withdrawn` and `refused` (FR-PIPELINE-39). `course_sectors`:
one row per approved version, append-only (a trigger refuses UPDATE and DELETE; FR-PIPELINE-41).

Revision ID: pipeline_0007
Revises: pipeline_0006 (same branch `pipeline`).
"""

from __future__ import annotations

from alembic import op

revision = "pipeline_0007"
down_revision = "pipeline_0006"
branch_labels = None
depends_on = None

UPGRADE = (
    """CREATE TABLE sector_proposals (
        id uuid PRIMARY KEY,
        owner_id uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
        course_id uuid NOT NULL REFERENCES courses (id) ON DELETE RESTRICT,
        status text NOT NULL CHECK (status IN
            ('drafting', 'proposed', 'approved', 'rejected', 'withdrawn', 'refused')),
        sectors jsonb NULL,
        model text NULL,
        cost_usd numeric(12, 6) NULL,
        refused text NULL,
        outline_cut int NOT NULL DEFAULT 0,
        created_at timestamptz NOT NULL DEFAULT now(),
        decided_at timestamptz NULL
    )""",
    "CREATE UNIQUE INDEX sector_proposals_open ON sector_proposals (course_id)"
    " WHERE status IN ('drafting', 'proposed')",
    """CREATE TABLE course_sectors (
        owner_id uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
        course_id uuid NOT NULL REFERENCES courses (id) ON DELETE RESTRICT,
        version int NOT NULL CHECK (version >= 1),
        sectors jsonb NOT NULL,
        proposal_id uuid NOT NULL REFERENCES sector_proposals (id),
        approved_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (course_id, version)
    )""",
    """CREATE FUNCTION course_sectors_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN RAISE EXCEPTION 'course_sectors is append-only'; END $$""",
    "CREATE TRIGGER course_sectors_append_only BEFORE UPDATE OR DELETE ON course_sectors"
    " FOR EACH ROW EXECUTE FUNCTION course_sectors_append_only()",
)
DOWNGRADE = (
    "DROP TABLE course_sectors",
    "DROP FUNCTION course_sectors_append_only()",
    "DROP TABLE sector_proposals",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
