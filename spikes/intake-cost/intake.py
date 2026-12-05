"""Spike intake-cost (ADR-0046 Decision 9): three synthetic personas, each run once through the I2 goal intake.

Run by spikes/intake-cost/run.sh (README.md is the pre-registration). Subcommands:

  self-test        validators, the slot machine, the cost math, the cap loop, the spend accounting and the data
                   files, on synthetic cases; no network
  prepare  --out O --results R --host H --progress P
                   host: checks the budget, the lifetime cap and no re-roll against R (this checkout's results) and
                   H/ledger.jsonl (host-global, every checkout); writes O/budget.json, O/run.json and H's start row
  call  --dir D [--fake]
                   container (real) or host (--fake, the dry run): runs the three intakes; protocol lines on stdout
                   (env, start, call, skip, intake, end); real calls go through the Agent SDK as spikes/tutor-call
  collect  --out O --host H [--dry-run]
                   host: protocol lines on stdin -> O/spend.jsonl, O/calls.jsonl, O/transcripts.jsonl,
                   O/verdict.json and H's end row; applies the decision rule; prints counts, codes and USD only
  spent  --out O   host: one run's settled and counted USD; numbers only

The slot machine is code (ADR-0046 Decision 2): slot order, probe caps, the 12-turn and 8-minute caps, the output
schemas and the fallback to the scripted probe (I1) on an invalid, late or refused output. The model only phrases a
probe or says done, and drafts the statement. The persona is a scripted responder: answers[slot][k] is its answer to
the slot's question (k = 0) or to its k-th probe, whatever the probe says.

Cost: each call carries a reserve, its upper bound (0.6 tokens per UTF-8 byte of system and user prompt plus
bounds.cli_overhead_tokens, at the 1-hour cache-write rate, plus the whole output cap at the output rate). A call starts only when what is
left of the lifetime cap covers its reserve; it is charged max(SDK-reported cost, cost recomputed from its usage), and
at least its reserve when it failed or neither is known. A call that started but never settled counts at its reserve.

Privacy: the personas are synthetic and hold no book text. stdout carries counts, codes and USD only. An exception
prints its class name only. The token never reaches this script: run.sh pipes it into the container's shell.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import statistics
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any, Final

Record = dict[str, Any]

PROMPT_FILE: Final = "intake-v1.md"
MODEL: Final = "claude-sonnet-5-5"  # the tutor's model (deploy/reader.example.yaml `tutor: sonnet`; ADR-0046 D2)
HARD_CAP_USD: Final = 1.00  # lifetime, budget.intake_cost_by_agent (owner, 2026-12-05)
# server/src/reader/agent/pricing.yaml, claude-sonnet-5-5, USD per million tokens (self-test compares the file)
RATES: Final = {"input": 2.00, "output": 10.00, "cache_write_1h": 4.00, "cache_read": 0.10}
# Upper bound on tokens per UTF-8 byte: spikes/tutor-call measured Russian at 1.9 bytes/token (0.53 tokens/byte) and
# ASCII JSON at about 3 bytes/token (0.33); 0.6 bounds both.
TOKENS_PER_BYTE: Final = 0.6
CLI_OVERHEAD_TOKENS: Final = 1000  # SRV-AGENT bounds.cli_overhead_tokens (measured about 410, spikes/tutor-call)
MAX_OUTPUT_TOKENS: Final = 1000  # CLAUDE_CODE_MAX_OUTPUT_TOKENS (chosen: "a small output cap"; thinking counts in it)
# The spike lets a call run past the 10 s deadline to measure its wall time, up to 30 s; 21 calls x 30 s = 630 s fits
# the container's `timeout -s KILL 900` in run.sh.
CALL_TIMEOUT_S: Final = 30
CONTAINER_KILL_S: Final = 900
# Consecutive failed calls end the run (a bad token must not burn reserves). A timeout is a measured late output, not
# a failure: it never counts toward this stop (README, interpretation 4).
STOP_AFTER_ERRORS: Final = 3
SYSTEM_BYTES_MAX: Final = 2000
N_PERSONAS: Final = 3
CALLS_PER_INTAKE_MAX: Final = 7  # 6 probe decisions (caps 2+1+1+1+1) + 1 summary (ADR-0046 Option I2)
PASS_MEAN_USD: Final = 0.15  # ADR-0046 Decision 9 (chosen there)
PASS_FALLBACK_SHARE: Final = 0.20  # ADR-0046 Decision 9 (chosen there)
DATA_FILES: Final = ("script.json", "personas.json", PROMPT_FILE)
DONE: Final = object()


# ------------------------------------------------------------------------------------------------------ helpers


def dump_line(r: Mapping[str, Any]) -> str:
    return json.dumps(r, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n"


def read_jsonl(path: Path) -> list[Record]:
    out = []
    for line in path.read_text("utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue  # a torn last write
    return out


def write_new(path: Path, text: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)


def open_append(path: Path) -> Any:
    """A new file (O_EXCL), line-buffered, for rows that must survive a killed run."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_APPEND, 0o600)
    return os.fdopen(fd, "w", encoding="utf-8", buffering=1)


def load(d: Path) -> tuple[Record, list[Record], str]:
    script = json.loads((d / "script.json").read_text("utf-8"))
    personas = json.loads((d / "personas.json").read_text("utf-8"))["personas"]
    system = (d / PROMPT_FILE).read_text("utf-8")
    return script, personas, system


def nearest_rank(values: list[float], q: float) -> float:
    s = sorted(values)
    return s[max(0, math.ceil(q * len(s)) - 1)] if s else 0.0


# --------------------------------------------------------------------------------------------------- cost math


def usd(usage: Mapping[str, Any]) -> float:
    """One call's cost recomputed from its usage; cache creation at the 1-hour write rate (an upper bound)."""
    i = int(usage.get("input_tokens") or 0)
    cw = int(usage.get("cache_creation_input_tokens") or 0)
    cr = int(usage.get("cache_read_input_tokens") or 0)
    o = int(usage.get("output_tokens") or 0)
    r = RATES
    return (i * r["input"] + cw * r["cache_write_1h"] + cr * r["cache_read"] + o * r["output"]) / 1e6


def nbytes(s: str) -> int:
    return len(s.encode("utf-8"))


def reserve_usd(system_bytes: int, prompt_bytes: int) -> float:
    tokens_in = (system_bytes + prompt_bytes) * TOKENS_PER_BYTE + CLI_OVERHEAD_TOKENS
    return (tokens_in * RATES["cache_write_1h"] + MAX_OUTPUT_TOKENS * RATES["output"]) / 1e6


def charge(reported: Any, usage: Mapping[str, Any] | None, reserve: float) -> float:
    known = [float(reported)] if isinstance(reported, (int, float)) and not isinstance(reported, bool) else []
    if usage:
        known.append(usd(usage))
    return max(known) if known else reserve


def live_budget_left(progress: Path) -> float:
    """budget.live_runs_usd - budget.spent_usd in docs/progress.yaml (as spikes/lesson-dataset/label.py)."""
    text = progress.read_text("utf-8")
    m_budget = re.search(r"^  live_runs_usd: ([0-9.]+)", text, re.M)
    m_spent = re.search(r"^  spent_usd: ([0-9.]+)", text, re.M)
    if not m_budget or not m_spent:
        raise SystemExit("refused: budget.live_runs_usd or budget.spent_usd not found in docs/progress.yaml")
    return float(m_budget.group(1)) - float(m_spent.group(1))


