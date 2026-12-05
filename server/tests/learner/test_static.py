"""SRV-LEARNER declarations as data: the workflow, the job kinds, the route table, the module's isolation.
[unit]

@trace FR-LEARNER-11 FR-LEARNER-19 FR-LEARNER-22 FR-LEARNER-24
"""

from __future__ import annotations

import ast
import json
import re
from datetime import UTC, datetime
from pathlib import Path

from .conftest import LESSON_FIXTURES, REPO, need

PACKAGE = REPO / "server" / "src" / "reader" / "learner"
ALLOWED_TABLES = {
    "learner_events",
    "diagnoses",
    "learner_routes",
    "job_keys",
    "users",
    "courses",
    "lessons",
    "lesson_revisions",
    "study_plans",
}


def test_workflow_constant() -> None:
    workflow = need("reader.learner.workflow")
    assert workflow.WORKFLOW == (
        ("start", ("diagnostic",)),
        ("explain", ("route", "explain", "changed", "erratum", "tradeoff")),
        ("practice", ("lab",)),
        ("check", ("check",)),
        ("review", ("diagnosis", "recall")),
    )
    kinds = set(json.loads((LESSON_FIXTURES / "cell.schema.json").read_text(encoding="utf-8"))["x-cell-type"])
    named = {k for _, ks in workflow.WORKFLOW for k in ks} - {"diagnosis"}
    assert named <= kinds


def test_job_kinds() -> None:
    jobs = need("reader.learner.jobs")
    from reader.jobs.catalog import KIND_MODULES, load_kinds

    kinds = {k.name: k for k in jobs.JOB_KINDS}
    assert set(kinds) == {"learner.diagnose", "learner.idle"}
    d, i = kinds["learner.diagnose"], kinds["learner.idle"]
    assert (d.queue, d.key, d.max_attempts, d.timeout_s, d.priority, d.key_retention_s, d.periodic) == (
        "learner",
        ("owner_id", "session_id"),
        3,
        60,
        0,
        None,
        None,
    )
    assert d.transient == (jobs.Retryable,)
    assert d.args.model_config.get("extra") == "forbid"
    assert set(d.args.model_fields) == {"owner_id", "session_id"}
    assert (i.queue, i.key, i.max_attempts, i.timeout_s, i.priority, i.key_retention_s, i.transient) == (
        "learner",
        ("slot",),
        1,
        120,
        0,
        86400,
        (),
    )
    assert i.args.model_config.get("extra") == "forbid"
    assert set(i.args.model_fields) == {"slot"}
    assert i.periodic is not None
    assert i.periodic[0] == "*/15 * * * *"
    first = i.periodic[1](datetime(2026, 12, 5, 10, 0, tzinfo=UTC))
    second = i.periodic[1](datetime(2026, 12, 5, 10, 15, tzinfo=UTC))
    assert first != second
    assert second["slot"] == first["slot"] + 1
    assert first["slot"] == int(datetime(2026, 12, 5, 10, 0, tzinfo=UTC).timestamp()) // 60 // 15
    assert "reader.learner.jobs" in KIND_MODULES
    assert {"learner.diagnose", "learner.idle"} <= set(load_kinds())


def test_route_table() -> None:
    routes = need("reader.learner.routes")
    assert {(r.method, r.path, r.auth) for r in routes.ROUTES} == {
        ("POST", "/api/learner/sessions", "session"),
        ("POST", "/api/learner/sessions/{session_id}/end", "session"),
        ("POST", "/api/learner/events", "session"),
        ("GET", "/api/learner/state", "session"),
        ("GET", "/api/learner/diagnoses", "session"),
        ("GET", "/api/learner/routes", "session"),
        ("DELETE", "/api/learner/data", "recent_session"),
    }
    assert len(routes.ROUTES) == 7
    from reader.api.app import ROUTERS

    assert "reader.learner.routes" in ROUTERS


def _sources() -> list[Path]:
    return sorted(PACKAGE.rglob("*.py"))


def test_no_import_of_agent_tutor_or_pipeline() -> None:
    assert _sources(), "reader.learner has no source yet (Red)"
    for path in _sources():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for name in names:
                assert not name.startswith(("reader.agent", "reader.tutor", "reader.pipeline")), (path, name)


def test_sql_names_only_allowed_tables() -> None:
    assert _sources(), "reader.learner has no source yet (Red)"
    pattern = re.compile(r"\b(?:FROM|JOIN|INTO|UPDATE|TABLE|REFERENCES)\s+([a-z_]+)")
    for path in _sources():
        if "migrations" in path.parts:
            continue
        for table in pattern.findall(path.read_text(encoding="utf-8")):
            assert table.lower() in ALLOWED_TABLES | {"unnest", "jsonb_array_elements"}, (path.name, table)
