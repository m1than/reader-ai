"""$0 checks of the M3 evaluator (evaluate.py) and of the spike's Node check (bench_goal_check.mts).

Run from the repository root: python3 -E spikes/goal-tutor-bench/dryrun.py
Synthetic records only; nothing is asked, nothing is spent.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from math import comb
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from evaluate import (  # noqa: E402
    ALLOWED_BETWEEN, PREREG, load_run, main as evaluate_main, mcnemar_exact, paired, reported, same_build,
    verdict_of, voids,
)

FAILS: list[str] = []
CHECKS = 0


def expect(cond: bool, label: str) -> None:
    global CHECKS
    CHECKS += 1
    if not cond:
        FAILS.append(label)


IDS = [f"q{i:02d}" for i in range(40)]
STAMP = "20261209T101112123Z"


def rec(i: int, state: str = "answered", grounded: bool = True, usd: float = 0.05) -> dict:
    return {
        "id": IDS[i], "chapter": 1, "question_id": None, "state": state, "wall_s": 10.0 + i, "usd": usd,
        "output_tokens": 100, "thinking_tokens": None, "grounded": grounded, "insufficient": False,
        "blocks": 2, "blocks_with_verified_quote": 2, "gold_in_find": True, "gold_cited": True, "gaps": 0,
        "outcome": "grounded" if grounded else "ungrounded", "blocks_uncited": 0, "gaps_in_sources": 0,
    }


def pair(lost: set[int], gained: set[int]) -> tuple[list[dict], list[dict]]:
    """off grounded everywhere except `gained`; all grounded everywhere except `lost`."""
    off = [rec(i, grounded=i not in gained) for i in range(40)]
    all_ = [rec(i, grounded=i not in lost) for i in range(40)]
    return off, all_


def write_run(d: Path, records: list[dict], framing: str | None, date: str = "2026-12-09",
              approved: int | None = 1, by_id: dict | None = None, stamp: str = STAMP,
              commit: str = "abc1234") -> None:
    d.mkdir(parents=True, exist_ok=True)
    header = {"kind": "tutor", "date": date, "branch": "V/m3-bench", "commit": commit,
              "lesson_id": "00000000-0000-4000-8000-000000000000", "set": "tutor-bench-v2"}
    (d / f"tutor-bench-{stamp}.json").write_text(json.dumps({**header, "records": records}), encoding="utf-8")
    if by_id is None:
        by_id = {r["id"]: {"goal_version": approved if framing == "all" else None,
                           "closing_question": False, "state": r["state"]} for r in records}
    side = {"framing": framing, "goal_version_approved": approved if framing == "all" else None, "by_id": by_id}
    (d / f"goal-sidecar-{stamp}.json").write_text(json.dumps(side), encoding="utf-8")


def git(*args: str) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "dryrun", "GIT_AUTHOR_EMAIL": "dryrun@example.invalid",
           "GIT_COMMITTER_NAME": "dryrun", "GIT_COMMITTER_EMAIL": "dryrun@example.invalid"}
    return subprocess.run(["git", "-c", "commit.gpgsign=false", *args], check=True, capture_output=True,
                          text=True, env=env).stdout.strip()


def check_paired_and_verdict() -> None:
    off, all_ = pair(lost={0, 1, 2}, gained={3})
    p = paired(off, all_)
    expect(p == {"lost": 3, "gained": 1, "n": 40}, f"paired lost3 gained1: {p}")
    expect(verdict_of(3, 1) == "pass", "lost 3 gained 1 passes")
    off, all_ = pair(lost={0, 1, 2, 4}, gained={3})
    p = paired(off, all_)
    expect(p["lost"] - p["gained"] == 3, f"lost 4 gained 1 is a difference of 3: {p}")
    expect(verdict_of(4, 1) == "fail", "lost 4 gained 1 fails")
    expect(not grounded_of({"state": "failed", "grounded": True}), "non-answered is not grounded")
    expect(mcnemar_exact(0, 7) == 0.015625, f"mcnemar_exact(0,7) = {mcnemar_exact(0, 7)}")
    tail = sum(comb(10, k) for k in range(7, 11)) / 2**10
    expect(abs(tail - 0.172) < 0.001, f"false-fail P(lost-gained>=3 | 10 discordant) = {tail:.4f}")


def grounded_of(r: dict) -> bool:
    from evaluate import grounded
    return grounded(r)


def check_loading() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        good = root / "good"
        write_run(good, [rec(i) for i in range(40)], "all")
        for extra in ("approve-goal.json", "restore-goal.json", "restore-refused-20261209T101112123Z.json",
                      "summary-tutor-bench-2026-12-09.json"):
            (good / extra).write_text("{}", encoding="utf-8")
        run = load_run(good)
        expect(run["voids"] == [], f"extra files ignored: {run['voids']}")
        expect(len(run["records"]) == 40, "40 records loaded")
        two = root / "two"
        write_run(two, [rec(i) for i in range(40)], "all")
        write_run(two, [rec(i) for i in range(40)], "all", stamp="20261209T111111111Z")
        expect("runs_in_dir" in load_run(two)["voids"], "two run files: runs_in_dir")
        nosc = root / "nosc"
        write_run(nosc, [rec(i) for i in range(40)], "all")
        (nosc / f"goal-sidecar-{STAMP}.json").unlink()
        expect("sidecar_in_dir" in load_run(nosc)["voids"], "no sidecar: sidecar_in_dir")
        skew = root / "skew"
        write_run(skew, [rec(i) for i in range(40)], "all")
        (skew / f"goal-sidecar-{STAMP}.json").rename(skew / "goal-sidecar-20261209T111111111Z.json")
        expect("sidecar_stamp" in load_run(skew)["voids"], "sidecar with another stamp: sidecar_stamp")


def check_voids() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        off_recs, all_recs = pair(lost=set(), gained=set())
        def runs(name: str, off: list[dict], all_: list[dict], framing_off: str | None = "off",
                 framing_all: str | None = "all", date_all: str = "2026-12-10", **kw):
            write_run(root / name / "off", off, framing_off, date="2026-12-09", approved=None, **kw)
            write_run(root / name / "all", all_, framing_all, date=date_all, approved=1, **kw)
            return load_run(root / name / "off"), load_run(root / name / "all")

        o, a = runs("valid", off_recs, all_recs)
        expect(voids(o, a, True) == [], f"valid pair voids nothing: {voids(o, a, True)}")
        o, a = runs("short", off_recs[:39], all_recs[:39])
        expect("n_lt_40" in voids(o, a, True), "39 records: n_lt_40")
        o, a = runs("same", off_recs, all_recs, date_all="2026-12-09")
        expect("same_utc_day" in voids(o, a, True), "same date: same_utc_day")
        o, a = runs("order", off_recs, all_recs, date_all="2026-12-08")
        expect("day_order" in voids(o, a, True), "framing day before baseline day: day_order")
        o, a = runs("shortoff", off_recs[:39], all_recs)
        expect("n_lt_40" in voids(o, a, True), "baseline with 39 records: n_lt_40")
        rep = reported(*runs("valid2", off_recs, all_recs))
        expect(rep["all"]["grounded_by_gold_in_find"]["in_find"] == {"n": 40, "grounded": 40},
               f"reported split by gold_in_find: {rep['all']['grounded_by_gold_in_find']}")
        o, a = runs("build", off_recs, all_recs)
        expect("build_differs" in voids(o, a, False), "build not same: build_differs")
        # an answered all-arm record whose sidecar says goal_version null
        o = load_run(root / "valid" / "off")
        write_run(root / "goalsent" / "all", all_recs, "all", date="2026-12-10", approved=1,
                  by_id={r["id"]: {"goal_version": None, "closing_question": True, "state": r["state"]}
                         for r in all_recs})
        a = load_run(root / "goalsent" / "all")
        expect("control:goal_sent" in voids(o, a, True), "answered with null goal_version: control:goal_sent")
        o, a = runs("offclean", off_recs, all_recs)
        write_run(root / "offclean" / "off", off_recs, "off", date="2026-12-09", approved=None,
                  by_id={r["id"]: {"goal_version": 1 if i == 0 else None, "closing_question": False, "state": "answered"}
                         for i, r in enumerate(off_recs)})
        o = load_run(root / "offclean" / "off")
        expect("control:off_clean" in voids(o, a, True), "off with an integer goal_version: control:off_clean")
        failed = [rec(i, state="failed", grounded=False) if i < 3 else rec(i) for i in range(40)]
        o, a = runs("failed", off_recs, failed)
        expect("failures_gt_2" in voids(o, a, True), "3 failed records: failures_gt_2")
        o, a = runs("nullframing", off_recs, all_recs, framing_off=None)
        expect("framing_mismatch:off" in voids(o, a, True), "null sidecar framing is void")


def check_build() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        cwd = os.getcwd()
        os.chdir(tmp)
        try:
            git("init", "-q")
            for path, text in {"pilot/bashir/course.yaml": "c: 1\n", "spikes/goal-tutor-bench/goal.json": "{}\n",
                               "docs/progress.yaml": "a: 1\n", "spikes/goal-tutor-bench/README.md": "r\n"}.items():
                Path(path).parent.mkdir(parents=True, exist_ok=True)
                Path(path).write_text(text, encoding="utf-8")
            git("add", "-A")
            git("commit", "-q", "-m", "c1")
            c1 = git("rev-parse", "HEAD")
            Path("docs/progress.yaml").write_text("a: 2\n", encoding="utf-8")
            Path("spikes/goal-tutor-bench/README.md").write_text("r2\n", encoding="utf-8")
            Path("spikes/goal-tutor-bench/results").mkdir(parents=True)
            Path("spikes/goal-tutor-bench/results/x.json").write_text("{}\n", encoding="utf-8")
            git("add", "-A")
            git("commit", "-q", "-m", "c2")
            c2 = git("rev-parse", "HEAD")
            repo = Path(tmp)
            expect(same_build(c1, c2, repo), "progress, README and results only: same_build")
            Path("pilot/bashir/course.yaml").write_text("c: 2\n", encoding="utf-8")
            git("commit", "-q", "-am", "c3")
            c3 = git("rev-parse", "HEAD")
            expect(not same_build(c1, c3, repo), "pilot/bashir/course.yaml changed: build_differs")
            # main() end to end on real commits: a measured pair passes, a pair across c3 is void
            off, all_ = pair(lost={0, 1, 2}, gained={3})
            with tempfile.TemporaryDirectory() as runs_tmp:
                rt = Path(runs_tmp)
                write_run(rt / "off", off, "off", approved=None, commit=c1)
                write_run(rt / "all", all_, "all", date="2026-12-10", approved=1, commit=c2)
                evaluate_main(rt / "off", rt / "all", rt / "out", repo)
                tag = json.loads(PREREG.read_text(encoding="utf-8"))["tag"]
                v = json.loads((rt / "out" / f"verdict-{tag}.json").read_text(encoding="utf-8"))
                expect(v["verdict"] == "pass" and (v["lost"], v["gained"], v["n"]) == (3, 1, 40),
                       f"main pass case: {v.get('verdict')}")
                write_run(rt / "all3", all_, "all", date="2026-12-10", approved=1, commit=c3)
                evaluate_main(rt / "off", rt / "all3", rt / "out3", repo)
                v3 = json.loads((rt / "out3" / f"verdict-{tag}.json").read_text(encoding="utf-8"))
                expect(v3["verdict"] == "void" and v3["causes"] == ["build_differs"],
                       f"main void case: {v3}")
            git("checkout", "-q", c1, "--", "pilot/bashir/course.yaml")
            Path("spikes/goal-tutor-bench/goal.json").write_text('{"x": 1}\n', encoding="utf-8")
            git("commit", "-q", "-am", "c4")
            c4 = git("rev-parse", "HEAD")
            expect(not same_build(c1, c4, repo), "goal.json changed: build_differs")
        finally:
            os.chdir(cwd)
    expect(ALLOWED_BETWEEN == ("docs/progress.yaml", "spikes/goal-tutor-bench/README.md",
                               "spikes/goal-tutor-bench/results/"), "ALLOWED_BETWEEN pinned")


def check_node() -> None:
    global CHECKS
    CHECKS += 1
    proc = subprocess.run(["node", "--experimental-strip-types", "--test", str(HERE / "bench_goal_check.mts")],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        FAILS.append(f"bench_goal_check.mts: exit {proc.returncode}\n{proc.stdout[-2000:]}{proc.stderr[-2000:]}")


def main() -> int:
    check_paired_and_verdict()
    check_loading()
    check_voids()
    check_build()
    check_node()
    if FAILS:
        for f in FAILS:
            print("FAIL", f)
        print(f"FAILED {len(FAILS)} of {CHECKS} checks")
        return 1
    print(f"PASS {CHECKS} checks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
