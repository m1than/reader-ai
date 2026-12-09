"""SRV-EXPORT part formats: findings as Markdown with front matter and wikilinks, recall as CSV
(VEC-EXPORT-1). [unit]

@trace FR-EXPORT-10 FR-EXPORT-11 VEC-EXPORT-1
"""

from __future__ import annotations

from typing import Any

import pytest

from .conftest import fixture, need

VECTOR = fixture("formats.yaml")


def _files(case: dict[str, Any]) -> dict[str, bytes]:
    files = {path: text.encode("utf-8") for path, text in (case.get("files") or {}).items()}
    for path, hexed in (case.get("files_hex") or {}).items():
        files[path] = bytes.fromhex(hexed.replace(" ", ""))
    return files


@pytest.mark.parametrize("case", VECTOR["kb"], ids=[c["name"] for c in VECTOR["kb"]])
def test_kb_cases(case: dict[str, Any]) -> None:
    formats = need("reader.export.formats")
    problems = formats.check_kb(_files(case))
    if case["ok"]:
        assert problems == []
    else:
        assert problems, case["name"]
        assert case["problem"] in {code for code, _ in problems}, problems


@pytest.mark.parametrize("case", VECTOR["recall"], ids=[c["name"] for c in VECTOR["recall"]])
def test_recall_cases(case: dict[str, Any]) -> None:
    formats = need("reader.export.formats")
    problems = formats.check_recall(_files(case))
    if case["ok"]:
        assert problems == []
    else:
        assert problems, case["name"]
        assert case["problem"] in {code for code, _ in problems}, problems


def test_problems_name_the_member() -> None:
    formats = need("reader.export.formats")
    case = next(c for c in VECTOR["kb"] if c["name"] == "unknown-kind")
    assert ("kind", "knowledge/a/x.md") in formats.check_kb(_files(case))
