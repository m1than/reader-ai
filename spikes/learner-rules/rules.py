"""Spike learner-rules: ADR-0041 Decision 3 applied to a learner_events log, and the spike's own measures.

Input: events as dicts (one line each of an events.jsonl). Fields read:
  id, seq, day (calendar day index in the learner's time zone), session, session_kind (lesson | review),
  served_as (part 1: lesson | recheck | review; part 1b: in_lesson | recheck | review), kind, cell_kind (check |
  diagnostic | ...), item, concepts, outcome.
Part 1 logs carry `session_kind` and `served_as` on each answer. Part 1b logs follow ADR-0043 Decision 3: `derive`
sets both from the log's own `session_start` and `serve` rows, as part 2 will on the real log; `probes` is
Decision 1's gap-flag probe; `day_of` derives `day` from `recorded_at` in Asia/Dubai (the owner's zone).
The false-alarm measure (`flags`, `gap_window`) is part 1's: on a 1b log it treats a re-check answered inside a
review session as that session serving the concept.

Every measure is causal (a unit's fields depend only on events up to it), so a log is replayed once over its whole
length and a window [0, end_day) is evaluated from the stored days; check.py compares that against replaying the
truncated log.

Never imported by shipped code. Standard library only.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

Event = dict[str, Any]

WHEEL_ATTEMPTS = 10  # ADR-0041: counted attempts >= 10 without mastery -> gap (Beck & Gong 2013)
MACHINE_GRADED = frozenset({"choice", "number", "exact"})  # ADR-0041 Decision 1 answer types; `self` is not


def wilson_lower(hits: int, n: int, z: float = 1.959963984540054) -> float:
    if n == 0:
        return 0.0
    p = hits / n
    den = 1 + z * z / n
    centre = p + z * z / (2 * n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (centre - half) / den


def normalise(events: Iterable[Event]) -> list[Event]:
    """Insert-or-ignore by id (first delivery wins), then the server order: seq."""
    seen: dict[str, Event] = {}
    for e in events:
        seen.setdefault(str(e["id"]), e)
    return sorted(seen.values(), key=lambda e: int(e["seq"]))


DAY_ZONE = "Asia/Dubai"  # the owner's zone for the 1-day rule (docs/decisions/2026-12-04-owner-confirm-3.md, Q3)


def day_of(recorded_at: str, zone: str = DAY_ZONE) -> date:
    """The calendar day of an ISO-8601 timestamp with an offset, in `zone`: the day of the 1-day rule (part 2)."""
    return datetime.fromisoformat(recorded_at).astimezone(ZoneInfo(zone)).date()


class Refused(ValueError):
    """An answer ADR-0043 Decision 3 makes the server refuse: no `serve` row and not an in-lesson answer."""


def derive(events: Iterable[Event]) -> list[Event]:
    """ADR-0043 Decision 3, read from the log alone: every event of a session gets the `session_kind` of its first
    `session_start` row (a retried start inserts nothing); an answer gets the `served_as` of its session's `serve`
    row for that item, else `in_lesson` if the session is a lesson session, else it is refused. Values an answer
    row carries itself are ignored: the server, not the client, is their source. Returns new dicts in `seq` order."""
    evs = normalise(events)
    kind: dict[str, str] = {}
    serve: dict[tuple[str, str], str] = {}
    for e in evs:
        if e["kind"] == "session_start":
            kind.setdefault(str(e["session"]), str(e["session_kind"]))
        elif e["kind"] == "serve":
            serve.setdefault((str(e["session"]), str(e["item"])), str(e["served_as"]))
    out: list[Event] = []
    for e in evs:
        d = dict(e)
        s = str(e["session"])
        if s not in kind:
            raise Refused(f"{e['id']}: session {s} has no session_start")
        d["session_kind"] = kind[s]
        if e["kind"] == "answer":
            sa = serve.get((s, str(e["item"])))
            if sa is None and kind[s] != "lesson":
                raise Refused(f"{e['id']}: no serve row in a {kind[s]} session")
            d["served_as"] = sa if sa is not None else "in_lesson"
        elif e["kind"] != "serve":
            d["served_as"] = ""
        out.append(d)
    return out


def counted(events: Sequence[Event]) -> list[Event]:
    """ADR-0041 Decision 3, "What counts": machine-graded check answers, first non-skipped attempt per
    (item, session); a re-check only if >= 1 calendar day after the concept's last counted event."""
    out: list[Event] = []
    used: set[tuple[str, str]] = set()
    last_day: dict[str, int] = {}
    for e in events:
        if e["kind"] != "answer" or e.get("cell_kind") != "check" or e.get("outcome") not in ("correct", "wrong"):
            continue
        if e.get("answer_type") not in MACHINE_GRADED:  # self-graded answers feed FSRS only
            continue
        key = (str(e["item"]), str(e["session"]))
        if key in used:
            continue
        concept = str(e["concepts"][0])
        if e.get("served_as") == "recheck" and concept in last_day and int(e["day"]) < last_day[concept] + 1:
            continue
        used.add(key)
        last_day[concept] = int(e["day"])
        out.append(e)
    return out