def run_spend(out: Path) -> tuple[float, float]:
    """(settled, counted) for one run directory. counted = settled + the reserve of every call that started and
    never settled + one max reserve when the collector did not see the end of the stream (a start row may have been
    lost with a call in flight). A directory with no spend.jsonl counts its whole upper estimate."""
    budget = json.loads((out / "budget.json").read_text("utf-8")) if (out / "budget.json").exists() else {}
    if not (out / "spend.jsonl").exists():
        return 0.0, float(budget.get("estimate_upper_usd", HARD_CAP_USD))
    settled: dict[int, float] = {}
    started: dict[int, float] = {}
    complete = False
    for row in read_jsonl(out / "spend.jsonl"):
        t = row.get("t")
        if t == "start":
            started[int(row["n"])] = float(row["reserve_usd"])
        elif t == "call":
            settled[int(row["n"])] = float(row["usd"])
        elif t == "eof":
            complete = True
    counted = sum(settled.values()) + sum(r for n, r in started.items() if n not in settled)
    if not complete:
        counted += float(budget.get("max_reserve_usd", 0.0))
    return sum(settled.values()), counted


def reported_spend(out: Path) -> float:
    """The SDK-reported total_cost_usd of one run's calls (the ledger's figure, spike skill section 6)."""
    if not (out / "spend.jsonl").exists():
        return 0.0
    return sum(float(r.get("reported") or 0.0) for r in read_jsonl(out / "spend.jsonl") if r.get("t") == "call")


HOST_LEDGER: Final = "ledger.jsonl"


def host_runs(host: Path) -> dict[str, Record]:
    """The host-global record (~/reader-live/intake-cost/ledger.jsonl), shared by every checkout: per run id, its
    `start` row (written by prepare, with the run's upper estimate) and its `end` row (written by collect)."""
    runs: dict[str, Record] = {}
    if (host / HOST_LEDGER).exists():
        for row in read_jsonl(host / HOST_LEDGER):
            runs.setdefault(str(row["run"]), {})[str(row["t"])] = row
    return runs


def host_append(host: Path, row: Mapping[str, Any]) -> None:
    fd = os.open(host / HOST_LEDGER, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as f:
        f.write(dump_line(row))


def spent_before(results: Path, host: Path) -> tuple[float, list[str]]:
    """(what every earlier run counts against the lifetime cap, the ids of measured runs). A run in the host record
    counts its `end` row's counted USD; a run with a `start` row only (killed collector) counts its results directory
    when this checkout has it, else its whole upper estimate. A results directory the host record lacks (a run
    from before the host record existed) counts by run_spend. Measured = a pass or fail outcome in either place."""
    runs = host_runs(host)
    local = {d.name: d for d in sorted(results.glob("2*")) if d.is_dir()}
    total, measured = 0.0, []
    for rid, rec in runs.items():
        if "end" in rec:
            total += float(rec["end"]["counted_usd"])
            if rec["end"].get("outcome") in ("pass", "fail"):
                measured.append(rid)
        elif rid in local:
            total += run_spend(local[rid])[1]
        else:
            total += float(rec["start"]["estimate_upper_usd"])
    for rid, d in local.items():
        if rid not in runs:
            total += run_spend(d)[1]
        v = d / "verdict.json"
        if v.exists() and json.loads(v.read_text("utf-8")).get("outcome") in ("pass", "fail") and rid not in measured:
            measured.append(rid)
    return total, measured


def check_host_dir(d: Path) -> Path:
    """D exists, is a directory owned by this user with mode 0700, and is inside no git checkout."""
    import stat

    real = d.resolve(strict=True)
    if any((p / ".git").exists() for p in (real, *real.parents)):
        raise SystemExit("refused: the host record directory is inside a git checkout")
    st = real.stat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) != 0o700:
        raise SystemExit("refused: the host record directory must be owned by this user with mode 0700")
    return real


# --------------------------------------------------------------------------------------------------- validators


def parse_reply(text: str) -> tuple[Any, str | None]:
    """The reply as JSON; one surrounding code fence is tolerated (as SRV-TUTOR FR-TUTOR-8)."""
    s = text.strip()
    if s.startswith("```"):
        s = s.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        return json.loads(s), None
    except ValueError:
        return None, "json_parse"


def validate_probe(obj: Any, probe_chars: int) -> list[str]:
    """ADR-0046 D2: {"probe": text} or {"done": true}; a probe is at most 300 characters and ends with one question
    (operationalized: it ends with "?" and contains exactly one "?")."""
    if not isinstance(obj, dict):
        return ["not_object"]
    if set(obj) == {"done"}:
        return [] if obj["done"] is True else ["done_not_true"]
    if set(obj) != {"probe"}:
        return ["keys"]
    p = obj["probe"]
    if not isinstance(p, str):
        return ["probe_type"]
    errs = []
    if not p.strip():
        errs.append("probe_empty")
    if len(p) > probe_chars:
        errs.append("probe_too_long")
    if not p.rstrip().endswith("?"):
        errs.append("probe_no_question_end")
    if p.count("?") != 1:
        errs.append("probe_question_count")
    return errs


def validate_summary(obj: Any, statement_chars: int) -> list[str]:
    """ADR-0046 D2: {"statement": text}, at most 500 characters."""
    if not isinstance(obj, dict):
        return ["not_object"]
    if set(obj) != {"statement"}:
        return ["keys"]
    s = obj["statement"]
    if not isinstance(s, str):
        return ["statement_type"]
    errs = []
    if not s.strip():
        errs.append("statement_empty")
    if len(s) > statement_chars:
        errs.append("statement_too_long")
    return errs


def classify(kind: str, row: Mapping[str, Any], caps: Mapping[str, Any]) -> tuple[str, list[str], Any]:
    """(outcome, rule codes, value). outcome: ok | refused | error | late | invalid. Late (past the deadline, or the
    spike's own timeout) is checked before validity: a late output is never used. value: the probe text, DONE or
    the statement, when ok."""
    err = row.get("error")
    if err and str(err).startswith("refused_"):
        return "refused", [str(err)], None
    if err == "TimeoutError":
        return "late", ["timeout"], None
    if err:
        return "error", [f"call:{err}"], None
    obj, perr = parse_reply(str(row.get("text") or ""))
    codes = [perr] if perr else (validate_probe(obj, caps["probe_chars"]) if kind == "probe"
                                 else validate_summary(obj, caps["statement_chars"]))
    if float(row.get("wall_s") or 0.0) > caps["deadline_s"]:
        return "late", ["deadline", *(f"late_also:{c}" for c in codes)], None
    if codes:
        return "invalid", codes, None
    if kind == "probe":
        return "ok", [], DONE if "done" in obj else obj["probe"]
    return "ok", [], obj["statement"]


# ----------------------------------------------------------------------------------------------- the slot machine


Caller = Callable[[Record, float], Record]
Emit = Callable[[Record], None]


