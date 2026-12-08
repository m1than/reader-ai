"""SRV-NOTIFY FR-NOTIFY-4: the five notify tables, their constraints and indexes.

One statement per op.execute: asyncpg runs prepared statements, which hold a single command.
"""

from __future__ import annotations

from alembic import op

revision = "notify_0001"
down_revision: str | None = None
branch_labels = ("notify",)
depends_on = ("0001_auth", "events_0001")  # SRV-AUTH's users, SRV-EVENTS' events

UPGRADE = (
    """CREATE TABLE notify_links (
        owner_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        channel text NOT NULL CHECK (channel ~ '^[a-z][a-z0-9_]{1,31}$'),
        address text NOT NULL CHECK (char_length(address) BETWEEN 1 AND 512),
        linked_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (owner_id, channel)
    )""",
    """CREATE TABLE notify_prefs (
        owner_id uuid PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        events text[] NULL,
        quiet_start time NULL,
        quiet_end time NULL,
        timezone text NULL,
        updated_at timestamptz NOT NULL DEFAULT now(),
        CHECK (
            (quiet_start IS NULL AND quiet_end IS NULL AND timezone IS NULL)
            OR (quiet_start IS NOT NULL AND quiet_end IS NOT NULL AND timezone IS NOT NULL
                AND quiet_start <> quiet_end AND char_length(timezone) BETWEEN 1 AND 64)
        )
    )""",
    """CREATE TABLE notify_link_tokens (
        token_sha256 bytea PRIMARY KEY CHECK (octet_length(token_sha256) = 32),
        owner_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        channel text NOT NULL CHECK (channel ~ '^[a-z][a-z0-9_]{1,31}$'),
        created_at timestamptz NOT NULL DEFAULT now(),
        expires_at timestamptz NOT NULL,
        consumed_at timestamptz NULL
    )""",
    "CREATE INDEX notify_link_tokens_expires ON notify_link_tokens (expires_at) WHERE consumed_at IS NULL",
    """CREATE TABLE notify_deliveries (
        owner_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        event_id bigint NOT NULL REFERENCES events(id) ON DELETE CASCADE,
        channel text NOT NULL CHECK (channel ~ '^[a-z][a-z0-9_]{1,31}$'),
        state text NOT NULL CHECK (state IN ('pending', 'sent', 'failed', 'dropped')),
        not_before timestamptz NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        sent_at timestamptz NULL,
        error_code text NULL,
        PRIMARY KEY (owner_id, event_id, channel),
        CHECK ((state = 'sent') = (sent_at IS NOT NULL)),
        CHECK ((state IN ('failed', 'dropped')) = (error_code IS NOT NULL))
    )""",
    "CREATE INDEX notify_deliveries_due ON notify_deliveries (not_before) WHERE state = 'pending'",
    "CREATE INDEX notify_deliveries_owner_channel ON notify_deliveries (owner_id, channel, created_at)",
    """CREATE TABLE notify_telegram_state (
        id int PRIMARY KEY CHECK (id = 1),
        update_offset bigint NOT NULL,
        updated_at timestamptz NOT NULL DEFAULT now()
    )""",
)
DOWNGRADE = (
    "DROP TABLE notify_telegram_state",
    "DROP TABLE notify_deliveries",
    "DROP TABLE notify_link_tokens",
    "DROP TABLE notify_prefs",
    "DROP TABLE notify_links",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
