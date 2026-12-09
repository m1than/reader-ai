"""$0 dry run of spikes/_lib/driver.py: every check uses temp files, temp git repos and no model call.

    python3 -E spikes/_lib/dryrun_driver.py      prints {"dry_run": "PASS", "checks": N} or lists the failures
"""

from __future__ import annotations

import hashlib
import json
import random
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any

import yaml

import driver as D

TAG = "t-2026"
SHA = "ab" * 32
TODAY = date(2026, 12, 10)
RESULTS: list[tuple[str, bool]] = []
READS = ("spec/fixtures/SRV-SKILLS/skills.yaml", "spec/fixtures/SRV-AGENT/pricing.yaml",
         "spikes/compile-cost/lesson-L02.json")  # the three files prep reads; default prereg inputs


def check(name: str, cond: bool) -> None:
    RESULTS.append((name, bool(cond)))


def raised(fn: Callable[[], Any], *needles: str) -> bool:
    """True when fn raises SystemExit or ValueError whose message contains every needle."""
    try:
        fn()
    except (SystemExit, ValueError) as e:
        return all(n in str(e) for n in needles)
    return False


@contextmanager
def tmp() -> Iterator[Path]:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "results").mkdir()
        yield root


def mk_prereg(**kw: Any) -> dict[str, Any]:
    p: dict[str, Any] = {
        "task": "V.test", "tag": TAG, "permission": ["k"], "funding": "live_runs_usd", "kind": "compile",
        "run_cap_usd": 8.0, "lifetime_cap_usd": 16.0, "runs": 2, "voids_allowed": 1, "stop_after_fail": True,
        "source_sha256": SHA, "source_pages": 25, "inputs": list(READS), "clean_paths": [], "dirty_allowed": [],
        "cfg": {"a1": False, "notebook_cap": 64000, "diagrams": 3, "measure_revise": False},
        "controls": ["diagram_request"], "mission_required": False, "requires": None, "same_harness_as": None,
    }
    p.update(kw)
    return p


def mk_bench(**kw: Any) -> dict[str, Any]:
    p = mk_prereg(kind="bench", **kw)
    for k in ("source_sha256", "source_pages", "cfg"):
        del p[k]
    return p


def mk_progress(*, live: float = 100.0, spent: float = 0.0, ledger: list[dict[str, Any]] | None = None,
                permission_text: str = "$16 cap", tasks: list[dict[str, Any]] | None = None,
                daily: dict[str, Any] | None = None, compile_usd: float = 8.0) -> dict[str, Any]:
    budget: dict[str, Any] = {
        "live_runs_usd": live, "spent_usd": spent, "ledger": list(ledger or []),
        "compile_cap_usd": {"usd": compile_usd}, "daily_cap_usd": daily or {"date": date(2000, 1, 1), "usd": 40},
        "k": permission_text,
    }
    return {"budget": budget, "tasks": tasks or [{"id": "V.test", "approved_tree": "T", "result": ""}]}


def cov(progress: dict[str, Any], p: dict[str, Any], lifetime: float = 0.0, unl: float = 0.0) -> str | None:
    return D.covered(progress, p, lifetime, unl, TODAY)


def covered_why(progress: dict[str, Any], p: dict[str, Any], lifetime: float, unl: float) -> str | None:
    return cov(progress, p, lifetime, unl)


def covered_ok(progress: dict[str, Any], p: dict[str, Any], lifetime: float, unl: float) -> bool:
    return cov(progress, p, lifetime, unl) is None


def write_rows(run_dir: Path, rows: list[dict[str, Any]]) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "calls.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")


def completed(seq: int, usd: float, assumed: bool = False) -> dict[str, Any]:
    r: dict[str, Any] = {"seq": seq, "total_cost_usd": usd}
    if assumed:
        r["cost_assumed"] = True
    return r


def summ(rid: str, *, tree: str | None = "T", status: str = "measured", stop: str = "passed", ok: bool = True,
         cost: float = 1.0, commit: str = "c1") -> dict[str, Any]:
    s: dict[str, Any] = {"run_id": rid, "commit": commit, "status": status, "stop": stop, "prereg": TAG,
                         "source_sha256": SHA, "total_cost_usd": cost}
    if tree is not None:
        s["config_tree"] = tree
    if status == "measured":
        s["controls"] = {"diagram_request": ok}
    return s


