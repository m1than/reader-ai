"""Host-side steps of run.sh (no model call, no secret): the budget check, the next-run decision, the container's
config, closing a run, and the source hash.

    python3 -E driver.py next <results> <progress.yaml> <commit>     prints run | done:<why> | blocked:<why>
    python3 -E driver.py prep <config.json> <run_id> <commit>        writes the container's config
    python3 -E driver.py close <results>/<run_id> <commit>           a run without summary.json -> void (harness)
    python3 -E driver.py spent <results>/<run_id>                    the run's spend (killed calls at their bound)
    python3 -E driver.py source-sha <source dir>                     the rendered source's sha256
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import yaml

import evaluate
import rules as R

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
RUN_CAP_USD = 8.00        # per run (budget.compile_cap_usd; ADR-0044 Decision 8 "Spend")
# Every run of this directory, the 2026-12-05 runs ($3.259979) included, counts against the $16 of
# budget.prereq_cost_by_agent, so the re-measure has at most $12.74 (owner confirm round 6).
LIFETIME_CAP_USD = 16.00
# Re-measure 2026-12-06 (README): the configuration every new run gets.
PREREG = evaluate.PREREG
PRIOR_SPEND_USD = 3.259979  # the 2026-12-05 runs (results/20261205T201700Z, 20261205T202254Z): must be counted
A1 = False                # ADR-0041's configuration without A1 (owner confirm round 6: option (b))
NOTEBOOK_CAP = 64000      # draft and revise max_output_tokens: the headroom lever (README, "Re-measure")
RUNS = 2
VOIDS_ALLOWED = 1         # a void run is re-run once (ADR-0044 Decision 8); a second void blocks
OUTSIDE_VOIDS = {"void_provider"}  # voids from outside the compile: re-run at the same commit; others need a fix
INPUTS = ("spec/fixtures/SRV-SKILLS/skills.yaml", "spec/fixtures/SRV-AGENT/pricing.yaml",
          "spikes/compile-cost/lesson-L02.json")  # read from outside this directory; their sha256 go in summary.json
# Pre-registered: sha256 of the rendered source of L02 (rules.render_source over data/spikes/compile-cost/source,
# PDF pages 60-84, the pages spikes/compile-cost measured). A different source is void before any spend.
SOURCE_SHA256 = "5a1972c8427750de9af371eba3dd45fa67a431077cc91f34323cdc8a99f3c0b4"  # 66,385 chars, 202 spans
SOURCE_PAGES = 25


def spent_in(run_dir: Path) -> float:
    """A run's spend: every completed call's cost, plus the bound of any call whose intent row has no completed row
    (a call cut by the container's kill), so a killed run never undercounts."""
    f = run_dir / "calls.jsonl"
    if not f.exists():
        return 0.0
    rows = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
    done = {r["seq"] for r in rows if not r.get("intent")}
    return sum(float(r.get("total_cost_usd") or 0) for r in rows if not r.get("intent")) + \
        sum(float(r["bound_usd"]) for r in rows if r.get("intent") and r["seq"] not in done)


def lifetime_spent(results: Path) -> float:
    return sum(spent_in(d) for d in results.iterdir() if d.is_dir()) if results.exists() else 0.0


def budget_check(progress: dict[str, Any], lifetime: float, runs_needed: int) -> str | None:
    """None when the next run is covered, else the reason. Projected = the hard cap, never the mean (spike skill §4).
    Every recorded spend of this spike is assumed missing from budget.spent_usd (conservative: a ledger already
    updated is counted twice, which can only refuse)."""
    b = progress["budget"]
    left = float(b["live_runs_usd"]) - float(b["spent_usd"]) - lifetime
    need = min(LIFETIME_CAP_USD - lifetime, RUN_CAP_USD * runs_needed)
    if left < need:
        return f"live_runs_usd - spent_usd - this spike's recorded spend = {left:.2f} < {need:.2f}"
    if lifetime + RUN_CAP_USD > LIFETIME_CAP_USD + 1e-9:
        return f"lifetime {lifetime:.2f} + {RUN_CAP_USD:.2f} > {LIFETIME_CAP_USD:.2f}"
    return None


def prior_counted(results: Path) -> bool:
    """The $12.74 bound rests on the 2026-12-05 runs being in `results/`: their untagged spend must be there."""
    untagged = [d for d in results.iterdir() if d.is_dir() and (d / "summary.json").exists()
                and json.loads((d / "summary.json").read_text(encoding="utf-8")).get("prereg") is None] \
        if results.exists() else []
    return sum(spent_in(d) for d in untagged) >= PRIOR_SPEND_USD - 1e-6


def decide(summaries: list[dict[str, Any]], progress: dict[str, Any], lifetime: float, commit: str) -> str:
    measured = [s for s in summaries if s.get("status") == "measured"]
    # A container that never spent (e.g. no token reached it) is not a run: it is neither counted nor re-run blindly.
    voids = [s for s in summaries if s.get("status") != "measured"
             and not (s.get("stop") == "no_summary" and not s.get("total_cost_usd"))]
    if len(measured) >= RUNS:
        return "done:two measured runs"
    if len(measured) == 1:
        v = evaluate.run_verdict(measured[0], evaluate.components(measured[0])["prerequisites"])
        if v["prerequisites_cost"] == "fail" and v["principle_pair_cost"] in ("fail", "not_measured"):
            return "done:run 1 fails every measured rule; run 2 adds no decision"
    if len(voids) > VOIDS_ALLOWED:
        return f"blocked:{len(voids)} void runs (one re-run allowed)"
    harness = [s for s in voids if s.get("stop") not in OUTSIDE_VOIDS and s.get("commit") == commit]
    if harness:
        return f"blocked:harness void ({harness[0].get('stop')}) at this commit: fix it in a commit first"
    why = budget_check(progress, lifetime, RUNS - len(measured))
    return f"blocked:{why}" if why else "run"


def prep(out: Path, run_id: str, commit: str) -> None:
    catalogue = yaml.safe_load((REPO / "spec/fixtures/SRV-SKILLS/skills.yaml").read_text(encoding="utf-8"))
    pricing = yaml.safe_load((REPO / "spec/fixtures/SRV-AGENT/pricing.yaml").read_text(encoding="utf-8"))["models"]
    lesson = json.loads((REPO / "spikes/compile-cost/lesson-L02.json").read_text(encoding="utf-8"))
    inputs = {p: hashlib.sha256((REPO / p).read_bytes()).hexdigest() for p in INPUTS}
    cfg = {"run_id": run_id, "commit": commit, "cap_usd": RUN_CAP_USD, "source_dir": "/in/source",
           "source_sha256": SOURCE_SHA256, "lesson": lesson, "catalogue": catalogue, "inputs": inputs,
           "prereg": PREREG, "a1": A1, "notebook_cap": NOTEBOOK_CAP,
           "pricing": {m: pricing[m] for m in ("claude-opus-5-5", "claude-sonnet-5-5")}}
    out.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")


def close(run_dir: Path, commit: str) -> None:
    if not (run_dir / "summary.json").exists():
        stub = {"run_id": run_dir.name, "commit": commit, "prereg": PREREG, "status": "void", "stop": "no_summary",
                "total_cost_usd": round(spent_in(run_dir), 6), "calls": []}
        (run_dir / "summary.json").write_text(json.dumps(stub, indent=1), encoding="utf-8")


def source_sha(directory: Path) -> str:
    pages = R.read_pages(directory)
    if len(pages) != SOURCE_PAGES:
        return f"pages:{len(pages)}"
    return R.sha256_text(R.render_source(pages)[0])


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "next":
        res, prog = Path(sys.argv[2]), Path(sys.argv[3])
        progress = yaml.safe_load(prog.read_text(encoding="utf-8"))
        for d in sorted(res.iterdir()) if res.exists() else []:
            if d.is_dir():
                close(d, sys.argv[4])  # a run left without a summary (run.sh itself killed) counts before the next
        if not prior_counted(res):
            print(f"blocked:the 2026-12-05 runs (${PRIOR_SPEND_USD}) are missing from {res}: run from the checkout "
                  "that holds them")
            sys.exit(0)
        print(decide(evaluate.load(res) if res.exists() else [], progress, lifetime_spent(res), sys.argv[4]))
    elif cmd == "prep":
        prep(Path(sys.argv[2]), sys.argv[3], sys.argv[4])
    elif cmd == "close":
        close(Path(sys.argv[2]), sys.argv[3])
    elif cmd == "spent":
        print(round(spent_in(Path(sys.argv[2])), 6))
    elif cmd == "source-sha":
        got = source_sha(Path(sys.argv[2]))
        print(got)
        sys.exit(0 if got == SOURCE_SHA256 else 1)
    else:
        sys.exit(f"unknown command {cmd}")
