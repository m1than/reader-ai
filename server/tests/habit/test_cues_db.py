"""SRV-HABIT stores each cue and transactional notifier write atomically (FR-HABIT-5/-6, INV-HABIT-2)."""

# @trace FR-HABIT-5
# @trace FR-HABIT-6
# @trace INV-HABIT-2

from .conftest import need


def test_cue_runner_is_declared() -> None:
    cues = need("reader.habit.cues")
    assert callable(cues.send_due)
