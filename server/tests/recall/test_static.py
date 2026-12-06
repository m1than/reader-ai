"""SRV-RECALL static checks: the route table (FR-RECALL-7) and the source scan of INV-RECALL-2 (card state never
stored: the only table written is recall_settings).

@trace FR-RECALL-7 INV-RECALL-2
"""

from __future__ import annotations

import re
from pathlib import Path

from .conftest import REPO, need

SRC = REPO / "server" / "src" / "reader" / "recall"


def _sources() -> dict[Path, str]:
    need("reader.recall.routes")
    return {p: p.read_text(encoding="utf-8") for p in SRC.rglob("*.py")}


def test_route_table_equals_the_text() -> None:
    routes = need("reader.recall.routes").ROUTES
    assert {(r.method, r.path, r.auth) for r in routes} == {
        ("GET", "/api/recall/due", "session"),
        ("GET", "/api/recall/next", "session"),
        ("GET", "/api/recall/cards", "session"),
        ("GET", "/api/recall/settings", "session"),
        ("POST", "/api/recall/settings", "session"),
        ("DELETE", "/api/recall/settings", "session"),
    }
    assert len(routes) == 6


def test_no_import_of_agent_tutor_or_pipeline() -> None:
    for path, source in _sources().items():
        assert not re.search(r"^\s*(from|import)\s+reader\.(agent|tutor|pipeline)\b", source, re.M), path


def test_only_recall_settings_is_written() -> None:
    # an upsert's `DO UPDATE SET` names no table: it writes the INSERT's table
    writes = re.compile(r"\b(INSERT\s+INTO|UPDATE|DELETE\s+FROM|TRUNCATE)\s+(?!SET\b)([a-z_]+)", re.I)
    seen: set[str] = set()
    for path, source in _sources().items():
        if path.parent.name == "migrations":
            continue
        for match in writes.finditer(source):
            seen.add(match.group(2).lower())
        assert "blobs.put" not in source and "write_revision" not in source, path
    assert seen <= {"recall_settings"}, seen
    assert "recall_settings" in seen