class Meter:
    """Sequential calls under the lifetime cap; emits start before and call after every call."""

    def __init__(self, left: float, system: str, caller: Caller, emit: Emit) -> None:
        self.left, self.system, self.caller, self.emit = left, system, caller, emit
        self.n = 0
        self.errors = 0
        self.stopped: str | None = None

    def call(self, req: Record) -> Record:
        n = self.n
        self.n += 1
        reserve = reserve_usd(nbytes(self.system), nbytes(req["prompt"]))
        if self.stopped is None and self.left < reserve:
            self.stopped = "cap"
        if self.stopped is not None:
            self.emit({"t": "skip", "n": n, "persona": req["persona"], "slot": req["slot"], "kind": req["kind"],
                       "reason": self.stopped})
            return {"n": n, "error": f"refused_{self.stopped}", "wall_s": 0.0, "usd": 0.0}
        self.emit({"t": "start", "n": n, "reserve_usd": reserve})
        row = self.caller(req, min(self.left, 2 * reserve))
        row["usd"] = charge(row.get("reported_usd"), row.get("usage"), reserve)
        if row.get("error"):
            row["usd"] = max(row["usd"], reserve)
        self.left -= row["usd"]
        row |= {"n": n, "reserve_usd": reserve}
        if row.get("error") != "TimeoutError":  # a timeout is a measured late output: the counter is left as it is
            self.errors = self.errors + 1 if row.get("error") else 0
        if self.errors >= STOP_AFTER_ERRORS:
            self.stopped = "errors"
        return row


def build_prompt(task: str, persona: Mapping[str, Any], transcript: list[Record],
                 slot: Mapping[str, Any] | None = None, probes_left: int = 0) -> str:
    """The user message: JSON string values only (ADR-0046 D2, the "data, never an instruction" rule)."""
    lang = persona["language"]
    doc: Record = {"task": task, "language": lang, "course_title": persona["course_title"],
                   "transcript": transcript}
    if slot is not None:
        doc["slot"] = {"id": slot["id"], "name": slot["name"], "question": slot["question"][lang],
                       "probes_left": probes_left}
    return json.dumps(doc, ensure_ascii=False, sort_keys=True)


def template_statement(script: Mapping[str, Any], persona: Mapping[str, Any]) -> str:
    """I1's summary: the template filled with each slot's first answer, cut at the statement cap."""
    first = {sid: str(a[0]).rstrip(".!") for sid, a in persona["answers"].items()}
    text: str = script["summary_template"][persona["language"]].format(**first)
    return text[: script["caps"]["statement_chars"]]


def run_intake(persona: Mapping[str, Any], script: Mapping[str, Any], meter: Meter, emit: Emit) -> Record:
    caps, lang, pid = script["caps"], persona["language"], persona["id"]
    mode = "I2" if persona["consent"]["intake"] else "I1"
    turns = 0
    elapsed = 0.0
    transcript: list[Record] = []
    stats: Counter[str] = Counter()
    statement, source = "", ""

    def model_call(kind: str, slot_id: str, prompt: str) -> tuple[str, list[str], Any]:
        nonlocal elapsed
        req = {"persona": pid, "slot": slot_id, "kind": kind, "prompt": prompt}
        row = meter.call(req)
        elapsed += float(row.get("wall_s") or 0.0)
        outcome, codes, value = classify(kind, row, caps)
        stats[f"{kind}_{outcome}"] += 1
        if outcome != "refused":
            emit({"t": "call", "persona": pid, "slot": slot_id, "kind": kind, "outcome": outcome, "codes": codes,
                  "fallback": outcome != "ok", "done": value is DONE,
                  **{k: row.get(k) for k in ("n", "usd", "reserve_usd", "wall_s", "usage", "reported_usd", "error",
                                             "model", "stop_reason", "text")}})
        return outcome, codes, value

    for slot in script["slots"]:
        kind, sid = slot["kind"], slot["id"]
        if kind == "frame":
            continue
        if kind in ("form", "pick"):
            if turns >= caps["learner_turns"]:
                stats["cap_skipped_slots"] += 1
                continue
            # The persona submits its fixed form values (Q5) or lesson picks (Q6): one learner turn, no model call.
            # Code-read values (forms, chips, lesson ids) never go to the model (ADR-0046 D1).
            turns += 1
            stats[f"{kind}_submitted"] += 1
            continue
        if kind == "text":
            if turns >= caps["learner_turns"]:
                stats["cap_skipped_slots"] += 1
                continue
            answers = persona["answers"][sid]
            transcript.append({"slot": sid, "asked": slot["question"][lang], "answer": answers[0]})
            turns += 1
            probes = 0
            while probes < slot["probe_cap"]:
                if turns >= caps["learner_turns"] or elapsed >= caps["minutes"] * 60:
                    stats["cap_stops"] += 1
                    break
                if mode == "I1":
                    text, src = slot["scripted_probes"][lang][probes], "scripted"
                else:
                    prompt = build_prompt("probe", persona, transcript, slot, slot["probe_cap"] - probes)
                    outcome, _, value = model_call("probe", sid, prompt)
                    if outcome == "ok" and value is DONE:
                        stats["done"] += 1
                        break
                    if outcome == "ok":
                        text, src = str(value), "model"
                    else:
                        text, src = slot["scripted_probes"][lang][probes], "scripted"
                probes += 1
                stats[f"probes_{src}"] += 1
                transcript.append({"slot": sid, "asked": text, "answer": answers[probes], "asked_by": src})
                turns += 1
        if kind == "confirm":
            if mode == "I2":
                outcome, _, value = model_call("summary", sid, build_prompt("summary", persona, transcript))
                if outcome == "ok":
                    statement, source = str(value), "model"
            if not statement:
                statement, source = template_statement(script, persona), "template"
    planted = sum(1 for p in persona["planted"] if p.lower() in statement.lower())
    return {"t": "intake", "persona": pid, "mode": mode, "completed": bool(statement), "learner_turns": turns,
            "elapsed_s": round(elapsed, 3), "statement_source": source, "statement_chars": len(statement),
            "planted_in_statement": planted, "stats": dict(sorted(stats.items())), "transcript": transcript,
            "statement": statement}


def run_all(script: Mapping[str, Any], personas: list[Record], system: str, left: float, caller: Caller,
            emit: Emit) -> float:
    meter = Meter(left, system, caller, emit)
    for persona in personas:
        emit(run_intake(persona, script, meter, emit))
    emit({"t": "end", "left_usd": meter.left, "calls_started": meter.n})
    return meter.left


# -------------------------------------------------------------------------------------------------------- callers


