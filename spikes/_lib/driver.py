"""Shared host-side driver for the paid spikes. Never imported by shipped code. Pure decisions take their inputs as
arguments; git, files and the clock are read only by the CLI and by the functions that name them.

    next <prereg.json> <results> <progress.yaml>      run | done:<why> | blocked:<why>
    tree [--harness] <prereg.json> [<commit>]         the config tree (or the harness tree) of a commit, HEAD by default
    prep <prereg.json> <config.json> <run_id> [--mission FILE --private-dir DIR]
    close <prereg.json> <run_dir> --tree <tree>
    spent <prereg.json> <run_dir>
    covered <prereg.json> <results> <progress.yaml>   covered | blocked:<why>
    clean <prereg.json>                               exit 1 listing the dirty paths
    bench-spend <bench_dir> <run_dir>
    ledger-row <prereg.json> <run_dir>
    log-line <prereg.json> <run_dir> <who> <outcome> -- <command...>
    source-sha <prereg.json> <source dir>
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import yaml

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
HARNESS = HERE.parent / "prerequisites-cost"
EXCLUDED = {"README.md", "RESULT.md", "results"}
TERMINAL = {"answered", "failed", "expired", "refused"}  # web/src/tutor/bench.ts TERMINAL_STATES
BENCH_BOUND_USD = 0.30  # bench.ts QUESTION_CAP_USD
TOP_REQUIRED = {"task", "tag", "permission", "funding", "kind", "run_cap_usd", "lifetime_cap_usd", "runs",
                "voids_allowed", "stop_after_fail", "inputs", "clean_paths", "dirty_allowed", "controls",
                "mission_required"}
TOP_OPTIONAL = {"requires", "same_harness_as", "source_sha256", "source_pages", "cfg"}
COMPILE_ONLY = {"source_sha256", "source_pages", "cfg"}
CFG_KEYS = {"a1", "notebook_cap", "diagrams", "measure_revise"}
MISSION_KEYS = {"outcome", "use_contexts"}
MISSION_OUTCOME_MAX = 500
MISSION_CONTEXTS_MAX = 3
MISSION_WHERE_MAX = 120
MISSION_HOW_MAX = 200
NOTEBOOK_CAP_MAX = 64000
# The three files prep reads from the working tree (skills, pricing, lesson); each must be a prereg input.
PREP_READS = ("spec/fixtures/SRV-SKILLS/skills.yaml", "spec/fixtures/SRV-AGENT/pricing.yaml",
              "spikes/compile-cost/lesson-L02.json")


# ---------------------------------------------------------------- prereg

def load_prereg(path: Path) -> dict[str, Any]:
    p = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(p, dict):
        raise ValueError("prereg: the file is not a JSON object")
    kind = p.get("kind")
    if kind not in ("compile", "bench"):
        raise ValueError("prereg: kind must be compile or bench")
    unknown = sorted(set(p) - TOP_REQUIRED - TOP_OPTIONAL)
    if unknown:
        raise ValueError(f"prereg: key(s) {unknown} are not allowed")
    missing = sorted(TOP_REQUIRED - set(p))
    if missing:
        raise ValueError(f"prereg: key(s) {missing} are required")
    for key in ("run_cap_usd", "lifetime_cap_usd"):
        if not _is_number(p[key]):
            raise ValueError(f"prereg: {key} must be a number")
    for key in ("runs", "voids_allowed"):
        if not (isinstance(p[key], int) and not isinstance(p[key], bool)):
            raise ValueError(f"prereg: {key} must be an integer")
    if kind == "compile":
        missing = sorted(COMPILE_ONLY - set(p))
        if missing:
            raise ValueError(f"prereg: a compile prereg needs {missing}")
        _check_cfg(p["cfg"])
    else:
        present = sorted(COMPILE_ONLY & set(p))
        if present:
            raise ValueError(f"prereg: a bench prereg has no {present}")
    permission = p["permission"]
    if not (isinstance(permission, list) and permission and all(isinstance(k, str) for k in permission)):
        raise ValueError("prereg: permission must be a non-empty list of budget keys")
    p.setdefault("requires", None)
    p.setdefault("same_harness_as", None)
    return p


def _is_number(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _check_cfg(cfg: Any) -> None:
    if not isinstance(cfg, dict):
        raise ValueError("prereg: cfg must be an object")
    unknown = sorted(set(cfg) - CFG_KEYS)
    if unknown:
        raise ValueError(f"prereg: cfg key(s) {unknown} are not allowed")
    for k, v in cfg.items():
        if k == "notebook_cap":
            ok = type(v) is int and 1 <= v <= NOTEBOOK_CAP_MAX
        elif k == "diagrams":
            ok = type(v) is int and 0 <= v <= 3
        else:
            ok = type(v) is bool
        if not ok:
            raise ValueError(f"prereg: cfg.{k} is out of range or of the wrong type")


# ---------------------------------------------------------------- git trees

def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


def _tree(paths: list[str], repo: Path, commit: str) -> str:
    if not paths:
        return hashlib.sha256(b"").hexdigest()
    lines = _git(repo, "ls-tree", "-r", commit, "--", *paths).splitlines()
    kept = sorted(line for line in lines
                  if not any(part in EXCLUDED for part in line.split("\t", 1)[1].split("/")))
    return hashlib.sha256("\n".join(kept).encode("utf-8")).hexdigest()


def config_tree(prereg: dict[str, Any], repo: Path, commit: str) -> str:
    """sha256 over the blobs of clean_paths and inputs at commit; READMEs, RESULTs and results/ are excluded."""
    return _tree(list(prereg["clean_paths"]) + list(prereg["inputs"]), repo, commit)


def harness_tree(prereg: dict[str, Any], repo: Path, commit: str) -> str:
    return _tree(["spikes/prerequisites-cost", "spikes/_lib"] + list(prereg["inputs"]), repo, commit)


def clean(prereg: dict[str, Any], repo: Path) -> list[str]:
    # review BLOCKING 2: the config tree covers the inputs too, so a dirty input is dirty
    paths = list(prereg["clean_paths"]) + list(prereg["inputs"])
    out = _git(repo, "status", "--porcelain", "--untracked-files=all", "--", *paths)
    allowed = set(prereg["dirty_allowed"])
    return [line[3:] for line in out.splitlines() if line[3:] not in allowed]


# ---------------------------------------------------------------- spend

def _rows(run_dir: Path) -> list[dict[str, Any]]:
    f = run_dir / "calls.jsonl"
    if not f.exists():
        return []
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]


def spent_in(run_dir: Path, prereg: dict[str, Any]) -> float:
    if prereg["kind"] == "bench":
        f = run_dir / "spend.json"
        if f.exists():
            return float(json.loads(f.read_text(encoding="utf-8"))["usd"])
        return float(prereg["run_cap_usd"]) if run_dir.exists() else 0.0
    rows = _rows(run_dir)
    done = {r["seq"] for r in rows if not r.get("intent")}
    completed_usd = sum(float(r.get("total_cost_usd") or 0) for r in rows if not r.get("intent"))
    open_usd = sum(float(r["bound_usd"]) for r in rows if r.get("intent") and r["seq"] not in done)
    return completed_usd + open_usd


def _task_rows(progress: dict[str, Any], prereg: dict[str, Any]) -> list[dict[str, Any]]:
    return [r for r in progress["budget"]["ledger"] if r.get("task") == prereg["task"]]


def _names_run(run_id: str, what: str) -> bool:
    """True when `what` names run_id as a whole word (run R1 is not named by a row for R10)."""
    return re.search(rf"(?<!\w){re.escape(run_id)}(?!\w)", what) is not None


def unledgered(results: Path, progress: dict[str, Any], prereg: dict[str, Any]) -> float:
    """Spend of the run dirs in results/ that no ledger row of this task names (by run id in `what`)."""
    if not results.exists():
        return 0.0
    rows = _task_rows(progress, prereg)
    total = 0.0
    for d in sorted(results.iterdir()):
        if d.is_dir() and not any(_names_run(d.name, str(r.get("what", ""))) for r in rows):
            total += spent_in(d, prereg)
    return total


def lifetime_spent(results: Path, progress: dict[str, Any], prereg: dict[str, Any]) -> float:
    return sum(float(r["usd"]) for r in _task_rows(progress, prereg)) + unledgered(results, progress, prereg)


def _iso(d: Any) -> str:
    return d.isoformat() if isinstance(d, date) else str(d)


def covered(progress: dict[str, Any], prereg: dict[str, Any], lifetime: float, unledgered_usd: float,
            today: date) -> str | None:
    b = progress["budget"]
    ledger_usd = sum(float(r["usd"]) for r in b["ledger"])
    spent = max(float(b["spent_usd"]), ledger_usd)
    live = float(b["live_runs_usd"])
    left = live - spent - unledgered_usd
    cap = float(prereg["run_cap_usd"])
    lifetime_cap = float(prereg["lifetime_cap_usd"])
    if prereg["funding"] != "live_runs_usd":
        return f"the funding of this spike is {prereg['funding']}, not live_runs_usd"
    needles = {f"${lifetime_cap:g}", f"${lifetime_cap:.2f}"}
    permission_ok = any(
        k in b and isinstance(b[k], str)
        and any(re.search(re.escape(s) + r"(?!\.?\d)", b[k]) for s in needles)
        for k in prereg["permission"])
    if not permission_ok:
        return f"no permission line {prereg['permission']} names ${lifetime_cap:g} in its text"
    if cap > left + 1e-9:
        return (f"live_runs_usd {live:.2f} - spent {spent:.2f} - unledgered {unledgered_usd:.2f} = "
                f"{left:.2f} < run cap {cap:.2f}")
    if lifetime + cap > lifetime_cap + 1e-9:
        return f"lifetime {lifetime:.2f} + run cap {cap:.2f} > lifetime cap {lifetime_cap:.2f}"
    if prereg["kind"] == "compile":
        compile_usd = float(b["compile_cap_usd"]["usd"])
        if cap > compile_usd + 1e-9:
            return f"run cap {cap:.2f} > compile_cap_usd {compile_usd:.2f}"
    daily = b.get("daily_cap_usd")
    if daily and _iso(daily["date"]) == today.isoformat():
        dated = sum(float(r["usd"]) for r in b["ledger"] if _iso(r.get("date")) == today.isoformat())
        room = float(daily["usd"]) - dated
        if cap > room + 1e-9:
            return f"run cap {cap:.2f} > daily_cap_usd {float(daily['usd']):.2f} - today's rows {dated:.2f}"
    return None


def zero_evidence(run_dir: Path) -> bool:
    rows = _rows(run_dir)
    completed_rows = [r for r in rows if not r.get("intent")]
    if completed_rows and all(r.get("cost_assumed") is True for r in completed_rows):
        return True
    no_intent = not any(r.get("intent") for r in rows)
    return no_intent and sum(float(r.get("total_cost_usd") or 0) for r in completed_rows) == 0


# ---------------------------------------------------------------- decide

def voids(summary: dict[str, Any], prereg: dict[str, Any]) -> list[str]:
    if summary.get("status") != "measured":
        return [str(summary.get("stop"))]
    causes: list[str] = []
    if summary.get("prereg") != prereg["tag"]:
        causes.append("wrong_prereg")
    if prereg["kind"] == "compile" and summary.get("source_sha256") != prereg["source_sha256"]:
        causes.append("source_mismatch")
    ctrl = summary.get("controls") or {}
    causes += [f"control:{n}" for n in prereg["controls"] if ctrl.get(n) is not True]
    return causes


def _harness_void(s: dict[str, Any], prereg: dict[str, Any], results: Path) -> bool:
    causes = voids(s, prereg)
    return bool(causes) and "void_provider" not in causes and not zero_evidence(results / str(s["run_id"]))


def _config_chain(runs: list[dict[str, Any]], head_tree: str, prereg: dict[str, Any],
                  results: Path) -> tuple[list[str], dict[str, Any] | None]:
    """Allowed tree changes (their log lines), and the run after which a change is blocked, if any."""
    seq = runs + [{"run_id": "HEAD", "config_tree": head_tree}]
    lines: list[str] = []
    for i, (prev, nxt) in enumerate(zip(seq, seq[1:])):
        if prev["config_tree"] == nxt["config_tree"]:
            continue
        # review BLOCKING 1: "no measured run yet" is judged up to and including prev, not over all runs
        measured_before = any(not voids(s, prereg) for s in runs[: i + 1])
        if measured_before or not _harness_void(prev, prereg, results):
            return lines, prev
        lines.append(f"config tree {prev['config_tree'][:12]} -> {nxt['config_tree'][:12]} "
                     f"after harness void {prev['run_id']}")
    return lines, None


def decide(summaries: list[dict[str, Any]], verdicts: dict[str, str], progress: dict[str, Any],
           prereg: dict[str, Any], results: Path, head_tree: str, lifetime: float, unledgered_usd: float,
           today: date, *, head_harness_tree: str | None = None,
           changed: Callable[[str], list[str]] | None = None) -> str:
    # Coordinator 2026-12-09 #1: head_harness_tree is passed by the CLI; blocked when same_harness_as is set and it is missing.
    # Coordinator 2026-12-09 #2: changed(run commit) -> paths changed to HEAD (CLI: git; dry run: a lambda).
    tasks = {t["id"]: t for t in progress.get("tasks", [])}
    req = prereg.get("requires")
    if req:  # line 1
        result = str(tasks.get(req["task"], {}).get("result") or "")
        if not result.startswith(req["result_prefix"]):
            return f"blocked:{req['task']} has not passed (result: {result[:40]})"
    runs = sorted(summaries, key=lambda s: str(s["run_id"]))
    for s in runs:  # line 2
        if "config_tree" not in s:
            return f"blocked:run {s['run_id']} has no config_tree"
    task = tasks.get(prereg["task"], {})
    approved = task.get("approved_tree")
    if approved is None:
        return f"blocked:task {prereg['task']} has no approved_tree"
    first = runs[0]["config_tree"] if runs else head_tree
    if first != approved:
        return f"blocked:config tree {first[:12]} is not the approved {approved[:12]}"
    other = prereg.get("same_harness_as")
    if other:
        want = tasks.get(other, {}).get("approved_harness_tree")
        if head_harness_tree is None or want is None or head_harness_tree != want:
            got = (head_harness_tree or "none")[:12]
            return f"blocked:harness tree {got} is not the approved harness tree of {other}"
    _, bad = _config_chain(runs, head_tree, prereg, results)  # line 3
    if bad is not None:
        if not bad.get("commit"):
            return f"blocked:run {bad['run_id']} has no commit"
        paths = changed(str(bad["commit"])) if changed else []
        return (f"blocked:configuration changed after run {bad['run_id']} (paths {' '.join(paths)}): "
                "a new pre-registration")
    measured = [s for s in runs if not voids(s, prereg)]
    if prereg["stop_after_fail"]:  # line 4
        for s in measured:
            if verdicts.get(str(s["run_id"])) == "fail":
                return f"done:run {s['run_id']} fails"
    if len(measured) >= prereg["runs"]:  # line 5
        return f"done:{len(measured)} measured runs"
    if runs:  # line 6
        newest = runs[-1]
        rid = str(newest["run_id"])
        cause = voids(newest, prereg)
        if cause and zero_evidence(results / rid) and not (results / rid / "ack.json").exists():
            stop = str(newest.get("stop"))
            if stop in ("no_summary", "void_provider"):
                return (f"blocked:void {rid} has no evidence of a provider call: check the token or the "
                        f"provider, then write results/{rid}/ack.json")
            return (f"blocked:void {rid} is a configuration problem ({stop}): fix the source or the caps, "
                    f"then write results/{rid}/ack.json")
    counted = [s for s in runs if voids(s, prereg) and not zero_evidence(results / str(s["run_id"]))]
    if len(counted) > prereg["voids_allowed"]:  # line 7
        return f"blocked:{len(counted)} void runs (allowed {prereg['voids_allowed']})"
    if runs:  # line 8
        newest = runs[-1]
        cause = voids(newest, prereg)
        if (cause and "void_provider" not in cause and not zero_evidence(results / str(newest["run_id"]))
                and newest["config_tree"] == head_tree):
            return f"blocked:harness void ({cause[0]}): fix it in a commit first"
    why = covered(progress, prereg, lifetime, unledgered_usd, today)  # line 9
    if why:
        return f"blocked:{why}"
    return "run"  # line 10


def config_change_lines(summaries: list[dict[str, Any]], head_tree: str, prereg: dict[str, Any],
                        results: Path) -> list[str]:
    runs = sorted(summaries, key=lambda s: str(s["run_id"]))
    return _config_chain(runs, head_tree, prereg, results)[0]


# ---------------------------------------------------------------- prep, close

def _mission(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    m = re.search(r"```json[ \t]*\n(.*?)```", text, re.S)
    if m is None:
        raise SystemExit("mission: no fenced json block")
    try:
        obj = json.loads(m.group(1))
    except json.JSONDecodeError:
        raise SystemExit("mission: the json block does not parse") from None
    if not isinstance(obj, dict):
        raise SystemExit("mission: the json block is not an object")
    extra = sorted(set(obj) - MISSION_KEYS)
    if extra:
        raise SystemExit(f"mission: key(s) {extra} are not allowed")
    missing = sorted(MISSION_KEYS - set(obj))
    if missing:
        raise SystemExit(f"mission: key(s) {missing} are required")
    outcome = obj["outcome"]
    if not (isinstance(outcome, str) and 1 <= len(outcome) <= MISSION_OUTCOME_MAX):
        raise SystemExit(f"mission.outcome must be a string of 1 to {MISSION_OUTCOME_MAX} characters")
    contexts = obj["use_contexts"]
    if not (isinstance(contexts, list) and len(contexts) <= MISSION_CONTEXTS_MAX):
        raise SystemExit(f"mission.use_contexts must be a list of at most {MISSION_CONTEXTS_MAX} entries")
    for i, c in enumerate(contexts):
        if not (isinstance(c, dict) and set(c) == {"where", "how"}
                and isinstance(c["where"], str) and isinstance(c["how"], str)):
            raise SystemExit(f"mission.use_contexts[{i}] must have exactly the string keys where and how")
        if len(c["where"]) > MISSION_WHERE_MAX:
            raise SystemExit(f"mission.use_contexts[{i}].where is over {MISSION_WHERE_MAX} characters")
        if len(c["how"]) > MISSION_HOW_MAX:
            raise SystemExit(f"mission.use_contexts[{i}].how is over {MISSION_HOW_MAX} characters")
    return obj


def _inside_repo(p: Path) -> bool:
    r = p.resolve()
    return r == REPO or REPO in r.parents


def prep(prereg: dict[str, Any], out: Path, run_id: str, commit: str, tree: str,
         mission: Path | None, private_dir: Path | None) -> dict[str, Any]:
    # Coordinator 2026-12-09 #7: prep raises SystemExit for kind bench, naming the bench runner.
    if prereg["kind"] != "compile":
        raise SystemExit("prep is for kind compile; a bench prereg is run by its bench runner "
                         "(e2e/live/slice.sh, the tutor-bench step)")
    for read in PREP_READS:  # review BLOCKING 2: what prep reads from the working tree must be in the tree
        if read not in prereg["inputs"]:
            raise SystemExit(f"prep reads {read}, which is not in the prereg inputs")
    if prereg["mission_required"] and mission is None:
        raise SystemExit("mission: this prereg requires --mission FILE")
    mission_obj = None
    if mission is not None:
        if private_dir is None:
            raise SystemExit("mission: --private-dir is required with --mission")
        mission_obj = _mission(mission)
        if _inside_repo(private_dir):
            raise SystemExit("mission: the private dir is inside the repository")
        if _inside_repo(out):
            raise SystemExit("mission: the config file is inside the repository; it holds the mission")
    skills_path, pricing_path, lesson_path = PREP_READS
    catalogue = yaml.safe_load((REPO / skills_path).read_text(encoding="utf-8"))
    pricing = yaml.safe_load((REPO / pricing_path).read_text(encoding="utf-8"))["models"]
    lesson = json.loads((REPO / lesson_path).read_text(encoding="utf-8"))
    inputs = {p: hashlib.sha256((REPO / p).read_bytes()).hexdigest() for p in prereg["inputs"]}
    cfg: dict[str, Any] = {
        "run_id": run_id, "commit": commit, "config_tree": tree, "prereg": prereg["tag"],
        "cap_usd": prereg["run_cap_usd"], "source_dir": "/in/source", "source_sha256": prereg["source_sha256"],
        "lesson": lesson, "catalogue": catalogue, "inputs": inputs,
        "pricing": {m: pricing[m] for m in ("claude-opus-5-5", "claude-sonnet-5-5")},
    }
    cfg.update(prereg["cfg"])
    result: dict[str, Any] = {"config_tree": tree}
    if mission_obj is not None and mission is not None and private_dir is not None:
        cfg["mission"] = mission_obj
        private_dir.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(mission.read_bytes()).hexdigest()
        (private_dir / "mission.sha256").write_text(digest + "\n", encoding="utf-8")
        result.update({
            "mission_keys": sorted(mission_obj),
            "outcome_chars": len(mission_obj["outcome"]),
            "use_contexts": len(mission_obj["use_contexts"]),
            "mission_bytes": mission.stat().st_size,
        })
    out.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    return result


def close(prereg: dict[str, Any], run_dir: Path, commit: str, tree: str) -> None:
    f = run_dir / "summary.json"
    if not f.exists():
        run_dir.mkdir(parents=True, exist_ok=True)
        stub = {"run_id": run_dir.name, "commit": commit, "prereg": prereg["tag"], "config_tree": tree,
                "status": "void", "stop": "no_summary", "total_cost_usd": round(spent_in(run_dir, prereg), 6),
                "calls": []}
        f.write_text(json.dumps(stub, indent=1), encoding="utf-8")
        return
    s = json.loads(f.read_text(encoding="utf-8"))
    if "config_tree" not in s:
        s["config_tree"] = tree
        f.write_text(json.dumps(s, indent=1), encoding="utf-8")


# ---------------------------------------------------------------- bench, ledger, log

def bench_spend(bench_dir: Path, run_dir: Path) -> float:
    # Coordinator 2026-12-09 #5: non-terminal records and expired records with usd 0 count $0.30; other terminal records at their usd.
    files = sorted(bench_dir.glob("tutor-bench-*.json"))
    if len(files) != 1:
        raise SystemExit("bench-spend: expected exactly one tutor-bench-*.json in the bench dir")
    records = json.loads(files[0].read_text(encoding="utf-8"))["records"]
    usd = 0.0
    charged_at_bound = 0
    for r in records:
        state = r.get("state")
        r_usd = float(r.get("usd") or 0)
        if state not in TERMINAL:  # bench.ts mayAsk: a non-terminal record counts max(usd, the question cap)
            usd += max(r_usd, BENCH_BOUND_USD)
            charged_at_bound += 1
        elif state == "expired" and r_usd == 0:
            usd += BENCH_BOUND_USD
            charged_at_bound += 1
        else:
            usd += r_usd
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "spend.json").write_text(
        json.dumps({"usd": round(usd, 6), "records": len(records), "non_terminal": charged_at_bound}),
        encoding="utf-8")
    return round(usd, 6)


def _summary(run_dir: Path) -> dict[str, Any] | None:
    f = run_dir / "summary.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def _usd(prereg: dict[str, Any], run_dir: Path, s: dict[str, Any] | None) -> float:
    if s is not None and "total_cost_usd" in s:
        return float(s["total_cost_usd"])
    return spent_in(run_dir, prereg)


def ledger_row(prereg: dict[str, Any], run_dir: Path, day: date) -> str:
    # Coordinator 2026-12-09 #4: the path in `what` is results/<run_id>, relative to the spike directory.
    s = _summary(run_dir)
    stop = s.get("stop") if s is not None else "no_summary"
    what = f"{prereg['tag']} run {run_dir.name} ({prereg['permission'][0]}): {stop}; results/{run_dir.name}"
    return (f"- {{ task: {prereg['task']}, usd: {_usd(prereg, run_dir, s):.6f}, date: {day.isoformat()}, "
            f"funding: {prereg['funding']}, what: \"{what}\" }}")


def _evaluate(spike: Path) -> Any | None:
    path = spike / "evaluate.py"
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location(f"spike_evaluate_{spike.name.replace('-', '_')}", path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def log_line(prereg: dict[str, Any], run_dir: Path, who: str, command: str, commit: str, outcome: str) -> str:
    # Coordinator 2026-12-09 #3: the driver defines no F. The spike's evaluate.py may define F(summary) -> float | None
    # (the name chosen here); when it does not, the log says n/a. The formula lives only in each spike's evaluate.py.
    s = _summary(run_dir)
    cfg_file = run_dir / "config.json"  # review: the run's own commit, from its config.json, when there is one
    if s is not None and "commit" in s:  # review (2026-12-09): the summary carries the run's commit
        commit = str(s["commit"])
    elif cfg_file.exists():
        commit = str(json.loads(cfg_file.read_text(encoding="utf-8")).get("commit", commit))
    stop = s.get("stop") if s is not None else "no_summary"
    mod = _evaluate(run_dir.parent.parent)  # run dirs are <spike>/results/<run_id>
    f_value = getattr(mod, "F", None) if mod is not None else None
    F = f_value(s) if (f_value is not None and s is not None) else None
    f_text = f"{float(F):.4f}" if F is not None else "n/a"
    ts = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return (f"- {ts}, {who}, `{command}` ({commit[:12]}): {outcome} {stop}, F {f_text}. "
            f"cost ${_usd(prereg, run_dir, s):.2f}")


# ---------------------------------------------------------------- CLI

def _head() -> str:
    return _git(REPO, "rev-parse", "HEAD").strip()


def _load_summaries(results: Path, prereg: dict[str, Any]) -> list[dict[str, Any]]:
    if not results.exists():
        return []
    out: list[dict[str, Any]] = []
    for d in sorted(results.iterdir()):
        if not d.is_dir():
            continue
        cfg_file = d / "config.json"
        if not (d / "summary.json").exists() and cfg_file.exists():
            cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
            if "config_tree" in cfg:
                close(prereg, d, str(cfg["commit"]), str(cfg["config_tree"]))
        if (d / "summary.json").exists():
            s = json.loads((d / "summary.json").read_text(encoding="utf-8"))
            s.setdefault("run_id", d.name)
            out.append(s)
    return out


def _results_of(prereg_path: Path, given: Path) -> Path:
    """The results directory is always <spike>/results, the one beside prereg.json; another path is refused."""
    expected = prereg_path.resolve().parent / "results"
    if given.resolve() != expected:
        raise SystemExit(f"results must be {expected}, not the path given")
    return expected


def _cmd_next(a: argparse.Namespace) -> int:
    # Coordinator 2026-12-09 #6: the spike directory is the one holding prereg.json; its evaluate.py gives the verdicts.
    results = _results_of(a.prereg, a.results)
    prereg = load_prereg(a.prereg)
    progress = yaml.safe_load(a.progress.read_text(encoding="utf-8"))
    summaries = _load_summaries(results, prereg)
    mod = _evaluate(a.prereg.parent)
    if mod is None or not hasattr(mod, "run_outcome"):
        raise SystemExit("next: the spike's evaluate.py must define run_outcome(summary, all_summaries)")
    verdicts = {str(s["run_id"]): mod.run_outcome(s, summaries) for s in summaries if not voids(s, prereg)}
    head = _head()
    head_tree = config_tree(prereg, REPO, head)
    head_h = harness_tree(prereg, REPO, head) if prereg["same_harness_as"] else None
    for line in config_change_lines(summaries, head_tree, prereg, results):
        print(line, file=sys.stderr)
    config_paths = list(prereg["clean_paths"]) + list(prereg["inputs"])
    print(decide(summaries, verdicts, progress, prereg, results, head_tree,
                 lifetime_spent(results, progress, prereg), unledgered(results, progress, prereg),
                 datetime.now(UTC).date(), head_harness_tree=head_h,
                 changed=lambda c: _git(REPO, "diff", "--name-only", c, "HEAD", "--", *config_paths).split()))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("next")
    s.add_argument("prereg", type=Path)
    s.add_argument("results", type=Path)
    s.add_argument("progress", type=Path)
    s = sub.add_parser("tree")
    s.add_argument("--harness", action="store_true")
    s.add_argument("prereg", type=Path)
    s.add_argument("commit", nargs="?", default="HEAD")
    s = sub.add_parser("prep")
    s.add_argument("prereg", type=Path)
    s.add_argument("config", type=Path)
    s.add_argument("run_id")
    s.add_argument("--mission", type=Path)
    s.add_argument("--private-dir", type=Path)
    s = sub.add_parser("close")
    s.add_argument("prereg", type=Path)
    s.add_argument("run_dir", type=Path)
    s.add_argument("--tree", required=True)
    s = sub.add_parser("spent")
    s.add_argument("prereg", type=Path)
    s.add_argument("run_dir", type=Path)
    s = sub.add_parser("covered")
    s.add_argument("prereg", type=Path)
    s.add_argument("results", type=Path)
    s.add_argument("progress", type=Path)
    s = sub.add_parser("clean")
    s.add_argument("prereg", type=Path)
    s = sub.add_parser("bench-spend")
    s.add_argument("bench_dir", type=Path)
    s.add_argument("run_dir", type=Path)
    s = sub.add_parser("ledger-row")
    s.add_argument("prereg", type=Path)
    s.add_argument("run_dir", type=Path)
    s = sub.add_parser("log-line")
    s.add_argument("prereg", type=Path)
    s.add_argument("run_dir", type=Path)
    s.add_argument("who")
    s.add_argument("outcome")
    s.add_argument("command", nargs="+")
    s = sub.add_parser("source-sha")
    s.add_argument("prereg", type=Path)
    s.add_argument("source_dir", type=Path)
    a = ap.parse_args(argv)

    if a.cmd == "next":
        return _cmd_next(a)
    if a.cmd == "tree":
        prereg = load_prereg(a.prereg)
        fn = harness_tree if a.harness else config_tree
        print(fn(prereg, REPO, a.commit if a.commit != "HEAD" else _head()))
        return 0
    if a.cmd == "prep":
        prereg = load_prereg(a.prereg)
        head = _head()
        tree = config_tree(prereg, REPO, head)
        result = prep(prereg, a.config, a.run_id, head, tree, a.mission, a.private_dir)
        print(json.dumps(result))
        return 0
    if a.cmd == "close":
        prereg = load_prereg(a.prereg)
        cfg_file = a.run_dir / "config.json"
        commit = json.loads(cfg_file.read_text(encoding="utf-8"))["commit"] if cfg_file.exists() else _head()
        close(prereg, a.run_dir, commit, a.tree)
        return 0
    if a.cmd == "spent":
        print(round(spent_in(a.run_dir, load_prereg(a.prereg)), 6))
        return 0
    if a.cmd == "covered":
        results = _results_of(a.prereg, a.results)
        prereg = load_prereg(a.prereg)
        progress = yaml.safe_load(a.progress.read_text(encoding="utf-8"))
        why = covered(progress, prereg, lifetime_spent(results, progress, prereg),
                      unledgered(results, progress, prereg), datetime.now(UTC).date())
        print("covered" if why is None else f"blocked:{why}")
        return 0
    if a.cmd == "clean":
        dirty = clean(load_prereg(a.prereg), REPO)
        for p in dirty:
            print(p)
        return 1 if dirty else 0
    if a.cmd == "bench-spend":
        print(bench_spend(a.bench_dir, a.run_dir))
        return 0
    if a.cmd == "ledger-row":
        print(ledger_row(load_prereg(a.prereg), a.run_dir, datetime.now(UTC).date()))
        return 0
    if a.cmd == "log-line":
        print(log_line(load_prereg(a.prereg), a.run_dir, a.who, " ".join(a.command), _head(), a.outcome))
        return 0
    if a.cmd == "source-sha":
        sys.path.insert(0, str(HARNESS))
        import rules as R  # the harness's rules, not copied here

        prereg = load_prereg(a.prereg)
        pages = R.read_pages(a.source_dir)
        if len(pages) != prereg["source_pages"]:
            print(f"pages:{len(pages)}")
            return 1
        got = R.sha256_text(R.render_source(pages)[0])
        print(got)
        return 0 if got == prereg["source_sha256"] else 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
