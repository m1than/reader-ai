"""Spike lesson-dataset, labelling pass: one Claude Haiku 5.5 call per thinking moment of the private dataset.

Run by spikes/lesson-dataset/label.sh (README "Labelling pass"). Subcommands:

  self-test        the validator, the cost math, the cap loop and the spend accounting on synthetic cases; no network
  prepare  --dataset D --work W --cap USD --progress P
                   host: reads D/moments.jsonl, D/items.jsonl, D/claims.jsonl; checks the cap; writes
                   W/requests.jsonl and W/budget.json; prints counts and the estimate
  call [--fake]    container (real) or host (--fake, the dry run): requests on stdin, protocol lines on stdout
                   (start, call, skip, end); real calls go through the Agent SDK as spikes/tutor-call/call.py
  collect  --dataset D --work W
                   host: protocol lines on stdin -> W/responses.jsonl, W/spend.jsonl; validates; writes
                   D/labels.jsonl and D/labels-manifest.json (into W when no label is valid); prints counts and spend
  spent  --work W  host: one run's settled and counted USD (work_spend); numbers only

Privacy (README "Privacy rules"): every file this script writes is created 0600 with O_EXCL in a directory that is
owned by this user, mode 0700 and outside any git checkout. stdout carries counts, rule codes, USD amounts and the
dataset directory's basename (a timestamp) only: never text, ids or a model reply. An exception prints its class
name only. The token never reaches this script: label.sh pipes it into the container's shell, which exports it for
the CLI.

Cost (README "Labelling pass"): each request carries a reserve, its upper-bound cost (every input token at the
1-hour cache-write rate, the whole output cap at the output rate). `prepare` refuses when the cap exceeds HARD_CAP_USD
or the live budget left, or the sum of the reserves exceeds what is left of the cap after every earlier labelling
run under the same base directory (work_spend). During the run a call starts only when what is left covers its
reserve; it is charged max(SDK-reported cost, cost recomputed from its usage), and at least its reserve when it
failed or neither cost is known. A call that started but never settled counts at its reserve.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any, Final

Record = dict[str, Any]

PROMPT_VERSION: Final = "label-v1"
MODEL: Final = "claude-haiku-5-5"
HARD_CAP_USD: Final = 0.10  # the owner's approval was for about $0.03 (docs/decisions/2026-12-04-owner-confirm.md, 3)
# server/src/reader/agent/pricing.yaml, claude-haiku-5-5, USD per million tokens (self-test compares the file)
RATES: Final = {"input": 0.10, "output": 0.50, "cache_write_1h": 0.20, "cache_read": 0.01}
RATES_ABOVE_100K: Final = {"input": 0.50, "output": 2.50, "cache_write_1h": 1.00, "cache_read": 0.05}
TOKENS_PER_CHAR: Final = 0.40  # book-derived text, spikes/retrieval-ablation stage 1 (0.38-0.40); used for all input
CLI_OVERHEAD_TOKENS: Final = 410  # beside a custom system prompt, spikes/tutor-call
MAX_OUTPUT_TOKENS: Final = 1200  # CLAUDE_CODE_MAX_OUTPUT_TOKENS: thinking counts inside it
CALL_TIMEOUT_S: Final = 180
STOP_AFTER_ERRORS: Final = 3  # consecutive failed calls end the run (a bad token must not burn reserves)
# Input caps (characters); a cut is counted, never silent
TEXT_MAX: Final = 8000
META_MAX: Final = 4000
CLAIMS_MAX: Final = 4000
ITEM_PROMPT_MAX: Final = 1000
# Output limits the validator enforces
SPEC_MAX: Final = 600
KEY_MAX: Final = 300
DIAGRAM_KINDS: Final = ("flow", "sequence", "state_machine", "comparison_table", "tree", "timeline",
                        "data_structure", "chart", "none")
CONFIDENCE: Final = ("low", "medium", "high")
KEY_ROLES: Final = frozenset({"pretest", "open", "check"})  # items that may get a key; recall cards have one
# The cell metadata fields a labeller needs; citations, provenance, routes and verification are left out
META_KEEP: Final = ("questions", "options", "rejected_because", "claims", "front", "back", "finding", "correction",
                    "asserts", "items", "as_of")

RUBRIC: Final = """\
You label one moment of an interactive lesson for a dataset. Reply with one JSON object and nothing else: no prose,
no code fence.

Input: a JSON object with
- moment: kind, moment_type, text (the cell's markdown or code) and meta (the cell's structured fields);
- items: the questions in this moment that need an answer key, each {item, role, prompt}; may be empty;
- lesson_claims: checked statements from the same lesson, for answer keys only; may be empty.

Output, exactly these keys:
{"diagram": {"wanted": <true|false>, "kind": "<kind>", "spec": <string or null>, "confidence": "low|medium|high"},
 "keys": [{"item": "<item from the input>", "derivable": <true|false>, "key": <string or null>}]}

diagram.wanted: true only if a diagram drawn next to this moment would help a learner think it through better than
the text alone: a structure, a process, a comparison, a change over time, or quantities. Decoration, a restatement of
one sentence, or a short list that is already clear: false.
diagram.kind: exactly one of
  flow             steps of a process, with decisions
  sequence         messages between parties over time
  state_machine    states and the transitions between them
  comparison_table options compared on shared criteria
  tree             a hierarchy or a decomposition
  timeline         events in time order
  data_structure   the layout of a record, block, message or memory
  chart            one quantity plotted against another
  none             no diagram
