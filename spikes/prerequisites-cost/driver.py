"""Host-side steps of run.sh (no model call, no secret): the budget check, the next-run decision, the container's
config, closing a run, and the source hash.

    python3 -E driver.py next <results> <progress.yaml> <invocation_spent_usd>   prints run | done:<why> | blocked:<why>
    python3 -E driver.py prep <config.json> <run_id> <commit>                    writes the container's config
    python3 -E driver.py close <results>/<run_id>                                 a run without summary.json -> void
    python3 -E driver.py source-sha <source dir>                                 the rendered source's sha256
"""

from __future__ import annotations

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
LIFETIME_CAP_USD = 16.00  # both runs, void re-runs included (owner: prereq_cost_by_agent, $16 lifetime)
RUNS = 2
VOIDS_ALLOWED = 1         # a void run is re-run once (ADR-0044 Decision 8); a second void blocks
# Pre-registered: sha256 of the rendered source of L02 (rules.render_source over data/spikes/compile-cost/source,
# PDF pages 60-84, the pages spikes/compile-cost measured). A different source is void before any spend.
SOURCE_SHA256 = "5a1972c8427750de9af371eba3dd45fa67a431077cc91f34323cdc8a99f3c0b4"  # 66,385 chars, 202 spans
SOURCE_PAGES = 25


def spent_in(run_dir: Path) -> float:
    f = run_dir / "calls.jsonl"
    if not f.exists():
        return 0.0
    return sum(float(json.loads(x).get("total_cost_usd") or 0) for x in f.read_text().splitlines() if x.strip())


def lifetime_spent(results: Path) -> float:
    return sum(spent_in(d) for d in results.iterdir() if d.is_dir()) if results.exists() else 0.0


def budget_check(progress: dict[str, Any], lifetime: float, invocation: float, runs_needed: int) -> str | None:
    """None when the next run is covered, else the reason. Projected = the hard cap, never the mean (spike skill §4)."""
    b = progress["budget"]
    left = float(b["live_runs_usd"]) - float(b["spent_usd"]) - invocation
    need = RUN_CAP_USD if invocation > 0 else min(LIFETIME_CAP_USD - lifetime, RUN_CAP_USD * runs_needed)
    if left < need:
        return f"live_runs_usd - spent_usd = {left:.2f} < {need:.2f}"
    if lifetime + RUN_CAP_USD > LIFETIME_CAP_USD + 1e-9:
        return f"lifetime {lifetime:.2f} + {RUN_CAP_USD:.2f} > {LIFETIME_CAP_USD:.2f}"
    return None


def decide(summaries: list[dict[str, Any]], progress: dict[str, Any], lifetime: float, invocation: float) -> str:
    measured = [s for s in summaries if s.get("status") == "measured"]
    voids = len(summaries) - len(measured)
    if len(measured) >= RUNS:
        return "done:two measured runs"
    if len(measured) == 1:
        v = evaluate.run_verdict(measured[0], evaluate.components(measured[0])["prerequisites"])
        if v["prerequisites_cost"] == "fail" and v["principle_pair_cost"] == "fail":
            return "done:run 1 fails both rules; run 2 adds no decision"
    if voids > VOIDS_ALLOWED:
        return f"blocked:{voids} void runs (one re-run allowed)"
    why = budget_check(progress, lifetime, invocation, RUNS - len(measured))
    return f"blocked:{why}" if why else "run"


def prep(out: Path, run_id: str, commit: str) -> None:
    catalogue = yaml.safe_load((REPO / "spec/fixtures/SRV-SKILLS/skills.yaml").read_text(encoding="utf-8"))
    pricing = yaml.safe_load((REPO / "spec/fixtures/SRV-AGENT/pricing.yaml").read_text(encoding="utf-8"))["models"]
    lesson = json.loads((REPO / "spikes/compile-cost/lesson-L02.json").read_text(encoding="utf-8"))
    cfg = {"run_id": run_id, "commit": commit, "cap_usd": RUN_CAP_USD, "source_dir": "/in/source",
           "source_sha256": SOURCE_SHA256, "lesson": lesson, "catalogue": catalogue,
           "pricing": {m: pricing[m] for m in ("claude-opus-5-5", "claude-sonnet-5-5")}}
    out.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")


def close(run_dir: Path) -> None:
    if not (run_dir / "summary.json").exists():
        stub = {"run_id": run_dir.name, "status": "void", "stop": "no_summary (killed or crashed)",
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
        res, prog, inv = Path(sys.argv[2]), Path(sys.argv[3]), float(sys.argv[4])
        progress = yaml.safe_load(prog.read_text(encoding="utf-8"))
        print(decide(evaluate.load(res) if res.exists() else [], progress, lifetime_spent(res), inv))
    elif cmd == "prep":
        prep(Path(sys.argv[2]), sys.argv[3], sys.argv[4])
    elif cmd == "close":
        close(Path(sys.argv[2]))
    elif cmd == "spent":
        print(round(spent_in(Path(sys.argv[2])), 6))
    elif cmd == "source-sha":
        got = source_sha(Path(sys.argv[2]))
        print(got)
        sys.exit(0 if got == SOURCE_SHA256 else 1)
    else:
        sys.exit(f"unknown command {cmd}")
