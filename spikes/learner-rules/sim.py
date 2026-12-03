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
    weeks: int = 26
    sessions_per_week: int = 7  # study days per calendar week (1 session a day)
    lesson_sessions: tuple[int, ...] = (3, 4)  # alternating: mean 3.5 sessions per lesson (spikes/study-rate)
    teaches: int = 8  # concepts per lesson (ADR-0041 cap 10)
    items_per_concept: int = 2  # check items per concept (ADR-0041 minimum 2)
    recheck_cap: int = 5
    review_cap: int = 10
    p_prior: float = 0.3  # known before the lesson
    p_read: float = 0.7  # learned by studying the lesson, before its check
    p_feedback: float = 0.3  # learned from the key shown after a counted answer, if not known
    p_review: float = 0.6  # learned in a review session, if not known
    guess: float = 0.2  # correct while not known
    slip: float = 0.10  # wrong while known
    forget: float = 0.01  # per calendar day since the concept was last practised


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
        self.seq += 1
        self.truth[self.seq] = k
        self.events.append(
            {
                "id": f"e{self.seq}", "seq": self.seq, "day": day, "session": session, "session_kind": session_kind,
                "served_as": served_as, "kind": "answer", "cell_kind": "check", "item": item, "concepts": [c],
                "outcome": "correct" if correct else "wrong",
            }
        )
        self.item_last_answer[item] = self.seq
        # Live rules: in the simulator every check answer is a first attempt per (item, session) and re-checks are
        # served only when due (>= 1 day), so each answer is counted; rules.counted() re-derives that from the log.
        self.last_counted_day[c] = day
        cs = self.live.setdefault(c, ConceptState())
        before = cs.state
        why = step(cs, correct, 3, 2)
        if why == "streak":
            self.mastered_interval[c] = 1
        elif before == "mastered" and cs.state == "mastered":
            self.mastered_interval[c] *= 2
        if why in ("error_run", "attempts"):
            self.pending_review.append(c)
        if not correct and not self.known[c] and self.rng.random() < self.p.p_feedback:
            self.known[c] = True

    def due(self, c: str) -> int:
        cs = self.live[c]
        gap = self.mastered_interval.get(c, 1) if cs.state == "mastered" else 1
        return self.last_counted_day[c] + gap

    def session(self, day: int, sid: str, lesson: tuple[int, int] | None) -> None:
        # 1. Re-checks at session start: gap, then learning, then mastered; oldest due date first; cap 5.
        due = [c for c, cs in self.live.items() if cs.state in PRIORITY and self.due(c) <= day]
        due.sort(key=lambda c: (PRIORITY[self.live[c].state], self.due(c)))
        for c in due[: self.p.recheck_cap]:
            item = min(self.items[c], key=lambda i: self.item_last_answer.get(i, 0))
            self.answer(c, item, day, sid, "lesson", "recheck")
        # 2. A review session for concepts flagged since the last one (the diagnosis lands by the next session).
        if self.pending_review:
            rid = f"{sid}r"
            budget = self.p.review_cap
            for c in list(self.pending_review):
                if budget <= 0:
                    break
                self.pending_review.remove(c)
                self.decay(c, day)
                if not self.known[c] and self.rng.random() < self.p.p_review:
                    self.known[c] = True
                for item in self.items[c][:budget]:
                    self.answer(c, item, day, rid, "review", "review")
                    budget -= 1
        # 3. The lesson; its check cell closes its last session.
        if lesson is not None:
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
            if day % 7 >= self.p.sessions_per_week:
                continue
            self.session(day, f"s{day}", (lesson, part))
            part += 1
            if part == self.lesson_len(lesson):
                lesson, part = lesson + 1, 0


def simulate(p: Params, seed: int) -> tuple[list[Event], dict[int, bool]]:
    s = Sim(p, random.Random(seed))
    s.run()
    return s.events, s.truth


def describe(p: Params) -> dict[str, Any]:
    return {k: getattr(p, k) for k in p.__dataclass_fields__}