def dec(summaries: list[dict[str, Any]], res: Path, *, verdicts: dict[str, str] | None = None,
        progress: dict[str, Any] | None = None, p: dict[str, Any] | None = None, head: str = "T",
        lifetime: float = 0.0, unl: float = 0.0, **kw: Any) -> str:
    return D.decide(summaries, verdicts or {}, progress or mk_progress(), p or mk_prereg(), res, head,
                    lifetime, unl, TODAY, **kw)


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=dry", "-c", "user.email=dry@invalid", *args],
                          check=True, capture_output=True, text=True).stdout


def commit_all(repo: Path, msg: str) -> str:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", msg)
    return git(repo, "rev-parse", "HEAD").strip()


def case_covered() -> None:
    # 1. left == cap is covered; cap - 0.01 is refused, the reason holds both numbers
    b = mk_bench(run_cap_usd=10.0)
    check("1a covered left == cap", cov(mk_progress(spent=90.0), b) is None)
    why = cov(mk_progress(spent=90.01), b) or ""
    check("1b refused below cap names both numbers", why.startswith("blocked") is False and "9.99" in why and "10.00" in why)
    # 2. permission keys
    p = mk_prereg()
    pr = mk_progress()
    del pr["budget"]["k"]
    check("2a missing permission key refused", cov(pr, p) is not None)
    pr = mk_progress()
    pr["budget"]["k"] = 16
    check("2b non-string permission refused", cov(pr, p) is not None)
    check("2c text without $16 refused", cov(mk_progress(permission_text="$15 cap"), p) is not None)
    check("2d $160 and $16.5 do not count for 16",
          cov(mk_progress(permission_text="$160 and $16.5"), p) is not None)
    pr = mk_progress(permission_text="no")
    pr["budget"]["b"] = "$6.30 spike"
    pr["budget"]["a"] = "no"
    del pr["budget"]["k"]
    check("2e $6.30 in the second key of a list counts for 6.30",
          cov(pr, mk_prereg(permission=["a", "b"], lifetime_cap_usd=6.3, run_cap_usd=3.15)) is None)
    # 3. lifetime
    check("3a lifetime 8 + cap 8 <= 16 covered", cov(mk_progress(), mk_prereg(), lifetime=8.0) is None)
    check("3b lifetime 8.01 + cap 8 refused", cov(mk_progress(), mk_prereg(), lifetime=8.01) is not None)
    # 4. daily cap dated today, other dates ignored, compile cap
    led = [{"task": "V.test", "usd": 4.0, "date": TODAY, "funding": "live_runs_usd", "what": "x"}]
    today_daily = {"date": TODAY, "usd": 10}
    bench6 = mk_bench(run_cap_usd=6.0)
    check("4a daily cap dated today: cap == usd - today's rows covered",
          cov(mk_progress(ledger=led, daily=today_daily), bench6) is None)
    check("4b daily cap dated today: 6.01 refused",
          cov(mk_progress(ledger=led, daily=today_daily), mk_bench(run_cap_usd=6.01)) is not None)
    other = {"date": date(2026, 12, 9), "usd": 1}
    check("4c other date ignored",
          cov(mk_progress(ledger=led, daily=other), bench6) is None)
    check("4d compile cap 8.01 > 8 refused", cov(mk_progress(), mk_prereg(run_cap_usd=8.01)) is not None)
    check("4e compile cap 8 covered", cov(mk_progress(), mk_prereg()) is None)
    check("4f funding must be live_runs_usd", cov(mk_progress(), mk_prereg(funding="test_budget_usd")) is not None)


