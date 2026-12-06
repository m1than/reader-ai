"""SRV-GOAL FR-GOAL-4: the slot machine, every VEC-GOAL-4 case step by step. [unit]

@trace FR-GOAL-4 VEC-GOAL-4
"""

from __future__ import annotations

from typing import Any

import pytest

from .conftest import fixture, need

CASES: list[dict[str, Any]] = fixture("slotmachine.yaml")["cases"]


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_vector_case(case: dict[str, Any]) -> None:
    script = need("reader.goal.script").load()
    machine = need("reader.goal.machine")
    state = machine.start(script, **case["start"])
    assert machine.describe(state) == case["then"]
    for i, item in enumerate(case["events"]):
        if "error" in item:
            before = machine.describe(state)
            with pytest.raises(machine.StepError) as raised:
                machine.advance(state, item["event"])
            assert raised.value.code == item["error"], (case["id"], i)
            assert machine.describe(state) == before, (case["id"], i)
            continue
        state = machine.advance(state, item["event"])
        assert machine.describe(state) == item["then"], (case["id"], i, item["event"])


def test_advance_does_not_mutate_its_input() -> None:
    script = need("reader.goal.script").load()
    machine = need("reader.goal.machine")
    state = machine.start(script, has_course=False, consent=True)
    before = machine.describe(state)
    after = machine.advance(state, {"answer": "Q1", "seconds": 3})
    assert machine.describe(state) == before
    assert machine.describe(after) == "pending Q1.0 - t=1 c=1"
