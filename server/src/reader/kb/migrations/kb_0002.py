"""SRV-KB migration: the `withdrawn` status and at most one proposed batch per lesson (FR-KB-10, INV-KB-5).

Revision ID: kb_0002
Revises: kb_0001
"""

from __future__ import annotations

from alembic import op

revision = "kb_0002"
down_revision: str | None = "kb_0001"
branch_labels = None
depends_on = None

_CHECK = "ALTER TABLE kb_batches ADD CONSTRAINT kb_batches_status_check CHECK (status IN ({0}))"
_DROP_CHECK = "ALTER TABLE kb_batches DROP CONSTRAINT kb_batches_status_check"

# One statement per op.execute: asyncpg runs prepared statements, which hold a single command.
UPGRADE = (
    _DROP_CHECK,
    _CHECK.format("'proposed', 'approved', 'rejected', 'withdrawn'"),
    "CREATE UNIQUE INDEX kb_batches_one_proposed ON kb_batches (owner_id, lesson_id)"
    " WHERE status = 'proposed' AND lesson_id IS NOT NULL",
)

DOWNGRADE = (
    "DROP INDEX kb_batches_one_proposed",
    _DROP_CHECK,
    _CHECK.format("'proposed', 'approved', 'rejected'"),  # refused while a withdrawn row exists
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
