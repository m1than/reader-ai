"""SRV-NOTIFY [unit]: quiet hours, `release_at` (FR-NOTIFY-9) over VEC-NOTIFY-1 (spec/fixtures/SRV-NOTIFY/
quiet-hours.yaml, hand-derived from the IANA rules and checked against zoneinfo).

@trace FR-NOTIFY-9 VEC-NOTIFY-1
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml import YAML

from .conftest import need

FIXTURE = Path(__file__).resolve().parents[3] / "spec" / "fixtures" / "SRV-NOTIFY" / "quiet-hours.yaml"
CASES = YAML(typ="safe").load(FIXTURE.read_text(encoding="utf-8"))["cases"]


def instant(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone(UTC)


@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_release_at_matches_the_vector(case: dict[str, Any]) -> None:
    quiet = need("reader.notify.quiet")
    release = quiet.release_at(instant(case["now"]), case["start"], case["end"], case["zone"])
    expected = None if case["release"] is None else instant(case["release"])
    assert release == expected


def test_the_result_is_an_aware_utc_instant_when_quiet() -> None:
    quiet = need("reader.notify.quiet")
    release = quiet.release_at(instant("2026-12-07T20:30:00Z"), "22:00", "07:00", "Europe/Moscow")
    assert release is not None
    assert release.utcoffset().total_seconds() == 0


def test_a_release_not_later_than_now_is_none() -> None:
    # FR-NOTIFY-9: the repeated hour of a fall-back night, when the window's next end has already passed.
    quiet = need("reader.notify.quiet")
    assert quiet.release_at(instant("2026-10-25T01:15:00Z"), "00:00", "02:30", "Europe/Berlin") is None
