"""The restore precondition's table classes (FR-CLI-18, amended for S1.OPS-CLI-restore-seed).

[unit]: the classes as data and the query built from them. [db]: Postgres via testcontainers (skipped without
a Docker daemon); the container carries the `restore-seed` name prefix and label (shared Docker host).

@trace FR-CLI-18
"""

from __future__ import annotations

import asyncio
import re
import secrets
import shutil
import subprocess
import textwrap
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

PG_IMAGE = (
    "pgvector/pgvector:0.8.7-pg18-trixie"
    "@sha256:ab49524d18df7200b74ac9a475e1db6297fc1eb57da4c214c63d10ecc4b754fa"
)
TEMPLATE = "restore_seed_tmpl"
CONFIG = """\
version: 1
instance: { url: "https://localhost", data_dir: ./data }
users:
  - { handle: ivan, role: owner }
  - { handle: anna, role: learner }
"""
# Application tables: every row refuses the restore. Listed here, not in reader.cli.maintenance, so no shipped
# module outside a table's owner names it (FR-CLI-18; SRV-INGEST and SRV-FRESH scan src for that).
DATA_TABLES = (
    "agent_spend", "anchor_maps", "anchor_runs", "audit_log", "base_packs", "citation_migrations",
    "compile_runs", "compile_steps", "course_plans", "courses", "diagnoses", "freshness_reports",
    "goal_calls", "goal_intakes", "goal_reasks", "goal_turns", "ingests", "learner_goals",
    "judge_inputs", "judge_outputs", "judge_prompt_proposals", "judge_requests", "kb_aliases", "kb_batches",
    "kb_concepts", "kb_edges", "kb_findings", "kb_links", "kb_registries", "kb_sectors", "learner_events",
    "learner_routes", "lesson_bookmarks", "mcp_tokens",
    "lesson_notes", "lesson_progress", "lesson_revision_stages", "lesson_revisions", "lessons",
    "manifest_entries", "material_bibliography", "material_outline", "material_spans", "materials",
    "obs_bench_results", "obs_eval_records", "obs_eval_runs", "obs_eval_scores", "overlays", "owner_labels",
    "pack_profiles", "pending_activations", "prefix_builds", "revision_packs", "search_chunks",
    "search_embeds", "search_span_vectors", "seq_maps", "sessions", "settings_overrides", "signup_attempts",
    "span_prefixes", "span_seq_map", "span_tags", "study_plans", "tutor_questions", "uploads",
    "webauthn_credentials",
    # owner data: SRV-PIPELINE (sector_proposals, course_sectors), SRV-RECALL (recall_settings)
    "course_sectors", "recall_settings", "sector_proposals",
    # owner data: SRV-EVENTS (events); SRV-NOTIFY (notify_links, notify_prefs, notify_link_tokens, deliveries)
    "events", "notify_links", "notify_prefs", "notify_link_tokens", "notify_deliveries",
    # owner data: SRV-HABIT (habit_intentions, habit_cues, habit_entries; owner_id: true)
    "habit_cues", "habit_entries", "habit_intentions",
)  # fmt: skip


def _m() -> Any:
    from reader.cli import maintenance

    return maintenance


# [unit] ---------------------------------------------------------------------------------------------------


def test_classes_are_disjoint_and_well_formed() -> None:
    m = _m()
    system, seeded, data = set(m.SYSTEM_TABLES), set(m.SEEDED_TABLES), set(DATA_TABLES)
    assert len(system) == len(m.SYSTEM_TABLES)
    assert len(data) == len(DATA_TABLES)
    assert not system & seeded
    assert not system & data
    assert not seeded & data
    assert seeded == {"users"}
    for name in system | seeded | data:
        assert re.fullmatch(r"[a-z_][a-z0-9_]*", name), name