@dataclass
class ConceptState:
    state: str = "new"
    streak: int = 0
    err_run: int = 0
    attempts: int = 0


@dataclass
class Transition:
    seq: int
    concept: str
    day: int
    session: str
    to: str  # mastered | gap | learning (revocation)
    why: str  # streak | error_run | attempts | revocation
    src: str = ""  # the state before (learning | gap | mastered)
    served_as: str = ""  # of the deciding answer: (in_)lesson | recheck | review


@dataclass
class Replay:
    states: dict[str, ConceptState] = field(default_factory=dict)
    transitions: list[Transition] = field(default_factory=list)


def step(cs: ConceptState, correct: bool, streak_len: int, error_run: int) -> str | None:
    """One counted outcome through ADR-0041's transition table. Returns the reason of a state change, if any."""
    if cs.state == "new":
        cs.state = "learning"
    if cs.state == "learning":
        cs.attempts += 1
        if correct:
            cs.streak += 1
            cs.err_run = 0
            if cs.streak >= streak_len:
                cs.state, cs.err_run, cs.attempts = "mastered", 0, 0
                return "streak"
            return None
        cs.streak = 0
        cs.err_run += 1
        if cs.err_run >= error_run:
            cs.state, cs.err_run, cs.attempts = "gap", 0, 0
            return "error_run"
        if cs.attempts >= WHEEL_ATTEMPTS:
            cs.state, cs.err_run, cs.attempts = "gap", 0, 0
            return "attempts"
        return None
    if cs.state == "mastered":
        if correct:
            return None
        # Revocation. The ADR sets streak 0 and error run 1; the attempt count restarts at this answer (chosen here).
        cs.state, cs.streak, cs.err_run, cs.attempts = "learning", 0, 1, 1
        return "revocation"
    # gap: the only way out is a streak.
    if correct:
        cs.streak += 1
        cs.err_run = 0
        if cs.streak >= streak_len:
            cs.state, cs.err_run, cs.attempts = "mastered", 0, 0
            return "streak"
        return None
    cs.streak = 0
    return None


def replay(events: Iterable[Event], streak_len: int = 3, error_run: int = 2) -> Replay:
    r = Replay()
    for e in counted(normalise(events)):
        c = str(e["concepts"][0])
        cs = r.states.setdefault(c, ConceptState())
        src = "learning" if cs.state == "new" else cs.state
        why = step(cs, e["outcome"] == "correct", streak_len, error_run)
        if why is not None:
            r.transitions.append(Transition(
                int(e["seq"]), c, int(e["day"]), str(e["session"]), cs.state, why, src, str(e.get("served_as", ""))
            ))
    return r


@dataclass(frozen=True)
class Answer:
    seq: int
    day: int
    correct: bool
    reserved: bool  # the item had been answered before (re-served), else first exposure