def case_lifetime() -> None:
    # 5. lifetime_spent (A3, A15)
    p = mk_prereg()
    with tmp() as root:
        res = root / "results"
        led = [{"task": "V.test", "usd": 4.5, "what": "a"}, {"task": "V.test", "usd": 4.5, "what": "b"}]
        prog = mk_progress(ledger=led)
        check("5a empty results, ledger 9.0 -> 9.0", abs(D.lifetime_spent(res, prog, p) - 9.0) < 1e-9)
        check("5b an $8 run refused at L 16 with ledger 9.0",
              cov(prog, p, lifetime=D.lifetime_spent(res, prog, p)) is not None)
        runA, runB = "20261201T000001Z", "20261201T000002Z"
        prog = mk_progress(ledger=[{"task": "V.test", "usd": 5.0, "what": f"run {runA}"}])
        write_rows(res / runB, [completed(1, 3.0)])
        check("5c ledger A 5 + unledgered B 3 = 8.0",
              abs(D.lifetime_spent(res, prog, p) - 8.0) < 1e-9)
        benchp = mk_bench(run_cap_usd=3.15)
        empty = root / "bres"
        (empty / "benchrun").mkdir(parents=True)
        check("5d bench run dir without spend.json counts at run cap 3.15",
              abs(D.lifetime_spent(empty, mk_progress(), benchp) - 3.15) < 1e-9)
    # 6. unledgered
    with tmp() as root:
        res = root / "results"
        runA, runC, runD = "20261202T000001Z", "20261202T000002Z", "20261202T000003Z"
        write_rows(res / runA, [completed(1, 7.0)])
        write_rows(res / runC, [completed(1, 2.0)])
        write_rows(res / runD, [completed(1, 1.5)])
        prog = mk_progress(spent=7.0, ledger=[
            {"task": "V.test", "usd": 7.0, "what": f"run {runA}"},
            {"task": "V.other", "usd": 0.0, "what": f"run {runD}"},
        ])
        check("6 ledgered A excluded; other task's row does not count; C 2.0 + D 1.5 = 3.5",
              abs(D.unledgered(res, prog, p) - 3.5) < 1e-9)
        # review: covered's left does not subtract the ledgered run A a second time (spent 7 once; left 93)
        big = mk_bench(run_cap_usd=93.0, lifetime_cap_usd=100.0)
        prog_a = mk_progress(spent=7.0, permission_text="$100 cap", ledger=[
            {"task": "V.test", "usd": 7.0, "what": f"run {runA}"}])
        with tmp() as only_a:
            write_rows(only_a / "results" / runA, [completed(1, 7.0)])
            unl_a = D.unledgered(only_a / "results", prog_a, big)
        check("6b covered left = 100 - 7 = 93 with A ledgered (no double count)",
              covered_ok(prog_a, big, 0.0, unl_a))
        check("6c left 93.01 refused and names 93.00",
              "93.00" in str(covered_why(prog_a, mk_bench(run_cap_usd=93.01, lifetime_cap_usd=100.0), 0.0, unl_a)))
    # review: unledgered matches the run id on word boundaries (run R1 is not named by a row for run R10)
    with tmp() as root:
        res = root / "results"
        write_rows(res / "R1", [completed(1, 2.0)])
        prog = mk_progress(ledger=[{"task": "V.test", "usd": 9.0, "what": "t run R10 (k): passed; results/R10"}])
        check("6d a row for R10 does not name R1", abs(D.unledgered(res, prog, p) - 2.0) < 1e-9)
    # 7. spent_in
    with tmp() as root:
        d = root / "run"
        write_rows(d, [{"seq": 1, "intent": True, "bound_usd": 2.4}, completed(1, 1.1),
                       {"seq": 2, "intent": True, "bound_usd": 2.4}])
        check("7a open intent at bound: 1.1 + 2.4", abs(D.spent_in(d, p) - 3.5) < 1e-9)
        bd = root / "bench"
        bd.mkdir()
        (bd / "spend.json").write_text(json.dumps({"usd": 1.23}), encoding="utf-8")
        check("7b bench spend.json honoured", abs(D.spent_in(bd, mk_bench()) - 1.23) < 1e-9)