wanted false requires kind "none"; wanted true requires another kind.
diagram.spec: when wanted, a plan an Excalidraw drawing can follow, at most 600 characters: the nodes (or columns)
with their labels, then the edges (or rows), for example: nodes: A "Request", B "Check"; edges: A->B "sends".
Write the labels in the language of the moment text. When not wanted: null.
diagram.confidence: how sure you are of wanted and kind.

keys: exactly one entry per input item, with the same item value, and no other entries. derivable is true only if
the moment text, its meta or lesson_claims state the answer; then key is the short correct answer, at most 300
characters, in the language of the item. A self-assessment question ("Can you explain ...?", "Have you ...?") or an
open research question has no correct answer: derivable false, key null. Never guess and never use knowledge from
outside the input.
"""


# ------------------------------------------------------------------------------------------------------ helpers


def sha256_text(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def read_jsonl(path: Path) -> list[Record]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def dump_line(r: Mapping[str, Any]) -> str:
    return json.dumps(r, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n"


def write_private(path: Path, data: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)


def open_private_append(path: Path) -> Any:
    """A new 0600 file (O_EXCL), line-buffered, for rows that must survive a killed run."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_APPEND, 0o600)
    return os.fdopen(fd, "w", encoding="utf-8", buffering=1)


def check_private_dir(d: Path) -> Path:
    """D exists, is a directory owned by this user with mode 0700, and is inside no git checkout."""
    real = d.resolve(strict=True)
    if any((p / ".git").exists() for p in (real, *real.parents)):
        raise SystemExit("refused: the directory is inside a git checkout")
    st = real.stat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) != 0o700:
        raise SystemExit("refused: the directory must be owned by this user with mode 0700")
    return real


def cut(s: str, limit: int) -> tuple[str, bool]:
    return (s, False) if len(s) <= limit else (s[:limit], True)


# --------------------------------------------------------------------------------------------------- cost math


def usd(usage: Mapping[str, Any]) -> float:
    """The cost of one call recomputed from its usage. Cache creation is priced at the 1-hour write rate (the CLI's
    measured behaviour, an upper bound for the 5-minute rate); prompts over 100,000 tokens at the higher tier."""
    i = int(usage.get("input_tokens") or 0)
    cw = int(usage.get("cache_creation_input_tokens") or 0)
    cr = int(usage.get("cache_read_input_tokens") or 0)
    o = int(usage.get("output_tokens") or 0)
    r = RATES_ABOVE_100K if i + cw + cr > 100_000 else RATES
    return (i * r["input"] + cw * r["cache_write_1h"] + cr * r["cache_read"] + o * r["output"]) / 1e6


def reserve_usd(prompt_chars: int) -> float:
    """Upper bound of one call: every input token at the 1-hour cache-write rate, the whole output cap."""
    tokens_in = (prompt_chars + len(RUBRIC)) * TOKENS_PER_CHAR + CLI_OVERHEAD_TOKENS
    r = RATES_ABOVE_100K if tokens_in > 100_000 else RATES
    return (tokens_in * r["cache_write_1h"] + MAX_OUTPUT_TOKENS * r["output"]) / 1e6


def charge(reported: Any, usage: Mapping[str, Any] | None, reserve: float) -> float:
    """What a call counts against the cap: max(SDK-reported, recomputed); its reserve when neither is known."""
    known = [float(reported)] if isinstance(reported, (int, float)) and not isinstance(reported, bool) else []
    if usage:
        known.append(usd(usage))
    return max(known) if known else reserve


def live_budget_left(progress: Path) -> float:
    """budget.live_runs_usd - budget.spent_usd in docs/progress.yaml (the pattern of spikes/mcp-judge/run.sh)."""
    text = progress.read_text("utf-8")
    m_budget = re.search(r"^  live_runs_usd: ([0-9.]+)", text, re.M)
    m_spent = re.search(r"^  spent_usd: ([0-9.]+)", text, re.M)
    if not m_budget or not m_spent:
        raise SystemExit("refused: budget.live_runs_usd or budget.spent_usd not found in docs/progress.yaml")
    return float(m_budget.group(1)) - float(m_spent.group(1))


def work_spend(work: Path) -> tuple[float, float]:
    """(settled, counted) for one labelling run. `settled` sums the charged calls. `counted` is what the cap counts:
    the settled calls, plus the reserve of every call that started but never settled, plus, when the collector did
    not see the end of the stream (no `eof` row: killed, crashed), the reserve of every request neither settled
    nor skipped. Unparsable lines (a torn last write) are ignored; the missing `eof` then counts conservatively."""
    reqs = read_jsonl(work / "requests.jsonl") if (work / "requests.jsonl").exists() else []
    settled: dict[int, float] = {}
    started: set[int] = set()
    skipped: set[int] = set()
    complete = False
    if (work / "spend.jsonl").exists():
        for line in (work / "spend.jsonl").read_text("utf-8").splitlines():
            try:
                row = json.loads(line)
                t = row["t"]
                if t == "call":
                    settled[int(row["i"])] = float(row["usd"])
                elif t == "start":
                    started.add(int(row["i"]))
                elif t == "skip":
                    skipped.add(int(row["i"]))
                elif t == "eof":
                    complete = True
            except (ValueError, KeyError, TypeError):
                continue
    counted = sum(settled.values())
    for r in reqs:
        i = int(r["i"])
        if i not in settled and (i in started or not (complete or i in skipped)):
            counted += float(r["reserve_usd"])
    return sum(settled.values()), counted


