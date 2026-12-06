"""SRV-GOAL migration: learner_goals, goal_intakes, goal_turns, goal_calls, goal_reasks and the append-only
triggers (FR-GOAL-2).

Revision ID: goal_0001
Revises: none (its own branch `goal`); depends on the heads of the `lessons` (courses, lessons) and `plan`
(study_plans) branches.
"""

from __future__ import annotations

from alembic import op

revision = "goal_0001"
down_revision: str | None = None
branch_labels = ("goal",)
depends_on = ("lessons_0003", "plan_0001")

_OWNER = "owner_id uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT"
_TEXT = "text NULL CHECK (char_length({0}) <= 500)"
_PHRASING = (
    "outcome", "why", "evidence", "experience", "obstacle", "if_then", "statement", "statement_draft",
)
_GOAL_KIND = "'apply_at_work', 'own_project', 'exam', 'career_change', 'teach_others', 'curiosity', 'other'"
_SELF_LEVEL = "'new', 'some', 'practiced'"

# One statement per op.execute: asyncpg runs prepared statements, which hold a single command.
UPGRADE = (
    f"""CREATE TABLE learner_goals (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        {_OWNER},
        course_id uuid NULL,
        material_id text NULL CHECK (char_length(material_id) BETWEEN 1 AND 200),
        version integer NULL CHECK (version >= 1),
        supersedes integer NULL,
        state text NOT NULL CHECK (state IN ('draft', 'approved', 'withdrawn')),
        source text NOT NULL CHECK (source IN ('intake', 'edit', 'recheck')),
        goal_kind text NULL CHECK (goal_kind IN ({_GOAL_KIND})),
        self_level text NULL CHECK (self_level IN ({_SELF_LEVEL})),
        focus_lessons uuid[] NOT NULL DEFAULT '{{}}' CHECK (cardinality(focus_lessons) <= 5),
        skip_lessons uuid[] NOT NULL DEFAULT '{{}}' CHECK (cardinality(skip_lessons) <= 500),
        consent_intake boolean NOT NULL DEFAULT false,
        consent_tutor boolean NOT NULL DEFAULT false,
        consent_compile boolean NOT NULL DEFAULT false,
        {", ".join(f"{c} {_TEXT.format(c)}" for c in _PHRASING)},
        statement_draft_source text NULL CHECK (statement_draft_source IN ('model', 'template')),
        use_contexts jsonb NOT NULL DEFAULT '[]'
            CHECK (jsonb_typeof(use_contexts) = 'array' AND jsonb_array_length(use_contexts) <= 3),
        created_at timestamptz NOT NULL DEFAULT now(),
        approved_at timestamptz NULL,
        CONSTRAINT learner_goals_course FOREIGN KEY (course_id, owner_id)
            REFERENCES courses (id, owner_id) ON DELETE RESTRICT,
        CONSTRAINT learner_goals_key CHECK (course_id IS NOT NULL OR material_id IS NOT NULL),
        CONSTRAINT learner_goals_version CHECK ((version IS NULL) = (state = 'draft')),
        CONSTRAINT learner_goals_attached CHECK (state = 'draft' OR course_id IS NOT NULL),
        CONSTRAINT learner_goals_approved CHECK (
            state <> 'approved'
            OR (approved_at IS NOT NULL AND statement IS NOT NULL AND btrim(statement) <> '')
        ),
        CONSTRAINT learner_goals_numbering UNIQUE (owner_id, course_id, version)
    )""",
    "CREATE UNIQUE INDEX learner_goals_course_draft ON learner_goals (owner_id, course_id)"
    " WHERE state = 'draft' AND course_id IS NOT NULL",
    "CREATE UNIQUE INDEX learner_goals_material_draft ON learner_goals (owner_id, material_id)"
    " WHERE state = 'draft' AND course_id IS NULL",
    f"""CREATE TABLE goal_intakes (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        {_OWNER},
        goal_id uuid NOT NULL UNIQUE REFERENCES learner_goals (id) ON DELETE CASCADE,
        language text NOT NULL CHECK (language IN ('ru', 'en')),
        course_title text NOT NULL CHECK (char_length(course_title) BETWEEN 1 AND 200),
        machine jsonb NOT NULL,
        phase text NOT NULL
            CHECK (phase IN ('ask', 'pending', 'form', 'wait_course', 'summary_pending', 'summary',
                'closed')),
        step integer NOT NULL,
        shown_at timestamptz NOT NULL,
        last_body_sha256 text NULL,
        learner_turns integer NULL,
        active_seconds integer NULL,
        calls integer NULL,
        fallbacks integer NULL,
        refused integer NULL,
        discarded integer NULL,
        late_queued integer NULL,
        redos integer NULL,
        cap text NULL CHECK (cap IN ('turns', 'time')),
        summary_source text NULL CHECK (summary_source IN ('model', 'template')),
        statement_draft_chars integer NULL,
        statement_edit_chars integer NULL,
        slots jsonb NULL,
        created_at timestamptz NOT NULL,
        closed_at timestamptz NULL
    )""",
    f"""CREATE TABLE goal_turns (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        {_OWNER},
        intake_id uuid NOT NULL REFERENCES goal_intakes (id) ON DELETE CASCADE,
        slot text NOT NULL,
        probe integer NOT NULL CHECK (probe >= 0),
        asked text NOT NULL CHECK (char_length(asked) BETWEEN 1 AND 300),
        asked_by text NOT NULL CHECK (asked_by IN ('script', 'model')),
        asked_at timestamptz NOT NULL,
        answer text NULL CHECK (char_length(answer) <= 500),
        answered_at timestamptz NULL,
        superseded boolean NOT NULL DEFAULT false
    )""",
    "CREATE INDEX goal_turns_intake ON goal_turns (intake_id, id)",
    f"""CREATE TABLE goal_calls (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        {_OWNER},
        intake_id uuid NOT NULL REFERENCES goal_intakes (id) ON DELETE CASCADE,
        kind text NOT NULL CHECK (kind IN ('probe', 'summary')),
        slot text NOT NULL,
        step integer NOT NULL,
        submitted_at timestamptz NOT NULL,
        deadline_at timestamptz NOT NULL,
        started_at timestamptz NULL,
        state text NOT NULL CHECK (state IN ('pending', 'ok', 'done', 'invalid', 'late', 'late_queued',
            'error', 'refused', 'discarded')),
        codes text[] NOT NULL DEFAULT '{{}}',
        output text NULL CHECK (char_length(output) <= 500),
        model text NULL,
        finished_at timestamptz NULL
    )""",
    "CREATE INDEX goal_calls_intake ON goal_calls (intake_id, submitted_at)",
    f"""CREATE TABLE goal_reasks (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        {_OWNER},
        course_id uuid NOT NULL,
        trigger text NOT NULL CHECK (trigger IN ('half', 'replan', 'end_passed')),
        offered_at timestamptz NOT NULL DEFAULT now(),
        answer text NULL CHECK (answer IN ('yes', 'adjust', 'drop_part')),
        answered_at timestamptz NULL,
        recheck_version integer NULL,
        CONSTRAINT goal_reasks_course FOREIGN KEY (course_id, owner_id)
            REFERENCES courses (id, owner_id) ON DELETE RESTRICT
    )""",
    "CREATE INDEX goal_reasks_course ON goal_reasks (owner_id, course_id, offered_at)",
    """CREATE FUNCTION goal_versions_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF TG_OP = 'TRUNCATE' THEN
            RAISE EXCEPTION 'learner_goals cannot be truncated';
        END IF;
        IF TG_OP = 'DELETE' THEN
            IF OLD.state = 'draft' OR current_setting('reader.goal_delete', true) = 'on' THEN
                RETURN OLD;
            END IF;
            RAISE EXCEPTION 'a goal version is removed only by deletion';
        END IF;
        IF OLD.state <> 'draft' THEN
            RAISE EXCEPTION 'a goal version never changes';
        END IF;
        IF NEW.id <> OLD.id OR NEW.owner_id <> OLD.owner_id OR NEW.state NOT IN ('draft', 'approved') THEN
            RAISE EXCEPTION 'a draft keeps its id and owner and leaves draft only to approved';
        END IF;
        RETURN NEW;
    END
    $$""",
    "CREATE TRIGGER learner_goals_guard BEFORE UPDATE OR DELETE ON learner_goals"
    " FOR EACH ROW EXECUTE FUNCTION goal_versions_guard()",
    "CREATE TRIGGER learner_goals_truncate BEFORE TRUNCATE ON learner_goals"
    " EXECUTE FUNCTION goal_versions_guard()",
    """CREATE FUNCTION goal_reasks_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            IF current_setting('reader.goal_delete', true) = 'on' THEN
                RETURN OLD;
            END IF;
            RAISE EXCEPTION 'a re-ask is removed only by deletion';
        END IF;
        IF OLD.answer IS NOT NULL OR OLD.answered_at IS NOT NULL OR OLD.recheck_version IS NOT NULL
                OR NEW.id <> OLD.id OR NEW.owner_id <> OLD.owner_id OR NEW.course_id <> OLD.course_id
                OR NEW.trigger <> OLD.trigger OR NEW.offered_at <> OLD.offered_at THEN
            RAISE EXCEPTION 'a re-ask is answered once';
        END IF;
        RETURN NEW;
    END
    $$""",
    "CREATE TRIGGER goal_reasks_guard BEFORE UPDATE OR DELETE ON goal_reasks"
    " FOR EACH ROW EXECUTE FUNCTION goal_reasks_guard()",
)

DOWNGRADE = (
    "DROP TABLE goal_reasks, goal_calls, goal_turns, goal_intakes, learner_goals",
    "DROP FUNCTION goal_reasks_guard()",
    "DROP FUNCTION goal_versions_guard()",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