@dataclass(frozen=True)
class Decision:
    """A `mastered` decision and its next counted item on that concept at least 1 calendar day later (or None)."""

    concept: str
    seq: int
    day: int
    nxt: Answer | None
    src: str = ""  # learning | gap
    served_as: str = ""  # of the deciding answer


@dataclass(frozen=True)
class Flag:
    """A `gap` flag; the days of the later study days (distinct days of later lesson sessions); its next two counted
    answers on the concept; the seq of the first review session serving the concept after the flag."""

    concept: str
    seq: int
    day: int
    why: str
    later_days: tuple[int, ...]
    nxt: tuple[Answer, ...]
    first_review_seq: int | None


def _index(events: Sequence[Event]) -> tuple[list[Event], dict[str, list[Event]], dict[int, bool]]:
    cnt = counted(events)
    by_concept: dict[str, list[Event]] = {}
    for e in cnt:
        by_concept.setdefault(str(e["concepts"][0]), []).append(e)
    first_answer: dict[str, int] = {}
    reserved: dict[int, bool] = {}
    for e in events:
        if e["kind"] == "answer":
            first_answer.setdefault(str(e["item"]), int(e["seq"]))
            reserved[int(e["seq"])] = first_answer[str(e["item"])] < int(e["seq"])
    return cnt, by_concept, reserved


def decisions(events: Iterable[Event], streak_len: int) -> list[Decision]:
    evs = normalise(events)
    _, by_concept, reserved = _index(evs)
    out: list[Decision] = []
    for t in replay(evs, streak_len).transitions:
        if t.to != "mastered":
            continue
        nxt = next(
            (e for e in by_concept[t.concept] if int(e["seq"]) > t.seq and int(e["day"]) >= t.day + 1), None
        )
        ans = None if nxt is None else Answer(
            int(nxt["seq"]), int(nxt["day"]), nxt["outcome"] == "correct", reserved[int(nxt["seq"])]
        )
        out.append(Decision(t.concept, t.seq, t.day, ans, t.src, t.served_as))
    return out


def flags(events: Iterable[Event], streak_len: int = 3, error_run: int = 2) -> list[Flag]:
    evs = normalise(events)
    _, by_concept, reserved = _index(evs)
    study_day_first_seq: dict[int, int] = {}
    review_starts: dict[str, list[int]] = {}
    seen_review: set[tuple[str, str]] = set()
    for e in evs:
        if e.get("session_kind") == "review":
            if e["kind"] != "answer":  # 1b: a review session's session_start and serve rows (part 1 had none)
                continue
            key = (str(e["concepts"][0]), str(e["session"]))
            if key not in seen_review:
                seen_review.add(key)
                review_starts.setdefault(key[0], []).append(int(e["seq"]))
        else:
            study_day_first_seq.setdefault(int(e["day"]), int(e["seq"]))
    out: list[Flag] = []
    for t in replay(evs, streak_len, error_run).transitions:
        if t.to != "gap":
            continue
        later = tuple(sorted(d for d, s in study_day_first_seq.items() if d > t.day and s > t.seq))
        nxt = tuple(
            Answer(int(e["seq"]), int(e["day"]), e["outcome"] == "correct", reserved[int(e["seq"])])
            for e in [e for e in by_concept[t.concept] if int(e["seq"]) > t.seq][:2]
        )
        rv = next((s for s in review_starts.get(t.concept, []) if s > t.seq), None)
        out.append(Flag(t.concept, t.seq, t.day, t.why, later, nxt, rv))
    return out


@dataclass(frozen=True)
class MasteryWindow:
    n: int  # uncensored decisions
    hits: int
    censored: int
    reserved_n: int
    reserved_hits: int
    first_n: int
    first_hits: int


