"""SRV-EXPORT archive paths: the slug rule (VEC-EXPORT-2), course directories and lesson files. [unit]

@trace FR-EXPORT-4 VEC-EXPORT-2
"""

from __future__ import annotations

import uuid

import pytest

from .conftest import fixture, need

CASES = fixture("slugs.yaml")["cases"]


@pytest.mark.parametrize("case", CASES, ids=[str(i) for i in range(len(CASES))])
def test_slug_cases(case: dict[str, str]) -> None:
    paths = need("reader.export.paths")
    assert paths.slug(case["title"]) == case["slug"]


def test_course_dirs_use_eight_hex_digits_unless_they_collide() -> None:
    paths = need("reader.export.paths")
    a = uuid.UUID("12345678-0000-4000-8000-000000000001")
    b = uuid.UUID("12345678-0000-4000-8000-000000000002")
    c = uuid.UUID("abcdef01-0000-4000-8000-000000000003")
    dirs = paths.course_dirs([(a, "Course A"), (b, "Course: B"), (c, "C")])
    assert dirs[a] == f"Course A ({a.hex})"
    assert dirs[b] == f"Course_ B ({b.hex})"
    assert dirs[c] == "C (abcdef01)"


def test_lesson_files_pad_ordinals_to_two_digits() -> None:
    paths = need("reader.export.paths")
    assert paths.lesson_file(1, "Intro") == "01 Intro"
    assert paths.lesson_file(10, "Ten") == "10 Ten"
    assert paths.lesson_file(100, "a/b") == "100 a_b"
