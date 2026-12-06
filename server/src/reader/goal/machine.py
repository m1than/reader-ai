"""The slot machine (SRV-GOAL FR-GOAL-4): pure, code owns every decision. `start` and `advance` return a
new `State`; `advance` raises `StepError(code)` and changes nothing for an event the state does not admit;
`describe` renders VEC-GOAL-4's notation. A model outcome is an event; the machine never reads model text."""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from .script import Script

PHASES: Final = ("ask", "pending", "form", "wait_course", "summary_pending", "summary", "closed")
PENDING: Final = frozenset({"pending", "summary_pending"})
SUMMARY: Final = frozenset({"summary_pending", "summary"})
_NEXT: Final = {"Q1": "Q2", "Q2": "Q3", "Q3": "Q4", "Q4": "Q5", "Q5": "Q6", "Q6": "Q7", "Q7": "Q8"}


class StepError(Exception):
    """An event the state does not admit (FR-GOAL-4's wrong events)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class State:
    script: Script = dataclasses.field(repr=False, compare=False)
    phase: str
    slot: str
    probe: int  # probes asked in the slot (0: its question is the step)
    by: str  # script | model (ask); model | template (summary); "-" else
    turns: int
    seconds: float
    calls: int
    redos: int
    redo: bool
    has_course: bool
    consent: bool
    cap: str | None
    answered: frozenset[str]  # text slots whose question has an answer

    def to_json(self) -> dict[str, Any]:
        """The stored machine (`goal_intakes.machine`): ids, flags and counters, no text."""
        return {
            "phase": self.phase, "slot": self.slot, "probe": self.probe, "by": self.by, "turns": self.turns,
            "seconds": self.seconds, "calls": self.calls, "redos": self.redos, "redo": self.redo,
            "has_course": self.has_course, "consent": self.consent, "cap": self.cap,
            "answered": sorted(self.answered),
        }


def from_json(script: Script, data: Mapping[str, Any]) -> State:
    return State(
        script, str(data["phase"]), str(data["slot"]), int(data["probe"]), str(data["by"]),
        int(data["turns"]), float(data["seconds"]), int(data["calls"]), int(data["redos"]),
        bool(data["redo"]), bool(data["has_course"]), bool(data["consent"]), data["cap"],
        frozenset(data["answered"]),
    )


def start(script: Script, has_course: bool, consent: bool) -> State:
    """Q0 is the start request itself: the first step is Q1's question."""
    return State(
        script, "ask", "Q1", 0, "script", 0, 0.0, 0, 0, False, has_course, consent, None, frozenset()
    )


def describe(state: State) -> str:
    out = f"{state.phase} {state.slot}.{state.probe} {state.by} t={state.turns} c={state.calls}"
    return out + (f" cap={state.cap}" if state.cap else "")


def _bound(s: State) -> str | None:
    if s.cap is not None:
        return s.cap
    if s.turns >= s.script.caps.learner_turns:
        return "turns"
    if s.seconds >= s.script.caps.active_seconds:
        return "time"
    return None


def _summary(s: State) -> State:
    """(h): a model call with consent and at least one answered question, else the template at once."""
    s = dataclasses.replace(s, slot="Q8", probe=0, redo=False)
    if s.consent and s.answered:
        return dataclasses.replace(s, phase="summary_pending", by="-", calls=s.calls + 1)
    return dataclasses.replace(s, phase="summary", by="template")


def _ask(s: State, slot: str, probe: int, by: str) -> State:
    cap = _bound(s)
    if cap is not None:
        return _summary(dataclasses.replace(s, cap=cap))
    return dataclasses.replace(s, phase="ask", slot=slot, probe=probe, by=by)


def _probe(s: State, slot: str, probe: int) -> State:
    """The next probe: a model call with consent, else the scripted probe (both under the caps, g)."""
    if not s.consent:
        return _ask(s, slot, probe + 1, "script")
    cap = _bound(s)
    if cap is not None:
        return _summary(dataclasses.replace(s, cap=cap))
    return dataclasses.replace(s, phase="pending", slot=slot, probe=probe, by="-", calls=s.calls + 1)