def mastery_window(ds: Sequence[Decision], end_day: int) -> MasteryWindow:
    inw = [d for d in ds if d.day < end_day]
    unc = [d.nxt for d in inw if d.nxt is not None and d.nxt.day < end_day]
    res = [a for a in unc if a is not None and a.reserved]
    first = [a for a in unc if a is not None and not a.reserved]
    return MasteryWindow(
        len(unc), sum(1 for a in unc if a is not None and a.correct), len(inw) - len(unc),
        len(res), sum(1 for a in res if a.correct), len(first), sum(1 for a in first if a.correct),
    )


@dataclass(frozen=True)
class FlagVerdict:
    flag: Flag
    excluded: bool  # fewer than 2 later study days in the window
    short: bool = False  # included, fewer than 2 later counted answers in the window: not a false alarm
    review_between: bool = False
    false_alarm: bool = False


def gap_window(fs: Sequence[Flag], end_day: int) -> list[FlagVerdict]:
    """ADR-0041: a flag is a false alarm when two counted correct answers on the concept follow it with no review
    session in between; flags followed by fewer than 2 later sessions are excluded. Operationalised as: the next two
    counted answers are both correct, and no review session serving the concept started at or before the second."""
    out: list[FlagVerdict] = []
    for f in fs:
        if f.day >= end_day:
            continue
        if sum(1 for d in f.later_days if d < end_day) < 2:
            out.append(FlagVerdict(f, True))
            continue
        nxt = [a for a in f.nxt if a.day < end_day]
        if len(nxt) < 2:
            out.append(FlagVerdict(f, False, True))
            continue
        between = f.first_review_seq is not None and f.first_review_seq <= nxt[1].seq
        out.append(FlagVerdict(f, False, False, between, all(a.correct for a in nxt) and not between))
    return out


@dataclass(frozen=True)
class Probe:
    """ADR-0043 Decision 1: a gap flag's probe is the concept's first counted answer with `served_as = recheck`
    after the flag, answered before any `review` answer on that concept. Without a probe, `review_day` is the day of
    the first review answer after the flag (review first), or None (no re-check yet). `disputed first` is not
    simulated."""

    concept: str
    seq: int
    day: int
    probe: Answer | None
    review_day: int | None = None


def probes(events: Iterable[Event], streak_len: int = 3, error_run: int = 2) -> list[Probe]:
    """Every gap flag of a derived log (`derive`) with its probe, in flag order. Causal: a probe or a review is read
    in a window [0, end) only if its day is < end (`probe_window`)."""
    evs = normalise(events)
    _, by_concept, reserved = _index(evs)
    review: dict[str, list[Event]] = {}
    for e in evs:
        if e["kind"] == "answer" and e.get("served_as") == "review":
            review.setdefault(str(e["concepts"][0]), []).append(e)
    out: list[Probe] = []
    for t in replay(evs, streak_len, error_run).transitions:
        if t.to != "gap":
            continue
        rc = next((e for e in by_concept[t.concept] if int(e["seq"]) > t.seq and e.get("served_as") == "recheck"),
                  None)
        rv = next((e for e in review.get(t.concept, []) if int(e["seq"]) > t.seq), None)
        if rc is not None and (rv is None or int(rc["seq"]) < int(rv["seq"])):
            a = Answer(int(rc["seq"]), int(rc["day"]), rc["outcome"] == "correct", reserved[int(rc["seq"])])
            out.append(Probe(t.concept, t.seq, t.day, a))
        else:
            out.append(Probe(t.concept, t.seq, t.day, None, None if rv is None else int(rv["day"])))
    return out


def probe_window(ps: Sequence[Probe], end_day: int) -> list[tuple[Probe, str]]:
    """Flags raised before `end_day`, each with its status in [0, end): `probed`, `review_first` or `no_recheck`."""
    out: list[tuple[Probe, str]] = []
    for p in ps:
        if p.day >= end_day:
            continue
        if p.probe is not None and p.probe.day < end_day:
            out.append((p, "probed"))
        elif p.review_day is not None and p.review_day < end_day:
            out.append((p, "review_first"))
        else:
            out.append((p, "no_recheck"))
    return out
