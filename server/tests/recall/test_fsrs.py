"""SRV-RECALL FR-RECALL-2: the FSRS scheduler's settings and the replay of a card's ratings; VEC-RECALL-1.

@trace FR-RECALL-2 VEC-RECALL-1
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest

from .conftest import fixture, need

T0 = datetime(2026, 1, 1, 8, 0, tzinfo=UTC)


def _ratings(*names: str, step: timedelta = timedelta(days=1)) -> list[tuple[datetime, str]]:
    return [(T0 + i * step, n) for i, n in enumerate(names)]


def test_scheduler_settings_equal_the_text() -> None:
    fsrs = need("reader.recall.fsrs")
    from fsrs.scheduler import DEFAULT_PARAMETERS

    s = fsrs.scheduler(90)
    assert tuple(s.parameters) == tuple(DEFAULT_PARAMETERS)
    assert s.desired_retention == pytest.approx(0.90)
    assert tuple(s.learning_steps) == () and tuple(s.relearning_steps) == ()
    assert s.maximum_interval == 36500
    assert s.enable_fuzzing is False
    assert fsrs.scheduler(80).desired_retention == pytest.approx(0.80)


@pytest.mark.parametrize("percent", [90, 80])
def test_first_rating_vector(percent: int) -> None:
    fsrs = need("reader.recall.fsrs")
    vec = fixture("first_rating.yaml")
    assert percent in vec["retention_percent"]
    for case in vec["cases"]:
        card = fsrs.replay([(T0, case["rating"])], fsrs.scheduler(percent))
        assert card is not None
        assert card.stability == pytest.approx(case["stability"], abs=5e-5)
        assert card.difficulty == pytest.approx(case["difficulty"], abs=5e-5)
        assert (card.due - T0).days == case["interval_days"][str(percent)], case["rating"]
        assert card.due - T0 == timedelta(days=case["interval_days"][str(percent)])


def test_replay_is_deterministic_and_empty_is_none() -> None:
    fsrs = need("reader.recall.fsrs")
    s = fsrs.scheduler(90)
    seq = _ratings("good", "again", "hard", "easy", "good")
    a, b = fsrs.replay(seq, s), fsrs.replay(seq, s)
    assert a is not None and b is not None
    assert (a.due, a.stability, a.difficulty, a.last_review) == (b.due, b.stability, b.difficulty, b.last_review)
    assert a.card_id == 0
    assert fsrs.replay([], s) is None


def test_unknown_rating_is_skipped() -> None:
    fsrs = need("reader.recall.fsrs")
    s = fsrs.scheduler(90)
    with_bad = [(T0, "good"), (T0 + timedelta(days=1), "perfect"), (T0 + timedelta(days=2), "good")]
    without = [(T0, "good"), (T0 + timedelta(days=2), "good")]
    a, b = fsrs.replay(with_bad, s), fsrs.replay(without, s)
    assert a is not None and b is not None
    assert (a.due, a.stability) == (b.due, b.stability)
    assert fsrs.replay([(T0, "perfect")], s) is None


def test_non_utc_aware_datetime_is_converted() -> None:
    fsrs = need("reader.recall.fsrs")
    s = fsrs.scheduler(90)
    dubai = T0.astimezone(timezone(timedelta(hours=4)))
    a, b = fsrs.replay([(dubai, "good")], s), fsrs.replay([(T0, "good")], s)
    assert a is not None and b is not None
    assert a.due == b.due and a.due.utcoffset() == timedelta(0)
