"""SRV-AUTH: drop the stage-1 `invitations` stub table (ADR-0045: no sharing, no invitations; FR-AUTH-13).

Revision ID: 0004_drop_invitations
Revises: 0003_manage
"""

from __future__ import annotations

from alembic import op

revision = "0004_drop_invitations"
down_revision = "0003_manage"
branch_labels = None
depends_on = None

UPGRADE = ("DROP TABLE invitations",)
# The stub as 0001_auth created it, empty: no route ever wrote it.
DOWNGRADE = (
    """CREATE TABLE invitations (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        owner_id uuid NOT NULL REFERENCES users (id),
        created_at timestamptz NOT NULL DEFAULT now()
    )""",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
