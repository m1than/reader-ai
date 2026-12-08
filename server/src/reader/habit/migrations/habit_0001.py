"""SRV-HABIT migration: the implementation intentions, the cue log and the first-action entries (FR-HABIT-1).

Revision ID: habit_0001
Revises: none (its own branch `habit`); depends on lessons_0001 (courses with UNIQUE (id, owner_id); users).
"""

from __future__ import annotations

from alembic import op

revision = "habit_0001"
down_revision: str | None = None
branch_labels = ("habit",)
depends_on = "lessons_0001"

UPGRADE = (
    """CREATE TABLE habit_intentions (
        owner_id uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
        course_id uuid NOT NULL,
        cue_time time NOT NULL CHECK (EXTRACT(second FROM cue_time) = 0),
        place text NOT NULL CHECK (char_length(place) BETWEEN 1 AND 120),
        stack text NULL CHECK (char_length(stack) BETWEEN 1 AND 120),
        obstacle text NULL CHECK (char_length(obstacle) BETWEEN 1 AND 500),
        if_then text NULL CHECK (char_length(if_then) BETWEEN 1 AND 500),
        started_on date NOT NULL,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY (owner_id, course_id),
        CONSTRAINT habit_intentions_course FOREIGN KEY (course_id, owner_id)
            REFERENCES courses (id, owner_id) ON DELETE RESTRICT
    )""",
    """CREATE TABLE habit_cues (
        owner_id uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
        course_id uuid NOT NULL,
        day date NOT NULL,
        kind text NOT NULL CHECK (kind IN ('daily_cue', 'missed_day')),
        plan text NOT NULL CHECK (plan IN ('normal', 'two_minute')),
        sent_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY (owner_id, course_id, day),
        CONSTRAINT habit_cues_intention FOREIGN KEY (owner_id, course_id)
            REFERENCES habit_intentions (owner_id, course_id) ON DELETE CASCADE
    )""",
    """CREATE TABLE habit_entries (
        owner_id uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
        id uuid NOT NULL,
        course_id uuid NOT NULL,
        session_id uuid NOT NULL,
        interactions integer NOT NULL CHECK (interactions BETWEEN 0 AND 1000),
        elapsed_ms integer NOT NULL CHECK (elapsed_ms BETWEEN 0 AND 3600000),
        recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY (owner_id, id),
        UNIQUE (owner_id, session_id),
        CONSTRAINT habit_entries_course FOREIGN KEY (course_id, owner_id)
            REFERENCES courses (id, owner_id) ON DELETE RESTRICT
    )""",
)
DOWNGRADE = ("DROP TABLE habit_cues", "DROP TABLE habit_entries", "DROP TABLE habit_intentions")


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