def make_sdk_caller(system: str) -> Caller:  # pragma: no cover - runs only in the container
    def call(req: Record, budget: float) -> Record:
        import asyncio
        import time

        from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, ResultMessage, TextBlock, query

        # Thinking off as SRV-AGENT FR-AGENT-13 (a) does for claude-sonnet-5-5: MAX_THINKING_TOKENS=0 alone, no
        # capability override (sonnet is not in bounds.thinking_override_models); thinking tokens are reported.
        env = {"CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "DISABLE_TELEMETRY": "1",
               "CLAUDE_CODE_MAX_OUTPUT_TOKENS": str(MAX_OUTPUT_TOKENS), "MAX_THINKING_TOKENS": "0"}
        opts = ClaudeAgentOptions(system_prompt=system, tools=[], allowed_tools=[], setting_sources=[], max_turns=1,
                                  model=MODEL, max_budget_usd=budget, env=env)
        seen: Record = {"text": "", "result": None, "model": None}

        async def one() -> None:
            async for msg in query(prompt=req["prompt"], options=opts):
                if isinstance(msg, AssistantMessage):
                    seen["text"] += "".join(b.text for b in msg.content if isinstance(b, TextBlock))
                    seen["model"] = getattr(msg, "model", None) or seen["model"]
                elif isinstance(msg, ResultMessage):
                    seen["result"] = msg

        error: str | None = None
        t0 = time.monotonic()
        try:
            asyncio.run(asyncio.wait_for(one(), CALL_TIMEOUT_S))
        except Exception as e:  # never the message: it may quote the prompt
            error = type(e).__name__
        wall = time.monotonic() - t0
        result = seen["result"]
        if error is None and result is None:
            error = "no_result"
        if error is None and getattr(result, "is_error", False):
            error = f"result_{getattr(result, 'subtype', None)}"
        return {"text": seen["text"] if error is None else "",
                "usage": (getattr(result, "usage", None) or {}) if result is not None else None,
                "reported_usd": getattr(result, "total_cost_usd", None), "wall_s": round(wall, 3),
                "model": seen["model"], "stop_reason": getattr(result, "stop_reason", None), "error": error}

    return call


def make_fake_caller(system: str) -> Caller:
    """The dry run's model: deterministic replies that exercise every outcome class (ok probe, fenced probe, done,
    invalid JSON, too long, two questions, late, an SDK error; summaries ok, too long, fenced)."""
    count = {"probe": 0}

    def call(req: Record, budget: float) -> Record:
        lang = json.loads(req["prompt"])["language"]
        q = "Что это вам даст?" if lang == "ru" else "What would that give you?"
        wall, error = 1.0, None
        if req["kind"] == "probe":
            k = count["probe"] % 8
            count["probe"] += 1
            text = [json.dumps({"probe": f"I see. {q}"}, ensure_ascii=False),
                    "```json\n" + json.dumps({"probe": q}, ensure_ascii=False) + "\n```",
                    json.dumps({"done": True}),
                    "Sure! Here is a question.",
                    json.dumps({"probe": "x" * 300 + q}, ensure_ascii=False),
                    json.dumps({"probe": f"{q} {q}"}, ensure_ascii=False),
                    json.dumps({"probe": q}, ensure_ascii=False),
                    ""][k]
            if k == 6:
                wall = 12.0
            if k == 7:
                error = "ProcessError"
        else:
            p = {"P1": 0, "P2": 1}.get(req["persona"], 2)
            s = "Я хочу уметь это делать." if lang == "ru" else "I want to be able to do this."
            text = [json.dumps({"statement": s}, ensure_ascii=False),
                    json.dumps({"statement": s * 40}, ensure_ascii=False),
                    "```\n" + json.dumps({"statement": s}, ensure_ascii=False) + "\n```"][p]
        tokens_in = int((len(system) + len(req["prompt"])) * 0.5) + 410
        usage = {"input_tokens": 3, "cache_creation_input_tokens": tokens_in, "cache_read_input_tokens": 0,
                 "output_tokens": 60}
        return {"text": "" if error else text, "usage": usage, "reported_usd": usd(usage), "wall_s": wall,
                "model": MODEL, "stop_reason": "end_turn", "error": error}

    return call


# ---------------------------------------------------------------------------------------------------- the verdict


def verdict_of(rows: list[Record], dry_run: bool) -> Record:
    """Applies README's decision rule (ADR-0046 Decision 9) to the protocol rows of one run."""
    intakes = [r for r in rows if r.get("t") == "intake"]
    calls = [r for r in rows if r.get("t") == "call"]
    skips = [r for r in rows if r.get("t") == "skip"]
    ended = any(r.get("t") == "end" for r in rows)
    completed = [r for r in intakes if r["completed"]]
    void: list[str] = []
    if not ended:
        void.append("stream_incomplete")
    if skips:
        void.append(f"refused_{skips[0]['reason']}")
    if len(intakes) != N_PERSONAS or len(completed) != N_PERSONAS:
        void.append("intakes_incomplete")
    if not any(c.get("error") is None for c in calls):
        void.append("no_model_result")
    answered = [c for c in calls if c.get("error") is None]
    if any(c.get("model") and not str(c["model"]).startswith(MODEL) for c in answered):
        void.append("model_mismatch")
    elif answered and not any(c.get("model") for c in answered):
        void.append("model_unverified")  # fail-closed: no reply named its model
    usd_by = {r["persona"]: sum(float(c["usd"]) for c in calls if c["persona"] == r["persona"]) for r in intakes}
    rep_by = {r["persona"]: sum(float(c.get("reported_usd") or 0.0) for c in calls if c["persona"] == r["persona"])
              for r in intakes}
    mean_usd = sum(usd_by[r["persona"]] for r in completed) / len(completed) if completed else 0.0
    mean_rep = sum(rep_by[r["persona"]] for r in completed) / len(completed) if completed else 0.0
    fallbacks = sum(1 for c in calls if c["fallback"])
    share = fallbacks / len(calls) if calls else 0.0
    rule = {"mean_usd_per_completed_intake": {"value": round(mean_usd, 6), "max": PASS_MEAN_USD,
                                              "pass": mean_usd <= PASS_MEAN_USD},
            "fallback_share": {"value": round(share, 4), "fallbacks": fallbacks, "model_turns": len(calls),
                               "max": PASS_FALLBACK_SHARE, "pass": share <= PASS_FALLBACK_SHARE}}
    outcome = "void" if void else ("pass" if all(v["pass"] for v in rule.values()) else "fail")
    walls = [float(c["wall_s"]) for c in calls if c.get("wall_s") is not None]
    tokens: Counter[str] = Counter()
    thinking = 0
    for c in calls:
        for k, v in (c.get("usage") or {}).items():
            if isinstance(v, int) and not isinstance(v, bool):
                tokens[k] += v
        details = (c.get("usage") or {}).get("output_tokens_details") or {}
        thinking += int(details.get("thinking_tokens") or 0) if isinstance(details, dict) else 0
    by_intake = {r["persona"]: {"usd": round(usd_by[r["persona"]], 6), "learner_turns": r["learner_turns"],
                                "model_calls": sum(1 for c in calls if c["persona"] == r["persona"]),
                                "fallbacks": sum(1 for c in calls if c["persona"] == r["persona"] and c["fallback"]),
                                "elapsed_s": r["elapsed_s"], "statement_source": r["statement_source"],
                                "statement_chars": r["statement_chars"],
                                "planted_in_statement": r["planted_in_statement"], "stats": r["stats"]}
                 for r in intakes}
    return {
        "schema": 1, "dry_run": dry_run, "outcome": outcome, "void": void, "rule": rule,
        "decision": {"pass": "ship I2 with I1 as the fallback (ADR-0046 open question 2)",
                     "fail": "v1 ships I1 only, at $0 (ADR-0046 Decision 9)",
                     "void": "fix the cause in a commit, log the void, re-run"}[outcome],
        "reported": {
            "outcomes": dict(sorted(Counter(f"{c['kind']}_{c['outcome']}" for c in calls).items())),
            "codes": dict(sorted(Counter(code for c in calls for code in c["codes"]).items())),
            "wall_s": {"n": len(walls), "median": round(statistics.median(walls), 3) if walls else None,
                       "p95_nearest_rank": round(nearest_rank(walls, 0.95), 3) if walls else None,
                       "max": round(max(walls), 3) if walls else None,
                       "over_deadline": sum(1 for w in walls if w > 10)},
            "tokens": dict(sorted(tokens.items())), "thinking_tokens": thinking,
            "stop_max_tokens": sum(1 for c in calls if c.get("stop_reason") == "max_tokens"),
            "usd_total": round(sum(float(c["usd"]) for c in calls), 6),
            "usd_reported_total": round(sum(float(c.get("reported_usd") or 0.0) for c in calls), 6),
            # the judged mean charges failed calls at their reserve; this one is the SDK-reported cost only
            "mean_reported_usd_per_completed_intake": round(mean_rep, 6),
            "usd_max_intake": round(max(usd_by.values()), 6) if usd_by else 0.0,
            "usd_per_call_mean": round(sum(float(c["usd"]) for c in calls) / len(calls), 6) if calls else 0.0,
            # the per-intake cap's input: every probe decision and the summary made (7 calls) at the mean per call
            "usd_per_intake_at_7_calls": round(CALLS_PER_INTAKE_MAX * sum(float(c["usd"]) for c in calls)
                                               / len(calls), 6) if calls else 0.0,
            "by_intake": by_intake,
        },
    }


