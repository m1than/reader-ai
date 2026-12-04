"""ADR-0040 stage 2 confirmation runs: the offline analysis and the pre-registered rule (stdlib only, no call).

    python3 spikes/judge-first-confirm/analyze.py <run dir> [<other run dir>]   # report; with two, the decision
    python3 spikes/judge-first-confirm/analyze.py --may-start <1|2> <prereg dir> [<UTC ISO time>]
    python3 spikes/judge-first-confirm/analyze.py --self-test

The rule is RESULT.md "Pre-registered rule" (SRV-SEARCH kl_owner_judge_first (7)-(9)), fixed before the first run:
- Response at T, per question: J's cards when J's judge output was applied live and the waiter's wait w <= T, else
  D's cards. Find time at T = t_find - w + min(w, T).
- pass(run, T): (v) the run ended under its cap; no arm misses more than 10% of the questions and no response set
  more than 10% of its grades; no J row recorded; the lane's judge.find settle rows (at least one per live J output)
  all report thinking 0, and no grade thought. (a) At most 20% of J's attempted judges are not judged at T. (b) The responses at T beat V0 and
  V2 (exact two-sided McNemar p < 0.05, gains > losses, on the questions graded ok in both), no type loses a net of
  more than 2 against either, and find p95 at T < 2.5 s.
- The decision: the smallest T in {1.5, 2.0} that passes in both runs; else `fail`.
- Timing: run 2 starts >= 6 h after run 1; one in the morning (06:00-11:59 Gulf time, UTC+4), one in the evening
  (18:00-23:59), either order.
- mem_limit = ceil(1.25 x the larger memory.peak / 128 MiB) x 128 MiB.
"""

from __future__ import annotations

import ast
import datetime as dt
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

TIMEOUTS = (1.5, 2.0)
P95_LIMIT_S = 2.5
DEGRADED_MAX = 0.20
MISSING_MAX = 0.10
NET_LOSS_MAX = 2
ALPHA = 0.05
APART = dt.timedelta(hours=6)
LAUNCH_MARGIN = dt.timedelta(minutes=10)
GULF = dt.timezone(dt.timedelta(hours=4))
WINDOWS = {"morning": (6, 12), "evening": (18, 24)}  # Gulf hours [start, end)
MIB = 1024 * 1024
ARMS = ("J", "D", "V0", "V2")
NOT_ATTEMPTED = (None, "gate", "slice_empty")
HERE = Path(__file__).resolve().parent


def mcnemar_p(gains: int, losses: int) -> float:
    """Exact two-sided McNemar: binomial(n = gains + losses, 0.5)."""
    n = gains + losses
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(gains, losses) + 1)) / 2**n
    return min(1.0, 2 * tail)


def p95(values: list[float]) -> float | None:
    """Nearest rank."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1)]


def window(at: dt.datetime) -> str | None:
    hour = at.astimezone(GULF).hour
    return next((name for name, (lo, hi) in WINDOWS.items() if lo <= hour < hi), None)


def may_start(run: int, now: dt.datetime, earlier: dt.datetime | None,
              margin: dt.timedelta = dt.timedelta(0)) -> str | None:
    """None when run `run` may start at `now` (UTC), given the other run's start; else the reason. A launch keeps
    LAUNCH_MARGIN to its window's end, because the start row is written after the lane restart and V0."""
    if window(now) is None:
        return "outside both windows (06:00-11:59 and 18:00-23:59 Gulf time)"
    if window(now + margin) != window(now):
        return f"within {margin} of the window's end"
    if run == 2 and earlier is None:
        return "run 1 has not started under this pre-registration"
    if earlier is not None and now - earlier < APART:
        return f"less than 6 h after the other run ({now - earlier})"
    if earlier is not None and window(earlier) == window(now):
        return f"the other run already started in the {window(now)} window"
    return None


def mem_limit_mib(peaks: list[int]) -> int:
    return math.ceil(1.25 * max(peaks) / (128 * MIB)) * 128