def case_load_and_voids() -> None:
    # 8. load_prereg refusals
    with tmp() as root:
        f = root / "prereg.json"

        def load(obj: dict[str, Any]) -> dict[str, Any]:
            f.write_text(json.dumps(obj), encoding="utf-8")
            return D.load_prereg(f)

        check("8a valid prereg loads", load(mk_prereg())["tag"] == TAG)
        base = mk_prereg()
        check("8b cfg cap_usd refused", raised(lambda: load({**base, "cfg": {**base["cfg"], "cap_usd": 20}}), "cap_usd"))
        check("8c cfg mission refused",
              raised(lambda: load({**base, "cfg": {**base["cfg"], "mission": {"outcome": "x"}}}), "mission"))
        check("8d unknown top-level key refused", raised(lambda: load({**base, "extra": 1}), "extra"))
        check("8e cfg diagrams True refused (strict int)",
              raised(lambda: load({**base, "cfg": {**base["cfg"], "diagrams": True}}), "diagrams"))
        # review: scalar types. Numbers for the caps (not bool, not str); ints for runs and voids_allowed (not bool)
        for key, bad_value in (("run_cap_usd", "8"), ("lifetime_cap_usd", True), ("runs", True),
                               ("voids_allowed", True), ("runs", "2")):
            check(f"8f {key}={bad_value!r} refused",
                  raised(lambda k=key, v=bad_value: load({**base, k: v}), key))
        check("8g numeric caps as ints still load",
              load({**base, "run_cap_usd": 8, "lifetime_cap_usd": 16})["run_cap_usd"] == 8)
    # 9. voids
    p = mk_prereg()
    check("9a void_provider gives exactly its stop", D.voids({"status": "void", "stop": "void_provider"}, p) == ["void_provider"])
    check("9b measured missing a control gives control:<name>",
          D.voids({"status": "measured", "prereg": TAG, "source_sha256": SHA, "controls": {}}, p)
          == ["control:diagram_request"])
    check("9c clean measured gives []",
          D.voids({"status": "measured", "prereg": TAG, "source_sha256": SHA,
                   "controls": {"diagram_request": True}}, p) == [])