def test_query_skips_exactly_the_system_and_seeded_tables() -> None:
    m = _m()
    sql = m.ROWS_SQL
    assert sql == m.rows_sql()
    skipped = re.search(r"tablename IN \(([^)]*)\)", sql)
    assert skipped is not None
    names = {n.strip().strip("'") for n in skipped.group(1).split(",")}
    assert names == {*m.SYSTEM_TABLES, *m.SEEDED_TABLES}
    assert "schemaname = 'public'" in sql
    assert "NOT IN ('pg_catalog', 'information_schema')" in sql
    for table, ignored in m.SEEDED_TABLES.items():
        assert f" + (SELECT count(*) FROM public.{table} t WHERE NOT ({ignored}))" in sql  # noqa: S608
    for name in DATA_TABLES:
        assert f"'{name}'" not in sql


def test_a_malformed_declared_name_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    m = _m()
    monkeypatch.setattr(m, "SYSTEM_TABLES", ("ok", "x'); DROP TABLE users; --"))
    with pytest.raises(ValueError, match="DROP TABLE"):
        m.rows_sql()


# [db] -----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Pg:
    host: str
    port: int
    password: str = field(repr=False)


def _daemon_up() -> bool:
    if shutil.which("docker") is None:
        return False
    return subprocess.run(["docker", "info"], capture_output=True, check=False, timeout=20).returncode == 0  # noqa: S607


def _engine(pg: Pg, database: str) -> Any:
    from reader.config import Secret
    from reader.db import DbTarget, make_engine

    return make_engine(DbTarget(pg.host, pg.port, "postgres", database, Secret(pg.password)))


async def _seeded_template(pg: Pg, tmp: Path) -> None:
    """The template: migrated to heads, then the api's start work (SRV-AUTH prepare: cleanup, user sync)."""
    from reader.auth.policy import settings_from_config
    from reader.auth.store import prepare
    from reader.config import load_config
    from reader.db import migrate

    path = tmp / "reader.yaml"
    path.write_text(textwrap.dedent(CONFIG), encoding="utf-8")
    engine = _engine(pg, TEMPLATE)
    try:
        await migrate(engine)
        await prepare(engine, settings_from_config(load_config(path)))
    finally:
        await engine.dispose()


@pytest.fixture(scope="module")
def pg_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[Pg, Any]]:
    if not _daemon_up():
        pytest.skip("docker daemon not reachable (Postgres via testcontainers)")
    from testcontainers.community.postgres import PostgresContainer

    password = "pw-" + secrets.token_hex(8)  # throwaway, generated here
    container = PostgresContainer(
        PG_IMAGE, username="postgres", password=password, dbname="postgres", driver=None
    )
    container.with_name("restore-seed-tables-pg-" + secrets.token_hex(4)).with_kwargs(
        labels={"restore-seed": "tests"}
    )
    with container as c:
        pg = Pg(c.get_container_host_ip(), int(c.get_exposed_port(5432)), password)
        code, out = c.exec(["psql", "-U", "postgres", "-c", f"CREATE DATABASE {TEMPLATE}"])
        assert code == 0, out
        asyncio.run(_seeded_template(pg, tmp_path_factory.mktemp("restore-seed-config")))
        yield pg, c


@pytest.fixture
def fresh(pg_server: tuple[Pg, Any]) -> tuple[Pg, str]:
    """A database copied from the seeded template: what a fresh stack holds after the api's first start."""
    pg, container = pg_server
    name = "t_" + secrets.token_hex(6)
    code, out = container.exec(
        ["psql", "-U", "postgres", "-c", f"CREATE DATABASE {name} TEMPLATE {TEMPLATE}"]
    )
    assert code == 0, out
    return pg, name


async def _query(pg: Pg, database: str, *statements: str) -> Any:
    """Run `statements` in one transaction, then the precondition's query; returns its single value."""
    from sqlalchemy import text

    engine = _engine(pg, database)
    try:
        async with engine.begin() as conn:
            for statement in statements:
                await conn.execute(text(statement))
        async with engine.connect() as conn:
            return (await conn.execute(text(_m().ROWS_SQL))).scalar_one()
    finally:
        await engine.dispose()