def spent_before(base: Path) -> float:
    """What every earlier labelling run under the base directory counts against the cap (work_spend)."""
    return sum(work_spend(w)[1] for w in sorted(base.glob("lessons-*/labels-work-*")) if w.is_dir())


# ---------------------------------------------------------------------------------------------------- requests


def meta_of(reader: Mapping[str, Any]) -> Record:
    meta: Record = {k: reader[k] for k in META_KEEP if k in reader}
    if "claims" in meta:
        meta["claims"] = [{"id": c.get("id"), "text": c.get("text")} for c in meta["claims"] or []]
    if "questions" in meta:
        meta["questions"] = [{"id": q.get("id"), "text": q.get("text")} for q in meta["questions"] or []]
    return meta


def build_requests(moments: list[Record], items: list[Record], claims: list[Record]) -> tuple[list[Record], Counter[str]]:
    """One request per moment, in dataset order. The prompt is the JSON the rubric describes."""
    stats: Counter[str] = Counter()
    by_moment: dict[str, list[Record]] = {}
    for it in items:
        if it.get("role") in KEY_ROLES and it.get("answer_status") == "missing":
            by_moment.setdefault(it["moment_id"], []).append(it)
    claims_by_lesson: dict[str, list[str]] = {}
    for c in claims:
        claims_by_lesson.setdefault(c["lesson_id"], []).append(str(c.get("text") or ""))
    out: list[Record] = []
    for index, m in enumerate(moments):
        text, t_cut = cut(str(m["content"]["text"]), TEXT_MAX)
        meta = meta_of(m.get("reader") or {})
        meta_json = json.dumps(meta, ensure_ascii=False, sort_keys=True)
        m_cut = len(meta_json) > META_MAX
        its = by_moment.get(m["moment_id"], [])
        # item_id = <moment_id>#<question id>; the question id may itself contain '#'
        suffixes = [str(i["item_id"])[len(m["moment_id"]) + 1:] for i in its]
        item_prompts = [cut(str(i["prompt"]), ITEM_PROMPT_MAX) for i in its]
        lesson_claims: list[str] = []
        c_cut = False
        if its:
            used = 0
            for ct in claims_by_lesson.get(m["lesson_id"], []):
                if used + len(ct) > CLAIMS_MAX:
                    c_cut = True
                    break
                lesson_claims.append(ct)
                used += len(ct)
        prompt = json.dumps({
            # meta as an object (no escaping); a meta too long is sent as its cut JSON text
            "moment": {"kind": m["kind"], "moment_type": m["moment_type"], "text": text,
                       "meta": meta_json[:META_MAX] if m_cut else meta},
            "items": [{"item": s, "role": i["role"], "prompt": p}
                      for s, i, (p, _) in zip(suffixes, its, item_prompts, strict=True)],
            "lesson_claims": lesson_claims,
        }, ensure_ascii=False, sort_keys=True)
        stats["text_cut"] += t_cut
        stats["meta_cut"] += m_cut
        stats["item_prompt_cut"] += sum(c for _, c in item_prompts)
        stats["claims_cut"] += c_cut
        stats["items_to_key"] += len(its)
        stats["prompt_chars"] += len(prompt)
        out.append({"i": index, "moment_id": m["moment_id"], "items": suffixes, "prompt": prompt,
                    "reserve_usd": reserve_usd(len(prompt))})
    return out, stats


# --------------------------------------------------------------------------------------------------- validator


def parse_reply(text: str) -> tuple[Any, str | None]:
    """The model's reply as JSON; a single surrounding code fence is tolerated."""
    s = text.strip()
    if s.startswith("```"):
        s = s.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        return json.loads(s), None
    except ValueError:
        return None, "json_parse"


def validate(obj: Any, items: list[str]) -> list[str]:
    """Rule codes the reply breaks (empty when valid). `items` are the item suffixes the request asked about."""
    if not isinstance(obj, dict):
        return ["not_object"]
    errs: list[str] = []
    if set(obj) != {"diagram", "keys"}:
        errs.append("top_keys")
    d = obj.get("diagram")
    if not isinstance(d, dict) or set(d) != {"wanted", "kind", "spec", "confidence"}:
        errs.append("diagram_shape")
    else:
        wanted, kind, spec = d["wanted"], d["kind"], d["spec"]
        if not isinstance(wanted, bool):
            errs.append("wanted_type")
        if kind not in DIAGRAM_KINDS:
            errs.append("kind_closed")
        elif isinstance(wanted, bool) and wanted == (kind == "none"):
            errs.append("wanted_kind_mismatch")
        if wanted is True and not (isinstance(spec, str) and spec.strip()):
            errs.append("spec_required")
        if wanted is False and spec is not None:
            errs.append("spec_null_required")
        if isinstance(spec, str) and len(spec) > SPEC_MAX:
            errs.append("spec_too_long")
        if d["confidence"] not in CONFIDENCE:
            errs.append("confidence_closed")
    keys = obj.get("keys")
    if not isinstance(keys, list):
        return [*errs, "keys_not_list"]
    seen: list[str] = []
    for k in keys:
        if not isinstance(k, dict) or set(k) != {"item", "derivable", "key"}:
            errs.append("key_shape")
            continue
        if k["item"] not in items:
            errs.append("key_item_unknown")
        elif k["item"] in seen:
            errs.append("key_item_duplicate")
        else:
            seen.append(k["item"])
        if not isinstance(k["derivable"], bool):
            errs.append("derivable_type")
        elif k["derivable"] and not (isinstance(k["key"], str) and k["key"].strip()):
            errs.append("key_required")
        elif not k["derivable"] and k["key"] is not None:
            errs.append("key_null_required")
        if isinstance(k["key"], str) and len(k["key"]) > KEY_MAX:
            errs.append("key_too_long")
    if set(seen) != set(items):
        errs.append("key_item_missing")
    return sorted(set(errs))