def case_decide() -> None:
    # 10 and 11 and 12: one line per case
    with tmp() as root:
        res = root / "results"
        # line 1: requires
        pr = mk_prereg(requires={"task": "V.dep", "result_prefix": "PASS"})
        tasks = [{"id": "V.test", "approved_tree": "T", "result": ""}, {"id": "V.dep", "result": "FAIL no"}]
        check("10-1 requires FAIL blocks", dec([], res, p=pr, progress=mk_progress(tasks=tasks)).startswith(
            "blocked:V.dep has not passed (result: FAIL no)"))
        tasks[1]["result"] = "PASS yes"
        check("14 requires PASS passes", dec([], res, p=pr, progress=mk_progress(tasks=tasks)) == "run")
        # line 2: config trees and the harness tree
        check("10-2 head tree not approved blocks", dec([], res, head="X").startswith("blocked:config tree X"))
        check("10-2b run without config_tree blocks",
              dec([summ("R1", tree=None)], res).startswith("blocked:run R1 has no config_tree"))
        check("10-2c run tree not approved blocks",
              dec([summ("R1", tree="X")], res).startswith("blocked:config tree X"))
        ph = mk_prereg(same_harness_as="V.other")
        ptasks = [{"id": "V.test", "approved_tree": "T"}, {"id": "V.other", "approved_harness_tree": "H"}]
        pg = mk_progress(tasks=ptasks)
        check("10-2d harness tree missing blocks", dec([], res, p=ph, progress=pg).startswith("blocked:harness tree"))
        check("10-2e harness tree not approved blocks",
              dec([], res, p=ph, progress=pg, head_harness_tree="H2").startswith("blocked:harness tree"))
        check("10-2f approved harness tree passes",
              dec([], res, p=ph, progress=pg, head_harness_tree="H") == "run")
        # line 3: config chain
        def harness_run(rid: str, tree: str, stop: str = "stage_failed") -> dict[str, Any]:
            write_rows(res / rid, [completed(1, 1.0)])
            return summ(rid, tree=tree, status="void", stop=stop, cost=1.0)

        check("10-3a measured R1 then HEAD changed blocks",
              dec([summ("R1")], res, head="T2", changed=lambda c: ["spikes/x/harness.py"]).startswith(
                  "blocked:configuration changed after run R1") and "spikes/x/harness.py" in dec(
                  [summ("R1")], res, head="T2", changed=lambda c: ["spikes/x/harness.py"]))
        check("10-3b harness void R1 then HEAD changed: run",
              dec([harness_run("R1", "T")], res, head="T2", lifetime=1.0) == "run")
        check("10-3c measured R1, void R2 at T, HEAD changed blocks",
              dec([summ("R1"), harness_run("R2", "T")], res, head="T2").startswith(
                  "blocked:configuration changed after run R2"))
        # review 2026-12-09 BLOCKING 1: a harness void and its fix, then a measured run, must not block for good
        check("10-3d void@T, measured@T2, HEAD T2 runs",
              dec([harness_run("R1", "T"), summ("R2", tree="T2")], res, head="T2") == "run")
        check("10-3e void@T, measured@T2, HEAD T3 still blocked",
              dec([harness_run("R1", "T"), summ("R2", tree="T2")], res, head="T3").startswith(
                  "blocked:configuration changed after run R2"))
        check("10-3f a change with no commit on the run is a clear block",
              dec([summ("R1", commit="")], res, head="T2", changed=lambda c: ["x"]) == (
                  "blocked:run R1 has no commit"))
        # 11: a README/results-only change keeps the tree, so run 1 stays measured and run 2 is allowed
        with tempfile.TemporaryDirectory() as gd:
            repo = Path(gd)
            git(repo, "init", "-q")
            (repo / "spikes/x/results/r").mkdir(parents=True)
            (repo / "spikes/x/evaluate.py").write_text("a = 1\n", encoding="utf-8")
            (repo / "spikes/x/README.md").write_text("r1\n", encoding="utf-8")
            (repo / "spikes/x/results/r/summary.json").write_text("s1\n", encoding="utf-8")
            c1 = commit_all(repo, "one")
            gp = mk_prereg(clean_paths=["spikes/x"])
            t1 = D.config_tree(gp, repo, c1)
            (repo / "spikes/x/README.md").write_text("r2\n", encoding="utf-8")
            (repo / "spikes/x/results/r/summary.json").write_text("s2\n", encoding="utf-8")
            c2 = commit_all(repo, "two")
            t2 = D.config_tree(gp, repo, c2)
            check("11a README and results changes keep the config tree", t1 == t2)
            (repo / "spikes/x/evaluate.py").write_text("a = 2\n", encoding="utf-8")
            t3 = D.config_tree(gp, repo, commit_all(repo, "three"))
            check("11b evaluate.py change changes the config tree", t3 != t1)
        check("11c run 1 stays measured, run 2 allowed",
              dec([summ("R1", commit="C1")], res, progress=mk_progress(tasks=[{"id": "V.test", "approved_tree": "T"}]),
                  head="T") == "run" and D.voids(summ("R1"), mk_prereg()) == [])
        # line 4: stop after fail
        check("10-4 measured fail stops", dec([summ("R1")], res, verdicts={"R1": "fail"}) == "done:run R1 fails")
        # line 5: enough measured runs
        check("10-5 two measured runs done",
              dec([summ("R1"), summ("R2")], res, verdicts={"R1": "pass", "R2": "pass"}) == "done:2 measured runs")
        # line 6: zero-evidence newest void
        write_rows(res / "R2", [{"seq": 1, "intent": True, "bound_usd": 2.4}, completed(1, 2.4, assumed=True)])
        ev = summ("R2", status="void", stop="void_provider", cost=2.4)
        check("10-6a zero-evidence void blocks",
              dec([ev], res, lifetime=2.4).startswith("blocked:void R2 has no evidence of a provider call"))
        (res / "R2" / "ack.json").write_text("{}", encoding="utf-8")
        check("10-6b with ack it runs (lifetime 2.4)", dec([ev], res, lifetime=2.4) == "run")
        with tmp() as r2:
            rr = r2 / "results"
            (rr / "R3").mkdir()
            cfg_bad = summ("R3", status="void", stop="refused", cost=0.0)
            check("10-6c refused zero-evidence void is a configuration problem",
                  dec([cfg_bad], rr).startswith("blocked:void R3 is a configuration problem (refused)"))
        # line 7: other voids over the allowance
        check("10-7 two harness voids over voids_allowed 1",
              dec([harness_run("R1", "T"), harness_run("R2", "T")], res, head="T", lifetime=2.0)
              == "blocked:2 void runs (allowed 1)")
        # line 8: newest harness void at HEAD's tree
        check("10-8 harness void at HEAD's tree",
              dec([harness_run("R1", "T")], res, head="T", lifetime=1.0)
              == "blocked:harness void (stage_failed): fix it in a commit first")
        # line 9: covered refuses
        check("10-9 covered refuses", dec([], res, progress=mk_progress(spent=95.0)).startswith(
            "blocked:live_runs_usd"))
        # line 10: run
        check("10-10 run", dec([], res) == "run")


