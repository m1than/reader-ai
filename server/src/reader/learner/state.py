"""Concept state as a pure function of the log (SRV-LEARNER FR-LEARNER-9, -10, -14; ADR-0041 Decision 3).

`replay` reads only the columns the server sets (INV-LEARNER-6); `Row` carries no client free data."""

from __future__ import annotations

import dataclasses
import uuid
import zoneinfo
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from reader.kb.registry import Registry, resolve
from reader.learner.rules import Rules

CardDue = Callable[[str], date | None]


@dataclass(frozen=True)
class Row:
    id: uuid.UUID
    seq: int
    recorded_at: datetime
    kind: str
    session_id: uuid.UUID
    session_kind: str | None
    cell_kind: str | None
    answer_type: str | None
    concepts: tuple[str, ...]
    outcome: str | None
    attempt: int | None
    served_as: str | None
    statement_id: str | None


@dataclass(frozen=True)
class Dispute:
    seq: int
    day: date
    qualified_ended: int


@dataclass(frozen=True)
class ConceptState:
    state: str
    streak: int
    error_run: int
    attempts: int
    last_counted_day: date | None
    mastered_interval_days: int | None
    disputed: Dispute | None


NEW = ConceptState("new", 0, 0, 0, None, None, None)


@dataclass(frozen=True)
class Transition:
    concept: str
    rule: str
    events: tuple[uuid.UUID, ...]
    cause: uuid.UUID
    seq: int
    session_id: uuid.UUID


@dataclass(frozen=True)
class State:
    concepts: dict[str, ConceptState]
    transitions: tuple[Transition, ...] = field(default=())


def zone_of(rules: Rules) -> zoneinfo.ZoneInfo:
    return zoneinfo.ZoneInfo(rules.day_zone)


def day_of(moment: datetime, rules: Rules) -> date:
    return moment.astimezone(zone_of(rules)).date()


def concept_state(state: State, concept: str) -> ConceptState:
    return state.concepts.get(concept, NEW)


def step(cs: ConceptState, outcome: str, rules: Rules) -> tuple[ConceptState, str | None]:
    """One counted event through the transition table (FR-LEARNER-10); the new state and the rule fired."""
    state = rules.state_alias.get(cs.state, cs.state)
    streak, error_run, attempts = cs.streak, cs.error_run, cs.attempts + 1
    new_state, rule, error_fired = state, None, False
    for op in rules.transitions[(state, outcome)]:
        if op == "streak_inc":
            streak += 1
        elif op == "streak_zero":
            streak = 0
        elif op == "error_inc":
            error_run += 1
        elif op == "error_zero":
            error_run = 0
        elif op == "error_set_1":
            error_run = 1
        elif op == "attempts_set_1":
            attempts = 1
        elif op == "to_mastered_if_streak" and streak >= rules.mastery_streak:
            new_state, rule = "mastered", "mastered.streak"
        elif op == "to_gap_if_error_run" and error_run >= rules.gap_error_run:
            new_state, rule, error_fired = "gap", "gap.error_run", True
        elif (
            op == "to_gap_if_attempts"
            and not error_fired
            and new_state != "gap"
            and attempts >= rules.gap_attempts
        ):
            new_state, rule = "gap", "gap.attempts"
        elif op == "to_learning":
            new_state = "learning"
            rule = "mastered.revoked" if state == "mastered" else rule
    if new_state != state and new_state in ("gap", "mastered"):
        error_run, attempts = 0, 0
    return dataclasses.replace(
        cs, state=new_state, streak=streak, error_run=error_run, attempts=attempts
    ), rule


def due_date(concept: str, cs: ConceptState, rules: Rules, card_due: CardDue | None = None) -> date | None:
    """FR-LEARNER-9: not due without a counted event; else the earliest card date, else the interval."""
    if cs.last_counted_day is None:
        return None
    if card_due is not None:
        found = card_due(concept)
        if found is not None:
            return found
    if cs.state == "mastered":
        days = cs.mastered_interval_days or rules.recheck.mastered_interval_start_days
    else:
        days = rules.recheck.min_days
    return cs.last_counted_day + timedelta(days=days)


def _counted(row: Row, rules: Rules) -> bool:
    c = rules.counted
    return (
        row.kind == c.kind
        and row.cell_kind == c.cell_kind
        and row.answer_type in c.answer_types
        and row.outcome in c.outcomes
        and row.attempt == c.attempt
    )