# ----------------------------------------------------------------------------------------------------- the run


Caller = Callable[[Record, float], Record]


def run_calls(requests: Iterable[Record], left: float, caller: Caller, emit: Callable[[Record], None]) -> float:
    """Sequential calls under the cap. A call starts only when `left` covers its reserve; after a skip every
    later request is skipped too. A `start` row is emitted (and must be written by the collector) before each call,
    so a call that never settles still counts at its reserve. A failed call is charged at least its reserve.
    Returns what is left."""
    errors = 0
    stopped: str | None = None
    for req in requests:
        reserve = float(req["reserve_usd"])
        if stopped is None and left < reserve:
            stopped = "cap"
        if stopped is not None:
            emit({"t": "skip", "i": req["i"], "reason": stopped})
            continue
        emit({"t": "start", "i": req["i"], "reserve_usd": reserve})
        row = caller(req, min(left, 2 * reserve))
        row["usd"] = charge(row.get("reported_usd"), row.get("usage"), reserve)
        if row.get("error"):
            row["usd"] = max(row["usd"], reserve)
        left -= row["usd"]
        emit({"t": "call", "i": req["i"], **row})
        errors = errors + 1 if row.get("error") else 0
        if errors >= STOP_AFTER_ERRORS:
            stopped = "errors"
    emit({"t": "end", "left_usd": left})
    return left


def sdk_caller(req: Record, budget: float) -> Record:  # pragma: no cover - runs only in the container
    import asyncio

    from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, ResultMessage, TextBlock, query

    env = {"CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "DISABLE_TELEMETRY": "1",
           "CLAUDE_CODE_MAX_OUTPUT_TOKENS": str(MAX_OUTPUT_TOKENS), "MAX_THINKING_TOKENS": "0",
           # SRV-AGENT FR-AGENT-13 (a): without it the CLI omits `thinking: disabled` for 5.5 models
           "CLAUDE_CODE_MODEL_CAPABILITIES": f"{MODEL}*=-rejects_disabled_thinking"}
    opts = ClaudeAgentOptions(system_prompt=RUBRIC, tools=[], allowed_tools=[], setting_sources=[], max_turns=1,
                              model=MODEL, max_budget_usd=budget, env=env)

    # Filled while the stream runs, so an error raised after the ResultMessage (the SDK raises on an is_error
    # result, error_max_budget_usd included) keeps the reported cost and usage.
    seen: Record = {"text": "", "result": None}

    async def one() -> None:
        async for msg in query(prompt=req["prompt"], options=opts):
            if isinstance(msg, AssistantMessage):
                seen["text"] += "".join(b.text for b in msg.content if isinstance(b, TextBlock))
            elif isinstance(msg, ResultMessage):
                seen["result"] = msg

    error: str | None = None
    try:
        asyncio.run(asyncio.wait_for(one(), CALL_TIMEOUT_S))
    except Exception as e:  # never the message: it may quote the prompt
        error = type(e).__name__
    result = seen["result"]
    if error is None and result is None:
        error = "no_result"
    if error is None and getattr(result, "is_error", False):
        error = f"result_{getattr(result, 'subtype', None)}"
    return {"text": seen["text"] if error is None else "",
            "usage": (getattr(result, "usage", None) or {}) if result is not None else None,
            "reported_usd": getattr(result, "total_cost_usd", None), "subtype": getattr(result, "subtype", None),
            "error": error}


def fake_caller(req: Record, budget: float) -> Record:
    """The dry run's model: deterministic replies, one of them broken on purpose for each failure class."""
    n = int(req["i"])
    keys = [{"item": s, "derivable": False, "key": None} for s in req["items"]]
    if n % 7 == 3:
        text = "not json"
    elif n % 7 == 5:
        text = json.dumps({"diagram": {"wanted": True, "kind": "mindmap", "spec": "x", "confidence": "high"},
                           "keys": keys})
    elif n % 2 == 0:
        text = "```json\n" + json.dumps({"diagram": {"wanted": True, "kind": "flow", "spec": 'nodes: A "a"',
                                                     "confidence": "medium"}, "keys": keys}) + "\n```"
    else:
        text = json.dumps({"diagram": {"wanted": False, "kind": "none", "spec": None, "confidence": "high"},
                           "keys": keys})
    tokens_in = int((len(req["prompt"]) + len(RUBRIC)) * TOKENS_PER_CHAR) + CLI_OVERHEAD_TOKENS
    usage = {"input_tokens": 3, "cache_creation_input_tokens": tokens_in, "cache_read_input_tokens": 0,
             "output_tokens": 200}
    return {"text": text, "usage": usage, "reported_usd": usd(usage), "subtype": "success", "error": None}


# ----------------------------------------------------------------------------------------------------- collect


