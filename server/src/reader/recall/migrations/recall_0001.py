"""SRV-RECALL migration: recall_settings, the learner's retention per course (FR-RECALL-9).

Revision ID: recall_0001
Revises: none (its own branch `recall`); depends on lessons_0001 (courses with UNIQUE (id, owner_id); users).
"""

from __future__ import annotations

from alembic import op

revision = "recall_0001"
down_revision: str | None = None
branch_labels = ("recall",)
depends_on = "lessons_0001"

UPGRADE = (
    """CREATE TABLE recall_settings (
        owner_id uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
        course_id uuid NOT NULL,
        retention_percent integer NOT NULL CHECK (retention_percent BETWEEN 70 AND 97),
        updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY (owner_id, course_id),
        CONSTRAINT recall_settings_course FOREIGN KEY (course_id, owner_id)
            REFERENCES courses (id, owner_id) ON DELETE RESTRICT
    )""",
)
DOWNGRADE = ("DROP TABLE recall_settings",)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