def case_zero_evidence_and_close() -> None:
    # 12a: a no_summary stub with no calls.jsonl (empty token): zero-evidence, $0, needs ack; mission (L 8) can run after
    mission = mk_prereg(lifetime_cap_usd=8.0, run_cap_usd=8.0)
    with tmp() as root:
        res = root / "results"
        (res / "R1").mkdir()
        D.close(mission, res / "R1", "c1", "T")
        stub = json.loads((res / "R1" / "summary.json").read_text(encoding="utf-8"))
        check("12-close stub carries config_tree, no_summary, $0",
              stub["config_tree"] == "T" and stub["stop"] == "no_summary" and stub["total_cost_usd"] == 0)
        check("12a empty-token stub is zero-evidence", D.zero_evidence(res / "R1"))
        check("12a blocks until ack", dec([stub], res, p=mission, lifetime=0.0).startswith(
            "blocked:void R1 has no evidence of a provider call: check the token"))
        (res / "R1" / "ack.json").write_text("{}", encoding="utf-8")
        check("12a after ack, mission-cost (L 8) runs",
              dec([stub], res, p=mission, progress=mk_progress(permission_text="$8 cap"), lifetime=0.0) == "run")
    # 12: part (a) zero-evidence void keeps its bounds in the lifetime sum
    with tmp() as root:
        res = root / "results"
        write_rows(res / "R1", [{"seq": 1, "intent": True, "bound_usd": 2.4}, completed(1, 2.4, assumed=True)])
        check("12 zero_evidence part (a) with assumed costs", D.zero_evidence(res / "R1"))
        check("12 lifetime_spent keeps 2.4 of the assumed void", abs(D.lifetime_spent(
            res, mk_progress(), mission) - 2.4) < 1e-9)
        (res / "R1" / "ack.json").write_text("{}", encoding="utf-8")
        why = dec([summ("R1", status="void", stop="void_provider", cost=2.4)], res, p=mission,
                  progress=mk_progress(permission_text="$8 cap"), lifetime=2.4)
        check("12 with ack, 2.4 booked leaves a money refusal at L 8", why.startswith("blocked:lifetime 2.40"))
    # 12b: close adds the tree to a summary without one
    with tmp() as root:
        d = root / "R9"
        d.mkdir()
        (d / "summary.json").write_text(json.dumps({"status": "void", "stop": "source_mismatch", "prereg": TAG}),
                                        encoding="utf-8")
        D.close(mk_prereg(), d, "c1", "TT")
        s = json.loads((d / "summary.json").read_text(encoding="utf-8"))
        check("12b close adds config_tree and keeps the stop",
              s.get("config_tree") == "TT" and s["stop"] == "source_mismatch")


def case_prep() -> None:
    # 13: mission validation in prep
    obj_ok = {"outcome": "Learn the topic", "use_contexts": [{"where": "w", "how": "h"}]}
    with tmp() as root:
        def mission_file(obj: Any, name: str = "mission.md") -> Path:
            f = root / name
            f.write_text("# Mission\n\n```json\n" + json.dumps(obj) + "\n```\n", encoding="utf-8")
            return f

        priv = root / "private"
        out = root / "config.json"
        pm = mk_prereg()
        bad = [
            ("13a extra key refused", {**obj_ok, "extra": "EXTRA_SECRET_VALUE"}, "extra"),
            ("13b outcome 501 refused", {"outcome": "Z" * 501, "use_contexts": []}, "500"),
            ("13c four contexts refused", {"outcome": "o", "use_contexts": [{"where": "w", "how": "h"}] * 4}, "3"),
            ("13d where 121 refused", {"outcome": "o", "use_contexts": [{"where": "W" * 121, "how": "h"}]}, "120"),
        ]
        for name, obj, needle in bad:
            f = mission_file(obj)
            ok = False
            try:
                D.prep(pm, out, "RUN1", "c1", "T", f, priv)
            except SystemExit as e:
                msg = str(e)
                ok = needle in msg and "SECRET" not in msg and "ZZZ" not in msg and "WWW" not in msg
            check(name, ok)
        check("13e no fenced block refused",
              raised(lambda: D.prep(pm, out, "RUN1", "c1", "T", _plain(root), priv), "json"))
        check("13f mission_required without --mission refused",
              raised(lambda: D.prep(mk_prereg(mission_required=True), out, "RUN1", "c1", "T", None, None),
                     "mission"))
        check("13g bench kind refused, naming the bench runner",
              raised(lambda: D.prep(mk_bench(), out, "RUN1", "c1", "T", None, None), "bench"))
        ok_file = mission_file(obj_ok, "ok.md")
        got = D.prep(pm, out, "RUN1", "c1", "T", ok_file, priv)
        check("13h valid mission returns only counts and the tree",
              set(got) <= {"config_tree", "mission_keys", "outcome_chars", "use_contexts", "mission_bytes"}
              and got["config_tree"] == "T" and got["outcome_chars"] == len(obj_ok["outcome"])
              and got["use_contexts"] == 1)
        msha = hashlib.sha256(ok_file.read_bytes()).hexdigest()
        check("13i no value and no sha256 in the returned dict",
              "Learn the topic" not in str(got) and msha not in str(got))
        cfg = json.loads(out.read_text(encoding="utf-8"))
        check("13j config.json holds the mission", cfg.get("mission") == obj_ok)
        check("13k private mission.sha256 written", (priv / "mission.sha256").read_text().strip() == msha)
        check("13l private dir inside the repo refused",
              raised(lambda: D.prep(pm, root / "c2.json", "RUN1", "c1", "T", ok_file, D.REPO / "spikes" / "_lib"),
                     "repository"))
        check("13m config out inside the repo refused when it holds a mission",
              raised(lambda: D.prep(pm, D.REPO / "spikes" / "_lib" / "x.json", "RUN1", "c1", "T", ok_file, priv),
                     "repository"))
        plain = D.prep(pm, root / "plain.json", "RUN1", "c1", "T", None, None)
        check("13n no mission returns only config_tree", plain == {"config_tree": "T"})


