"""SRV-KB migration: sectors, findings and links (FR-KB-21, revision 2).

Revision ID: kb_0003
Revises: kb_0002
"""

from __future__ import annotations

from alembic import op

revision = "kb_0003"
down_revision: str | None = "kb_0002"
branch_labels = None
depends_on = None

_OWNER = "owner_id uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT"
_SECTOR = r"'^[a-z0-9]+(-[a-z0-9]+)*(/[a-z0-9]+(-[a-z0-9]+)*){0,2}$'"
_FINDING_FK = "FOREIGN KEY ({0}, owner_id) REFERENCES kb_findings (id, owner_id) ON DELETE RESTRICT"
_SECTOR_FK = "FOREIGN KEY (owner_id, {0}) REFERENCES kb_sectors (owner_id, id) ON DELETE RESTRICT"

# One statement per op.execute: asyncpg runs prepared statements, which hold a single command.
UPGRADE = (
    f"""CREATE TABLE kb_sectors (
        {_OWNER},
        id text NOT NULL CHECK (char_length(id) <= 96 AND id ~ {_SECTOR}),
        title text NOT NULL CHECK (char_length(title) BETWEEN 1 AND 200),
        origin text NOT NULL CHECK (origin IN ('taxonomy', 'finding', 'user')),
        parent text GENERATED ALWAYS AS (NULLIF(regexp_replace(id, '/?[^/]*$', ''), '')) STORED,
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (owner_id, id),
        CONSTRAINT kb_sectors_parent FOREIGN KEY (owner_id, parent) REFERENCES kb_sectors (owner_id, id)
            ON DELETE RESTRICT
    )""",
    f"""CREATE TABLE kb_findings (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        {_OWNER},
        kind text NOT NULL CHECK (kind IN ('conclusion', 'tradeoff', 'decision', 'measurement', 'definition',
            'erratum', 'open_question')),
        body text NOT NULL CHECK (char_length(body) BETWEEN 1 AND 240),
        origin text NOT NULL CHECK (origin IN ('pipeline', 'tutor', 'learner', 'mcp')),
        status text NOT NULL CHECK (status IN ('proposed', 'reviewed', 'rejected')),
        verified boolean NOT NULL DEFAULT false,
        credibility smallint NULL CHECK (credibility BETWEEN 1 AND 6),
        lesson_id uuid NULL,
        cell_id text NULL CHECK (char_length(cell_id) BETWEEN 1 AND 128),
        cite_spn text[] NOT NULL,
        cite_sha text[] NOT NULL,
        sectors text[] NOT NULL,
        concepts text[] NOT NULL DEFAULT '{{}}',
        created_at timestamptz NOT NULL DEFAULT now(),
        decided_at timestamptz NULL,
        UNIQUE (id, owner_id),
        CONSTRAINT kb_findings_verified CHECK (NOT verified OR origin = 'pipeline'),
        CONSTRAINT kb_findings_cell CHECK (cell_id IS NULL OR lesson_id IS NOT NULL),
        CONSTRAINT kb_findings_decided CHECK ((decided_at IS NOT NULL) = (status <> 'proposed')),
        CONSTRAINT kb_findings_cites CHECK (
            cardinality(cite_spn) BETWEEN 1 AND 8 AND cardinality(cite_sha) = cardinality(cite_spn)
            AND array_position(cite_spn, NULL) IS NULL AND array_position(cite_sha, NULL) IS NULL
            AND array_to_string(cite_spn, chr(1)) ~ ('^spn:[^' || chr(1) || ']*(' || chr(1) || 'spn:[^'
                || chr(1) || ']*)*$')
            AND array_to_string(cite_sha, '') ~ ('^([0-9a-f]{{64}})+$')),
        CONSTRAINT kb_findings_sectors CHECK (
            cardinality(sectors) BETWEEN 1 AND 4 AND array_position(sectors, NULL) IS NULL),
        CONSTRAINT kb_findings_concepts CHECK (
            cardinality(concepts) <= 10 AND array_position(concepts, NULL) IS NULL),
        CONSTRAINT kb_findings_lesson FOREIGN KEY (lesson_id, owner_id) REFERENCES lessons (id, owner_id)
            ON DELETE RESTRICT
    )""",
    "CREATE INDEX kb_findings_sectors_gin ON kb_findings USING gin (sectors)",
    "CREATE INDEX kb_findings_owner_status ON kb_findings (owner_id, status, created_at)",
    f"""CREATE TABLE kb_links (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        {_OWNER},
        type text NOT NULL CHECK (type IN ('supports', 'contradicts', 'supersedes', 'depends_on')),
        from_finding uuid NULL,
        to_finding uuid NULL,
        from_sector text NULL,
        to_sector text NULL,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        CONSTRAINT kb_links_ends CHECK (
            (from_finding IS NOT NULL AND to_finding IS NOT NULL AND from_sector IS NULL AND to_sector IS NULL
             AND from_finding <> to_finding)
            OR (from_sector IS NOT NULL AND to_sector IS NOT NULL
             AND from_finding IS NULL AND to_finding IS NULL
             AND from_sector <> to_sector AND type = 'depends_on')),
        CONSTRAINT kb_links_from_finding {_FINDING_FK.format("from_finding")},
        CONSTRAINT kb_links_to_finding {_FINDING_FK.format("to_finding")},
        CONSTRAINT kb_links_from_sector {_SECTOR_FK.format("from_sector")},
        CONSTRAINT kb_links_to_sector {_SECTOR_FK.format("to_sector")},
        CONSTRAINT kb_links_unique UNIQUE NULLS NOT DISTINCT (owner_id, type, from_finding, to_finding,
            from_sector, to_sector)
    )""",
    """CREATE FUNCTION kb_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = TG_TABLE_NAME || ' rows are append-only';
    END
    $$""",
    """CREATE FUNCTION kb_findings_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF TG_OP = 'INSERT' THEN
            IF (NEW.origin IN ('pipeline', 'mcp')) <> (NEW.status = 'proposed')
               OR (NEW.origin IN ('tutor', 'learner')) <> (NEW.status = 'reviewed') THEN
                RAISE EXCEPTION USING ERRCODE = '23514',
                    MESSAGE = 'kb_findings: wrong initial status for the origin';
            END IF;
            IF NEW.status = 'reviewed' AND NEW.decided_at IS DISTINCT FROM NEW.created_at THEN
                RAISE EXCEPTION USING ERRCODE = '23514',
                    MESSAGE = 'kb_findings: a reviewed insert is decided at once';
            END IF;
            IF cardinality(NEW.sectors) <> (SELECT count(DISTINCT s) FROM unnest(NEW.sectors) s)
               OR cardinality(NEW.concepts) <> (SELECT count(DISTINCT c) FROM unnest(NEW.concepts) c)
               OR cardinality(NEW.cite_spn) <> (SELECT count(DISTINCT c) FROM unnest(NEW.cite_spn) c) THEN
                RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'kb_findings: repeated array elements';
            END IF;
            RETURN NEW;
        END IF;
        IF TG_OP = 'UPDATE' AND OLD.status = 'proposed' AND NEW.status IN ('reviewed', 'rejected')
           AND NEW.decided_at IS NOT NULL
           AND (NEW.id, NEW.owner_id, NEW.kind, NEW.body, NEW.origin, NEW.verified, NEW.credibility,
                NEW.lesson_id, NEW.cell_id, NEW.cite_spn, NEW.cite_sha, NEW.sectors, NEW.concepts,
                NEW.created_at)
               IS NOT DISTINCT FROM
               (OLD.id, OLD.owner_id, OLD.kind, OLD.body, OLD.origin, OLD.verified, OLD.credibility,
                OLD.lesson_id, OLD.cell_id, OLD.cite_spn, OLD.cite_sha, OLD.sectors, OLD.concepts,
                OLD.created_at) THEN
            RETURN NEW;
        END IF;
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'kb_findings rows are append-only';
    END
    $$""",
    "CREATE TRIGGER kb_findings_guard BEFORE INSERT OR UPDATE OR DELETE ON kb_findings"
    " FOR EACH ROW EXECUTE FUNCTION kb_findings_guard()",
    *(
        f"CREATE TRIGGER {t}_guard BEFORE UPDATE OR DELETE ON {t} "
        "FOR EACH ROW EXECUTE FUNCTION kb_append_only()"
        for t in ("kb_sectors", "kb_links")
    ),
    *(
        f"CREATE TRIGGER {t}_truncate BEFORE TRUNCATE ON {t} EXECUTE FUNCTION kb_append_only()"
        for t in ("kb_sectors", "kb_findings", "kb_links")
    ),
)

DOWNGRADE = (
    "DROP TABLE kb_links",
    "DROP TABLE kb_findings",
    "DROP TABLE kb_sectors",
    "DROP FUNCTION kb_findings_guard(), kb_append_only()",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
