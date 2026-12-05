"""SRV-LEARNER migration: learner_events, diagnoses, learner_routes and append-only triggers (FR-LEARNER-2).

Revision ID: learner_0001
Revises: none (its own branch `learner`); depends on lessons_0001 (courses, lessons, lesson_revisions; users).
"""

from __future__ import annotations

from alembic import op

revision = "learner_0001"
down_revision: str | None = None
branch_labels = ("learner",)
depends_on = "lessons_0001"

_OWNER = "owner_id uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT"
_HEX64 = "CHECK ({0} ~ '^[0-9a-f]{{64}}$')"
_TABLES = ("learner_events", "diagnoses", "learner_routes")

# One statement per op.execute: asyncpg runs prepared statements, which hold a single command.
UPGRADE = (
    f"""CREATE TABLE learner_events (
        seq bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
        id uuid NOT NULL,
        {_OWNER},
        recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        kind text NOT NULL CHECK (kind IN ('answer', 'recall_rating', 'lab_run', 'dispute', 'decline',
            'session_start', 'session_end', 'serve')),
        session_id uuid NOT NULL,
        course_id uuid NOT NULL REFERENCES courses (id) ON DELETE RESTRICT,
        lesson_id uuid NOT NULL REFERENCES lessons (id) ON DELETE RESTRICT,
        revision_sha256 text NOT NULL,
        session_kind text NULL CHECK (session_kind IN ('lesson', 'review')),
        serve_id uuid NULL,
        cell_id text NULL,
        item_id text NULL,
        cell_kind text NULL,
        answer_type text NULL CHECK (answer_type IN ('choice', 'number', 'exact', 'self')),
        concepts text[] NOT NULL DEFAULT '{{}}',
        outcome text NULL CHECK (outcome IN ('correct', 'wrong', 'skipped')),
        attempt integer NULL CHECK (attempt >= 1),
        served_as text NULL CHECK (served_as IN ('in_lesson', 'recheck', 'review', 'dispute')),
        statement_id text NULL,
        route_id text NULL,
        detail jsonb NOT NULL DEFAULT '{{}}',
        PRIMARY KEY (owner_id, id),
        CONSTRAINT learner_events_revision FOREIGN KEY (lesson_id, revision_sha256)
            REFERENCES lesson_revisions (lesson_id, sha256) ON DELETE RESTRICT,
        CONSTRAINT learner_events_session_kind CHECK ((session_kind IS NOT NULL) = (kind = 'session_start')),
        CONSTRAINT learner_events_served_as
            CHECK (served_as IS NULL OR kind IN ('serve', 'answer', 'recall_rating'))
    )""",
    "CREATE UNIQUE INDEX learner_events_one_start ON learner_events (owner_id, session_id)"
    " WHERE kind = 'session_start'",
    "CREATE UNIQUE INDEX learner_events_one_end ON learner_events (owner_id, session_id)"
    " WHERE kind = 'session_end'",
    "CREATE INDEX learner_events_session ON learner_events (owner_id, session_id, seq)",
    f"""CREATE TABLE diagnoses (
        {_OWNER},
        id text NOT NULL {_HEX64.format("id")},
        session_id uuid NOT NULL,
        course_id uuid NOT NULL REFERENCES courses (id) ON DELETE RESTRICT,
        rule text NOT NULL
            CHECK (rule IN ('gap.error_run', 'gap.attempts', 'mastered.streak', 'mastered.revoked')),
        concept text NOT NULL,
        events uuid[] NOT NULL CHECK (cardinality(events) >= 1),
        rules_version integer NOT NULL,
        registry_version integer NOT NULL,
        route_action text NULL CHECK (route_action IN ('review')),
        language text NOT NULL CHECK (language IN ('ru', 'en')),
        text text NOT NULL CHECK (char_length(text) BETWEEN 1 AND 1000),
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY (owner_id, id)
    )""",
    f"""CREATE TABLE learner_routes (
        {_OWNER},
        id text NOT NULL {_HEX64.format("id")},
        statement_id text NOT NULL,
        action text NOT NULL CHECK (action IN ('review', 'recall')),
        course_id uuid NOT NULL REFERENCES courses (id) ON DELETE RESTRICT,
        concepts text[] NOT NULL,
        items jsonb NOT NULL,
        minutes integer NULL,
        optional boolean NOT NULL DEFAULT false,
        rules_version integer NOT NULL,
        offered_from date NOT NULL,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY (owner_id, id),
        CONSTRAINT learner_routes_statement FOREIGN KEY (owner_id, statement_id)
            REFERENCES diagnoses (owner_id, id) ON DELETE CASCADE
    )""",
    """CREATE FUNCTION learner_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF TG_OP = 'DELETE' AND current_setting('reader.learner_delete', true) = 'on' THEN
            RETURN OLD;
        END IF;
        RAISE EXCEPTION '% rows are append-only', TG_TABLE_NAME;
    END
    $$""",
    *(
        f"CREATE TRIGGER {t}_append_only BEFORE UPDATE OR DELETE ON {t}"
        " FOR EACH ROW EXECUTE FUNCTION learner_append_only()"
        for t in _TABLES
    ),
    *(
        f"CREATE TRIGGER {t}_truncate BEFORE TRUNCATE ON {t} EXECUTE FUNCTION learner_append_only()"
        for t in _TABLES
    ),
)

DOWNGRADE = (
    "DROP TABLE learner_routes, diagnoses, learner_events",
    "DROP FUNCTION learner_append_only()",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