def _after(s: State, slot: str) -> State:
    """(e): the step after a finished slot."""
    if s.redo:
        return _summary(s)
    nxt = _NEXT[slot]
    kind = s.script.slot(nxt).kind
    if kind == "form":
        return dataclasses.replace(s, phase="form", slot=nxt, probe=0, by="-")
    if kind == "pick" and not s.has_course:
        return dataclasses.replace(s, phase="wait_course", slot=nxt, probe=0, by="-")
    if kind in ("pick", "text"):
        return _ask(s, nxt, 0, "script")
    return _summary(s)


def _model(s: State, outcome: str) -> State:
    if s.phase == "summary_pending":
        if outcome == "done":
            raise StepError("not_a_probe")
        return dataclasses.replace(s, phase="summary", by="model" if outcome == "ok" else "template")
    if outcome == "done":
        return _after(s, s.slot)
    return _ask(s, s.slot, s.probe + 1, "model" if outcome == "ok" else "script")


def advance(state: State, event: Mapping[str, Any]) -> State:
    s = state
    script = s.script
    if "consent" in event:
        s = dataclasses.replace(s, consent=bool(event["consent"]))
        if not s.consent and s.phase in PENDING:
            return _model(s, "fallback")  # (c), (h): the pending call is discarded
        return s
    if "attach" in event:
        s = dataclasses.replace(s, has_course=True)
        return _ask(s, "Q6", 0, "script") if s.phase == "wait_course" else s
    if "done_for_now" in event:
        if s.phase in SUMMARY:
            raise StepError("in_summary")
        return _summary(s)
    if "redo" in event:
        target = event["redo"]
        if s.phase != "summary":
            raise StepError("not_in_summary")
        kind = script.slot(target).kind if target in _NEXT or target == "Q8" else None
        if not (kind == "text" or target == "Q6"):
            raise StepError("not_redoable")
        if s.redos >= script.caps.redo_max:
            raise StepError("redo_limit")
        if target == "Q6" and not s.has_course:
            raise StepError("no_course")
        return dataclasses.replace(
            s, phase="ask", slot=target, probe=0, by="script", redo=True, redos=s.redos + 1,
            answered=s.answered - {target},
        )
    if "model" in event:
        if s.phase not in PENDING:
            raise StepError("not_pending")
        return _model(s, str(event["model"]))
    if s.phase in PENDING:
        raise StepError("pending")
    if "answer" in event:
        if s.phase != "ask" or event["answer"] != s.slot or script.slot(s.slot).kind != "text":
            raise StepError("step_stale")
        s = dataclasses.replace(s, turns=s.turns + 1, seconds=s.seconds + float(event.get("seconds", 0)))
        if s.probe == 0:
            s = dataclasses.replace(s, answered=s.answered | {s.slot})
        if s.probe < script.slot(s.slot).probe_cap:
            return _probe(s, s.slot, s.probe)
        return _after(s, s.slot)
    if "skip" in event:
        if s.phase != "ask" or event["skip"] != s.slot:
            raise StepError("step_stale")
        slot = script.slot(s.slot)
        if s.probe == 0 and not slot.skippable:
            raise StepError("not_skippable")
        return _after(s, s.slot)
    if "form" in event:
        if s.phase != "form" or event["form"] != s.slot:
            raise StepError("step_stale")
        return _after(s, s.slot)
    if "pick" in event:
        if s.phase != "ask" or event["pick"] != s.slot or s.slot != "Q6":
            raise StepError("step_stale")
        s = dataclasses.replace(s, turns=s.turns + 1, seconds=s.seconds + float(event.get("seconds", 0)))
        return _after(s, s.slot)
    raise StepError("step_stale")
