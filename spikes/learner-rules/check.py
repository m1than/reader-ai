"""Spike learner-rules: harness checks (criterion H in README.md). Exits non-zero on the first failure.

Usage: python3 -I spikes/learner-rules/check.py
"""

from __future__ import annotations

import hashlib
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from rules import (  # noqa: E402
    ConceptState, Event, Refused, day_of, decisions, derive, flags, gap_window, mastery_window, probe_window, probes,
    replay, step, wilson_lower,
)
from sim import Params, Sim, simulate  # noqa: E402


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
       kind: str = "answer", cell_kind: str = "check", session_kind: str = "lesson",
       answer_type: str = "choice") -> Event:
    return {"id": f"e{seq}", "seq": seq, "day": day, "session": session, "session_kind": session_kind,
            "served_as": served_as, "kind": kind, "cell_kind": cell_kind, "answer_type": answer_type, "item": item,
            "concepts": [concept], "outcome": outcome}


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
    ok(run_table("cccww")[-1] == ("gap", "error_run"), "revoked then wrong -> gap")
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
    selfg = [ev(i, i, f"s{i}", f"i{i}", "correct", answer_type="self") for i in range(1, 5)]
    ok(not replay(selfg).transitions and "x" not in replay(selfg).states, "self-graded answers are not counted")

    # Operationalisation 8: review-session answers count, without the 1-day rule, so gap -> mastered one day after
    # the flag is possible (re-check correct, then both review items correct on the same day).
    log = [
        ev(1, 0, "s0", "a", "wrong"), ev(2, 0, "s0", "b", "wrong"),  # flag on day 0
        ev(3, 1, "s1", "a", "correct", served_as="recheck"),
        ev(4, 1, "s1r", "a", "correct", served_as="review", session_kind="review"),
        ev(5, 1, "s1r", "b", "correct", served_as="review", session_kind="review"),
    ]
    tr = replay(log).transitions
    ok([(t.to, t.day, t.src, t.served_as) for t in tr] == [("gap", 0, "learning", "lesson"),
                                                           ("mastered", 1, "gap", "review")],
       "review answers count: gap -> mastered on day 1 (operationalisation 8)")
    # The gap measure on that shape: the review starts at or before the second answer, so no false alarm.
    log2 = log + [ev(6, 2, "s2", "c0", "correct", concept="y"), ev(7, 3, "s3", "c1", "correct", concept="y")]
    v = gap_window(flags(log2), 10)
    ok([(x.excluded, x.short, x.review_between, x.false_alarm) for x in v] == [(False, False, True, False)],
       "gap measure: re-check then review -> review in between, not a false alarm")

    # The simulator: live state equals the replay; no review answer in its own flag's session or day.
    for seed in (7, 8):
        s = Sim(Params(), random.Random(seed))
        s.run()
        rp = replay(s.events)
        ok({c: vars(x) for c, x in s.live.items()} == {c: vars(x) for c, x in rp.states.items()},
           f"seed {seed}: live state == replay")
        flag_days = {(t.concept, t.day) for t in rp.transitions if t.to == "gap"}
        ok(not any((e["concepts"][0], e["day"]) in flag_days and e["served_as"] == "review"
                   and any(t.concept == e["concepts"][0] and t.day == e["day"] and t.seq < e["seq"]
                           for t in rp.transitions if t.to == "gap")
                   for e in s.events if e["kind"] == "answer"),
           f"seed {seed}: no review on its flag's day")

    # Idempotency and order: duplicate and reordered deliveries give the same transitions.
    events, _, _ = simulate(Params(), 7)
    base = replay(events).transitions
    noisy = events + random.Random(1).sample(events, len(events) // 3)
    random.Random(2).shuffle(noisy)
    ok(replay(noisy).transitions == base, "duplicates and reordering change nothing")

    # Causality: evaluating a window of the full log equals replaying the truncated log.
    events, _, last = simulate(Params(), 11)
    full_d, full_f = decisions(events, 3), flags(events)
    for end in (14, 28, 63, last + 1):
        cut = [e for e in events if e["day"] < end]
        ok(mastery_window(full_d, end) == mastery_window(decisions(cut, 3), end), f"mastery window causal at day {end}")
        ok([(v.excluded, v.short, v.review_between, v.false_alarm) for v in gap_window(full_f, end)]
           == [(v.excluded, v.short, v.review_between, v.false_alarm) for v in gap_window(flags(cut), end)],
           f"gap window causal at day {end}")

    # Positive control: a learner with no guess, slip or forgetting is always right once known, so every uncensored
    # mastery decision is followed by a correct answer and the decision was made while the concept was known.
    events, truth, last = simulate(Params(guess=0.0, slip=0.0, forget=0.0), 3)
    ds = decisions(events, 3)
    mw = mastery_window(ds, last + 1)
    ok(mw.n > 0 and mw.hits == mw.n and all(truth[d.seq] for d in ds), "positive control: precision 1, all known")
    # Negative control: a learner who never knows anything and guesses at 0.5 reaches mastery by luck only, and the
    # measured precision is near the guess rate. One concept per lesson, so the re-check cap does not censor it away.
    p = Params(teaches=1, lessons=52, p_prior=0.0, p_read=0.0, p_feedback=0.0, p_review=0.0, guess=0.5)
    hits = n = 0
    for seed in range(40):
        events, truth, last = simulate(p, seed)
        mw = mastery_window(decisions(events, 3), last + 1)
        hits, n = hits + mw.hits, n + mw.n
        if seed == 0:
            ok(not any(truth.values()), "negative control: never known")
    ok(n > 100 and abs(hits / n - 0.5) < 0.05, f"negative control: precision {hits / n:.3f} ~ guess 0.5 (n={n})")
    part_1b()
    print("all checks passed")


# sha256 of part 1's simulate(Params(), seed) output, computed on commit 9c4b00b0 before part 1b changed sim.py.
PART1_SHA = {
    7: "9524a2f7b3927ea10401e314b9266bb7d8fab022f7947132cb09b2240db5e67f",
    8: "c97578311b1b02e81715a245dc77f5e65979cfd0b423a3f8703da2980ff9ddcd",
    11: "41d9c90dc552890ef9a4451c2bc282f916896a86b320ae5c7868e9e90f5e2031",
}


def part_1b() -> None:
    """Criterion H1b (README, part 1b)."""
    for seed, sha in PART1_SHA.items():
        ev_, tr_, last_ = simulate(Params(), seed)
        got = hashlib.sha256(json.dumps([ev_, sorted(tr_.items()), last_], sort_keys=True).encode()).hexdigest()
        ok(got == sha, f"part 1 simulation unchanged (seed {seed})")

    # The day of the 1-day rule in Asia/Dubai (UTC+4, no daylight saving).
    ok(str(day_of("2026-12-04T19:59:59+00:00")) == "2026-12-04" and str(day_of("2026-12-04T20:00:00Z")) == "2026-12-05"
       and str(day_of("2026-12-05T00:30:00+04:00")) == "2026-12-05", "day boundary: 20:00 UTC = midnight Asia/Dubai")

    # derive(): served_as and session_kind from session_start and serve rows; client values ignored; refusals.
    def row(seq: int, session: str, kind: str, **kw: object) -> Event:
        return {"id": f"e{seq}", "seq": seq, "day": 0, "session": session, "kind": kind, "concepts": ["x"], **kw}

    log = [
        row(1, "s", "session_start", session_kind="lesson", concepts=[]),
        row(2, "s", "session_start", session_kind="review", concepts=[]),  # retried start: ignored
        row(3, "s", "serve", item="a", served_as="recheck"),
        row(4, "s", "answer", item="a", served_as="review", session_kind="review"),  # client values: ignored
        row(5, "s", "answer", item="b"),
        row(6, "r", "session_start", session_kind="review", concepts=[]),
        row(7, "r", "serve", item="b", served_as="review"),
        row(8, "r", "answer", item="b"),
    ]
    d = {e["seq"]: (e["session_kind"], e["served_as"]) for e in derive(log) if e["kind"] == "answer"}
    ok(d == {4: ("lesson", "recheck"), 5: ("lesson", "in_lesson"), 8: ("review", "review")},
       "derive: serve row, in-lesson default, review session, retried start, client values ignored")
    for bad, what in ((log + [row(9, "r", "answer", item="c")], "an unserved answer in a review session"),
                      ([row(1, "z", "answer", item="a")], "an answer with no session_start")):
        try:
            derive(bad)
            ok(False, f"derive refuses {what}")
        except Refused:
            ok(True, f"derive refuses {what}")

    # probes(): probe before review, review first, no re-check yet; the window.
    def a(seq: int, day: int, session: str, item: str, outcome: str, served_as: str, sk: str = "lesson") -> Event:
        return ev(seq, day, session, item, outcome, served_as=served_as, session_kind=sk)

    flag = [a(1, 0, "s0", "a", "wrong", "in_lesson"), a(2, 0, "s0", "b", "wrong", "in_lesson")]
    pr = probes(flag + [a(3, 1, "s1r", "a", "correct", "recheck", "review"),
                        a(4, 1, "s1r", "b", "correct", "review", "review")])
    ok(len(pr) == 1 and pr[0].probe is not None and pr[0].probe.day - pr[0].day == 1 and pr[0].probe.correct,
       "probe: re-check before the review, 1 day after the flag, correct")
    ok([st for _, st in probe_window(pr, 1)] == ["no_recheck"] and [st for _, st in probe_window(pr, 2)] == ["probed"],
       "probe window is causal")
    pr = probes(flag + [a(3, 1, "s1r", "b", "correct", "review", "review"),
                        a(4, 2, "s2", "a", "correct", "recheck")])
    ok(pr[0].probe is None and pr[0].review_day == 1 and [st for _, st in probe_window(pr, 9)] == ["review_first"],
       "probe: a review answer first -> review_first")
    ok([st for _, st in probe_window(probes(flag), 9)] == ["no_recheck"], "probe: nothing after the flag -> no_recheck")

    # The 1b simulator: answers carry no served_as; derive() equals the sim's own; live state == replay; no item twice
    # in a session; every session's re-checks precede its review items (serve rows and answers); the cap per session;
    # reserved slots taken when mastered concepts are due.
    for cap, res, rfirst in ((5, 0, True), (5, 2, True), (8, 1, True), (5, 0, False)):
        for seed in (7, 8):
            s = Sim(Params(serving="adr0043", recheck_cap=cap, reserved_mastered=res, review_first=rfirst),
                    random.Random(seed))
            s.run()
            tag = f"1b cap {cap} slots {res}{'' if rfirst else ' lesson-first'} seed {seed}"
            ok(not any("served_as" in e or "session_kind" in e for e in s.events if e["kind"] == "answer"),
               f"{tag}: answer rows carry no served_as or session_kind")
            dv = derive(s.events)
            ok({e["seq"]: e["served_as"] for e in dv if e["kind"] == "answer"} == s.served, f"{tag}: derive == sim")
            rp = replay(dv)
            ok({c: vars(x) for c, x in s.live.items()} == {c: vars(x) for c, x in rp.states.items()},
               f"{tag}: live state == replay")
            by_session: dict[str, list[Event]] = {}
            for e in dv:
                by_session.setdefault(str(e["session"]), []).append(e)
            twice = order = over = False
            for es in by_session.values():
                served = [str(e["item"]) for e in es if e["kind"] == "serve"]
                twice |= len(served) != len(set(served))
                for k in ("serve", "answer"):
                    seen = [str(e["served_as"]) for e in es if e["kind"] == k and e["served_as"] in ("recheck", "review")]
                    order |= seen != sorted(seen)  # "recheck" < "review"
                over |= sum(1 for e in es if e["kind"] == "serve" and e["served_as"] == "recheck") > cap
            ok(not twice and not order and not over, f"{tag}: no item twice, re-checks first, cap {cap} per session")
            ok(all(m >= min(res, due) for due, m in s.slots), f"{tag}: reserved slots go to due mastered concepts")
            ok(any(e["served_as"] == "review" for e in dv) and any(e["session_kind"] == "review" for e in dv)
               and any(e["served_as"] == "recheck" and e["session_kind"] == "review" for e in dv),
               f"{tag}: review sessions exist and serve re-checks first")


if __name__ == "__main__":
    main()
