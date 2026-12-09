"""M3 evaluator: the goal-tutor bench, `off` against `all` (ADR-0046 Decision 9, NFR-TUTOR-3). Stdlib only.

Usage (from the repository root): python3 -E spikes/goal-tutor-bench/evaluate.py <off_bench_dir> <all_bench_dir> <results_dir>
Writes <results_dir>/verdict-<tag>.json: numbers, states and ids only. A void writes its causes and no numbers.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from math import comb
from pathlib import Path
from typing import Any

TERMINAL = {"answered", "failed", "expired", "refused"}
# Paths that may differ between the two runs' commits (C3). An entry ending in "/" is a directory prefix.
ALLOWED_BETWEEN = ("docs/progress.yaml", "spikes/goal-tutor-bench/README.md", "spikes/goal-tutor-bench/results/")
GATE_N = 40
RUN = re.compile(r"^tutor-bench-.+\.json$")
SIDECAR = re.compile(r"^goal-sidecar-\d{8}T\d+Z\.json$")
STAMP = re.compile(r"^\d{8}T\d+Z$")  # YYYYMMDDTHHMMSSmmmZ, the run file's stamp (e2e/web/live/bench-goal.ts)
PREREG = Path(__file__).resolve().with_name("prereg.json")
REPO_ROOT = Path(__file__).resolve().parents[2]  # git diff runs here, whatever the caller's cwd


def load_run(bench_dir: Path) -> dict[str, Any]:
    """One run: exactly one tutor-bench-*.json and one goal-sidecar-<stamp>.json. Other files are ignored (C7)."""
    names = sorted(p.name for p in bench_dir.iterdir() if p.is_file())
    runs = [n for n in names if RUN.match(n)]
    sidecars = [n for n in names if SIDECAR.match(n)]
    causes = []
    if len(runs) != 1:
        causes.append("runs_in_dir")
    if len(sidecars) != 1:
        causes.append("sidecar_in_dir")
    if causes:
        return {"voids": causes}
    stamp = runs[0][len("tutor-bench-"):-len(".json")]
    if not STAMP.match(stamp) or sidecars[0] != f"goal-sidecar-{stamp}.json":
        return {"voids": ["sidecar_stamp"]}
    record = json.loads((bench_dir / runs[0]).read_text(encoding="utf-8"))
    sidecar = json.loads((bench_dir / sidecars[0]).read_text(encoding="utf-8"))
    return {"voids": [], "header": {k: record.get(k) for k in ("date", "commit", "branch", "lesson_id", "set")},
            "records": record["records"], "sidecar": sidecar}


def same_build(c1: str, c2: str, repo: Path = REPO_ROOT) -> bool:
    """True when every path that differs between c1 and c2 is an allowed one (git runs in `repo`)."""
    out = subprocess.run(["git", "diff", "--name-only", c1, c2], cwd=repo, capture_output=True, text=True,
                         check=True).stdout
    paths = [p for p in out.splitlines() if p]
    return all(any(p == a or (a.endswith("/") and p.startswith(a)) for a in ALLOWED_BETWEEN) for p in paths)


def grounded(r: dict[str, Any]) -> bool:
    """The stored grounded column; a record that is not answered is not grounded."""
    return r.get("state") == "answered" and r.get("grounded") is True


def paired(off: list[dict[str, Any]], all_: list[dict[str, Any]]) -> dict[str, int]:
    """Paired by bench id. lost: grounded in off and not in all; gained: the reverse."""
    off_by = {r["id"]: r for r in off}
    all_by = {r["id"]: r for r in all_}
    common = sorted(set(off_by) & set(all_by))
    lost = sum(1 for i in common if grounded(off_by[i]) and not grounded(all_by[i]))
    gained = sum(1 for i in common if not grounded(off_by[i]) and grounded(all_by[i]))
    return {"lost": lost, "gained": gained, "n": len(common)}


def verdict_of(lost: int, gained: int) -> str:
    """ADR-0046 D9 (chosen): pass iff lost - gained <= 2. It guards a large regression only (NFR-TUTOR-3)."""
    return "pass" if lost - gained <= 2 else "fail"


def mcnemar_exact(lost: int, gained: int) -> float:
    """Two-sided exact McNemar p on the discordant pairs (binomial, p 0.5)."""
    n = lost + gained
    if n == 0:
        return 1.0
    tail = sum(comb(n, i) for i in range(min(lost, gained) + 1)) / 2**n
    return min(1.0, 2 * tail)


def _terminal(run: dict[str, Any]) -> list[dict[str, Any]]:
    return [r for r in run["records"] if r.get("state") in TERMINAL]


def voids(off_run: dict[str, Any], all_run: dict[str, Any], build_ok: bool) -> list[str]:
    """The void causes; an empty list means the pair is measured. Nothing is judged when a cause is listed."""
    if off_run["voids"] or all_run["voids"]:
        return [c for run in (off_run, all_run) for c in run["voids"]]
    causes: list[str] = []
    for arm, run in (("off", off_run), ("all", all_run)):
        if run["sidecar"].get("framing") != arm:
            causes.append(f"framing_mismatch:{arm}")
        if len(_terminal(run)) < GATE_N:
            causes.append("n_lt_40")
        if sum(1 for r in run["records"] if r.get("state") in ("failed", "expired")) > 2:
            causes.append("failures_gt_2")
    ids = {arm: [r["id"] for r in run["records"]] for arm, run in (("off", off_run), ("all", all_run))}
    if any(len(v) != GATE_N or len(set(v)) != GATE_N for v in ids.values()) or set(ids["off"]) != set(ids["all"]):
        causes.append("ids_not_bench_set")
    off_day, all_day = off_run["header"]["date"], all_run["header"]["date"]
    if off_day == all_day:
        causes.append("same_utc_day")
    elif not off_day < all_day:  # ISO dates compare as strings: the baseline is day 1, the framing day 2
        causes.append("day_order")
    if not build_ok:
        causes.append("build_differs")
    approved = all_run["sidecar"].get("goal_version_approved")
    by_all = all_run["sidecar"].get("by_id", {})
    if any(r.get("state") == "answered"
           and (not isinstance(approved, int) or by_all.get(r["id"], {}).get("goal_version") != approved)
           for r in all_run["records"]):
        causes.append("control:goal_sent")
    if any(v.get("goal_version") is not None for v in off_run["sidecar"].get("by_id", {}).values()):
        causes.append("control:off_clean")
    return causes


def p95(xs: list[float]) -> float | None:
    """Nearest rank: rank ceil(0.95 n) of the sorted samples (as web/src/tutor/bench.ts)."""
    if not xs:
        return None
    s = sorted(xs)
    return s[(95 * len(s) + 99) // 100 - 1]


def _arm_numbers(run: dict[str, Any]) -> dict[str, Any]:
    recs = run["records"]
    n = len(recs)
    answered = [r for r in recs if r.get("state") == "answered"]
    blocks = sum(r["blocks"] for r in recs)
    verified = sum(r["blocks_with_verified_quote"] for r in recs)
    closing = sum(1 for v in run["sidecar"].get("by_id", {}).values() if v.get("closing_question") is True)
    g = sum(1 for r in recs if grounded(r))
    return {
        "n": n,
        "grounded": g,
        "grounded_share": round(g / n, 4) if n else None,
        "outcomes": {o: sum(1 for r in recs if r.get("outcome") == o)
                     for o in ("grounded", "grounded_partial", "ungrounded")},
        "verified_share": round(verified / blocks, 4) if blocks else None,
        "closing_question_share": round(closing / len(answered), 4) if answered else None,
        "insufficient": sum(1 for r in recs if r.get("insufficient") is True),
        "gold_in_find": sum(1 for r in recs if r.get("gold_in_find") is True),
        # the grounded share split by whether a gold page was among find's cards (a miss is the tutor's or retrieval's)
        "grounded_by_gold_in_find": {
            name: {"n": len(part), "grounded": sum(1 for r in part if grounded(r))}
            for name, part in (("in_find", [r for r in recs if r.get("gold_in_find") is True]),
                               ("not_in_find", [r for r in recs if r.get("gold_in_find") is not True]))
        },
        "p95_wall_s": p95([r["wall_s"] for r in recs]),
        "mean_usd": round(sum(r["usd"] for r in answered) / len(answered), 6) if answered else None,
        "total_usd": round(sum(r["usd"] for r in recs), 6),
        "failed": sum(1 for r in recs if r.get("state") == "failed"),
        "refused": sum(1 for r in recs if r.get("state") == "refused"),
    }


def reported(off_run: dict[str, Any], all_run: dict[str, Any]) -> dict[str, Any]:
    """Numbers reported, not judged (the README's Metrics)."""
    return {"off": _arm_numbers(off_run), "all": _arm_numbers(all_run)}


def main(off_dir: Path, all_dir: Path, out: Path, repo: Path = REPO_ROOT) -> None:
    tag = json.loads(PREREG.read_text(encoding="utf-8"))["tag"]
    off_run, all_run = load_run(off_dir), load_run(all_dir)
    loaded = not off_run["voids"] and not all_run["voids"]
    build_ok = loaded and same_build(off_run["header"]["commit"], all_run["header"]["commit"], repo)
    causes = voids(off_run, all_run, build_ok)
    if causes:
        result: dict[str, Any] = {"verdict": "void", "causes": causes}
    else:
        p = paired(off_run["records"], all_run["records"])
        result = {
            "verdict": verdict_of(p["lost"], p["gained"]),
            "rule": "lost - gained <= 2 (ADR-0046 D9, chosen)",
            **p,
            "lost_minus_gained": p["lost"] - p["gained"],
            "mcnemar_p": round(mcnemar_exact(p["lost"], p["gained"]), 6),
            "reported": reported(off_run, all_run),
        }
    out.mkdir(parents=True, exist_ok=True)
    (out / f"verdict-{tag}.json").write_text(
        json.dumps({"tag": tag, **result}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
