"""Spike learner-rules: a simulated learner on ADR-0041's schedule, writing a learner_events-shaped log.

Every parameter is an assumption stated in README.md ("Simulated learner"), not a measurement of the owner.
The live system runs the rules at streak 3 and error run 2 (ADR-0041's chosen values); those live states drive the
re-check scheduler and the review sessions. The truth sidecar records, for each answer, whether the simulated
learner knew the concept just before answering.

Never imported by shipped code. Standard library only.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any

from rules import ConceptState, Event, step

PRIORITY = {"gap": 0, "learning": 1, "mastered": 2}


@dataclass(frozen=True)
class Params:
    weeks: int = 26  # upper bound; sessions stop when the course ends
    lessons: int = 23  # the pilot's lessons (pilot/bashir/course.yaml)
    sessions_per_week: int = 7  # study days per calendar week (1 session a day)
    lesson_sessions: tuple[int, ...] = (3, 4)  # alternating: mean 3.5 sessions per lesson (spikes/study-rate)
    teaches: int = 8  # concepts per lesson (ADR-0041 cap 10)
    items_per_concept: int = 2  # check items per concept (ADR-0041 minimum 2)
    recheck_cap: int = 5
    review_cap: int = 10
    p_decline: float = 0.0  # a review session is not taken (declined, or no free minute)
    p_prior: float = 0.3  # known before the lesson
    p_read: float = 0.7  # learned by studying the lesson, before its check
    p_feedback: float = 0.3  # learned from the key shown after a wrong answer, if not known
    p_review: float = 0.6  # learned in a review session, if not known
    guess: float = 0.2  # correct while not known
    slip: float = 0.10  # wrong while known
    forget: float = 0.01  # per calendar day since the concept was last practised
    # Part 1b (README "Part 1b"): "adr0041" is part 1's schedule, unchanged; "adr0043" is ADR-0043 Decision 3's
    # serving model (a review session of its own, server-written `serve` rows, re-checks first in every session).
    serving: str = "adr0041"
    reserved_mastered: int = 0  # re-check slots reserved for due `mastered` concepts (ADR-0043 Decision 4, H-cap)
    review_first: bool = True  # 1b: on a review day the review session is opened before the lesson session


@dataclass
class Sim:
    p: Params
    rng: random.Random
    events: list[Event] = field(default_factory=list)
    truth: dict[int, bool] = field(default_factory=dict)  # seq -> known just before the answer
    known: dict[str, bool] = field(default_factory=dict)
    last_practice: dict[str, int] = field(default_factory=dict)
    live: dict[str, ConceptState] = field(default_factory=dict)
    last_counted_day: dict[str, int] = field(default_factory=dict)
    mastered_interval: dict[str, int] = field(default_factory=dict)
    items: dict[str, list[str]] = field(default_factory=dict)
    item_last_answer: dict[str, int] = field(default_factory=dict)
    pending_review: list[str] = field(default_factory=list)
    seq: int = 0
    last_day: int = -1  # day of the course's last session
    served: dict[int, str] = field(default_factory=dict)  # 1b: answer seq -> the sim's own served_as (check.py)
    slots: list[tuple[int, int]] = field(default_factory=list)  # 1b: (due mastered, mastered served) per session

    def emit(self, e: Event) -> None:
        self.seq += 1
        e.update({"id": f"e{self.seq}", "seq": self.seq})
        self.events.append(e)

    def decay(self, c: str, day: int) -> None:
        if self.known.get(c) and c in self.last_practice:
            for _ in range(day - self.last_practice[c]):
                if self.rng.random() < self.p.forget:
                    self.known[c] = False
                    break
        self.last_practice[c] = day

    def answer(self, c: str, item: str, day: int, session: str, session_kind: str, served_as: str) -> None:
        self.decay(c, day)
        k = self.known[c]
        correct = self.rng.random() < ((1 - self.p.slip) if k else self.p.guess)
        if self.p.serving == "adr0043":
            # The server sets served_as and session_kind (ADR-0043 Decision 3): the answer row carries neither, and
            # rules.derive() reads them from the session's `session_start` and `serve` rows.
            self.emit({
                "day": day, "session": session, "kind": "answer", "cell_kind": "check", "answer_type": "choice",
                "item": item, "concepts": [c], "outcome": "correct" if correct else "wrong",
            })
            self.served[self.seq] = served_as
        else:
            self.emit({
                "day": day, "session": session, "session_kind": session_kind, "served_as": served_as,
                "kind": "answer", "cell_kind": "check", "answer_type": "choice", "item": item, "concepts": [c],
                "outcome": "correct" if correct else "wrong",
            })
        self.truth[self.seq] = k
        self.item_last_answer[item] = self.seq
        # Live rules: every simulated check answer is a first attempt per (item, session) and re-checks are served
        # only when due (>= 1 day), so each answer is counted; check.py pins live state == rules.replay().
        self.last_counted_day[c] = day
        cs = self.live.setdefault(c, ConceptState())
        before = cs.state
        why = step(cs, correct, 3, 2)
        if why == "streak":
            self.mastered_interval[c] = 1
        elif before == "mastered" and cs.state == "mastered":
            self.mastered_interval[c] *= 2
        if why in ("error_run", "attempts") and not (self.p.serving == "adr0043" and c in self.pending_review):
            self.pending_review.append(c)  # 1b: a concept re-flagged while its review waits is queued once
        if not correct and not self.known[c] and self.rng.random() < self.p.p_feedback:
            self.known[c] = True

    def due(self, c: str) -> int:
        cs = self.live[c]
        gap = self.mastered_interval.get(c, 1) if cs.state == "mastered" else 1
        return self.last_counted_day[c] + gap

    def schedule(self, day: int) -> list[str]:
        """Due re-checks for a session opened now (ADR-0041 order: gap, learning, mastered; oldest due first), with
        `reserved_mastered` of the cap taken first by the oldest due `mastered` concepts; unused reserved slots go
        to the others. Served in the ADR-0041 order."""
        due = [c for c, cs in self.live.items() if cs.state in PRIORITY and self.due(c) <= day]
        order = sorted(due, key=lambda c: (PRIORITY[self.live[c].state], self.due(c)))
        mastered = [c for c in order if self.live[c].state == "mastered"]
        first = mastered[: min(self.p.reserved_mastered, self.p.recheck_cap)]
        rest = [c for c in order if c not in first][: self.p.recheck_cap - len(first)]
        chosen = [c for c in order if c in first or c in rest]
        self.slots.append((len(mastered), sum(1 for c in chosen if self.live[c].state == "mastered")))
        return chosen

    def open(self, day: int, sid: str, kind: str, rows: list[tuple[str, str, str]]) -> None:
        """`session_start` with its server-set kind, then one `serve` row per scheduled (concept, item, served_as)."""
        self.emit({"day": day, "session": sid, "session_kind": kind, "kind": "session_start", "concepts": []})
        for c, item, served_as in rows:
            self.emit({"day": day, "session": sid, "kind": "serve", "item": item, "concepts": [c],
                       "served_as": served_as})

    def recheck_item(self, c: str) -> str:
        return min(self.items[c], key=lambda i: self.item_last_answer.get(i, 0))

    def session_1b(self, day: int, sid: str, lesson: tuple[int, int]) -> None:
        """ADR-0043 Decision 3. A study day with earlier flags waiting (and the review not declined) has a review
        session and the lesson session, the review first unless `review_first` is False (README, part 1b); each
        session schedules its due re-checks before anything else."""
        to_review = list(self.pending_review)  # flags of earlier sessions only, as in part 1
        take = bool(to_review) and not self.rng.random() < self.p.p_decline
        if to_review and not take:
            for c in to_review:
                self.pending_review.remove(c)
        if take and self.p.review_first:
            self.review_session(day, f"{sid}r", to_review)
        self.lesson_session(day, sid, lesson)
        if take and not self.p.review_first:
            self.review_session(day, f"{sid}r", to_review)

    def review_session(self, day: int, rid: str, to_review: list[str]) -> None:
        rechecks = [(c, self.recheck_item(c)) for c in self.schedule(day)]
        taken = {i for _, i in rechecks}
        budget, review = self.p.review_cap, []
        for c in to_review:
            items = [i for i in self.items[c] if i not in taken]
            if len(items) > budget:
                break
            budget -= len(items)
            self.pending_review.remove(c)
            review.append((c, items))
        self.open(day, rid, "review", [(c, i, "recheck") for c, i in rechecks]
                  + [(c, i, "review") for c, items in review for i in items])
        for c, item in rechecks:
            self.answer(c, item, day, rid, "review", "recheck")
        for c, items in review:
            self.decay(c, day)
            if not self.known[c] and self.rng.random() < self.p.p_review:
                self.known[c] = True
            for item in items:
                self.answer(c, item, day, rid, "review", "review")

    def lesson_session(self, day: int, sid: str, lesson: tuple[int, int]) -> None:
        rechecks = [(c, self.recheck_item(c)) for c in self.schedule(day)]
        self.open(day, sid, "lesson", [(c, i, "recheck") for c, i in rechecks])
        for c, item in rechecks:
            self.answer(c, item, day, sid, "lesson", "recheck")
        index, part = lesson
        concepts = [f"L{index}c{j}" for j in range(self.p.teaches)]
        if part == 0:
            for c in concepts:
                self.known[c] = self.rng.random() < self.p.p_prior
                self.last_practice[c] = day
                self.items[c] = [f"{c}i{n}" for n in range(self.p.items_per_concept)]
        if part == self.lesson_len(index) - 1:
            for c in concepts:
                self.decay(c, day)
                if not self.known[c] and self.rng.random() < self.p.p_read:
                    self.known[c] = True
            for c in concepts:
                for item in self.items[c]:
                    self.answer(c, item, day, sid, "lesson", "in_lesson")

    def session(self, day: int, sid: str, lesson: tuple[int, int]) -> None:
        if self.p.serving == "adr0043":
            self.session_1b(day, sid, lesson)
            return
        self.emit({"day": day, "session": sid, "session_kind": "lesson", "served_as": "", "kind": "session_start",
                   "concepts": []})
        # Flags of earlier sessions only: learner.diagnose runs after session_end (ADR-0041 Decisions 2 and 5).
        to_review = list(self.pending_review)
        # 1. Re-checks at session start: gap, then learning, then mastered; oldest due date first; cap 5.
        due = [c for c, cs in self.live.items() if cs.state in PRIORITY and self.due(c) <= day]
        due.sort(key=lambda c: (PRIORITY[self.live[c].state], self.due(c)))
        for c in due[: self.p.recheck_cap]:
            item = min(self.items[c], key=lambda i: self.item_last_answer.get(i, 0))
            self.answer(c, item, day, sid, "lesson", "recheck")
        # 2. A review session for the earlier flags: whole concepts, at most 10 items; the rest wait for the next.
        if to_review:
            if self.rng.random() < self.p.p_decline:
                for c in to_review:
                    self.pending_review.remove(c)
            else:
                rid = f"{sid}r"
                budget = self.p.review_cap
                for c in to_review:
                    n = len(self.items[c])
                    if n > budget:
                        break
                    budget -= n
                    self.pending_review.remove(c)
                    self.decay(c, day)
                    if not self.known[c] and self.rng.random() < self.p.p_review:
                        self.known[c] = True
                    for item in self.items[c]:
                        self.answer(c, item, day, rid, "review", "review")
        # 3. The lesson; its check cell closes its last session.
        index, part = lesson
        concepts = [f"L{index}c{j}" for j in range(self.p.teaches)]
        if part == 0:
            for c in concepts:
                self.known[c] = self.rng.random() < self.p.p_prior
                self.last_practice[c] = day
                self.items[c] = [f"{c}i{n}" for n in range(self.p.items_per_concept)]
        if part == self.lesson_len(index) - 1:
            for c in concepts:
                self.decay(c, day)
                if not self.known[c] and self.rng.random() < self.p.p_read:
                    self.known[c] = True
            for c in concepts:
                for item in self.items[c]:
                    self.answer(c, item, day, sid, "lesson", "lesson")

    def lesson_len(self, index: int) -> int:
        return self.p.lesson_sessions[index % len(self.p.lesson_sessions)]

    def run(self) -> None:
        lesson, part = 0, 0
        for day in range(self.p.weeks * 7):
            if lesson >= self.p.lessons:
                break  # the course is over; the learner stops (README, simulated learner)
            if day % 7 >= self.p.sessions_per_week:
                continue
            self.session(day, f"s{day}", (lesson, part))
            self.last_day = day
            part += 1
            if part == self.lesson_len(lesson):
                lesson, part = lesson + 1, 0


def simulate(p: Params, seed: int) -> tuple[list[Event], dict[int, bool], int]:
    """The log, the truth sidecar and the course's last day."""
    s = Sim(p, random.Random(seed))
    s.run()
    return s.events, s.truth, s.last_day


def describe(p: Params) -> dict[str, Any]:
    return {k: getattr(p, k) for k in p.__dataclass_fields__}