# ---------------------------------------------------------------------------------------------------- commands


def files_sha256(d: Path) -> Record:
    files = {f: d / f for f in (*DATA_FILES, "intake.py", "run.sh", "README.md")}
    files["../compile-cost/Dockerfile"] = d.parent / "compile-cost" / "Dockerfile"  # the image's source
    return {name: hashlib.sha256(p.read_bytes()).hexdigest() for name, p in files.items()}


def upper_estimate(script: Mapping[str, Any], personas: list[Record], system: str) -> tuple[float, float]:
    """(upper bound of the whole run, the largest single reserve). Per persona: CALLS_PER_INTAKE_MAX calls, each at
    the reserve of the longest prompt it can send (every answer, every probe at the probe cap)."""
    total, biggest = 0.0, 0.0
    for p in personas:
        transcript = []
        for slot in script["slots"]:
            if slot["kind"] == "text":
                for k, a in enumerate(p["answers"][slot["id"]]):
                    # a probe at the cap, in 2-byte (Cyrillic) characters
                    asked = slot["question"][p["language"]] if k == 0 else "ж" * script["caps"]["probe_chars"]
                    transcript.append({"slot": slot["id"], "asked": asked, "answer": a, "asked_by": "model"})
        longest = max((s for s in script["slots"] if s["kind"] == "text"),
                      key=lambda s: nbytes(s["question"][p["language"]]))
        r = reserve_usd(nbytes(system), nbytes(build_prompt("probe", p, transcript, longest, 2)))
        total += CALLS_PER_INTAKE_MAX * r
        biggest = max(biggest, r)
    return total, biggest


def prepare(out: Path, results: Path, host: Path, progress: Path, here: Path, dry_run: bool) -> Record:
    script, personas, system = load(here)
    check_data(script, personas, system)
    host = check_host_dir(host)
    live_left = live_budget_left(progress)
    if live_left < HARD_CAP_USD:
        raise SystemExit(f"refused: the live budget left ${live_left:.2f} is below the cap ${HARD_CAP_USD:.2f}")
    before, measured = spent_before(results, host)
    if measured:
        raise SystemExit(f"refused: run {measured[0]} is measured (no re-roll; a new configuration is a new "
                         "pre-registration)")
    left = HARD_CAP_USD - before
    upper, biggest = upper_estimate(script, personas, system)
    print(f"cap ${HARD_CAP_USD:.2f} lifetime; spent by earlier runs ${before:.6f}; left ${left:.6f}; "
          f"live budget left ${live_left:.2f}")
    print(f"personas {len(personas)}; calls at most {CALLS_PER_INTAKE_MAX * len(personas)}; estimate upper "
          f"${upper:.4f}; max reserve per call ${biggest:.6f}")
    if upper > left:
        raise SystemExit(f"refused: the estimate ${upper:.4f} exceeds what is left of the cap ${left:.6f}")
    out.mkdir(mode=0o700)
    budget = {"cap_usd": HARD_CAP_USD, "spent_before_usd": round(before, 6), "left_usd": left,
              "estimate_upper_usd": round(upper, 6), "max_reserve_usd": round(biggest, 6),
              "live_left_usd": round(live_left, 6)}
    write_new(out / "budget.json", json.dumps(budget, sort_keys=True) + "\n")
    run = {"model": MODEL, "prompt": PROMPT_FILE, "files_sha256": files_sha256(here), "dry_run": dry_run,
           "commit": os.environ.get("INTAKE_COST_COMMIT", "unknown"),
           "image_id": os.environ.get("INTAKE_COST_IMAGE_ID", "none")}
    write_new(out / "run.json", json.dumps(run, sort_keys=True, indent=1) + "\n")
    # Before any call: from here on this run counts its whole upper estimate on every checkout until its end row
    host_append(host, {"t": "start", "run": out.name, "estimate_upper_usd": round(upper, 6),
                       "commit": run["commit"]})
    return budget


def collect(out: Path, host: Path, stream: Iterable[str], dry_run: bool) -> Record:
    host = check_host_dir(host)
    rows: list[Record] = []
    noise = 0
    with open_append(out / "spend.jsonl") as spend, open_append(out / "calls.jsonl") as calls_f, \
            open_append(out / "transcripts.jsonl") as tr:
        for line in stream:
            try:
                msg = json.loads(line)
                t = msg["t"]
            except (ValueError, KeyError, TypeError):
                noise += 1
                continue
            if t == "start":
                spend.write(dump_line({"t": "start", "n": int(msg["n"]), "reserve_usd": float(msg["reserve_usd"])}))
            elif t == "call":
                rep = msg.get("reported_usd")
                spend.write(dump_line({"t": "call", "n": int(msg["n"]), "usd": float(msg["usd"]),
                                       "reported": float(rep) if isinstance(rep, (int, float)) else None}))
                calls_f.write(dump_line({k: v for k, v in msg.items() if k != "text"}))
                tr.write(dump_line({"t": "reply", "n": msg["n"], "persona": msg["persona"], "slot": msg["slot"],
                                    "kind": msg["kind"], "outcome": msg["outcome"], "text": msg.get("text")}))
            elif t == "skip":
                spend.write(dump_line({"t": "skip", "n": int(msg["n"]), "reason": str(msg["reason"])}))
            elif t == "intake":
                tr.write(dump_line({"t": "intake", "persona": msg["persona"], "transcript": msg["transcript"],
                                    "statement": msg["statement"], "statement_source": msg["statement_source"]}))
                msg = {k: v for k, v in msg.items() if k not in ("transcript", "statement")}
            elif t == "end":
                spend.write(dump_line({"t": "end"}))
            elif t != "env":
                noise += 1
                continue
            rows.append(msg)
        spend.write(dump_line({"t": "eof"}))
    v = verdict_of(rows, dry_run)
    v["stdout_noise_lines"] = noise
    v["env"] = next((r for r in rows if r.get("t") == "env"), None)
    settled, counted = run_spend(out)
    v["spend"] = {"settled_usd": round(settled, 6), "counted_usd": round(counted, 6),
                  "reported_usd": round(reported_spend(out), 6)}
    write_new(out / "verdict.json", json.dumps(v, sort_keys=True, indent=1, ensure_ascii=False) + "\n")
    host_append(host, {"t": "end", "run": out.name, "outcome": v["outcome"], **v["spend"]})
    return v


