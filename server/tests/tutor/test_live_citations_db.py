# @trace FR-TUTOR-8 FR-TUTOR-9
"""The owner's zero-credit count of stored tutor citations with a locator and no quote_sha256 (SRV-TUTOR
kl_citation_hash_check; e2e/live/lib/kl_live.py step `tutor citations`). Runs the helper's exact SQL against a
migrated Postgres and parses its psql line. [db]"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import uuid
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from .conftest import MAT, Pg, execute, insert_question, world

pytestmark = pytest.mark.anyio
REPO = Path(__file__).resolve().parents[3]
LOC = f"spn:{MAT}:p1:0-10"


def helper() -> ModuleType:
    lib = REPO / "e2e" / "live" / "lib"
    sys.path.insert(0, str(lib))
    try:
        spec = importlib.util.spec_from_file_location("kl_live", lib / "kl_live.py")
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(lib))


def cite(span: str, quote_sha256: str | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {"span": span, "page": 1, "material_title": "Book"}
    if quote_sha256 is not None:
        body["quote_sha256"] = quote_sha256
    return body


async def answered(w: Any, answer: Any) -> uuid.UUID:
    qid = await insert_question(w)
    await execute(w.engine, "UPDATE tutor_questions SET state = 'answered', answer = CAST(:a AS jsonb),"
                  " finished_at = now() WHERE id = :i", a=json.dumps(answer), i=qid)
    return qid


async def test_the_live_count_names_locator_citations_without_a_hash(pg: Pg, tmp_path: Path) -> None:
    from sqlalchemy import text

    live = helper()
    w = await world(pg, tmp_path)
    try:
        await answered(w, {"blocks": [
            {"text": "a", "citations": [cite(LOC, "a" * 64), cite(f"spn:{MAT}:p2:0-5")]},  # one without a hash
            {"text": "b", "citations": [cite(f"{MAT}:3")]},  # a legacy id: never carries a hash
        ], "insufficient": False})
        await answered(w, {"blocks": [{"text": "c", "citations": [cite(f"spn:{MAT}:p3:0-4", "A" * 64)]}],
                           "insufficient": False})  # a malformed hash counts as missing
        await answered(w, {"blocks": "not an array", "insufficient": False})  # no citation, no query error
        await answered(w, {"blocks": [{"text": "d", "citations": "x"}, {"text": "e", "citations": ["x"]}],
                           "insufficient": False})  # a non-array citations: none; a non-object element: other
        await insert_question(w)  # queued, no answer
        async with w.engine.connect() as conn:
            got = [[str(v) for v in row] for row in await conn.execute(text(live.CITATIONS_SQL))]
        assert live.citation_counts(got) == {"missing": 2, "locator": 3, "other": 2, "answers": 3}
        assert live.CITATIONS_SQL.startswith("SELECT ") and live.CITATIONS_SQL.count(";") == 1  # one read
    finally:
        await w.engine.dispose()


def test_the_psql_line_parses_or_is_refused() -> None:
    live = helper()
    assert live.citation_counts([["0", "12", "4", "7"]]) == {"missing": 0, "locator": 12, "other": 4, "answers": 7}
    for bad in (None, [], [["0", "1", "2"]], [["0", "x", "2", "3"]], [["0", "1", "2", "3"], ["0", "1", "2", "3"]]):
        assert live.citation_counts(bad) is None


@pytest.mark.parametrize(
    ("line", "verdict"),
    [(["0", "5", "1", "3"], "PASS"), (["2", "5", "1", "3"], "FAIL"), (["0", "0", "4", "2"], "SKIP"), (None, "FAIL")],
)
def test_the_step_passes_only_on_zero_missing(
    line: list[str] | None, verdict: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    live = helper()
    monkeypatch.setattr(live, "rows", lambda project, sql: None if line is None else [line])
    before = live.plan_live.failures
    res: dict[str, Any] = {}
    live.step_tutor_citations(argparse.Namespace(project="reader"), res)
    out = [s for s in capsys.readouterr().out.splitlines() if not s.startswith("INFO ")]
    assert len(out) == 1 and out[0].startswith(f"{verdict} tutor citations")
    assert live.plan_live.failures - before == (1 if verdict == "FAIL" else 0)
    assert res["tutor_citations"] == live.citation_counts(None if line is None else [line])