def label_rows(requests: list[Record], calls: Mapping[int, Record], skips: Mapping[int, str]) -> list[Record]:
    rows = []
    for req in requests:
        i = int(req["i"])
        row: Record = {"schema": 1, "moment_id": req["moment_id"], "prompt_version": PROMPT_VERSION,
                       "labelled_by": f"model:{MODEL}", "label_version": PROMPT_VERSION, "diagram": None,
                       "keys": [], "errors": [], "usd": 0.0, "usage": None}
        call = calls.get(i)
        if call is None:
            row["status"] = f"skipped_{skips[i]}" if i in skips else "not_called"
        elif call.get("error"):
            row |= {"status": "call_error", "errors": [f"call:{call['error']}"], "usd": call["usd"],
                    "usage": call.get("usage")}
        else:
            obj, perr = parse_reply(str(call.get("text") or ""))
            errs = [perr] if perr else validate(obj, list(req["items"]))
            row |= {"usd": call["usd"], "usage": call.get("usage"), "errors": errs,
                    "status": "invalid" if errs else "ok"}
            if not errs:
                row["diagram"] = obj["diagram"]
                row["keys"] = [k | {"item_id": f"{req['moment_id']}#{k['item']}"} for k in obj["keys"]]
        rows.append(row)
    return rows


def manifest_of(rows: list[Record], requests: list[Record], moments: Mapping[str, Record],
                budget: Mapping[str, Any], dataset_manifest_sha256: str) -> Record:
    ok = [r for r in rows if r["status"] == "ok"]
    keys = [k for r in ok for k in r["keys"]]
    cand = {m: bool(moments[m]["diagram"]["candidate"]) for m in moments}
    tokens: Counter[str] = Counter()
    for r in rows:
        for k, v in (r["usage"] or {}).items():
            if isinstance(v, int) and not isinstance(v, bool):
                tokens[k] += v
    calls = sum(1 for r in rows if r["usage"] is not None or r["status"] == "call_error")
    spent = sum(float(r["usd"]) for r in rows)
    return {
        "schema": 1, "labeller": "spikes/lesson-dataset/label.py", "prompt_version": PROMPT_VERSION, "model": MODEL,
        "rubric_sha256": sha256_text(RUBRIC),
        "labeller_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "dataset_manifest_sha256": dataset_manifest_sha256,
        "counts": {
            "requests": len(requests), "calls": calls,
            "by_status": dict(sorted(Counter(r["status"] for r in rows).items())),
            "invalid_by_rule": dict(sorted(Counter(e for r in rows for e in r["errors"]).items())),
            "diagram_wanted": dict(sorted(Counter(str(r["diagram"]["wanted"]).lower() for r in ok).items())),
            "diagram_kind": dict(sorted(Counter(r["diagram"]["kind"] for r in ok).items())),
            "diagram_confidence": dict(sorted(Counter(r["diagram"]["confidence"] for r in ok).items())),
            # how well build.py's structural hints predict the model's `wanted` (README "Diagram hints")
            "candidate_vs_wanted": dict(sorted(Counter(
                f"candidate_{str(cand[r['moment_id']]).lower()}/wanted_{str(r['diagram']['wanted']).lower()}"
                for r in ok).items())),
            "items_to_key": sum(len(q["items"]) for q in requests),
            "keys_derivable": dict(sorted(Counter(str(k["derivable"]).lower() for k in keys).items())),
            "tokens": dict(sorted(tokens.items())),
        },
        "spend": {
            "usd": round(spent, 6), "cap_usd": budget["cap_usd"], "spent_before_usd": budget["spent_before_usd"],
            "estimate_upper_usd": budget["estimate_upper_usd"],
            "usd_per_call": round(spent / calls, 6) if calls else 0.0,
        },
    }