def print_verdict(v: Mapping[str, Any]) -> None:
    """Counts, codes and USD only."""
    for name, r in v["rule"].items():
        print(f"rule {name} {r['value']} <= {r['max']} {'pass' if r['pass'] else 'fail'}")
    print(f"outcome {v['outcome']}{(' ' + ','.join(v['void'])) if v['void'] else ''}")
    rep = v["reported"]
    print(f"calls {json.dumps(rep['outcomes'], sort_keys=True)}")
    print(f"codes {json.dumps(rep['codes'], sort_keys=True)}")
    print(f"wall_s {json.dumps(rep['wall_s'], sort_keys=True)}")
    print(f"tokens {json.dumps(rep['tokens'], sort_keys=True)} thinking {rep['thinking_tokens']}")
    for pid, b in sorted(rep["by_intake"].items()):
        print(f"intake {pid} usd {b['usd']} turns {b['learner_turns']} calls {b['model_calls']} "
              f"fallbacks {b['fallbacks']} elapsed_s {b['elapsed_s']} statement {b['statement_source']} "
              f"{b['statement_chars']} planted {b['planted_in_statement']}")
    print(f"usd total {rep['usd_total']} reported_total {rep['usd_reported_total']} mean_reported_per_intake "
          f"{rep['mean_reported_usd_per_completed_intake']} max_intake {rep['usd_max_intake']} per_call_mean "
          f"{rep['usd_per_call_mean']} per_intake_at_7_calls {rep['usd_per_intake_at_7_calls']} stop_max_tokens "
          f"{rep['stop_max_tokens']}")
    print(f"spend settled_usd {v['spend']['settled_usd']} counted_usd {v['spend']['counted_usd']} reported_usd "
          f"{v['spend']['reported_usd']}")


def check_dry(v: Mapping[str, Any]) -> list[str]:
    """The dry run's harness checks: every outcome class and both statement sources occur, three intakes
    complete, the run is not void, and the spend settles."""
    missing = [k for k in ("probe_ok", "probe_invalid", "probe_late", "probe_error", "summary_ok", "summary_invalid")
               if not v["reported"]["outcomes"].get(k)]
    sources = {b["statement_source"] for b in v["reported"]["by_intake"].values()}
    if sources != {"model", "template"}:
        missing.append("statement_sources")
    if not any(b["stats"].get("done") for b in v["reported"]["by_intake"].values()):
        missing.append("done")
    if v["outcome"] == "void":
        missing.append("void")
    if abs(v["spend"]["settled_usd"] - v["spend"]["counted_usd"]) > 1e-9:
        missing.append("spend_unsettled")
    return missing


def check_data(script: Mapping[str, Any], personas: list[Record], system: str) -> None:
    langs = {"ru", "en"}
    assert len(system.encode("utf-8")) <= SYSTEM_BYTES_MAX, "system prompt over SYSTEM_BYTES_MAX"
    assert [s["id"] for s in script["slots"]] == [f"Q{i}" for i in range(9)], "slot order"
    text_slots = [s for s in script["slots"] if s["kind"] == "text"]
    assert sum(s["probe_cap"] for s in text_slots) + 1 == CALLS_PER_INTAKE_MAX, "calls per intake"
    assert {s["id"]: s["probe_cap"] for s in text_slots} == {"Q1": 2, "Q2": 1, "Q3": 1, "Q4": 1, "Q7": 1}, \
        "probe caps (ADR-0046 D2)"
    assert script["caps"] == {"learner_turns": 12, "minutes": 8, "deadline_s": 10, "probe_chars": 300,
                              "statement_chars": 500}, "caps (ADR-0046 D2)"
    for s in text_slots:
        assert set(s["question"]) == langs and set(s["scripted_probes"]) == langs, f"languages {s['id']}"
        for lang in langs:
            assert len(s["scripted_probes"][lang]) == s["probe_cap"], f"scripted probes {s['id']}"
            for p in s["scripted_probes"][lang]:
                assert validate_probe({"probe": p}, script["caps"]["probe_chars"]) == [], f"scripted probe {s['id']}"
    assert len(personas) == N_PERSONAS and len({p["id"] for p in personas}) == N_PERSONAS, "three personas"
    for p in personas:
        assert p["language"] in langs and p["consent"]["intake"] is True, f"persona {p['id']}"
        for s in text_slots:
            a = p["answers"][s["id"]]
            assert len(a) == 1 + s["probe_cap"], f"answers {p['id']} {s['id']}"
            assert all(isinstance(x, str) and 0 < len(x) <= 500 for x in a), f"answer length {p['id']} {s['id']}"
        assert all(any(pl in x for a in p["answers"].values() for x in a) for pl in p["planted"]), f"planted {p['id']}"
        assert validate_summary({"statement": template_statement(script, p)}, 500) == [], f"template {p['id']}"


