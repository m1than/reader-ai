"""Spike learner-rules: harness checks (criterion H in README.md). Exits non-zero on the first failure.

Usage: python3 -I spikes/learner-rules/check.py
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from rules import (  # noqa: E402
    ConceptState, Event, decisions, flags, gap_window, mastery_window, replay, step, wilson_lower,
)
from sim import Params, simulate  # noqa: E402


def ok(cond: bool, what: str) -> None:
    if not cond:
        sys.exit(f"FAIL {what}")
    print(f"ok   {what}")


def run_table(outcomes: str, streak_len: int = 3, error_run: int = 2) -> list[tuple[str, str | None]]:
    cs = ConceptState()
    out: list[tuple[str, str | None]] = []
    for o in outcomes:
        why = step(cs, o == "c", streak_len, error_run)
        out.append((cs.state, why))
    return out


def ev(seq: int, day: int, session: str, item: str, outcome: str, served_as: str = "lesson", concept: str = "x",
       kind: str = "answer", cell_kind: str = "check", session_kind: str = "lesson") -> Event:
    return {"id": f"e{seq}", "seq": seq, "day": day, "session": session, "session_kind": session_kind,
            "served_as": served_as, "kind": kind, "cell_kind": cell_kind, "item": item, "concepts": [concept],
            "outcome": outcome}


def main() -> None:
    # Transition table vectors (ADR-0041 Decision 3).
    ok([s for s, _ in run_table("ccc")] == ["learning", "learning", "mastered"], "3 correct -> mastered")
    ok(run_table("ww")[-1] == ("gap", "error_run"), "2 consecutive wrong -> gap (error run)")
    ok(run_table("wcwcwcwcwc")[-1] == ("learning", None), "alternating 10: streak and error run never reach")
    ok(run_table("wcwcwcwcww")[-1] == ("gap", "error_run"), "error run wins at the 10th when it is the 2nd wrong")
    ok(run_table("cwcwcwcwcw")[-1] == ("gap", "attempts"), "10 attempts without mastery -> gap (attempts)")
    ok(run_table("cccw")[-1] == ("learning", "revocation"), "mastered + wrong -> learning (revocation)")
    cs = ConceptState()
    for o in "cccw":
        step(cs, o == "c", 3, 2)
    ok((cs.streak, cs.err_run) == (0, 1), "revocation: streak 0, error run 1")
    ok(run_table("cccwW".lower())[-1] == ("gap", "error_run"), "revoked then wrong -> gap")
    ok(run_table("wwcwccc")[-1] == ("mastered", "streak") and run_table("wwcwcc")[-1][0] == "gap",
       "gap: a wrong resets the streak; 3 in a row is the only exit")
    ok(run_table("cc", 2)[-1] == ("mastered", "streak"), "streak length is a parameter")
    ok(run_table("www", 3, 3)[-1] == ("gap", "error_run") and run_table("ww", 3, 3)[-1][0] == "learning",
       "error run is a parameter")
    ok(abs(wilson_lower(29, 30) - 0.8333) < 5e-4 and abs(wilson_lower(28, 30) - 0.7868) < 5e-4,
       "Wilson lower bound: 29/30 = 0.833, 28/30 = 0.787 (ADR-0041 quotes 0.83 and 0.79)")

    # What counts.
    log = [
        ev(1, 0, "s0", "a", "correct"),
        ev(2, 0, "s0", "a", "wrong"),  # second attempt of item a in s0: not counted
        ev(3, 0, "s0", "b", "skipped"),  # skipped: not counted, does not use the first attempt
        ev(4, 0, "s0", "b", "correct"),
        ev(5, 0, "s0", "c", "correct", cell_kind="diagnostic"),  # pretest: not counted
        ev(6, 0, "s0r", "a", "correct", served_as="recheck"),  # re-check on the same day: not counted
        ev(7, 1, "s1", "a", "correct", served_as="recheck"),  # re-check a day later: counted -> mastered
    ]
    r = replay(log)
    ok([t.seq for t in r.transitions] == [7] and r.states["x"].state == "mastered", "what counts (5 cases)")

    # Idempotency and order: duplicate and reordered deliveries give the same transitions.
    events, _ = simulate(Params(weeks=8), 7)
    base = replay(events).transitions
    noisy = events + random.Random(1).sample(events, len(events) // 3)
    random.Random(2).shuffle(noisy)
    ok(replay(noisy).transitions == base, "duplicates and reordering change nothing")

    # Causality: evaluating a window of the full log equals replaying the truncated log.
    events, _ = simulate(Params(weeks=26), 11)
    full_d, full_f = decisions(events, 3), flags(events)
    for weeks in (2, 4, 9, 26):
        end = weeks * 7
        cut = [e for e in events if e["day"] < end]
        ok(mastery_window(full_d, end) == mastery_window(decisions(cut, 3), end), f"mastery window causal at {weeks} w")
        ok([(v.excluded, v.short, v.review_between, v.false_alarm) for v in gap_window(full_f, end)]
           == [(v.excluded, v.short, v.review_between, v.false_alarm) for v in gap_window(flags(cut), end)],
           f"gap window causal at {weeks} w")

    # Positive control: a learner with no guess, slip or forgetting is always right once known, so every uncensored
    # mastery decision is followed by a correct answer and the decision was made while the concept was known.
    p = Params(guess=0.0, slip=0.0, forget=0.0)
    events, truth = simulate(p, 3)
    ds = decisions(events, 3)
    mw = mastery_window(ds, 26 * 7)
    ok(mw.n > 0 and mw.hits == mw.n and all(truth[d.seq] for d in ds), "positive control: precision 1, all known")
    # Negative control: a learner who never knows anything and guesses at 0.5 reaches mastery by luck only, and the
    # measured precision is near the guess rate. One concept per lesson, so the re-check cap does not censor it away.
    p = Params(teaches=1, p_prior=0.0, p_read=0.0, p_feedback=0.0, p_review=0.0, guess=0.5)
    hits = n = 0
    for seed in range(20):
        events, truth = simulate(p, seed)
        mw = mastery_window(decisions(events, 3), 26 * 7)
        hits, n = hits + mw.hits, n + mw.n
        ok(not any(truth.values()), f"negative control seed {seed}: never known") if seed == 0 else None
    ok(n > 100 and abs(hits / n - 0.5) < 0.05, f"negative control: precision {hits / n:.3f} ~ guess 0.5 (n={n})")
    print("all checks passed")


if __name__ == "__main__":
    main()