def collect(dataset: Path, work: Path, stream: Iterable[str]) -> Record:
    requests = read_jsonl(work / "requests.jsonl")
    budget = json.loads((work / "budget.json").read_text("utf-8"))
    calls: dict[int, Record] = {}
    skips: dict[int, str] = {}
    noise = 0
    with open_private_append(work / "responses.jsonl") as resp, open_private_append(work / "spend.jsonl") as spend:
        for line in stream:
            try:
                msg = json.loads(line)
                kind, i = msg["t"], int(msg.get("i", -1))
                if kind == "start":
                    spend.write(dump_line({"t": "start", "i": i, "reserve_usd": float(msg["reserve_usd"])}))
                elif kind == "call":
                    spend.write(dump_line({"t": "call", "i": i, "usd": float(msg["usd"]), "error": msg.get("error")}))
                    resp.write(dump_line(msg))
                    calls[i] = msg
                elif kind == "skip":
                    spend.write(dump_line({"t": "skip", "i": i, "reason": str(msg["reason"])}))
                    skips[i] = str(msg["reason"])
                elif kind == "end":
                    spend.write(dump_line({"t": "end"}))
                else:
                    noise += 1
            except (ValueError, KeyError, TypeError, AttributeError):
                noise += 1
        # the whole stream was read: no call can start after this row (work_spend)
        spend.write(dump_line({"t": "eof"}))
    moments = {m["moment_id"]: m for m in read_jsonl(dataset / "moments.jsonl")}
    rows = label_rows(requests, calls, skips)
    ds_manifest = hashlib.sha256((dataset / "manifest.json").read_bytes()).hexdigest()
    manifest = manifest_of(rows, requests, moments, budget, ds_manifest)
    manifest["counts"]["stdout_noise_lines"] = noise
    # A run with no valid label (a bad token, every call failed) leaves the dataset unlabelled, so it can be run
    # again; its rows and manifest stay in the work directory.
    dest = dataset if manifest["counts"]["by_status"].get("ok") else work
    manifest["written_to"] = "dataset" if dest == dataset else "work"
    write_private(dest / "labels.jsonl", "".join(dump_line(r) for r in rows).encode("utf-8"))
    write_private(dest / "labels-manifest.json",
                  (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode("utf-8"))
    return manifest


# ---------------------------------------------------------------------------------------------------- commands


def prepare(dataset: Path, work: Path, cap: float, progress: Path) -> Record:
    dataset = check_private_dir(dataset)
    if (dataset / "labels.jsonl").exists():
        raise SystemExit("refused: this dataset is already labelled (labels.jsonl exists)")
    if cap > HARD_CAP_USD:
        raise SystemExit(f"refused: the cap ${cap:.2f} exceeds the hard cap ${HARD_CAP_USD:.2f}")
    live_left = live_budget_left(progress)
    if cap > live_left:
        raise SystemExit(f"refused: the cap ${cap:.2f} exceeds the live budget left ${live_left:.2f}")
    before = spent_before(dataset.parent)
    left = cap - before
    requests, stats = build_requests(read_jsonl(dataset / "moments.jsonl"), read_jsonl(dataset / "items.jsonl"),
                                     read_jsonl(dataset / "claims.jsonl"))
    upper = sum(r["reserve_usd"] for r in requests)
    print(f"labelling: cap ${cap:.2f} (hard cap ${HARD_CAP_USD:.2f}); spent by earlier labelling runs "
          f"${before:.6f}; left ${left:.6f}; live budget left ${live_left:.2f}")
    print(f"requests {len(requests)}; items_to_key {stats['items_to_key']}; prompt_chars {stats['prompt_chars']}; "
          f"cut text {stats['text_cut']} meta {stats['meta_cut']} claims {stats['claims_cut']} "
          f"item_prompt {stats['item_prompt_cut']}")
    print(f"estimate: upper ${upper:.4f} (every input token at the 1-hour cache-write rate, {MAX_OUTPUT_TOKENS} "
          f"output tokens per call), max reserve per call ${max((r['reserve_usd'] for r in requests), default=0):.6f}")
    if upper > left:
        raise SystemExit(f"refused: the estimate ${upper:.4f} exceeds what is left of the cap ${left:.6f}")
    work.mkdir(mode=0o700)
    check_private_dir(work)
    write_private(work / "requests.jsonl", "".join(dump_line(r) for r in requests).encode("utf-8"))
    budget = {"cap_usd": cap, "spent_before_usd": round(before, 6), "left_usd": left,
              "estimate_upper_usd": round(upper, 6)}
    write_private(work / "budget.json", (json.dumps(budget, sort_keys=True) + "\n").encode("utf-8"))
    return budget


def print_manifest(m: Mapping[str, Any], dataset: Path) -> None:
    """Counts, rule codes and USD only."""
    for k, v in sorted(m["counts"].items()):
        print(f"count {k} {json.dumps(v, sort_keys=True)}")
    for k, v in sorted(m["spend"].items()):
        print(f"spend {k} {v}")
    where = dataset.name if m["written_to"] == "dataset" else f"{dataset.name}/labels-work-* (no valid label)"
    print(f"labels written to {where}: labels.jsonl, labels-manifest.json")


def self_test() -> None:
    items = ["q1", "q2"]
    good: Record = {"diagram": {"wanted": True, "kind": "flow", "spec": "nodes: A", "confidence": "high"},
            "keys": [{"item": "q1", "derivable": True, "key": "42"}, {"item": "q2", "derivable": False, "key": None}]}
    assert validate(good, items) == []
    none: Record = {"diagram": {"wanted": False, "kind": "none", "spec": None, "confidence": "low"}, "keys": []}
    assert validate(none, []) == []

    def broken(path: str, value: Any) -> Record:
        obj: Record = json.loads(json.dumps(good))
        *head, last = path.split(".")
        target: Any = obj
        for p in head:
            target = target[int(p)] if p.isdigit() else target[p]
        target[int(last) if last.isdigit() else last] = value
        return obj

    cases: list[tuple[Any, list[str], str]] = [
        ([], items, "not_object"),
        (good | {"extra": 1}, items, "top_keys"),
        (broken("diagram", "flow"), items, "diagram_shape"),
        (broken("diagram.wanted", "yes"), items, "wanted_type"),
        (broken("diagram.kind", "mindmap"), items, "kind_closed"),
        (broken("diagram.kind", "none"), items, "wanted_kind_mismatch"),
        (broken("diagram.spec", None), items, "spec_required"),
        (broken("diagram.spec", " "), items, "spec_required"),
        (none | {"diagram": none["diagram"] | {"spec": "x"}}, [], "spec_null_required"),
        (broken("diagram.spec", "x" * (SPEC_MAX + 1)), items, "spec_too_long"),
        (broken("diagram.confidence", "sure"), items, "confidence_closed"),
        (broken("keys", {}), items, "keys_not_list"),
        (broken("keys.0", "q1"), items, "key_shape"),
        (broken("keys.0.item", "q9"), items, "key_item_unknown"),
        (broken("keys.1.item", "q1"), items, "key_item_duplicate"),
        (broken("keys", good["keys"][:1]), items, "key_item_missing"),
        (broken("keys.0.derivable", "true"), items, "derivable_type"),
        (broken("keys.0.key", None), items, "key_required"),
        (broken("keys.1.key", "guess"), items, "key_null_required"),
        (broken("keys.0.key", "x" * (KEY_MAX + 1)), items, "key_too_long"),
    ]
    for obj, its, code in cases:
        assert code in validate(obj, its), f"validator misses {code}"
    assert parse_reply("```json\n" + json.dumps(good) + "\n```")[0] == good
    assert parse_reply("Here: {}") == (None, "json_parse")
    assert parse_reply(json.dumps(good))[1] is None

    # pricing.yaml agrees with RATES (the committed source of the rates)
    pricing = (Path(__file__).resolve().parents[2] / "server" / "src" / "reader" / "agent" / "pricing.yaml")
    if pricing.exists():
        m = re.search(rf"^\s*{re.escape(MODEL)}:\s*\{{(.*?)above_100k:\s*\{{(.*?)\}}", pricing.read_text("utf-8"),
                      re.M | re.S)
        assert m, "pricing.yaml has no claude-haiku-5-5 row"
        for part, rates in ((m.group(1), RATES), (m.group(2), RATES_ABOVE_100K)):
            listed = {k: float(v) for k, v in re.findall(r"(\w+): ([0-9.]+)", part)}
            assert all(listed.get(k) == v for k, v in rates.items()), "RATES differ from pricing.yaml"
    assert abs(usd({"input_tokens": 100_000}) - 0.01) < 1e-12, "usd input"
    assert abs(usd({"cache_creation_input_tokens": 100_000}) - 0.02) < 1e-12, "usd cache write"
    assert abs(usd({"cache_read_input_tokens": 100_000}) - 0.001) < 1e-12, "usd cache read"
    assert abs(usd({"output_tokens": 1_000_000}) - 0.50) < 1e-12, "usd output"
    assert abs(usd({"input_tokens": 100_001}) - 100_001 * 0.50 / 1e6) < 1e-12, "usd above-100k tier"
    assert charge(None, None, 0.5) == 0.5, "charge reserve"
    assert charge(0.01, {"output_tokens": 1_000_000}, 0.1) == 0.5, "charge recomputed"
    assert charge(0.7, {"output_tokens": 10}, 0.5) == 0.7, "charge reported"
    assert charge(True, None, 0.25) == 0.25, "charge bool"
    assert reserve_usd(1000) < reserve_usd(2000), "reserve grows"
    assert reserve_usd(0) >= MAX_OUTPUT_TOKENS * RATES["output"] / 1e6, "reserve covers the output cap"

    # the cap loop: stops before a call whose reserve is not covered; errors stop it too
    reqs = [{"i": n, "moment_id": f"m{n}", "items": [], "prompt": "{}", "reserve_usd": 0.03} for n in range(5)]
    out: list[Record] = []
    left = run_calls(reqs, 0.10, lambda r, b: {"text": "{}", "usage": {"output_tokens": 50_000},
                                               "reported_usd": 0.0}, out.append)
    assert [o["t"] for o in out] == ["start", "call"] * 3 + ["skip"] * 2 + ["end"], "cap loop order"
    assert abs(left - (0.10 - 3 * 0.025)) < 1e-12, "cap loop charge"
    assert left >= 0, "cap loop stays under the cap"
    out = []
    run_calls(reqs, 1.0, lambda r, b: {"text": "", "usage": None, "reported_usd": None, "error": "X"}, out.append)
    assert [o["t"] for o in out] == ["start", "call"] * STOP_AFTER_ERRORS + ["skip"] * 2 + ["end"], "error stop"
    assert all(o["usd"] == 0.03 for o in out if o["t"] == "call"), "no cost known: charged the reserve"
    assert all(o.get("reason") == "errors" for o in out if o["t"] == "skip"), "skip reason errors"
    # an error after a result (is_error, max budget): charged max(reported, recomputed, reserve)
    out = []
    run_calls(reqs[:2], 1.0, lambda r, b: {"usage": {"output_tokens": 100_000}, "reported_usd": 0.01,
                                           "error": "result_error_max_budget_usd"}, out.append)
    assert [o["usd"] for o in out if o["t"] == "call"] == [0.05, 0.05], "error with result: recomputed wins"
    out = []
    run_calls(reqs[:1], 1.0, lambda r, b: {"usage": {"output_tokens": 10}, "reported_usd": 0.001,
                                           "error": "ProcessError"}, out.append)
    assert [o["usd"] for o in out if o["t"] == "call"] == [0.03], "error with a small result: the reserve"

    # spend accounting across runs (work_spend), in a temporary directory with synthetic rows
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        w = Path(tmp)
        write_private(w / "requests.jsonl", "".join(dump_line({"i": n, "reserve_usd": 0.01}) for n in range(4))
                      .encode())
        rows_killed: list[Record] = [{"t": "start", "i": 0, "reserve_usd": 0.01}, {"t": "call", "i": 0, "usd": 0.001},
                       {"t": "start", "i": 1, "reserve_usd": 0.01}]
        (w / "spend.jsonl").write_text("".join(dump_line(r) for r in rows_killed) + '{"t": "ca', "utf-8")
        settled, counted = work_spend(w)
        assert abs(settled - 0.001) < 1e-12, "killed run: settled"
        assert abs(counted - (0.001 + 0.01 + 2 * 0.01)) < 1e-12, "killed run: unsettled and unseen at reserve"
        done: list[Record] = [*rows_killed, {"t": "call", "i": 1, "usd": 0.002}, {"t": "skip", "i": 2, "reason": "cap"},
                {"t": "skip", "i": 3, "reason": "cap"}, {"t": "end"}, {"t": "eof"}]
        (w / "spend.jsonl").write_text("".join(dump_line(r) for r in done), "utf-8")
        assert abs(work_spend(w)[1] - 0.003) < 1e-12, "complete run: settled only"
        hung: list[Record] = [{"t": "start", "i": 0, "reserve_usd": 0.01}, {"t": "eof"}]
        (w / "spend.jsonl").write_text("".join(dump_line(r) for r in hung), "utf-8")
        assert abs(work_spend(w)[1] - 0.01) < 1e-12, "started, never settled: its reserve"
        (w / "spend.jsonl").unlink()
        assert abs(work_spend(w)[1] - 0.04) < 1e-12, "no spend file: every reserve"
        base = Path(tmp) / "base"
        (base / "lessons-x" / "labels-work-1").mkdir(parents=True)
        os.replace(w / "requests.jsonl", base / "lessons-x" / "labels-work-1" / "requests.jsonl")
        assert abs(spent_before(base) - 0.04) < 1e-12, "spent_before sums every work directory"
    # the budget passed to the SDK never exceeds what is left
    seen: list[float] = []

    def spy(r: Record, b: float) -> Record:
        seen.append(b)
        return {"usage": None, "reported_usd": 0.0}

    run_calls(reqs[:1], 0.04, spy, lambda _: None)
    assert seen == [0.04]

    # label rows: ok, invalid, call error, skipped, not called
    reqs2 = [{"i": n, "moment_id": f"L/c{n}", "items": ["q1"] if n == 0 else [], "prompt": "{}",
              "reserve_usd": 0.01} for n in range(5)]
    calls = {0: {"text": json.dumps({"diagram": good["diagram"], "keys": [good["keys"][0]]}), "usd": 0.001,
                 "usage": {"output_tokens": 1}},
             1: {"text": "nope", "usd": 0.001, "usage": {"output_tokens": 1}},
             2: {"text": "", "usd": 0.01, "usage": None, "error": "TimeoutError"}}
    rows = label_rows(reqs2, calls, {3: "cap"})
    assert [r["status"] for r in rows] == ["ok", "invalid", "call_error", "skipped_cap", "not_called"], "statuses"
    assert rows[0]["keys"][0]["item_id"] == "L/c0#q1", "item id rebuilt"
    assert rows[1]["errors"] == ["json_parse"], "parse error code"
    # item suffixes keep a '#' inside a question id
    mom: Record = {"moment_id": "L/c0", "lesson_id": "L", "kind": "diagnostic", "moment_type": "pretest",
         "content": {"text": "t"}, "reader": {}}
    it: Record = {"item_id": "L/c0#a#b", "moment_id": "L/c0", "role": "pretest", "answer_status": "missing", "prompt": "p"}
    assert build_requests([mom], [it], [])[0][0]["items"] == ["a#b"], "suffix with '#'"
    print("self-test ok")


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("self-test")
    pp = sub.add_parser("prepare")
    pp.add_argument("--dataset", required=True)
    pp.add_argument("--work", required=True)
    pp.add_argument("--cap", type=float, required=True)
    pp.add_argument("--progress", required=True)
    pc = sub.add_parser("call")
    pc.add_argument("--fake", action="store_true", help="the dry run's deterministic model; no SDK, no network")
    pl = sub.add_parser("collect")
    pl.add_argument("--dataset", required=True)
    pl.add_argument("--work", required=True)
    ps = sub.add_parser("spent")
    ps.add_argument("--work", required=True)
    args = p.parse_args()
    try:
        if args.cmd == "self-test":
            self_test()
        elif args.cmd == "prepare":
            prepare(Path(args.dataset), Path(args.work), args.cap, Path(args.progress))
        elif args.cmd == "call":
            left = float(os.environ["CAP_REMAINING"])
            requests = (json.loads(line) for line in sys.stdin if line.strip())
            caller = fake_caller if args.fake else sdk_caller

            def emit(msg: Record) -> None:
                sys.stdout.write(dump_line(msg))
                sys.stdout.flush()

            run_calls(requests, left, caller, emit)
        elif args.cmd == "spent":
            settled, counted = work_spend(check_private_dir(Path(args.work)))
            print(f"{settled:.6f} {counted:.6f}")
        else:
            # Ctrl-C reaches the whole pipeline: the container stops (docker run forwards it), and the collector
            # keeps reading until the stream ends, so every started call is recorded and the eof row is written.
            import signal

            signal.signal(signal.SIGINT, signal.SIG_IGN)
            dataset = check_private_dir(Path(args.dataset))
            work = check_private_dir(Path(args.work))
            print_manifest(collect(dataset, work, sys.stdin), dataset)
    except SystemExit:
        raise
    except KeyboardInterrupt:
        raise SystemExit("FAIL interrupted") from None
    except AssertionError as e:  # self-test: the failing case's code, never dataset text
        raise SystemExit(f"FAIL self-test {e.args[0] if e.args and isinstance(e.args[0], str) else ''}") from None
    except Exception as e:  # never the message or a traceback: either may quote a record
        raise SystemExit(f"FAIL {type(e).__name__}") from None
    return 0


if __name__ == "__main__":
    sys.exit(main())
