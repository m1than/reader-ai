"""SRV-GOAL INV-GOAL-4: the caps hold for any event sequence the slot machine accepts. [unit, Hypothesis]

@trace INV-GOAL-4 FR-GOAL-4
"""

from __future__ import annotations

import re
from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from .conftest import need

SLOTS = ["Q1", "Q2", "Q3", "Q4", "Q5", "Q6", "Q7", "Q8"]
EVENT = st.one_of(
    st.builds(lambda s, n: {"answer": s, "seconds": n}, st.sampled_from(SLOTS), st.integers(0, 200)),
    st.builds(lambda s: {"skip": s}, st.sampled_from(SLOTS)),
    st.just({"form": "Q5"}),
    st.builds(lambda n: {"pick": "Q6", "seconds": n}, st.integers(0, 200)),
    st.builds(lambda o: {"model": o}, st.sampled_from(["ok", "done", "fallback"])),
    st.builds(lambda b: {"consent": b}, st.booleans()),
    st.just({"attach": True}),
    st.just({"done_for_now": True}),
    st.builds(lambda s: {"redo": s}, st.sampled_from(SLOTS)),
)
DESCRIBE = re.compile(r"^(\w+) (Q\d)\.(\d+) (\S+) t=(\d+) c=(\d+)(?: cap=(turns|time))?$")


@settings(max_examples=400, deadline=None)
@given(has_course=st.booleans(), consent=st.booleans(), events=st.lists(EVENT, max_size=80))
def test_caps_hold(has_course: bool, consent: bool, events: list[dict[str, Any]]) -> None:
    script = need("reader.goal.script").load()
    machine = need("reader.goal.machine")
    caps = script.caps
    probe_caps = {s.id: s.probe_cap for s in script.slots if s.kind == "text"}
    call_bound = (sum(probe_caps.values()) + 1) + caps.redo_max * (max(probe_caps.values()) + 1)
    state = machine.start(script, has_course=has_course, consent=consent)
    cap_seen: str | None = None
    for event in events:
        before = DESCRIBE.match(machine.describe(state))
        assert before is not None
        try:
            state = machine.advance(state, event)
        except machine.StepError:
            continue
        m = DESCRIBE.match(machine.describe(state))
        assert m is not None
        phase, slot, probe, _by, turns, calls, cap = m.groups()
        assert int(turns) <= caps.learner_turns + caps.redo_max
        assert int(calls) <= call_bound
        if slot in probe_caps:
            assert int(probe) <= probe_caps[slot]
        if cap_seen is not None:
            assert cap == cap_seen, "a cap once set stays set"
            assert phase != "pending", "no probe call after a cap"
            moved = (before.group(1), before.group(2), before.group(3)) != (phase, slot, probe)
            if phase == "ask" and moved:
                assert "redo" in event and probe == "0", "after a cap only a redone slot's question is asked"
        cap_seen = cap or cap_seen