def load(directory: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in (directory / "rows.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()]


def paired(o: dict[str, bool | None], base: dict[str, bool | None], types: dict[str, str]) -> dict[str, Any]:
    both = [q for q in base if base[q] is not None and o.get(q) is not None]
    gains = sum(bool(o[q]) and not base[q] for q in both)
    losses = sum(bool(base[q]) and not o[q] for q in both)
    net = {t: sum(bool(o[q]) - bool(base[q]) for q in both if types[q] == t) for t in sorted(set(types.values()))}
    p = mcnemar_p(gains, losses)
    beats = gains > losses and p < ALPHA and min(net.values(), default=0) >= -NET_LOSS_MAX
    return {"pairs": len(both), "gains": gains, "losses": losses, "p": p, "net_by_type": net, "beats": beats}


def run_report(rows: list[dict[str, Any]]) -> dict[str, Any]:
    start = next(r for r in rows if r["kind"] == "start")
    end = next((r for r in rows if r["kind"] == "end"), None)
    thinking = next((r for r in rows if r["kind"] == "thinking"), None)
    n = int(start["questions"])
    finds: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    types: dict[str, str] = {}
    grades: dict[tuple[str, tuple[str, ...]], bool] = {}
    spend: dict[str, float] = {}
    for r in rows:
        if r["kind"] == "find":
            finds[r["arm"]][r["qid"]] = r
            types[r["qid"]] = r["type"]
        elif r["kind"] == "grade" and r.get("code") == "ok":
            grades[(r["qid"], tuple(r["cards"]))] = bool(r["sufficient"])
        elif r["kind"] == "phase_spend":
            spend[r["arm"]] = float(r["usd"])
    j_errors = sum(r["kind"] == "find_error" and r["arm"] == "J" for r in rows)  # attempted, not judged
    qids = sorted(types)
    j, d = finds["J"], finds["D"]
    recorded = sum(r.get("judge_source") == "recorded" for r in j.values())
    live = sum(bool(r.get("judge_ran")) and r.get("judge_source") == "live" for r in j.values())
    thought = (thinking is not None and thinking["lane_rows"] >= max(1, live) and thinking["lane_positive"] == 0
               and thinking["lane_unreported"] == 0 and thinking["grade_positive"] == 0)
    arms_missing = {a: 1 - len(finds[a]) / n for a in ARMS}
    valid = {"ended": end is not None and not end.get("stopped_at_cap"), "recorded": recorded == 0,
             "zero_thinking": thought, "arms_present": all(v <= MISSING_MAX for v in arms_missing.values())}

    def suff(cards_of: dict[str, list[str] | None]) -> dict[str, bool | None]:
        return {q: None if cards_of.get(q) is None else grades.get((q, tuple(cards_of[q] or ()))) for q in qids}

    def judged_at(row: dict[str, Any], t: float) -> bool:
        return bool(row.get("judge_ran")) and row.get("judge_source") == "live" and float(row["t_wait_s"]) <= t

    base = {a: suff({q: r["cards"] for q, r in finds[a].items()}) for a in ("V0", "V2")}
    attempted = [r for r in j.values() if r.get("judge_ran") or r.get("judge_skip") not in NOT_ATTEMPTED]
    mismatch = sum(1 for q, r in j.items() if not r.get("judge_ran") and q in d and r["cards"] != d[q]["cards"])
    at: dict[str, Any] = {}
    for t in TIMEOUTS:
        cards_of: dict[str, list[str] | None] = {}
        for q in qids:
            row = j.get(q)
            cards_of[q] = row["cards"] if row is not None and judged_at(row, t) else (d[q]["cards"] if q in d else None)
        s = suff(cards_of)
        times = [r["t_find_s"] - (r.get("t_wait_s") or 0.0) + min(r.get("t_wait_s") or 0.0, t) for r in j.values()]
        not_judged = sum(not judged_at(r, t) for r in attempted) + j_errors
        tried = len(attempted) + j_errors
        degraded = not_judged / tried if tried else 1.0
        missing = {"at_T": sum(v is None for v in s.values()) / n,
                   **{a: sum(v is None for v in base[a].values()) / n for a in base}}
        vs = {a: paired(s, base[a], types) for a in base}
        checks = {"valid": all(valid.values()), "grades_present": all(v <= MISSING_MAX for v in missing.values()),
                  "degradation": degraded <= DEGRADED_MAX, "beats_V0": vs["V0"]["beats"],
                  "beats_V2": vs["V2"]["beats"]}
        found_p95 = p95(times)
        checks["p95"] = found_p95 is not None and found_p95 < P95_LIMIT_S
        by_type: dict[str, int] = defaultdict(int)
        for q, v in s.items():
            by_type[types[q]] += bool(v)
        at[str(t)] = {"pass": all(checks.values()), "checks": checks, "sufficient": sum(bool(v) for v in s.values()),
                      "sufficient_by_type": dict(by_type), "vs": vs, "find_p95_s": found_p95,
                      "degraded_share": degraded, "completion": 1 - degraded if attempted else 0.0,
                      "missing": missing, "judged_sets": sum(judged_at(r, t) for r in j.values())}
    cards = [r["card_tokens"] for r in j.values()]
    return {"run": start["run"], "prereg": start["prereg"], "started_utc": start["started_utc"],
            "started_window": window(dt.datetime.fromisoformat(start["started_utc"])),
            "policy_version_shipped": start["policy_version_shipped"], "fingerprint": start.get("fingerprint"),
            "valid": valid, "arms_missing": arms_missing,
            "attempted": len(attempted) + j_errors, "j_find_errors": j_errors, "recorded_rows": recorded,
            "thinking": thinking,
            "sufficient": {a: sum(bool(v) for v in base[a].values()) for a in base}, "at": at,
            "judge_usd_per_query": spend.get("J", 0.0) / n, "card_tokens_mean_J": sum(cards) / len(cards) if cards else None,
            "degraded_mismatch": mismatch, "end": end}


def decide(one: dict[str, Any], two: dict[str, Any] | None, peaks: list[int]) -> dict[str, Any]:
    if two is None:
        return {"outcome": "pending", "why": "one run only"}
    first, second = sorted((one, two), key=lambda r: r["run"])
    starts = [dt.datetime.fromisoformat(r["started_utc"]) for r in (first, second)]
    timing = may_start(2, starts[1], starts[0]) if (first["run"], second["run"]) == (1, 2) else "run numbers"
    if timing is None and first["started_window"] is None:
        timing = "run 1's start row lies outside both windows"
    same = first["prereg"] == second["prereg"] and first["fingerprint"] == second["fingerprint"]
    chosen = next((t for t in TIMEOUTS if first["at"][str(t)]["pass"] and second["at"][str(t)]["pass"]), None)
    if timing is not None or not same:
        return {"outcome": "fail", "T": None, "why": timing or "different pre-registrations or system fingerprints",
                "mem_limit_mib": None}
    if chosen is None:
        return {"outcome": "fail", "T": None, "why": "no T passes in both runs", "mem_limit_mib": None}
    usable = len(peaks) == 2 and all(r.get("oom_kills") == 0 and not r.get("lane_restarted")
                                     for r in (first, second))
    return {"outcome": "pick", "T": chosen, "why": "smallest T passing in both runs",
            "mem_limit_mib": mem_limit_mib(peaks) if usable else None,
            "mem_limit_note": None if usable else ("no value: a memory.peak or memory.events is missing, a run saw "
                                                     "oom_kill > 0, or the lane restarted during a run (2g stays)")}


def run2_blocked(report: dict[str, Any]) -> str | None:
    """Run 2 is refused when run 1 already decides `fail`: invalid, or passing at no T."""
    if not all(report["valid"].values()):
        return f"run 1 is invalid ({report['valid']}): the outcome is fail; no run 2"
    if not any(a["pass"] for a in report["at"].values()):
        return "run 1 passes at no T: the outcome is fail; no run 2"
    return None


def oom_kills(directory: Path) -> int | None:
    path = directory / "memory.events"
    if not path.exists():
        return None
    for line in path.read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition(" ")
        if key == "oom_kill" and value.strip().isdigit():
            return int(value)
    return None


def peak_of(directory: Path) -> int | None:
    path = directory / "memory.peak"
    text = path.read_text(encoding="utf-8").strip() if path.exists() else ""
    return int(text) if text.isdigit() else None


def grader_prompt(path: Path) -> str:
    """GRADER_SYSTEM as written in a driver file (read with ast, never imported)."""
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "GRADER_SYSTEM" for t in node.targets):
            value = ast.literal_eval(node.value)
            assert isinstance(value, str)
            return value
    raise ValueError(f"no GRADER_SYSTEM in {path}")


def self_test() -> None:
    assert grader_prompt(HERE / "driver.py") == grader_prompt(HERE.parent / "judge-gate" / "driver.py")
    assert abs(mcnemar_p(30, 0) - 1.862645149230957e-09) < 1e-15 and mcnemar_p(0, 0) == 1.0
    assert mem_limit_mib([700 * MIB, 650 * MIB]) == 896  # 875 MiB -> 7 x 128
    assert mem_limit_mib([1024 * MIB]) == 1280
    utc = dt.UTC
    morning = dt.datetime(2026, 12, 5, 3, 30, tzinfo=utc)  # 07:30 Gulf
    evening = dt.datetime(2026, 12, 5, 15, 0, tzinfo=utc)  # 19:00 Gulf
    assert window(morning) == "morning" and window(evening) == "evening"
    assert window(dt.datetime(2026, 12, 5, 0, 0, tzinfo=utc)) is None  # 04:00 Gulf, the ledger's day turns
    assert may_start(1, morning, None) is None and may_start(2, morning, None) is not None
    assert may_start(2, evening, morning) is None
    assert may_start(2, morning + dt.timedelta(hours=4), morning) is not None  # same window, under 6 h
    assert may_start(2, dt.datetime(2026, 12, 5, 19, 59, tzinfo=utc), dt.datetime(2026, 12, 5, 14, 30,
                                                                                    tzinfo=utc)) is not None  # 5.5 h
    assert may_start(2, dt.datetime(2026, 12, 6, 2, 30, tzinfo=utc), evening) is None  # evening, then morning

    def rows(run: int, started: dt.datetime, wait: list[float], judged_good: int, *, thinking: int = 0,
             recorded: int = 0, capped: bool = False, unreported: int = 0, grade_thinking: int = 0,
             image: str = "img1") -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = [
            {"kind": "start", "run": run, "prereg": "abc", "started_utc": started.isoformat(), "questions": 30,
             "policy_version_shipped": "v" * 64, "fingerprint": {"prereg": "abc", "image_ids": image}},
            {"kind": "thinking", "lane_rows": sum(w <= 2.0 for w in wait), "lane_positive": thinking,
             "lane_unreported": unreported, "grade_rows": 60, "grade_positive": grade_thinking},
            {"kind": "phase_spend", "arm": "J", "usd": "0.018"},
            {"kind": "end", "stopped_at_cap": capped}]
        for i in range(30):
            q, t = f"q{i:02}", ("exact", "thematic", "fact-check")[i % 3]
            base = {"kind": "find", "qid": q, "type": t, "card_tokens": 3600, "t_find_s": 0.4}
            source = "recorded" if i < recorded else "live"
            ran = wait[i] <= 2.0
            out += [{**base, "arm": "V0", "cards": [f"a{i}"]}, {**base, "arm": "V2", "cards": [f"b{i}"]},
                    {**base, "arm": "D", "cards": [f"x{i}"]},
                    {**base, "arm": "J", "cards": [f"j{i}"] if ran else [f"x{i}"], "t_find_s": 0.4 + min(wait[i], 2.0),
                     "t_wait_s": min(wait[i], 2.02), "judge_ran": ran, "judge_source": source if ran else None,
                     "judge_skip": None if ran else "timeout"}]
            # V0 sufficient on 3, V2 on 6, D on 6 (V2's), J's judged sets on `judged_good`
            out += [{"kind": "grade", "code": "ok", "qid": q, "cards": [c], "sufficient": s}
                    for c, s in ((f"a{i}", i < 3), (f"b{i}", i < 6), (f"x{i}", i < 6), (f"j{i}", i < judged_good))]
        return out

    fast = [1.0] * 25 + [1.8] * 5  # every judge in time at 2.0; 5 of 30 (17%) miss 1.5
    r1 = run_report(rows(1, morning, fast, 24))
    assert r1["at"]["1.5"]["pass"] and r1["at"]["2.0"]["pass"], r1["at"]
    assert abs(r1["at"]["1.5"]["degraded_share"] - 5 / 30) < 1e-9 and r1["at"]["2.0"]["degraded_share"] == 0
    assert r1["at"]["1.5"]["sufficient"] == 24  # j0..j23; q25..q29 fall back to D (x25..x29, insufficient)
    assert r1["at"]["1.5"]["judged_sets"] == 25 and r1["at"]["2.0"]["judged_sets"] == 30
    assert abs(r1["at"]["1.5"]["find_p95_s"] - 1.9) < 1e-9  # 0.4 + 1.5
    slow = [1.0] * 20 + [1.8] * 10  # 33% miss 1.5: (a) fails at 1.5, holds at 2.0
    r2 = run_report(rows(2, evening, slow, 24))
    assert not r2["at"]["1.5"]["pass"] and not r2["at"]["1.5"]["checks"]["degradation"]
    assert r2["at"]["2.0"]["pass"]
    sound = {"oom_kills": 0, "lane_restarted": False}
    picked = decide({**r1, **sound}, {**r2, **sound}, [700 * MIB, 760 * MIB])
    assert picked == {"outcome": "pick", "T": 2.0, "why": "smallest T passing in both runs", "mem_limit_mib": 1024,
                      "mem_limit_note": None}
    assert decide(r1, r2, [700 * MIB, 760 * MIB])["mem_limit_mib"] is None  # memory.events missing: no value
    assert decide({**r1, **sound}, {**r2, **sound, "lane_restarted": True}, [1, 1])["mem_limit_mib"] is None
    # decide() compares the fingerprint only; driver.py records git_commit outside it (a progress.yaml commit between
    # the runs pairs them), so equal fingerprints pair whatever the commit
    assert decide(r1, run_report(rows(2, evening, fast, 24)), [1, 1])["T"] == 1.5
    flaky = rows(2, evening, fast, 24)
    next(r for r in flaky if r["kind"] == "thinking")["lane_without_usage"] = 3  # failed lane calls: not gating
    assert run_report(flaky)["at"]["2.0"]["pass"]
    errs = [r for r in rows(2, evening, fast, 24) if not (r["kind"] == "find" and r["arm"] == "J"
                                                          and r["qid"] in ("q00", "q01"))]
    errs += [{"kind": "find_error", "arm": "J", "qid": q} for q in ("q00", "q01")]
    erred = run_report(errs)  # find errors count as attempted and not judged
    assert erred["attempted"] == 30 and abs(erred["at"]["2.0"]["degraded_share"] - 2 / 30) < 1e-9
    assert may_start(1, dt.datetime(2026, 12, 5, 7, 55, tzinfo=utc), None, LAUNCH_MARGIN) is not None  # 11:55
    assert may_start(1, dt.datetime(2026, 12, 5, 7, 45, tzinfo=utc), None, LAUNCH_MARGIN) is None  # 11:45
    both = decide(r1, run_report(rows(2, evening, fast, 24)), [700 * MIB, 700 * MIB])
    assert both["T"] == 1.5
    assert decide(r1, run_report(rows(2, morning + APART, fast, 24)), [1, 1])["outcome"] == "fail"  # same window
    assert decide(r1, None, [])["outcome"] == "pending"
    for bad in (rows(2, evening, fast, 24, thinking=1), rows(2, evening, fast, 24, recorded=1),
                rows(2, evening, fast, 24, capped=True), rows(2, evening, fast, 24, unreported=1),
                rows(2, evening, fast, 24, grade_thinking=1)):
        assert not run_report(bad)["at"]["2.0"]["pass"]
        assert decide(r1, run_report(bad), [1, 1])["outcome"] == "fail"
        assert run2_blocked(run_report(bad)) is not None  # as a run 1, it forbids run 2
    assert run2_blocked(r1) is None and run2_blocked(run_report(rows(1, morning, [2.6] * 30, 24))) is not None
    moved = decide(r1, run_report(rows(2, evening, fast, 24, image="img2")), [1, 1])
    assert moved["outcome"] == "fail" and "fingerprint" in moved["why"]
    oom = decide({**r1, "oom_kills": 1}, run_report(rows(2, evening, fast, 24)), [700 * MIB, 700 * MIB])
    assert oom["T"] == 1.5 and oom["mem_limit_mib"] is None
    weak = run_report(rows(2, evening, fast, 9))  # judged sets sufficient on 9: beats V0 (3), not V2 (6)
    assert weak["at"]["2.0"]["vs"]["V0"]["gains"] == 6 and not weak["at"]["2.0"]["checks"]["beats_V2"]
    late = run_report(rows(2, evening, [2.6] * 30, 24))  # nothing in time: degraded everywhere
    assert late["at"]["2.0"]["degraded_share"] == 1.0 and late["attempted"] == 30
    assert late["degraded_mismatch"] == 0
    print("self-test ok")


def report_dir(directory: Path) -> dict[str, Any]:
    found = run_report(load(directory))
    found["memory_peak_bytes"] = peak_of(directory)
    found["oom_kills"] = oom_kills(directory)  # None (file missing) voids the mem_limit value
    before, after = (directory / "lane.before", directory / "lane.after")
    found["lane_restarted"] = (not before.exists() or not after.exists()
                               or before.read_text(encoding="utf-8") != after.read_text(encoding="utf-8"))
    (directory / "summary.json").write_text(json.dumps(found, indent=2, sort_keys=True, default=str) + "\n",
                                            encoding="utf-8")
    return found


def started(directory: Path) -> dt.datetime | None:
    """A run counts as started once its rows hold a `start` row (written just before the first find)."""
    path = directory / "rows.jsonl"
    if not path.exists():
        return None
    first = next((r for r in load(directory) if r["kind"] == "start"), None)
    return None if first is None else dt.datetime.fromisoformat(first["started_utc"])


def main(argv: list[str]) -> int:
    if argv[1:] == ["--self-test"]:
        self_test()
        return 0
    if len(argv) >= 4 and argv[1] == "--may-start":
        run, prereg = int(argv[2]), Path(argv[3])
        now = dt.datetime.fromisoformat(argv[4]) if len(argv) > 4 else dt.datetime.now(dt.UTC)
        runs = {r: [s for d in sorted(prereg.glob(f"run-{r}-*")) if (s := started(d)) is not None] for r in (1, 2)}
        if runs[run]:
            print(f"refused: run {run} already started under this pre-registration ({runs[run][0]}); no re-roll")
            return 1
        other = runs[3 - run][0] if runs[3 - run] else None
        why = may_start(run, now, other, LAUNCH_MARGIN)
        done = [d for d in sorted(prereg.glob(f"run-{3 - run}-*")) if started(d) is not None]
        if why is None and done:
            why = run2_blocked(run_report(load(done[0])))
        print("ok" if why is None else f"refused: {why}")
        return 0 if why is None else 1
    if len(argv) not in (2, 3):
        print(__doc__, file=sys.stderr)
        return 2
    reports = [report_dir(Path(a)) for a in argv[1:]]
    for r in reports:
        print(f"run {r['run']} ({r['started_utc']}): valid={r['valid']} sufficient V0/V2={r['sufficient']} "
              f"judge $/query={r['judge_usd_per_query']:.5f} memory.peak={r['memory_peak_bytes']} "
              f"degraded_mismatch={r['degraded_mismatch']}")
        for t, a in r["at"].items():
            vs = {k: (v["gains"], v["losses"], f"{v['p']:.3g}", v["net_by_type"]) for k, v in a["vs"].items()}
            print(f"  T {t}: pass={a['pass']} {a['checks']} sufficient={a['sufficient']} vs={vs} "
                  f"p95={a['find_p95_s']} degraded={a['degraded_share']:.3f}")
    peaks = [p for p in (r["memory_peak_bytes"] for r in reports) if p is not None]
    decision = decide(reports[0], reports[1] if len(reports) == 2 else None, peaks)
    print(f"decision: {decision}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