async def _tables(pg: Pg, database: str) -> dict[str, set[str]]:
    from sqlalchemy import text

    engine = _engine(pg, database)
    try:
        async with engine.connect() as conn:
            rows = await conn.execute(
                text(
                    "SELECT schemaname, tablename FROM pg_tables"
                    " WHERE schemaname NOT IN ('pg_catalog', 'information_schema')"
                )
            )
            out: dict[str, set[str]] = {}
            for schema, table in rows:
                out.setdefault(schema, set()).add(table)
            return out
    finally:
        await engine.dispose()


def test_every_migrated_table_is_classified(fresh: tuple[Pg, str]) -> None:
    m = _m()
    tables = asyncio.run(_tables(*fresh))
    assert set(tables) == {"public"}, "a table outside schema public: classify it and extend the query"
    declared = {*m.SYSTEM_TABLES, *m.SEEDED_TABLES, *DATA_TABLES}
    assert sorted(tables["public"] - declared) == [], "unclassified tables: add each to one class"
    assert sorted(declared - tables["public"]) == [], "declared tables the migrations no longer create"


def test_a_freshly_seeded_database_counts_zero(fresh: tuple[Pg, str]) -> None:
    pg, database = fresh
    assert asyncio.run(_query(pg, database, "SELECT 1")) == 0


SYSTEM_ROWS = (
    "INSERT INTO obs_tracing (started_at, enabled) VALUES (now(), true)",
    "INSERT INTO auth_failures (reason, scope) VALUES ('bad_signature', 'auth')",
    "INSERT INTO auth_challenges (ceremony_sha256, kind, challenge, expires_at)"
    " VALUES ('\\x01', 'authenticate', '\\x02', now() + interval '5 minutes')",
    "INSERT INTO bootstrap_tokens (token_sha256, user_id, expires_at)"
    " VALUES ('\\x03', (SELECT id FROM users WHERE handle = 'ivan'), now())",
    "INSERT INTO obs_stack_status (member, ok, detail, checked_at) VALUES ('rotel', true, 'healthy', now())",
)


def test_system_rows_are_ignored(fresh: tuple[Pg, str]) -> None:
    pg, database = fresh
    assert asyncio.run(_query(pg, database, *SYSTEM_ROWS)) == 0


COUNTED = {
    "passkey": (
        "INSERT INTO webauthn_credentials"
        " (credential_id, owner_id, public_key, sign_count, aaguid, backed_up) VALUES"
        " ('\\x10', (SELECT id FROM users WHERE handle = 'ivan'), '\\x11', 0, gen_random_uuid(), false)",
        2,  # the credential row and ivan's users row, which no longer matches the seed predicate
    ),
    "session": (
        "INSERT INTO sessions (id_sha256, owner_id, expires_at, revoked_at)"
        " VALUES ('\\x20', (SELECT id FROM users WHERE handle = 'ivan'), now(), now())",
        2,  # a revoked session still means somebody signed in
    ),
    "signup user": (
        "INSERT INTO users (handle, role, webauthn_user_id, display_name, consent_evaluation,"
        " handle_skeleton, source, state) VALUES ('sam', 'learner', decode(repeat('ab', 64), 'hex'),"
        " 'sam', false, 'sam', 'signup', 'pending')",
        1,
    ),
    "application row": (
        "INSERT INTO settings_overrides (key, value, updated_by, version)"
        " VALUES ('k', '1', (SELECT id FROM users WHERE handle = 'ivan'), 1)",
        1,
    ),
}


@pytest.mark.parametrize("kind", sorted(COUNTED))
def test_counted_rows_refuse(fresh: tuple[Pg, str], kind: str) -> None:
    pg, database = fresh
    statement, expected = COUNTED[kind]
    assert asyncio.run(_query(pg, database, *SYSTEM_ROWS, statement)) == expected


def test_an_unclassified_table_counts(fresh: tuple[Pg, str]) -> None:
    pg, database = fresh
    statements = ("CREATE TABLE later_feature (x int)", "INSERT INTO later_feature VALUES (1)")
    assert asyncio.run(_query(pg, database, *statements)) == 1
