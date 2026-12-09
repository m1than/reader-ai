"""SRV-LEARNER migration learner_0002 (diagram_revision FR-LEARNER-2): the diagram kinds, the graph answer
type, the diagram columns (FR-LEARNER-25, -26), their CHECKs and the unique tuple of the two diagram kinds.

Revision ID: learner_0002
Revises: learner_0001 (the same branch; depends on nothing new).
"""

from __future__ import annotations

from alembic import op

revision = "learner_0002"
down_revision = "learner_0001"
branch_labels = None
depends_on = None

_OLD_KINDS = (
    "'answer', 'recall_rating', 'lab_run', 'dispute', 'decline', 'session_start', 'session_end', 'serve'"
)
_NEW_KINDS = "'diagram_shown', 'diagram_drawn'"
_DIAGRAM = f"kind IN ({_NEW_KINDS})"

# One statement per op.execute: asyncpg runs prepared statements, which hold a single command.
UPGRADE = (
    "ALTER TABLE learner_events DROP CONSTRAINT learner_events_kind_check",
    f"ALTER TABLE learner_events ADD CONSTRAINT learner_events_kind_check"
    f" CHECK (kind IN ({_OLD_KINDS}, {_NEW_KINDS}))",
    "ALTER TABLE learner_events DROP CONSTRAINT learner_events_answer_type_check",
    "ALTER TABLE learner_events ADD CONSTRAINT learner_events_answer_type_check"
    " CHECK (answer_type IN ('choice', 'number', 'exact', 'self', 'graph'))",
    """ALTER TABLE learner_events
        ADD COLUMN diagram_id text NULL CHECK (char_length(diagram_id) BETWEEN 1 AND 64),
        ADD COLUMN diagram_role text NULL CHECK (diagram_role IN ('worked', 'completion', 'draw', 'none')),
        ADD COLUMN diagram_roles jsonb NULL
            CHECK (diagram_roles IS NULL OR jsonb_typeof(diagram_roles) = 'object'),
        ADD COLUMN rules_version integer NULL,
        ADD COLUMN registry_version integer NULL""",
    f"""ALTER TABLE learner_events ADD CONSTRAINT learner_events_diagram_required
        CHECK ({_DIAGRAM} = false OR (diagram_id IS NOT NULL AND diagram_role IS NOT NULL
            AND rules_version IS NOT NULL AND registry_version IS NOT NULL))""",
    f"""ALTER TABLE learner_events ADD CONSTRAINT learner_events_diagram_only
        CHECK ({_DIAGRAM} OR (diagram_id IS NULL AND diagram_role IS NULL))""",
    f"""ALTER TABLE learner_events ADD CONSTRAINT learner_events_diagram_cell_kind
        CHECK ({_DIAGRAM} = false OR cell_kind IS NULL)""",
    "ALTER TABLE learner_events ADD CONSTRAINT learner_events_roles_only"
    " CHECK (diagram_roles IS NULL OR kind = 'session_start')",
    f"""ALTER TABLE learner_events ADD CONSTRAINT learner_events_versions_only
        CHECK ((rules_version IS NULL AND registry_version IS NULL)
            OR kind = 'session_start' OR {_DIAGRAM})""",
    "CREATE UNIQUE INDEX learner_events_diagram_once"
    " ON learner_events (owner_id, session_id, diagram_id, kind)"
    f" WHERE {_DIAGRAM}",
)

# Refused while a diagram row or any graph answer type exists: the old CHECKs would refuse them
# (FR-LEARNER-2). Its message is the one the tests match.
DOWNGRADE = (
    """DO $$
    BEGIN
        IF EXISTS (SELECT 1 FROM learner_events WHERE kind IN ('diagram_shown', 'diagram_drawn')
                OR answer_type = 'graph') THEN
            RAISE EXCEPTION 'learner_0002 downgrade refused: diagram or graph rows exist';
        END IF;
    END
    $$""",
    "DROP INDEX learner_events_diagram_once",
    "ALTER TABLE learner_events DROP CONSTRAINT learner_events_versions_only",
    "ALTER TABLE learner_events DROP CONSTRAINT learner_events_roles_only",
    "ALTER TABLE learner_events DROP CONSTRAINT learner_events_diagram_cell_kind",
    "ALTER TABLE learner_events DROP CONSTRAINT learner_events_diagram_only",
    "ALTER TABLE learner_events DROP CONSTRAINT learner_events_diagram_required",
    """ALTER TABLE learner_events
        DROP COLUMN registry_version,
        DROP COLUMN rules_version,
        DROP COLUMN diagram_roles,
        DROP COLUMN diagram_role,
        DROP COLUMN diagram_id""",
    "ALTER TABLE learner_events DROP CONSTRAINT learner_events_answer_type_check",
    "ALTER TABLE learner_events ADD CONSTRAINT learner_events_answer_type_check"
    " CHECK (answer_type IN ('choice', 'number', 'exact', 'self'))",
    "ALTER TABLE learner_events DROP CONSTRAINT learner_events_kind_check",
    f"ALTER TABLE learner_events ADD CONSTRAINT learner_events_kind_check CHECK (kind IN ({_OLD_KINDS}))",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
