"""SRV-EVENTS FR-EVENTS-41, -43: the `events` table, its position sequence, the update guard and the commit
trigger.

One statement per op.execute: asyncpg runs prepared statements, which hold a single command.
"""

from __future__ import annotations

from alembic import op

revision = "events_0001"
down_revision: str | None = None
branch_labels = ("events",)
depends_on = "0001_auth"  # SRV-AUTH's revision that creates `users`

UPGRADE = (
    """CREATE TABLE events (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        pos bigint NULL UNIQUE,
        owner_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        kind text NOT NULL CHECK (char_length(kind) BETWEEN 3 AND 64),
        payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
        trace text NULL,
        created_at timestamptz NOT NULL DEFAULT statement_timestamp()
    )""",
    "CREATE SEQUENCE events_pos_seq CACHE 1",
    "CREATE INDEX events_owner_pos ON events (owner_id, pos)",
    # Only FR-EVENTS-43's position assignment may change a row: `pos` from NULL to a value, nothing else.
    """CREATE FUNCTION events_update_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF OLD.pos IS NULL AND NEW.pos IS NOT NULL
           AND NEW.id = OLD.id AND NEW.owner_id = OLD.owner_id AND NEW.kind = OLD.kind
           AND NEW.payload = OLD.payload AND NEW.created_at = OLD.created_at
           AND NEW.trace IS NOT DISTINCT FROM OLD.trace THEN
            RETURN NEW;
        END IF;
        RAISE EXCEPTION 'events rows are append-only';
    END $$""",
    "CREATE TRIGGER events_update_guard BEFORE UPDATE ON events FOR EACH ROW"
    " EXECUTE FUNCTION events_update_guard()",
    # FR-EVENTS-43: the position is drawn at commit, under one transaction-level lock (namespace "RDEV"),
    # and the NOTIFY is delivered after the commit (REF-EVENTS-8, REF-EVENTS-10).
    """CREATE FUNCTION events_commit_fn() RETURNS trigger LANGUAGE plpgsql SET lock_timeout = '10s' AS $$
    BEGIN
        PERFORM pg_advisory_xact_lock(1380205910, 1);
        UPDATE events SET pos = nextval('events_pos_seq') WHERE id = NEW.id AND pos IS NULL;
        IF NOT FOUND THEN
            IF EXISTS (SELECT 1 FROM events WHERE id = NEW.id) THEN
                RAISE EXCEPTION 'events position already set';
            END IF;
            RETURN NULL;
        END IF;
        PERFORM pg_notify('reader_events', NEW.owner_id::text);
        RETURN NULL;
    END $$""",
    """CREATE CONSTRAINT TRIGGER events_commit AFTER INSERT ON events DEFERRABLE INITIALLY DEFERRED
       FOR EACH ROW EXECUTE FUNCTION events_commit_fn()""",
)
DOWNGRADE = (
    "DROP TRIGGER events_commit ON events",
    "DROP FUNCTION events_commit_fn()",
    "DROP TRIGGER events_update_guard ON events",
    "DROP FUNCTION events_update_guard()",
    "DROP TABLE events",
    "DROP SEQUENCE events_pos_seq",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