def _pretest(row: Row, rules: Rules) -> bool:
    p = rules.pretest
    return (
        row.kind == "answer"
        and row.cell_kind == p.cell_kind
        and row.answer_type in p.answer_types
        and row.outcome in ("correct", "wrong")
    )


def ordered(events: Iterable[Row]) -> list[Row]:
    """`seq` order; a row whose id was already seen is ignored."""
    seen: set[uuid.UUID] = set()
    out = []
    for row in sorted(events, key=lambda r: r.seq):
        if row.id not in seen:
            seen.add(row.id)
            out.append(row)
    return out


def canonical(registry: Registry, concept: str) -> str:
    return resolve(registry, concept) or concept


def replay(events: Iterable[Row], rules: Rules, registry: Registry, card_due: CardDue | None = None) -> State:
    del card_due  # due dates are read through due_date(); replay itself never needs them
    concepts: dict[str, ConceptState] = {}
    counted: dict[str, list[tuple[uuid.UUID, str]]] = {}
    qualifying: dict[str, set[uuid.UUID]] = {}
    transitions: list[Transition] = []
    recheck = rules.recheck
    for row in ordered(events):
        day = day_of(row.recorded_at, rules)
        names = list(dict.fromkeys(canonical(registry, c) for c in row.concepts))
        for concept in names:
            cs = concepts.get(concept, NEW)
            if row.kind == "answer" and _counted(row, rules):
                if (
                    row.served_as in rules.counted.day_rule_for_served_as
                    and cs.last_counted_day is not None
                    and day < cs.last_counted_day + timedelta(days=recheck.min_days)
                ):
                    continue
                history = counted.setdefault(concept, [])
                history.append((row.id, str(row.outcome)))
                before = cs
                cs, rule = step(cs, str(row.outcome), rules)
                interval = before.mastered_interval_days
                if rule == "mastered.streak":
                    interval = recheck.mastered_interval_start_days
                elif rule == "mastered.revoked":
                    interval = None
                elif (
                    before.state == "mastered"
                    and cs.state == "mastered"
                    and row.outcome == "correct"
                    and row.served_as == "recheck"
                    and interval is not None
                ):
                    interval = min(
                        interval * recheck.mastered_interval_factor, recheck.mastered_interval_max_days
                    )
                last = day if cs.last_counted_day is None else max(cs.last_counted_day, day)
                disputed = None if row.served_as == "dispute" else cs.disputed
                if disputed is None:
                    qualifying.pop(concept, None)
                cs = dataclasses.replace(
                    cs, last_counted_day=last, mastered_interval_days=interval, disputed=disputed
                )
                if rule is not None:
                    k = {
                        "gap.error_run": rules.gap_error_run,
                        "gap.attempts": before.attempts + 1,
                        "mastered.streak": rules.mastery_streak,
                        "mastered.revoked": 1,
                    }[rule]
                    cited = tuple(i for i, _ in history[-k:])
                    transitions.append(Transition(concept, rule, cited, row.id, row.seq, row.session_id))
            elif row.kind == "answer" and _pretest(row, rules) and cs.state == rules.pretest.from_state:
                cs = dataclasses.replace(cs, state=rules.pretest.to_state)
            elif row.kind == "dispute" and cs.disputed is None:
                cs = dataclasses.replace(cs, disputed=Dispute(row.seq, day, 0))
                qualifying[concept] = set()
            elif (
                row.kind == "serve"
                and row.served_as == "dispute"
                and cs.disputed is not None
                and row.seq > cs.disputed.seq
            ):
                qualifying.setdefault(concept, set()).add(row.session_id)
            else:
                continue
            concepts[concept] = cs
        if row.kind == "session_end":
            for concept, sessions in list(qualifying.items()):
                cs = concepts[concept]
                if row.session_id not in sessions or cs.disputed is None:
                    continue
                sessions.discard(row.session_id)
                ended = cs.disputed.qualified_ended + 1
                if ended >= rules.dispute.revert_after_sessions:
                    concepts[concept] = dataclasses.replace(cs, disputed=None)
                    del qualifying[concept]
                else:
                    concepts[concept] = dataclasses.replace(
                        cs, disputed=dataclasses.replace(cs.disputed, qualified_ended=ended)
                    )
    return State(concepts, tuple(transitions))


def as_row(data: Any) -> Row:
    """A `Row` from a mapping with the learner_events columns (extra columns ignored)."""
    values: dict[str, Any] = {f.name: data[f.name] for f in dataclasses.fields(Row)}
    values["concepts"] = tuple(values["concepts"])
    return Row(**values)