def _plain(root: Path) -> Path:
    f = root / "nofence.md"
    f.write_text("no block here\n", encoding="utf-8")
    return f


def case_bench_ledger_property() -> None:
    # 15: bench_spend
    with tmp() as root:
        bd = root / "bench"
        bd.mkdir()
        recs: list[dict[str, Any]] = [{"state": "answered", "usd": 0.1} for _ in range(39)]
        recs.append({"state": None, "usd": 0})
        (bd / "tutor-bench-20261210T000000Z.json").write_text(json.dumps({"records": recs}), encoding="utf-8")
        rd = root / "run"
        got = D.bench_spend(bd, rd)
        check("15a 39 answered + 1 pending = 3.9 + 0.30", abs(got - 4.2) < 1e-9)
        check("15b spend.json written", json.loads((rd / "spend.json").read_text())["usd"] == got)
        bd2 = root / "bench2"
        bd2.mkdir()
        recs2 = [{"state": "answered", "usd": 0.1}, {"state": "expired", "usd": 0},
                 {"state": "refused", "usd": 0}]
        (bd2 / "tutor-bench-20261210T000001Z.json").write_text(json.dumps({"records": recs2}), encoding="utf-8")
        check("15c expired with usd 0 charged 0.30, refused at its usd",
              abs(D.bench_spend(bd2, root / "run2") - 0.4) < 1e-9)
        bd3 = root / "bench3"
        bd3.mkdir()
        (bd3 / "tutor-bench-20261210T000002Z.json").write_text(
            json.dumps({"records": [{"state": None, "usd": 0.5}]}), encoding="utf-8")
        check("15d a non-terminal record charges max(usd, 0.30) (bench.ts mayAsk)",
              abs(D.bench_spend(bd3, root / "run3") - 0.5) < 1e-9)
    # 16: ledger_row round trip
    p = mk_prereg()
    with tmp() as root:
        res = root / "results"
        rid = "20261210T000005Z"
        write_rows(res / rid, [completed(1, 2.5)])
        (res / rid / "summary.json").write_text(json.dumps({"total_cost_usd": 2.5, "stop": "passed"}), encoding="utf-8")
        row = D.ledger_row(p, res / rid, TODAY)
        parsed = yaml.safe_load(row[2:])
        check("16a ledger row parses", parsed["task"] == "V.test" and abs(parsed["usd"] - 2.5) < 1e-9
              and parsed["funding"] == "live_runs_usd")
        check("16b ledger row names the run id", rid in parsed["what"] and "results/" + rid in parsed["what"])
        check("16c the row is picked up as ledgered", D.unledgered(
            res, mk_progress(ledger=[parsed]), p) == 0.0)
    # 17: property over 300 random tuples
    rnd = random.Random(20261210)
    bad = 0
    for _ in range(300):
        live = rnd.uniform(0, 100)
        spent = rnd.uniform(0, 100)
        life = rnd.uniform(0, 16)
        cap = rnd.uniform(0.5, 10)
        got = cov(mk_progress(live=live, spent=spent), mk_prereg(run_cap_usd=cap), lifetime=life)
        expected = (live - spent >= cap - 1e-9) and (life + cap <= 16 + 1e-9) and (cap <= 8 + 1e-9)
        if (got is None) != expected:
            bad += 1
    check("17 covered is None iff every inequality holds (300 tuples)", bad == 0)