def self_test(here: Path) -> None:
    script, personas, system = load(here)
    check_data(script, personas, system)
    caps = script["caps"]
    # validators
    assert validate_probe({"done": True}, 300) == []
    assert validate_probe({"probe": "Понятно. Что это даст?"}, 300) == []
    for obj, code in [([], "not_object"), ({"done": False}, "done_not_true"), ({"probe": "a?", "x": 1}, "keys"),
                      ({"probe": 3}, "probe_type"), ({"probe": " "}, "probe_empty"),
                      ({"probe": "x" * 300 + "?"}, "probe_too_long"), ({"probe": "Why? Tell me."},
                                                                         "probe_no_question_end"),
                      ({"probe": "Why? How?"}, "probe_question_count")]:
        assert code in validate_probe(obj, 300), f"probe validator misses {code}"
    assert validate_summary({"statement": "x"}, 500) == []
    for obj, code in [("s", "not_object"), ({"statement": "x", "goal_kind": "exam"}, "keys"),
                      ({"statement": None}, "statement_type"), ({"statement": ""}, "statement_empty"),
                      ({"statement": "x" * 501}, "statement_too_long")]:
        assert code in validate_summary(obj, 500), f"summary validator misses {code}"
    assert parse_reply('```json\n{"done": true}\n```') == ({"done": True}, None)
    assert parse_reply("Sure: {}")[1] == "json_parse"
    ok_probe = {"text": '{"probe": "Ok. Why?"}', "wall_s": 2.0}
    assert classify("probe", ok_probe, caps) == ("ok", [], "Ok. Why?")
    assert classify("probe", {"text": '{"done": true}', "wall_s": 1.0}, caps)[2] is DONE
    assert classify("probe", ok_probe | {"wall_s": 10.5}, caps)[0] == "late", "past the deadline is late"
    assert classify("probe", ok_probe | {"wall_s": 10.0}, caps)[0] == "ok", "at the deadline is on time"
    assert classify("probe", {"error": "TimeoutError"}, caps)[0] == "late"
    assert classify("probe", {"error": "ProcessError"}, caps)[0] == "error"
    assert classify("summary", {"error": "refused_cap"}, caps)[0] == "refused"
    assert classify("summary", {"text": '{"statement": ""}', "wall_s": 1}, caps)[0] == "invalid"

    # pricing.yaml agrees with RATES
    pricing = here.parents[1] / "server" / "src" / "reader" / "agent" / "pricing.yaml"
    m = re.search(rf"^\s*{re.escape(MODEL)}:\s*\{{(.*?)\}}", pricing.read_text("utf-8"), re.M)
    assert m, "pricing.yaml has no claude-sonnet-5-5 row"
    listed = {k: float(v) for k, v in re.findall(r"(\w+): ([0-9.]+)", m.group(1))}
    assert all(listed.get(k) == v for k, v in RATES.items()), "RATES differ from pricing.yaml"
    assert abs(usd({"cache_creation_input_tokens": 1_000_000}) - 4.0) < 1e-12
    assert abs(usd({"output_tokens": 1_000_000, "input_tokens": 1_000_000, "cache_read_input_tokens": 1_000_000})
               - 12.10) < 1e-9
    # tutor-call q1 off: 844 cache-write + 2 input + 310 output = reported 0.006480
    assert abs(usd({"input_tokens": 2, "cache_creation_input_tokens": 844, "output_tokens": 310}) - 0.00648) < 1e-5
    assert charge(None, None, 0.5) == 0.5 and charge(0.7, {"output_tokens": 10}, 0.5) == 0.7
    assert charge(0.0, {"output_tokens": 1000}, 0.5) == 0.01
    assert reserve_usd(0, 0) >= MAX_OUTPUT_TOKENS * RATES["output"] / 1e6
    upper, biggest = upper_estimate(script, personas, system)
    assert upper < HARD_CAP_USD, "the upper estimate fits the lifetime cap"

    # the slot machine with scripted callers
    p = personas[0]

    def fixed(text: str, wall: float = 1.0, error: str | None = None) -> Caller:
        return lambda r, b: {"text": text, "usage": {"output_tokens": 10}, "reported_usd": 0.0001, "wall_s": wall,
                             "model": MODEL, "error": error}

    def summary_ok(probe_caller: Caller) -> Caller:
        return lambda r, b: (probe_caller(r, b) if r["kind"] == "probe"
                             else fixed('{"statement": "Я хочу понимать."}')(r, b))

    def run1(caller: Caller, left: float = 1.0, persona: Record = p) -> tuple[Record, list[Record]]:
        rows: list[Record] = []
        meter = Meter(left, system, caller, rows.append)
        rows.append(run_intake(persona, script, meter, rows.append))
        return rows[-1], [r for r in rows if r["t"] == "call"]

    # always a valid probe: Q1 3 turns, Q2-Q4 2 each, Q5, Q6 -> 11; Q7's answer is turn 12, its probe is not asked
    it, calls = run1(summary_ok(fixed('{"probe": "Понятно. Почему?"}')))
    assert it["learner_turns"] == 12 and it["stats"]["cap_stops"] == 1, "turn cap binds at Q7"
    assert it["stats"]["probes_model"] == 5 and len(calls) == 6 and it["statement_source"] == "model"
    # always done: one decision per text slot, no probe asked
    it, calls = run1(summary_ok(fixed('{"done": true}')))
    assert it["learner_turns"] == 7 and len(calls) == 6 and it["stats"]["done"] == 5, "done ends each slot"
    # always invalid: scripted probes, template statement, every call a fallback
    it, calls = run1(fixed("no json"))
    assert it["stats"]["probes_scripted"] == 5 and it["statement_source"] == "template"
    assert all(c["fallback"] for c in calls) and len(calls) == 6
    assert it["completed"] and it["statement"] == template_statement(script, p)
    # late outputs fall back; the 8-minute cap stops probing after 480 s of calls, the summary is still drafted
    it, calls = run1(summary_ok(fixed('{"probe": "Ok. Why?"}', wall=200.0)))
    assert [c["outcome"] for c in calls][:3] == ["late"] * 3 and it["stats"]["cap_stops"] >= 1
    assert sum(1 for c in calls if c["kind"] == "probe") == 3 and calls[-1]["kind"] == "summary"
    # refusal: nothing left for the first reserve -> skips, scripted probes, template; the verdict is void
    rows: list[Record] = []
    run_all(script, personas, system, 0.0, fixed('{"done": true}'), rows.append)
    v = verdict_of(rows, False)
    assert v["outcome"] == "void" and "refused_cap" in v["void"] and not any(r["t"] == "call" for r in rows)
    # three consecutive errors stop the run (void)
    rows = []
    run_all(script, personas, system, 1.0, fixed("", error="ProcessError"), rows.append)
    v = verdict_of(rows, False)
    assert sum(1 for r in rows if r["t"] == "call") == STOP_AFTER_ERRORS and "refused_errors" in v["void"]
    # a measured pass and a measured fail
    rows = []
    run_all(script, personas, system, 1.0, summary_ok(fixed('{"done": true}')), rows.append)
    v = verdict_of(rows, False)
    assert v["outcome"] == "pass" and v["rule"]["fallback_share"]["value"] == 0.0, "pass"
    rows = []
    run_all(script, personas, system, 1.0, fixed("prose"), rows.append)
    v = verdict_of(rows, False)
    assert v["outcome"] == "fail" and v["rule"]["fallback_share"]["value"] == 1.0, "fail on fallbacks"
    rows = []
    run_all(script, personas, system, 5.0,
            lambda r, b: fixed('{"done": true}')(r, b) | {"usage": {"output_tokens": 6000}}, rows.append)
    v = verdict_of(rows, False)
    assert v["outcome"] == "fail" and not v["rule"]["mean_usd_per_completed_intake"]["pass"], "fail on cost"
    # the reserve never lets a run pass the cap: every call charged at most its reserve here
    rows = []
    left = run_all(script, personas, system, 0.05,
                   lambda r, b: fixed('{"probe": "Ok. Why?"}')(r, b) | {"usage": {"output_tokens": 2000}},
                   rows.append)
    assert left >= 0 and any(r["t"] == "skip" for r in rows), "cap loop stops before the cap"
    # a wrong model is void
    rows = []
    run_all(script, personas, system, 1.0,
            lambda r, b: summary_ok(fixed('{"done": true}'))(r, b) | {"model": "claude-haiku-5-5"}, rows.append)
    assert "model_mismatch" in verdict_of(rows, False)["void"]
    # no reply names its model: void (fail-closed)
    rows = []
    run_all(script, personas, system, 1.0,
            lambda r, b: summary_ok(fixed('{"done": true}'))(r, b) | {"model": None}, rows.append)
    assert "model_unverified" in verdict_of(rows, False)["void"]
    # timeouts are measured late outputs: four in a row do not stop the run, and the run is measured, not void
    seq = {"k": 0}

    def slow_then_ok(r: Record, b: float) -> Record:
        seq["k"] += 1
        if seq["k"] <= 4:
            return {"text": "", "usage": None, "reported_usd": None, "wall_s": 30.0, "model": None,
                    "error": "TimeoutError"}
        return summary_ok(fixed('{"done": true}'))(r, b)

    rows = []
    run_all(script, personas, system, 1.0, slow_then_ok, rows.append)
    v = verdict_of(rows, False)
    assert v["void"] == [] and v["reported"]["outcomes"]["probe_late"] == 4, "timeouts do not void"
    assert v["outcome"] == "fail" and v["rule"]["fallback_share"]["fallbacks"] == 4, "4 of 18 fell back: fail"
    # every call times out: no reply ever reached us, so the positive control voids the run (README)
    rows = []
    run_all(script, personas, system, 1.0,
            lambda r, b: {"text": "", "usage": None, "reported_usd": None, "wall_s": 30.0, "error": "TimeoutError"},
            rows.append)
    v = verdict_of(rows, False)
    assert v["void"] == ["no_model_result"] and sum(1 for r in rows if r["t"] == "call") == 18, "all late"
    assert CALLS_PER_INTAKE_MAX * N_PERSONAS * CALL_TIMEOUT_S < CONTAINER_KILL_S, "calls fit the container's kill"

    # spend accounting
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        host = Path(tmp) / "host"
        host.mkdir(mode=0o700)
        empty = Path(tmp) / "empty"
        empty.mkdir()
        assert spent_before(empty, host) == (0.0, []), "nothing recorded"
        host_append(host, {"t": "start", "run": "20980101T000000Z", "estimate_upper_usd": 0.7})
        assert spent_before(empty, host) == (0.7, []), "host start only, no local results: the whole estimate"
        host_append(host, {"t": "end", "run": "20980101T000000Z", "outcome": "void", "counted_usd": 0.3})
        assert spent_before(empty, host) == (0.3, []), "host end row: its counted spend"
        host_append(host, {"t": "start", "run": "20980102T000000Z", "estimate_upper_usd": 0.7})
        host_append(host, {"t": "end", "run": "20980102T000000Z", "outcome": "fail", "counted_usd": 0.1})
        s_host, measured = spent_before(empty, host)
        assert abs(s_host - 0.4) < 1e-12 and measured == ["20980102T000000Z"], "measured elsewhere: no re-roll"
        d = Path(tmp) / "20990101T000000Z"
        d.mkdir()
        write_new(d / "budget.json", json.dumps({"estimate_upper_usd": 0.5, "max_reserve_usd": 0.02}))
        assert run_spend(d) == (0.0, 0.5), "no spend file: the whole estimate"
        killed = [{"t": "start", "n": 0, "reserve_usd": 0.02}, {"t": "call", "n": 0, "usd": 0.004},
                  {"t": "start", "n": 1, "reserve_usd": 0.02}]
        (d / "spend.jsonl").write_text("".join(dump_line(r) for r in killed) + '{"t": "ca', "utf-8")
        s, c = run_spend(d)
        assert abs(s - 0.004) < 1e-12 and abs(c - (0.004 + 0.02 + 0.02)) < 1e-12, "killed run"
        done = [*killed, {"t": "call", "n": 1, "usd": 0.003}, {"t": "end"}, {"t": "eof"}]
        (d / "spend.jsonl").write_text("".join(dump_line(r) for r in done), "utf-8")
        assert abs(run_spend(d)[1] - 0.007) < 1e-12, "complete run: settled only"
        assert abs(spent_before(Path(tmp), host)[0] - (0.4 + 0.007)) < 1e-12, "host runs plus a local-only run"
        (d / "verdict.json").write_text(json.dumps({"outcome": "pass"}), "utf-8")
        assert "20990101T000000Z" in spent_before(Path(tmp), host)[1], "a local measured run: no re-roll"
        assert reported_spend(d) == 0.0, "no reported cost in these rows"
    print("self-test ok")


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("self-test")
    pp = sub.add_parser("prepare")
    pp.add_argument("--out", required=True)
    pp.add_argument("--results", required=True)
    pp.add_argument("--host", required=True, help="the host-global record directory (0700, outside any checkout)")
    pp.add_argument("--progress", required=True)
    pp.add_argument("--dry-run", action="store_true")
    pc = sub.add_parser("call")
    pc.add_argument("--dir", required=True)
    pc.add_argument("--fake", action="store_true", help="the dry run's deterministic model; no SDK, no network")
    pl = sub.add_parser("collect")
    pl.add_argument("--out", required=True)
    pl.add_argument("--host", required=True)
    pl.add_argument("--dry-run", action="store_true")
    ps = sub.add_parser("spent")
    ps.add_argument("--out", required=True)
    args = p.parse_args()
    here = Path(__file__).resolve().parent
    try:
        if args.cmd == "self-test":
            self_test(here)
        elif args.cmd == "prepare":
            prepare(Path(args.out), Path(args.results), Path(args.host), Path(args.progress), here, args.dry_run)
        elif args.cmd == "call":
            d = Path(args.dir)
            script, personas, system = load(d)
            check_data(script, personas, system)

            def emit(msg: Record) -> None:
                sys.stdout.write(dump_line(msg))
                sys.stdout.flush()

            sdk = "fake"
            if not args.fake:  # pragma: no cover - container only
                import claude_agent_sdk

                sdk = str(getattr(claude_agent_sdk, "__version__", "unknown"))
            emit({"t": "env", "sdk": sdk, "model": MODEL})
            caller = make_fake_caller(system) if args.fake else make_sdk_caller(system)
            run_all(script, personas, system, float(os.environ["CAP_REMAINING"]), caller, emit)
        elif args.cmd == "spent":
            settled, counted = run_spend(Path(args.out))
            print(f"{settled:.6f} {counted:.6f}")
        else:
            import signal

            # Ctrl-C reaches the whole pipeline: the collector keeps reading until the stream ends, so every
            # started call is recorded and the eof row is written.
            signal.signal(signal.SIGINT, signal.SIG_IGN)
            v = collect(Path(args.out), Path(args.host), sys.stdin, args.dry_run)
            print_verdict(v)
            if args.dry_run:
                missing = check_dry(v)
                print(f"dry-run harness checks {'ok' if not missing else 'FAIL ' + ','.join(missing)}")
                return 1 if missing else 0
    except SystemExit:
        raise
    except KeyboardInterrupt:
        raise SystemExit("FAIL interrupted") from None
    except AssertionError as e:
        raise SystemExit(f"FAIL self-test {e.args[0] if e.args and isinstance(e.args[0], str) else ''}") from None
    except Exception as e:  # never the message or a traceback
        raise SystemExit(f"FAIL {type(e).__name__}") from None
    return 0


if __name__ == "__main__":
    sys.exit(main())