def case_inputs_and_cli() -> None:
    # review BLOCKING 2: an uncommitted edit to a file prep reads must make the run dirty
    with tempfile.TemporaryDirectory() as gd:
        repo = Path(gd)
        git(repo, "init", "-q")
        (repo / "spikes/x").mkdir(parents=True)
        (repo / "spec/fixtures").mkdir(parents=True)
        (repo / "spikes/x/evaluate.py").write_text("a\n", encoding="utf-8")
        (repo / "spec/fixtures/pricing.yaml").write_text("p: 1\n", encoding="utf-8")
        commit_all(repo, "base")
        p = mk_prereg(clean_paths=["spikes/x"], inputs=["spec/fixtures/pricing.yaml"])
        check("B2a committed tree is clean", D.clean(p, repo) == [])
        (repo / "spec/fixtures/pricing.yaml").write_text("p: 2\n", encoding="utf-8")
        check("B2b an uncommitted input edit is listed", D.clean(p, repo) == ["spec/fixtures/pricing.yaml"])
        exempt = mk_prereg(clean_paths=["spikes/x"], inputs=["spec/fixtures/pricing.yaml"],
                           dirty_allowed=["spec/fixtures/pricing.yaml"])
        check("B2c dirty_allowed exempts it", D.clean(exempt, repo) == [])
    # review BLOCKING 2: prep reads three files; each must be a declared input
    with tmp() as root:
        partial = mk_prereg(inputs=["spec/fixtures/SRV-AGENT/pricing.yaml"])
        check("B2d prep refuses when skills.yaml is not an input",
              raised(lambda: D.prep(partial, root / "c.json", "RUN1", "c1", "T", None, None), "skills.yaml"))
        full = mk_prereg(inputs=["spec/fixtures/SRV-SKILLS/skills.yaml", "spec/fixtures/SRV-AGENT/pricing.yaml",
                                 "spikes/compile-cost/lesson-L02.json"])
        check("B2e prep with all three inputs runs",
              D.prep(full, root / "c2.json", "RUN1", "c1", "T", None, None) == {"config_tree": "T"})
    # review: log-line stamps the run's config.json commit
    with tmp() as root:
        rd = root / "spike" / "results" / "R1"
        rd.mkdir(parents=True)
        (rd / "config.json").write_text(json.dumps({"commit": "abcdef012345xyz"}), encoding="utf-8")
        line = D.log_line(mk_prereg(), rd, "agent", "cmd", "ZZZZ0000", "measured")
        check("L1 log line carries the config commit", "(abcdef012345)" in line and "ZZZZ0000" not in line)
        (rd / "summary.json").write_text(json.dumps({"commit": "fedcba987654xyz", "stop": "passed"}), encoding="utf-8")
        line = D.log_line(mk_prereg(), rd, "agent", "cmd", "ZZZZ0000", "measured")
        check("L2 log line prefers the summary's commit", "(fedcba987654)" in line and "abcdef012345" not in line)
    # review: next/covered refuse a results path other than <spike>/results
    with tmp() as root:
        spike = root / "spike"
        spike.mkdir()
        pj = spike / "prereg.json"
        pj.write_text(json.dumps(mk_prereg()), encoding="utf-8")
        (root / "p.yaml").write_text(yaml.safe_dump(mk_progress()), encoding="utf-8")
        check("R1 covered refuses another results path",
              raised(lambda: D.main(["covered", str(pj), str(root / "elsewhere"), str(root / "p.yaml")]), "results"))


def main() -> int:
    case_covered()
    case_lifetime()
    case_load_and_voids()
    case_decide()
    case_zero_evidence_and_close()
    case_prep()
    case_bench_ledger_property()
    case_inputs_and_cli()
    failed = [n for n, ok in RESULTS if not ok]
    if failed:
        for n in failed:
            print("FAIL", n)
        print(json.dumps({"dry_run": "FAIL", "checks": len(RESULTS), "failed": len(failed)}))
        return 1
    print(json.dumps({"dry_run": "PASS", "checks": len(RESULTS)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
