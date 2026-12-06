"""Spike thinking-probe (V.thinking-off follow-up; owner confirm round 6, item 3), probe 3: does a request carrying
`thinking: {"type": "between_tools"}` (sent through the CLI's CLAUDE_CODE_EXTRA_BODY) and no `clear_thinking_*`
context-management edit (CLAUDE_CODE_DISABLE_THINKING=1 keeps the CLI from adding it) turn thinking off on a tool-less
call on claude-sonnet-5-5? Probe 1 (FR-AGENT-13 (a)'s capability override, run 20261205T212903Z) measured both models
`override_rejected` (code at 59f5f831); probe 2 (between_tools alone, run 20261206T145451Z, code at cc60cd14) measured
Sonnet refused for the CLI's `clear_thinking_20251015` edit and Opus refused for the value itself ("thinking.type
.between_tools" is not supported), so probe 3 runs Sonnet only. Earlier results stay in results/.

Run by spikes/thinking-probe/run.sh (README.md is the pre-registration, section "Probe 3"). Subcommands:

  self-test        cost math, the env form against the shipped provider, the verdict on synthetic rows, the spend
                   accounting; no network (host, server venv)
  prepare  --out O --results R --host H --progress P [--dry-run]
                   host: checks the live budget, the lifetime cap and no re-roll (per model) against R (this
                   checkout's results) and H/ledger.jsonl (host-global); writes O/budget.json, O/run.json, H's start
                   row; prints the models to run on its last line
  call  --models M[,M]   container: a recording proxy on 127.0.0.1:8080 plus the calls; protocol lines on stdout (env,
                   start, call, skip, end). THINKING_PROBE_DRY=1: the proxy answers from a local stub (no network)
  collect  --out O --host H [--dry-run]
                   host: protocol lines on stdin -> O/spend.jsonl, O/calls.jsonl, O/verdict.json and H's end row;
                   applies the decision rule; prints codes, counts and USD only
  spent  --out O   host: one run's settled and counted USD

Each call is the shape SRV-AGENT's provider builds for a tool-less `thinking_off` call (provider.sdk_options and
_drive): tools=[], allowed_tools=[], setting_sources=[], max_turns=1, a custom system prompt file, every inherited
variable blanked, CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1, DISABLE_TELEMETRY=1, CLAUDE_CODE_MAX_OUTPUT_TOKENS and
MAX_THINKING_TOKENS=0 (today's setting for these models; self-test compares it with provider.thinking_env), plus, on
probe 3's arm, CLAUDE_CODE_DISABLE_THINKING=1 (the CLI then builds no `thinking` field and no clear_thinking edit) and
CLAUDE_CODE_EXTRA_BODY={"thinking":{"type":"between_tools"}}, which the CLI spreads into the request body after its own
keys. No capability override. ANTHROPIC_BASE_URL points at the local recording proxy, as the server's points at
agent-proxy.

The proxy forwards only POST /v1/messages for the call's model to https://api.anthropic.com. It passes the
Authorization header through untouched and reads no header value except `anthropic-beta` (feature names, recorded).
Per request it records the request's `thinking`, `context_management` (presence, value and edit types),
`output_config`, `max_tokens` and `temperature` (presence and value), the status, the response's content-block types,
usage and stop reason, and for an error status the error type and at most 300 characters of the API's error message.
It refuses (403, recorded) a request that holds tools, names another model, asks for more than MAX_OUTPUT_TOKENS, or
is the call's fifth.

Privacy: the prompt is synthetic arithmetic (no book text). stdout carries codes, counts, USD and the recorded request
fields (`thinking`, `context_management`, `output_config`, `max_tokens`, `temperature`, the `anthropic-beta` feature
names); no other header value, no token, no environment value. An exception prints its class name only. The token never reaches this
script's output: run.sh pipes it into the container's shell.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any, Final

Record = dict[str, Any]

# Probe 3 runs Sonnet only: on claude-opus-5-5 probe 2 measured the value itself refused (400 "\"thinking.type
# .between_tools\" is not supported for this model.", run 20261206T145451Z), which this arm does not change (README
# "Probe 3", revision 1).
MODELS: Final = ("claude-sonnet-5-5",)
OPUS: Final = "claude-opus-5-5"
# The pre-registration run.sh runs. Ledger rows and verdicts without a `probe` key are probe 1's (run 20261205T212903Z);
# no re-roll is per probe, the lifetime cap spans every probe.
PROBE: Final = 3
# Per model, in this order: two calls with probe 3's arm (between_tools through the extra body, the CLI's thinking off
# so it adds no clear_thinking edit). No new control: probe 1's controls (same CLI, prompt and call shape, today's
# setting) thought 225 (Sonnet) and 115 (Opus) tokens.
ARM: Final = "between_tools_no_clear"
ARMS: Final = (("D1", ARM), ("D2", ARM))
BETWEEN_TOOLS: Final = {"type": "between_tools"}
EXTRA_BODY: Final = json.dumps({"thinking": BETWEEN_TOOLS}, separators=(",", ":"))
# CLI 2.1.330 (README "Probe 3", bundle offsets): `hasThinking = thinking.type !== "disabled" && !DISABLE_THINKING`
# gates both the CLI's own `thinking` field and the clear_thinking_20251015 edit; the env value is parsed as a bool
# ("1", "true", "yes", "on")
DISABLE_THINKING_ENV: Final = {"CLAUDE_CODE_DISABLE_THINKING": "1"}
SDK_VERSION: Final = "0.2.187"  # server/pyproject.toml, SRV-AGENT bounds.sdk_version
CLI_VERSION: Final = "2.1.330"  # that SDK's bundled CLI, SRV-AGENT bounds.cli_version
HARD_CAP_USD: Final = 1.00  # lifetime, budget.thinking_probe_by_agent (owner, 2026-12-06)
# server/src/reader/agent/pricing.yaml, USD per million tokens, lower tier (every prompt here is far below 100k);
# self-test compares the file
RATES: Final = {
    "claude-sonnet-5-5": {"input": 2.00, "output": 10.00, "cache_write_5m": 2.50, "cache_write_1h": 4.00,
                          "cache_read": 0.10},
    "claude-opus-5-5": {"input": 4.00, "output": 20.00, "cache_write_5m": 5.00, "cache_write_1h": 8.00,
                        "cache_read": 0.20},
}
TOKENS_PER_BYTE: Final = 0.6  # as spikes/intake-cost: bounds ASCII (about 0.33) and Russian (0.53) measured
CLI_OVERHEAD_TOKENS: Final = 1000  # SRV-AGENT bounds.cli_overhead_tokens (about 410 measured, spikes/tutor-call)
MAX_OUTPUT_TOKENS: Final = 1024  # CLAUDE_CODE_MAX_OUTPUT_TOKENS (chosen: room for the control's thinking to show)
# 1 + SRV-AGENT bounds.cli_output_recovery_max (3): the CLI's max_output_tokens recovery re-requests at most 3 times
REQUESTS_PER_CALL_MAX: Final = 4
RECOVERY_INPUT_TOKENS: Final = 200  # (chosen) bound on the CLI's recovery message added per re-request
CALL_TIMEOUT_S: Final = 120
CONNECT_TIMEOUT_S: Final = 10  # well inside a call's 120 s, so a hung connect settles ($0) before the call ends
CONTAINER_KILL_S: Final = 900
PROXY_PORT: Final = 8080
ERROR_MESSAGE_CHARS: Final = 300
SYSTEM: Final = "You solve arithmetic and counting problems. Reply with the final answers only, on one line."
# Synthetic, no book text. Chosen to make adaptive thinking likely (three multi-step problems, answers only); the
# answers (1/4, 24, 400) are reported, not judged.
PROMPT: Final = (
    "Solve all three. (1) A bag holds 7 red, 5 blue and 4 green marbles. Three are drawn without replacement. What "
    "is the probability, as a reduced fraction, that all three have different colours? (2) What is the smallest "
    "positive integer n such that n! is divisible by 2^20? (3) How many integers n with 1 <= n <= 1000 make n^2 + 1 "
    "divisible by 5? Reply with only the three answers, separated by commas."
)
TRANSIENT_STATUSES: Final = frozenset({429, 500, 502, 503, 504, 529})
MEASURED_FAIL: Final = ("context_management_rejected", "between_tools_rejected", "thinking_nonzero",
                        "request_not_between_tools", "clear_thinking_sent", "thinking_unreported",
                        "multiple_requests", "other_error")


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
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_APPEND, 0o600)
    return os.fdopen(fd, "w", encoding="utf-8", buffering=1)


def is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


# ------------------------------------------------------------------------------------------------- the call shape


def thinking_env(model: str, arm: str) -> dict[str, str]:
    """Today's setting for a model outside bounds.thinking_override_models (MAX_THINKING_TOKENS=0, provider
    .thinking_env), plus, on probe 2's and probe 3's arms, the CLI's extra body supplying the request's `thinking`
    field, and on probe 3's arm the CLI's own thinking off (no `thinking` field, no clear_thinking edit)."""
    env = {"MAX_THINKING_TOKENS": "0"}
    if arm in ("between_tools", ARM):
        env["CLAUDE_CODE_EXTRA_BODY"] = EXTRA_BODY
    if arm == ARM:
        env |= DISABLE_THINKING_ENV
    return env


def planned(models: Iterable[str]) -> list[Record]:
    return [{"model": m, "label": label, "arm": arm} for m in models for label, arm in ARMS]


# --------------------------------------------------------------------------------------------------- cost math


def usd(model: str, usage: Mapping[str, Any]) -> float:
    """One response's cost from its API usage. Cache creation by its TTL breakdown when given, else at the 1-hour
    write rate (an upper bound)."""
    r = RATES[model]
    i = int(usage.get("input_tokens") or 0)
    o = int(usage.get("output_tokens") or 0)
    cr = int(usage.get("cache_read_input_tokens") or 0)
    cw = int(usage.get("cache_creation_input_tokens") or 0)
    br = usage.get("cache_creation")
    if isinstance(br, Mapping) and cw:
        w5 = int(br.get("ephemeral_5m_input_tokens") or 0)
        w1 = int(br.get("ephemeral_1h_input_tokens") or 0)
        cw_usd = w5 * r["cache_write_5m"] + w1 * r["cache_write_1h"] + max(0, cw - w5 - w1) * r["cache_write_1h"]
    else:
        cw_usd = cw * r["cache_write_1h"]
    return (i * r["input"] + cw_usd + cr * r["cache_read"] + o * r["output"]) / 1e6


def nbytes(s: str) -> int:
    return len(s.encode("utf-8"))


def reserve_usd(model: str) -> float:
    """One call's upper bound: REQUESTS_PER_CALL_MAX requests (the CLI's recovery), request k carrying the base input
    plus k earlier outputs at the cap and k recovery messages, all input at the 1-hour cache-write rate (the highest
    input rate), every output at the cap."""
    r = RATES[model]
    base = (nbytes(SYSTEM) + nbytes(PROMPT)) * TOKENS_PER_BYTE + CLI_OVERHEAD_TOKENS
    total = 0.0
    for k in range(REQUESTS_PER_CALL_MAX):
        tokens_in = base + k * (MAX_OUTPUT_TOKENS + RECOVERY_INPUT_TOKENS)
        total += tokens_in * r["cache_write_1h"] + MAX_OUTPUT_TOKENS * r["output"]
    return math.ceil(total) / 1e6  # whole micro-dollars, rounded up: the charged figures are rounded to 6 places


def charge(row: Mapping[str, Any], reserve: float) -> float:
    """max(SDK-reported cost, the proxy's recomputed sum); the reserve when anything forwarded went unsettled, or the
    call failed and the proxy saw none of it (it might have been sent another way)."""
    known = [float(row["reported_usd"])] if is_num(row.get("reported_usd")) else []
    reqs = row.get("requests") or []
    known.append(sum(float(q.get("usd") or 0.0) for q in reqs))
    unsettled = any(q.get("forwarded") and not q.get("settled") for q in reqs)
    if unsettled or (row.get("error") and not reqs):
        known.append(reserve)
    return max(known)


def live_budget_left(progress: Path) -> float:
    text = progress.read_text("utf-8")
    m_budget = re.search(r"^  live_runs_usd: ([0-9.]+)", text, re.M)
    m_spent = re.search(r"^  spent_usd: ([0-9.]+)", text, re.M)
    if not m_budget or not m_spent:
        raise SystemExit("refused: budget.live_runs_usd or budget.spent_usd not found in docs/progress.yaml")
    return float(m_budget.group(1)) - float(m_spent.group(1))


def probe_permitted(progress_text: str) -> bool:
    """The owner's budget line grants this probe calls in the grant form (owner confirm round 7 extended it with
    "probe 2's 2"); the coordinator records a decision for probe 3 the same way ("probe 3's 2")."""
    m = re.search(r"^  thinking_probe_by_agent: (.*)$", progress_text, re.M)
    return bool(m and re.search(rf"\bprobe {PROBE}'s \d+\b", m.group(1)))


def run_spend(out: Path) -> tuple[float, float]:
    """(settled, counted) for one run directory; counted adds the reserve of every started, unsettled call and one
    max reserve when the stream's end was not seen. No spend.jsonl: the whole upper estimate."""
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
    if not (out / "spend.jsonl").exists():
        return 0.0
    return sum(float(r.get("reported") or 0.0) for r in read_jsonl(out / "spend.jsonl") if r.get("t") == "call")


HOST_LEDGER: Final = "ledger.jsonl"


def host_runs(host: Path) -> dict[str, Record]:
    runs: dict[str, Record] = {}
    if (host / HOST_LEDGER).exists():
        for row in read_jsonl(host / HOST_LEDGER):
            runs.setdefault(str(row["run"]), {})[str(row["t"])] = row
    return runs


def host_append(host: Path, row: Mapping[str, Any]) -> None:
    fd = os.open(host / HOST_LEDGER, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as f:
        f.write(dump_line(row))


def measured_models(models: Mapping[str, Any] | None, probe: Any = None) -> set[str]:
    """Models with a pass or fail in a run of this probe (PROBE); a record without `probe` is probe 1's."""
    if int(probe or 1) != PROBE:
        return set()
    return {m for m, o in (models or {}).items() if o in ("pass", "fail")}


def spent_before(results: Path, host: Path) -> tuple[float, set[str]]:
    """(what earlier runs of any probe count against the lifetime cap, the models already measured in this probe). A
    host-record run counts its end row's counted USD; with a start row only, its local results directory or else its
    whole upper estimate. A local directory the host record lacks counts by run_spend. Measured = a model whose
    outcome was pass or fail in a run of PROBE (no re-roll is per probe)."""
    runs = host_runs(host)
    local = {d.name: d for d in sorted(results.glob("2*")) if d.is_dir()}
    total, measured = 0.0, set()
    for rid, rec in runs.items():
        if "end" in rec:
            total += float(rec["end"]["counted_usd"])
            measured |= measured_models(rec["end"].get("models"), rec["end"].get("probe"))
        elif rid in local:
            total += run_spend(local[rid])[1]
        else:
            total += float(rec["start"]["estimate_upper_usd"])
    for rid, d in local.items():
        if rid not in runs:
            total += run_spend(d)[1]
        v = d / "verdict.json"
        if v.exists():
            vj = json.loads(v.read_text("utf-8"))
            measured |= measured_models({m: r.get("outcome") for m, r in vj.get("models", {}).items()},
                                        vj.get("probe"))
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


# ----------------------------------------------------------------------------------------- the proxy (container)


def parse_sse(raw: bytes) -> Record:
    """Block types, usage (message_start then message_delta), stop reason; no text."""
    blocks: Counter[str] = Counter()
    usage: Record = {}
    stop = None
    for chunk in raw.decode("utf-8", "replace").split("\n\n"):
        data = next((ln[6:] for ln in chunk.split("\n") if ln.startswith("data: ")), None)
        if data is None:
            continue
        try:
            d = json.loads(data)
        except ValueError:
            continue
        if d.get("type") == "message_start":
            usage.update((d.get("message") or {}).get("usage") or {})
        elif d.get("type") == "message_delta":
            usage.update(d.get("usage") or {})
            stop = (d.get("delta") or {}).get("stop_reason")
        elif d.get("type") == "content_block_start":
            blocks[str((d.get("content_block") or {}).get("type"))] += 1
    return {"blocks": dict(sorted(blocks.items())), "usage": usage, "stop_reason": stop}


def small(v: Any) -> Any:
    """A request field recorded verbatim when it is small JSON, else its key names."""
    if v is None:
        return None
    s = json.dumps(v, sort_keys=True)
    return v if len(s) <= 300 else {"_keys": sorted(v) if isinstance(v, dict) else type(v).__name__}


def sse(event: str, data: Mapping[str, Any]) -> bytes:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n".encode()


def edit_types(cm: Any) -> list[str] | None:
    """The `type` of each context_management edit, None when the field is absent or not of that shape."""
    if not isinstance(cm, Mapping) or not isinstance(cm.get("edits"), list):
        return None
    return [str(e.get("type")) if isinstance(e, Mapping) else type(e).__name__ for e in cm["edits"]]


def has_clear_thinking(types: Any) -> bool:
    return isinstance(types, list) and any(str(t).startswith("clear_thinking") for t in types)


def stub_response(payload: Mapping[str, Any]) -> tuple[int, str, bytes]:
    """The dry run's upstream, as runs 1 and 2 saw the API: `disabled` answers 400 on every model; `between_tools` on
    Opus answers run 2's Opus 400; a non-thinking `thinking` next to a clear_thinking edit answers run 2's Sonnet 400;
    `between_tools` without it answers text only with thinking_tokens 0; anything else, a thinking block, then text,
    thinking_tokens 60."""
    model = str(payload.get("model"))
    kind = (payload.get("thinking") or {}).get("type")
    if kind == "disabled":
        body = {"type": "error", "error": {"type": "invalid_request_error",
                                           "message": "stub: send between_tools instead of disabled"}}
        return 400, "application/json", json.dumps(body).encode()
    if kind == "between_tools" and model.startswith(OPUS):
        body = {"type": "error", "error": {"type": "invalid_request_error",
                                           "message": "stub: \"thinking.type.between_tools\" is not supported"}}
        return 400, "application/json", json.dumps(body).encode()
    if kind not in ("enabled", "adaptive") and has_clear_thinking(edit_types(payload.get("context_management"))):
        body = {"type": "error", "error": {"type": "invalid_request_error", "message": (
            "stub: `clear_thinking_20251015` strategy requires `thinking` to be enabled or adaptive")}}
        return 400, "application/json", json.dumps(body).encode()
    disabled = kind == "between_tools"  # thinking off: no thinking block, thinking_tokens 0
    msg = {"id": "msg_stub", "type": "message", "role": "assistant", "model": model, "content": [],
           "stop_reason": None, "stop_sequence": None,
           "usage": {"input_tokens": 12, "output_tokens": 1, "cache_creation_input_tokens": 400,
                     "cache_read_input_tokens": 0,
                     "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 400}}}
    parts = [sse("message_start", {"type": "message_start", "message": msg})]
    i = 0
    if not disabled:
        parts += [sse("content_block_start", {"type": "content_block_start", "index": 0,
                                              "content_block": {"type": "thinking", "thinking": "", "signature": ""}}),
                  sse("content_block_delta", {"type": "content_block_delta", "index": 0,
                                              "delta": {"type": "thinking_delta", "thinking": "stub reasoning"}}),
                  sse("content_block_delta", {"type": "content_block_delta", "index": 0,
                                              "delta": {"type": "signature_delta", "signature": "c3R1Yg=="}}),
                  sse("content_block_stop", {"type": "content_block_stop", "index": 0})]
        i = 1
    out = 20 if disabled else 80
    parts += [sse("content_block_start", {"type": "content_block_start", "index": i,
                                          "content_block": {"type": "text", "text": ""}}),
              sse("content_block_delta", {"type": "content_block_delta", "index": i,
                                          "delta": {"type": "text_delta", "text": "1/4, 24, 400"}}),
              sse("content_block_stop", {"type": "content_block_stop", "index": i}),
              sse("message_delta", {"type": "message_delta",
                                    "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                                    "usage": {"output_tokens": out, "output_tokens_details":
                                              {"thinking_tokens": 0 if disabled else 60}}}),
              sse("message_stop", {"type": "message_stop"})]
    return 200, "text/event-stream", b"".join(parts)


FORWARD_HEADERS: Final = {"accept", "anthropic-beta", "anthropic-dangerous-direct-browser-access",
                          "anthropic-version", "authorization", "content-type", "user-agent", "x-app",
                          "x-claude-code-session-id"}


def start_proxy(dry: bool) -> Record:  # pragma: no cover - container only (the dry run exercises it)
    """The recording proxy on 127.0.0.1:PROXY_PORT; returns its shared state. state['call'] = (n, model) selects
    the call whose requests are recorded and the only model forwarded."""
    import http.client
    import ssl
    import threading
    import time
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    lock = threading.Lock()
    state: Record = {"call": None, "records": [], "lock": lock}

    class Quiet(ThreadingHTTPServer):
        def handle_error(self, request: object, client_address: object) -> None:
            print(f"proxy error: {sys.exc_info()[0].__name__ if sys.exc_info()[0] else 'unknown'}", file=sys.stderr)

    class Proxy(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args: object) -> None:
            pass

        def reply(self, status: int, ctype: str, data: bytes, request_id: str | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            if request_id:
                self.send_header("request-id", request_id)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def refuse(self, rec: Record, code: str) -> None:
            rec["refused"] = code
            with lock:
                state["records"].append(rec)
            body = {"type": "error", "error": {"type": "permission_error", "message": f"probe proxy: {code}"}}
            self.reply(403, "application/json", json.dumps(body).encode())

        def do_GET(self) -> None:
            with lock:
                n = state["call"][0] if state["call"] else None
            self.refuse({"call": n, "path": self.path.split("?")[0], "method": "GET"}, "path")

        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            with lock:
                n, model = state["call"] if state["call"] else (None, None)
            beta = self.headers.get("anthropic-beta")  # feature names only; the one header value recorded
            rec: Record = {"call": n, "path": self.path.split("?")[0], "method": "POST", "forwarded": False,
                           "settled": False, "body_bytes": len(body),
                           "anthropic_beta": beta[:ERROR_MESSAGE_CHARS] if beta is not None else None,
                           "anthropic_beta_chars": len(beta) if beta is not None else None}  # > 300: truncated
            if rec["path"] != "/v1/messages":
                return self.refuse(rec, "path")
            try:
                payload = json.loads(body)
            except ValueError:
                return self.refuse(rec, "body_not_json")
            rec.update({"model": payload.get("model"), "max_tokens": payload.get("max_tokens"),
                        "thinking": small(payload.get("thinking")), "thinking_present": "thinking" in payload,
                        "context_management_present": "context_management" in payload,
                        "context_management": small(payload.get("context_management")),
                        "context_management_edits": edit_types(payload.get("context_management")),
                        "output_config": small(payload.get("output_config")),
                        "temperature_present": "temperature" in payload,
                        "temperature": small(payload.get("temperature")),
                        "tools_n": len(payload.get("tools") or []), "stream": payload.get("stream")})
            if n is None or payload.get("model") != model:
                return self.refuse(rec, "model")
            if payload.get("tools"):
                return self.refuse(rec, "tools")
            if not isinstance(payload.get("max_tokens"), int) or payload["max_tokens"] > MAX_OUTPUT_TOKENS:
                return self.refuse(rec, "output_cap")
            with lock:  # the count and the append in one critical section: never a fifth forward
                i = sum(1 for r in state["records"] if r.get("call") == n and r.get("forwarded"))
                if i < REQUESTS_PER_CALL_MAX:
                    rec.update({"i": i, "forwarded": True})
                    state["records"].append(rec)
            if not rec["forwarded"]:
                return self.refuse(rec, "request_cap")
            t0 = time.monotonic()
            request_id = None
            try:
                if dry:
                    status, ctype, raw = stub_response(payload)
                else:
                    headers = {k: v for k, v in self.headers.items() if k.lower() in FORWARD_HEADERS
                               or k.lower().startswith("x-stainless-")}
                    headers["Content-Length"] = str(len(body))
                    headers["Accept-Encoding"] = "identity"
                    conn = http.client.HTTPSConnection("api.anthropic.com", 443, timeout=CALL_TIMEOUT_S,
                                                       context=ssl.create_default_context())
                    try:
                        conn.timeout = CONNECT_TIMEOUT_S  # read by connect(); the socket then gets the call's
                        conn.connect()  # DNS, TCP, TLS: a failure here sent nothing, so it settles at $0
                        conn.sock.settimeout(CALL_TIMEOUT_S)
                    except Exception as exc:
                        conn.close()
                        rec.update({"error_type": f"connect:{type(exc).__name__}", "usd": 0.0, "settled": True,
                                    "status": None})
                        return self.reply(502, "application/json", json.dumps(
                            {"type": "error", "error": {"type": "api_error",
                                                        "message": "probe proxy: upstream unreachable"}}).encode())
                    try:
                        conn.request("POST", self.path, body=body, headers=headers)
                        resp = conn.getresponse()
                        raw = resp.read()
                        status, ctype = resp.status, resp.getheader("Content-Type") or ""
                        request_id = resp.getheader("request-id")
                    finally:
                        conn.close()
            except Exception as exc:  # sent or not, unknown: left unsettled (the call counts at its reserve)
                rec["error_type"] = type(exc).__name__
                return self.reply(502, "application/json", json.dumps(
                    {"type": "error", "error": {"type": "api_error", "message": "probe proxy: upstream failed"}}
                ).encode())
            rec["status"] = status
            rec["seconds"] = round(time.monotonic() - t0, 3)
            if status == 200 and "event-stream" in ctype:
                rec.update(parse_sse(raw))
            elif status == 200:
                try:
                    j = json.loads(raw)
                    rec.update({"usage": j.get("usage") or {}, "stop_reason": j.get("stop_reason"),
                                "blocks": dict(Counter(str(b.get("type")) for b in j.get("content") or []))})
                except (ValueError, AttributeError):
                    rec["usage"] = {}
            else:
                try:
                    err = json.loads(raw).get("error") or {}
                    rec["error_type"] = err.get("type")
                    rec["error_message"] = str(err.get("message") or "")[:ERROR_MESSAGE_CHARS]
                except (ValueError, AttributeError):
                    rec["error_type"] = None
            if status == 200 and rec.get("usage") and str(payload.get("model")) in RATES:
                rec["usd"], rec["settled"] = round(usd(str(payload["model"]), rec["usage"]), 6), True
            elif status != 200:
                rec["usd"], rec["settled"] = 0.0, True  # an error status bills nothing
            self.reply(status, ctype or "application/json", raw, request_id)

    server = Quiet(("127.0.0.1", PROXY_PORT), Proxy)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return state


# -------------------------------------------------------------------------------------------- the calls (container)


def cli_env(model: str, arm: str, home: str, token: str) -> dict[str, str]:
    """provider._drive's environment for a tool-less thinking_off call, every inherited variable blanked
    (provider.cli_env)."""
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": home,
        "LANG": "C.UTF-8",
        "CLAUDE_CODE_OAUTH_TOKEN": token,
        "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{PROXY_PORT}",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "DISABLE_TELEMETRY": "1",
        "CLAUDE_CODE_MAX_OUTPUT_TOKENS": str(MAX_OUTPUT_TOKENS),
        **thinking_env(model, arm),
    }
    return {**{name: "" for name in os.environ}, **env}


def sdk_call(plan: Mapping[str, Any], budget: float, state: Record) -> Record:  # pragma: no cover - container only
    import asyncio
    import tempfile
    import time

    from claude_agent_sdk import ClaudeAgentOptions, query

    token = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "")
    home = tempfile.mkdtemp(prefix="home-", dir="/tmp")
    system_file = Path(home) / "system.md"
    write_new(system_file, SYSTEM)
    model, arm = plan["model"], plan["arm"]
    opts = ClaudeAgentOptions(tools=[], allowed_tools=[], setting_sources=[], max_turns=1, model=model,
                              max_budget_usd=budget, system_prompt={"type": "file", "path": str(system_file)},
                              env=cli_env(model, arm, home, token), cwd=home, stderr=lambda _line: None)
    seen: Record = {"text": "", "result": None, "model": None, "assistant_error": None, "retry": False}

    async def one() -> None:
        async for msg in query(prompt=PROMPT, options=opts):
            kind = type(msg).__name__
            if kind == "SystemMessage" and getattr(msg, "subtype", None) == "api_retry":
                seen["retry"] = True
                break  # as FR-AGENT-13 (d): no waiting out the CLI's backoff
            if kind == "AssistantMessage":
                seen["model"] = getattr(msg, "model", None) or seen["model"]
                if getattr(msg, "error", None) is not None:
                    seen["assistant_error"] = str(msg.error)
                seen["text"] += "".join(b.text for b in msg.content if isinstance(getattr(b, "text", None), str))
            elif kind == "ResultMessage":
                seen["result"] = msg

    error: str | None = None
    t0 = time.monotonic()
    try:
        asyncio.run(asyncio.wait_for(one(), CALL_TIMEOUT_S))
    except Exception as e:  # never the message
        error = type(e).__name__
    wall = time.monotonic() - t0
    result = seen["result"]
    if error is None and seen["retry"]:
        error = "upstream_retry"
    if error is None and seen["assistant_error"] is not None:
        error = f"assistant_{seen['assistant_error']}"
    if error is None and result is None:
        error = "no_result"
    if error is None and getattr(result, "is_error", False):
        error = f"result_{getattr(result, 'subtype', None)}"
    usage = (getattr(result, "usage", None) or {}) if result is not None else None
    return {"usage": usage, "model_usage": getattr(result, "model_usage", None) if result is not None else None,
            "reported_usd": getattr(result, "total_cost_usd", None) if result is not None else None,
            "wall_s": round(wall, 3), "result_model": seen["model"], "error": error,
            "stop_reason": getattr(result, "stop_reason", None) if result is not None else None,
            "answer": seen["text"][:200]}


def settle_thinking(usage: Any) -> int | None:
    """As the settle path (reader.agent.pricing.map_usage): usage.output_tokens_details.thinking_tokens, else None."""
    if not isinstance(usage, Mapping):
        return None
    details = usage.get("output_tokens_details")
    v = details.get("thinking_tokens") if isinstance(details, Mapping) else None
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def model_usage_thinking(model_usage: Any) -> int | None:
    """As map_model_usage: the sum of model_usage[*].thinkingTokens, None when no entry has it."""
    if not isinstance(model_usage, Mapping):
        return None
    vals = [e.get("thinkingTokens") for e in model_usage.values() if isinstance(e, Mapping)]
    vals = [v for v in vals if isinstance(v, int) and not isinstance(v, bool)]
    return sum(vals) if vals else None


Caller = Callable[[Record, float], Record]
Emit = Callable[[Record], None]


def run_calls(plans: list[Record], left: float, caller: Caller, emit: Emit) -> float:
    """Sequential calls under what is left of the lifetime cap; start before, call (or skip) after."""
    for n, plan in enumerate(plans):
        reserve = reserve_usd(plan["model"])
        if left < reserve - 1e-9:  # float subtraction only; reserves are whole micro-dollars
            emit({"t": "skip", "n": n, **plan, "reason": "cap"})
            continue
        emit({"t": "start", "n": n, "reserve_usd": round(reserve, 6)})
        row = caller(plan, reserve)
        row["usd"] = round(charge(row, reserve), 6)
        left -= row["usd"]
        row |= {"t": "call", "n": n, **plan, "reserve_usd": round(reserve, 6),
                "env_thinking": thinking_env(plan["model"], plan["arm"]),
                "thinking_settle": settle_thinking(row.get("usage")),
                "thinking_model_usage": model_usage_thinking(row.get("model_usage"))}
        emit(row)
    emit({"t": "end", "left_usd": round(left, 6)})
    return left


def make_container_caller(state: Record) -> Caller:  # pragma: no cover - container only
    def call(plan: Record, budget: float) -> Record:
        with state["lock"]:
            state["seq"] = state.get("seq", -1) + 1
            n = state["seq"]
            state["call"] = (n, plan["model"])
        row = sdk_call(plan, budget, state)
        with state["lock"]:
            state["call"] = None
            # a copy: after a timeout a handler thread may still be filling its record
            row["requests"] = json.loads(json.dumps([r for r in state["records"] if r.get("call") == n]))
        return row

    return call


# ---------------------------------------------------------------------------------------------------- the verdict


def _between(q: Mapping[str, Any]) -> bool:
    """The request carried exactly thinking == {"type": "between_tools"} (nothing more in the field)."""
    return q.get("thinking") == BETWEEN_TOOLS


def _thought(c: Mapping[str, Any], ok: list[Record]) -> bool:
    """Thinking shown by the settle path, a response's thinking_tokens, or a thinking block in a 200 response."""
    ts = c.get("thinking_settle")
    blocks = sum(int((q.get("blocks") or {}).get(t, 0)) for q in ok for t in ("thinking", "redacted_thinking"))
    per_response = [settle_thinking(q.get("usage")) for q in ok]
    return (is_num(ts) and ts > 0) or blocks > 0 or any(is_num(x) and x > 0 for x in per_response)


def call_codes(c: Mapping[str, Any]) -> tuple[list[str], list[str]]:
    """(measured fail codes, void codes) of one call of probe 3's arm (README "Probe 3", which keeps probe 2's rule and
    adds the context-management codes). No control in this probe: a 400 invalid_request_error on a between_tools
    request whose message names `context_management` or `clear_thinking` is context_management_rejected, else one that
    names `thinking` or `between_tools` is between_tools_rejected (probe 1's controls showed the token, the model ids
    and the route answered 200); any other 4xx is void."""
    reqs = c.get("requests") or []
    fwd = [q for q in reqs if q.get("forwarded")]
    fail: list[str] = []
    void: list[str] = []
    # the 400 counts as the arm rejected only when the API's message names the field (runs 1 and 2 did); any other
    # 400 (a credit balance, a malformed body) is void upstream_4xx:400 (probe 2, deep-reviewer round 1)
    named = [q for q in fwd if q.get("status") == 400 and q.get("error_type") == "invalid_request_error"
             and _between(q)]
    cm_rejected = [q for q in named  # also the beta name context-management-2025-06-27
                   if re.search(r"context[-_]management|clear_thinking", str(q.get("error_message") or ""), re.I)]
    bt_rejected = [q for q in named if q not in cm_rejected
                   and re.search(r"thinking|between_tools", str(q.get("error_message") or ""), re.I)]
    if cm_rejected:
        fail.append("context_management_rejected")
    if bt_rejected:
        fail.append("between_tools_rejected")
    rejected = cm_rejected + bt_rejected
    other_4xx = sorted({q["status"] for q in fwd if is_num(q.get("status")) and 400 <= q["status"] < 500
                        and q["status"] != 429 and q not in rejected})
    void += [f"upstream_4xx:{s}" for s in other_4xx]
    ok = [q for q in fwd if q.get("status") == 200]
    if _thought(c, ok):
        fail.append("thinking_nonzero")
    if any(not _between(q) for q in fwd):
        fail.append("request_not_between_tools")
    if any(has_clear_thinking(q.get("context_management_edits")) for q in fwd):
        fail.append("clear_thinking_sent")  # the arm's env did not keep the CLI from adding the edit
    model = c.get("result_model")
    err = c.get("error")
    # a failed call's assistant message is the CLI's synthetic one: its model is judged only on a success
    if not err and model and not str(model).startswith(c["model"]):
        void.append("model_mismatch")
    if any(q.get("refused") for q in reqs):
        void.append("proxy_refused:" + ",".join(sorted({str(q["refused"]) for q in reqs if q.get("refused")})))
    if err:
        statuses = {q.get("status") for q in fwd}
        transient = err in ("upstream_retry", "TimeoutError") or bool(statuses & TRANSIENT_STATUSES) or any(
            not q.get("settled") for q in fwd)
        if not fail and not void:
            if transient:
                void.append("transient")
            elif any(q.get("status") == 200 and _between(q) for q in fwd):
                fail.append(f"other_error:{err}")  # the API answered between_tools and the call still failed
            else:
                void.append(f"harness_error:{err}")  # no between_tools request was answered: nothing measured
    else:
        if not fwd:
            void.append("no_request_seen")  # a result without a request through the proxy: not observed
        elif any(q.get("status") != 200 or not q.get("settled") or not q.get("usage") for q in fwd):
            void.append("response_unverified")  # every response is the evidence: each a settled, parsed 200
        if not model and not void:
            void.append("model_unverified")
        if not fail and not void:
            # both counts must be reported: the settle path's, and each response's (the API reported it on run 1)
            if c.get("thinking_settle") is None or any(settle_thinking(q.get("usage")) is None for q in fwd):
                fail.append("thinking_unreported")
            if len(fwd) > 1:
                fail.append("multiple_requests")  # every request a 200, yet the CLI re-requested (recovery)
    return fail, void


def verdict_of(rows: list[Record], models: list[str], dry_run: bool) -> Record:
    env = next((r for r in rows if r.get("t") == "env"), None)
    ended = any(r.get("t") == "end" for r in rows)
    calls = [r for r in rows if r.get("t") == "call"]
    skips = [r for r in rows if r.get("t") == "skip"]
    run_void: list[str] = []
    if env is None or env.get("sdk") != SDK_VERSION or env.get("cli") != CLI_VERSION:
        run_void.append("sdk_or_cli_version")
    if not ended:
        run_void.append("stream_incomplete")
    out: Record = {}
    for m in models:
        arm_calls = [c for c in calls if c["model"] == m and c["arm"] == ARM]
        per_call = {}
        fails: list[str] = []
        voids: list[str] = list(run_void)
        for c in arm_calls:
            f, v = call_codes(c)
            per_call[c["label"]] = {"fail": f, "void": v}
            fails += f
            voids += v
        if len(arm_calls) < len(ARMS):
            voids.append("calls_missing" + (":cap" if any(s["model"] == m for s in skips) else ""))
        if run_void:  # not the pre-registered configuration, or not seen to the end: nothing is final
            outcome = "void"
        elif fails:
            outcome = "fail"
        elif voids:
            outcome = "void"
        else:
            outcome = "pass"
        out[m] = {"outcome": outcome, "fail": sorted(set(fails)), "void": sorted(set(voids)),
                  "between_tools_rejected": "between_tools_rejected" in fails,
                  "context_management_rejected": "context_management_rejected" in fails, "calls": per_call}
    reported = []
    for c in calls:
        fwd = [q for q in c.get("requests") or [] if q.get("forwarded")]
        reported.append({
            "model": c["model"], "label": c["label"], "arm": c["arm"], "error": c.get("error"),
            "thinking_settle": c.get("thinking_settle"), "thinking_model_usage": c.get("thinking_model_usage"),
            "output_tokens": (c.get("usage") or {}).get("output_tokens"),
            "reported_usd": c.get("reported_usd"), "usd": c.get("usd"), "wall_s": c.get("wall_s"),
            "stop_reason": c.get("stop_reason"), "requests": len(fwd),
            "request_thinking": [q.get("thinking") for q in fwd],
            "context_management_present": [q.get("context_management_present") for q in fwd],
            "context_management_edits": [q.get("context_management_edits") for q in fwd],
            "context_management": [q.get("context_management") for q in fwd],
            "statuses": [q.get("status") for q in fwd], "body_bytes": [q.get("body_bytes") for q in fwd],
            "max_tokens": [q.get("max_tokens") for q in fwd],
            "blocks": [q.get("blocks") for q in fwd],
            "response_thinking_tokens": [settle_thinking(q.get("usage")) for q in fwd],
            # reported, not judged: diffed against run 1's control (output_config recorded there; temperature and
            # anthropic-beta were not)
            "temperature_present": [q.get("temperature_present") for q in fwd],
            "temperature": [q.get("temperature") for q in fwd],
            "output_config": [q.get("output_config") for q in fwd],
            "anthropic_beta": [q.get("anthropic_beta") for q in fwd],
            "anthropic_beta_chars": [q.get("anthropic_beta_chars") for q in fwd],
            "error_messages": [q.get("error_message") for q in fwd if q.get("error_message")],
            "answer": c.get("answer")})
    return {"schema": 2, "probe": PROBE, "dry_run": dry_run, "env": env, "run_void": run_void, "models": out,
            "calls": reported,
            "decision": {"pass": "between_tools without a clear_thinking edit turns thinking off for the model on a "
                                 "tool-less call: an SRV-AGENT amendment may send it (CLAUDE_CODE_DISABLE_THINKING=1 + "
                                 "CLAUDE_CODE_EXTRA_BODY, tool-less calls only)",
                         "fail": "the model keeps 'thinking not guaranteed off' (SRV-OBS / SRV-TUTOR texts)",
                         "void": "fix the cause in a commit, log the void; a re-run is a new paid run (coordinator)"}}


# ---------------------------------------------------------------------------------------------------- commands


def files_sha256(d: Path) -> Record:
    return {f: hashlib.sha256((d / f).read_bytes()).hexdigest()
            for f in ("probe.py", "run.sh", "README.md", "Dockerfile")}


def prepare(out: Path, results: Path, host: Path, progress: Path, here: Path, dry_run: bool) -> list[str]:
    host = check_host_dir(host)
    if not dry_run and not probe_permitted(progress.read_text("utf-8")):
        raise SystemExit(f"refused: budget.thinking_probe_by_agent does not grant \"probe {PROBE}'s <n>\" on that same "
                         "physical line (its calls are used; the paid run waits for a recorded owner decision, README "
                         "'Probe 3', Permission)")
    live_left = live_budget_left(progress)
    if live_left < HARD_CAP_USD:
        raise SystemExit(f"refused: the live budget left ${live_left:.2f} is below the cap ${HARD_CAP_USD:.2f}")
    before, measured = spent_before(results, host)
    models = [m for m in MODELS if m not in measured]
    if not models:
        raise SystemExit("refused: every model is measured (no re-roll; a new configuration is a new "
                         "pre-registration)")
    left = HARD_CAP_USD - before
    plans = planned(models)
    upper = sum(reserve_usd(p["model"]) for p in plans)
    biggest = max(reserve_usd(p["model"]) for p in plans)
    print(f"cap ${HARD_CAP_USD:.2f} lifetime; spent by earlier runs ${before:.6f}; left ${left:.6f}; "
          f"live budget left ${live_left:.2f}")
    print(f"models {','.join(models)}{' (measured, skipped: ' + ','.join(sorted(measured)) + ')' if measured else ''}; "
          f"calls {len(plans)}; estimate upper ${upper:.6f}; max reserve per call ${biggest:.6f}")
    if upper > left:
        raise SystemExit(f"refused: the estimate ${upper:.6f} exceeds what is left of the cap ${left:.6f}")
    out.mkdir(mode=0o700)
    budget = {"cap_usd": HARD_CAP_USD, "spent_before_usd": round(before, 6), "left_usd": left,
              "estimate_upper_usd": round(upper, 6), "max_reserve_usd": round(biggest, 6),
              "live_left_usd": round(live_left, 6), "models": models, "probe": PROBE}
    write_new(out / "budget.json", json.dumps(budget, sort_keys=True) + "\n")
    run = {"models": models, "arms": [list(a) for a in ARMS], "files_sha256": files_sha256(here),
           "dry_run": dry_run, "commit": os.environ.get("THINKING_PROBE_COMMIT", "unknown"),
           "image_id": os.environ.get("THINKING_PROBE_IMAGE_ID", "none"), "max_output_tokens": MAX_OUTPUT_TOKENS,
           "probe": PROBE, "env_thinking": {m: thinking_env(m, ARMS[0][1]) for m in models}}
    write_new(out / "run.json", json.dumps(run, sort_keys=True, indent=1) + "\n")
    host_append(host, {"t": "start", "run": out.name, "estimate_upper_usd": round(upper, 6),
                       "commit": run["commit"], "models": models, "probe": PROBE})
    print(",".join(models))
    return models


def collect(out: Path, host: Path, stream: Iterable[str], dry_run: bool) -> Record:
    host = check_host_dir(host)
    models = json.loads((out / "budget.json").read_text("utf-8"))["models"]
    rows: list[Record] = []
    noise = 0
    with open_append(out / "spend.jsonl") as spend, open_append(out / "calls.jsonl") as calls_f:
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
                                       "reported": float(rep) if is_num(rep) else None}))
                calls_f.write(dump_line(msg))
            elif t == "skip":
                spend.write(dump_line({"t": "skip", "n": int(msg["n"]), "reason": str(msg["reason"])}))
            elif t == "end":
                spend.write(dump_line({"t": "end"}))
            elif t != "env":
                noise += 1
                continue
            rows.append(msg)
        spend.write(dump_line({"t": "eof"}))
    v = verdict_of(rows, models, dry_run)
    v["stdout_noise_lines"] = noise
    settled, counted = run_spend(out)
    v["spend"] = {"settled_usd": round(settled, 6), "counted_usd": round(counted, 6),
                  "reported_usd": round(reported_spend(out), 6)}
    write_new(out / "verdict.json", json.dumps(v, sort_keys=True, indent=1, ensure_ascii=False) + "\n")
    host_append(host, {"t": "end", "run": out.name, **v["spend"], "probe": PROBE,
                       "models": {m: r["outcome"] for m, r in v["models"].items()}})
    return v


def print_verdict(v: Mapping[str, Any]) -> None:
    """Codes, counts, USD and the recorded request fields (module docstring, Privacy)."""
    print(f"env {json.dumps(v['env'], sort_keys=True)} run_void {v['run_void']}")
    for c in v["calls"]:
        print(f"call {c['model']} {c['label']} {c['arm']} error {c['error']} thinking_settle {c['thinking_settle']} "
              f"thinking_model_usage {c['thinking_model_usage']} output {c['output_tokens']} requests {c['requests']} "
              f"request_thinking {json.dumps(c['request_thinking'], sort_keys=True)} "
              f"context_management_present {c['context_management_present']} "
              f"context_management {json.dumps(c['context_management'], sort_keys=True)} statuses {c['statuses']} "
              f"body_bytes {c['body_bytes']} max_tokens {c['max_tokens']} "
              f"blocks {json.dumps(c['blocks'], sort_keys=True)} usd {c['usd']} reported {c['reported_usd']} "
              f"wall_s {c['wall_s']} stop {c['stop_reason']} "
              f"response_thinking_tokens {c['response_thinking_tokens']} "
              f"temperature_present {c['temperature_present']} temperature {c['temperature']} "
              f"output_config {json.dumps(c['output_config'], sort_keys=True)} "
              f"anthropic_beta {json.dumps(c['anthropic_beta'])}")
    for m, r in v["models"].items():
        print(f"model {m} outcome {r['outcome']} fail {r['fail']} void {r['void']} between_tools_rejected "
              f"{r['between_tools_rejected']} context_management_rejected {r['context_management_rejected']}")
    print(f"spend settled_usd {v['spend']['settled_usd']} counted_usd {v['spend']['counted_usd']} reported_usd "
          f"{v['spend']['reported_usd']}")


def check_dry(v: Mapping[str, Any]) -> list[str]:
    """The dry run's expected outcome from the stub: both models pass with no fail or void code, both calls of each
    ran, each call sent exactly one request and it carried exactly thinking == {"type": "between_tools"} (the CLI's
    extra body reached the wire) and no clear_thinking edit (the stub answers such a request probe 2's 400; the check
    also reads the recorded edit types directly), spend settles."""
    missing = []
    for m in MODELS:
        r = v["models"].get(m, {})
        if r.get("outcome") != "pass" or r.get("fail") or r.get("void"):
            missing.append(f"{m}_{r.get('outcome')}:{r.get('fail')}{r.get('void')}")
    if sorted((c["model"], c["label"]) for c in v["calls"]) != sorted((m, lb) for m in MODELS for lb, _ in ARMS):
        missing.append("calls")
    for c in v["calls"]:
        if c["requests"] != 1 or c["request_thinking"] != [BETWEEN_TOOLS]:
            missing.append(f"request_{c['model']}_{c['label']}")
        if any(has_clear_thinking(t) for t in c["context_management_edits"]):
            missing.append(f"clear_thinking_{c['model']}_{c['label']}")
    if v["run_void"]:
        missing.append("run_void")
    if abs(v["spend"]["settled_usd"] - v["spend"]["counted_usd"]) > 1e-9:
        missing.append("spend_unsettled")
    return missing


def self_test(here: Path) -> None:
    repo = here.parents[1]
    # pricing.yaml agrees with RATES
    pricing = (repo / "server" / "src" / "reader" / "agent" / "pricing.yaml").read_text("utf-8")
    for model, rates in RATES.items():
        m = re.search(rf"^\s*{re.escape(model)}:\s*\{{(.*?)\}}", pricing, re.M)
        assert m, f"pricing.yaml has no {model} row"
        listed = {k: float(x) for k, x in re.findall(r"(\w+): ([0-9.]+)", m.group(1))}
        assert all(listed.get(k) == x for k, x in rates.items()), f"RATES differ from pricing.yaml for {model}"
    # SRV-AGENT bounds: versions, the recovery bound, the overhead
    spec = (repo / "spec" / "modules" / "SRV-AGENT.yaml").read_text("utf-8")
    assert f'sdk_version: "{SDK_VERSION}"' in spec and f'cli_version: "{CLI_VERSION}"' in spec, "version pins"
    assert re.search(r"cli_output_recovery_max: 3\b", spec) and REQUESTS_PER_CALL_MAX == 4, "recovery bound"
    assert re.search(rf"cli_overhead_tokens: {CLI_OVERHEAD_TOKENS}\b", spec), "cli overhead"
    assert re.search(r'claude-agent-sdk==' + re.escape(SDK_VERSION),
                     (repo / "server" / "pyproject.toml").read_text("utf-8")), "server pin"
    # the arm = today's shipped setting for these models (no capability override) + the extra body, nothing else
    from reader.agent import provider

    for m in MODELS:
        assert m not in provider.THINKING_OVERRIDE_MODELS, f"{m} is already in the shipped set"
        arm = thinking_env(m, ARM)
        added = {"CLAUDE_CODE_EXTRA_BODY", "CLAUDE_CODE_DISABLE_THINKING"}
        assert set(arm) == {"MAX_THINKING_TOKENS", *added}, "arm env keys"
        assert {k: x for k, x in arm.items() if k not in added} == provider.thinking_env(m), "base"
        assert json.loads(arm["CLAUDE_CODE_EXTRA_BODY"]) == {"thinking": {"type": "between_tools"}}, "extra body"
        assert arm["CLAUDE_CODE_DISABLE_THINKING"] == "1", "the CLI's bool parser reads 1 as true"
        # probe 2's arm, as it ran (run 20261206T145451Z): no DISABLE_THINKING
        assert set(thinking_env(m, "between_tools")) == {"MAX_THINKING_TOKENS", "CLAUDE_CODE_EXTRA_BODY"}, "probe 2"
    assert [a for _, a in ARMS] == [ARM, ARM] and PROBE == 3, "probe 3 plan"
    import claude_agent_sdk
    from claude_agent_sdk import _cli_version

    assert claude_agent_sdk.__version__ == SDK_VERSION and _cli_version.__cli_version__ == CLI_VERSION, "host SDK"
    # cost math
    assert abs(usd("claude-sonnet-5-5", {"cache_creation_input_tokens": 1_000_000}) - 4.0) < 1e-12
    assert abs(usd("claude-opus-5-5", {"cache_creation_input_tokens": 1_000_000, "cache_creation": {
        "ephemeral_5m_input_tokens": 1_000_000, "ephemeral_1h_input_tokens": 0}}) - 5.0) < 1e-12
    assert abs(usd("claude-opus-5-5", {"input_tokens": 10**6, "output_tokens": 10**6, "cache_read_input_tokens":
                                       10**6}) - 24.2) < 1e-9
    upper = sum(reserve_usd(p["model"]) for p in planned(MODELS))
    # 2 x 0.091040 (Sonnet only); probe 1's run counted $0.0117 of the $1.00 lifetime cap and probe 2's $0, $0.9883
    # left
    assert MODELS == ("claude-sonnet-5-5",), "probe 3: Sonnet only"
    assert abs(upper - 0.18208) < 1e-9 and upper <= HARD_CAP_USD - 0.0117, f"the upper estimate {upper} fits"
    # the paid run needs the owner's line to grant "probe 3's <n>" on the same physical line (ASCII apostrophe); the
    # live file is not asserted here: run.sh runs self-test first, and the owner's decision changes that file
    assert probe_permitted("  thinking_probe_by_agent: \"owner: probe 1's 3, probe 2's 2 and probe 3's 2\"\n")
    assert not probe_permitted("  other_by_agent: \"probe 3's 2\"\n"), "only the thinking-probe line counts"
    assert not probe_permitted("  thinking_probe_by_agent: \"probe 1's 3 and probe 2's 2 (5 calls, all used)\"\n")
    assert not probe_permitted("  thinking_probe_by_agent: \"probe 2's 2; probe 3 not allowed\"\n"), "a negative"
    # documented, fail-safe negative: a grant wrapped onto a continuation line is not read
    assert not probe_permitted("  thinking_probe_by_agent: \"probe 2's 2,\n    and probe 3's 2\"\n"), "wrapped"
    # each reserve covers four responses at the cap, even when every input is charged at the 1h write rate
    for m in (*MODELS, OPUS):
        worst = sum(usd(m, {"cache_creation_input_tokens": math.ceil((nbytes(SYSTEM) + nbytes(PROMPT)) * 0.6
                                                                     + CLI_OVERHEAD_TOKENS + k * 1224),
                            "output_tokens": MAX_OUTPUT_TOKENS}) for k in range(4))
        assert worst <= reserve_usd(m) + 1e-6, f"reserve {m}"
    assert charge({"reported_usd": 0.01, "requests": []}, 0.5) == 0.01
    assert charge({"error": "ProcessError", "requests": []}, 0.5) == 0.5, "failed, nothing seen: reserve"
    assert charge({"error": "x", "requests": [{"forwarded": True, "settled": True, "usd": 0.0, "status": 400}]},
                  0.5) == 0.0, "a 400 bills nothing"
    assert charge({"requests": [{"forwarded": True, "settled": False}]}, 0.5) == 0.5, "unsettled: reserve"
    assert charge({"reported_usd": 0.01, "requests": [{"forwarded": True, "settled": True, "usd": 0.02}]},
                  0.5) == 0.02, "the larger figure"
    # thinking as the settle path reads it
    assert settle_thinking({"output_tokens_details": {"thinking_tokens": 0}}) == 0
    assert settle_thinking({"output_tokens": 3}) is None and settle_thinking(None) is None
    assert model_usage_thinking({"m": {"thinkingTokens": 7}, "n": {"thinkingTokens": 1}}) == 8

    # the verdict on synthetic rows
    env = {"t": "env", "sdk": SDK_VERSION, "cli": CLI_VERSION}
    bt = dict(BETWEEN_TOOLS)
    dis = {"type": "disabled"}
    BT = ARM

    def req(thinking: Any, status: int = 200, blocks: Mapping[str, int] | None = None, ts: int | None = 0,
            error_type: str | None = None,
            error_message: str = 'thinking type "between_tools" is not supported on this model',
            edits: list[str] | None = None) -> Record:
        r: Record = {"forwarded": True, "settled": True, "thinking": thinking, "status": status,
                     "blocks": dict(blocks or {"text": 1}), "usd": 0.001, "context_management_edits": edits,
                     "context_management_present": edits is not None}
        if status == 200:
            r["usage"] = {"output_tokens": 10 + (ts or 0)}
            if ts is not None:
                r["usage"]["output_tokens_details"] = {"thinking_tokens": ts}
        else:
            r["error_type"] = error_type or {400: "invalid_request_error", 401: "authentication_error",
                                             404: "not_found_error", 529: "overloaded_error"}.get(status, "api_error")
            r["error_message"] = error_message
        return r

    def call(label: str, reqs: list[Record], ts: int | None = 0, error: str | None = None,
             result_model: str | None = "same", model: str = "claude-sonnet-5-5") -> Record:
        return {"t": "call", "n": 0, "model": model, "label": label, "arm": BT, "requests": reqs,
                "thinking_settle": ts, "error": error, "usd": 0.001,
                "result_model": model if result_model == "same" else result_model}

    S = "claude-sonnet-5-5"

    def outcome(b1: Record | None, b2: Record | None) -> Record:
        rows = [env, *[x for x in (b1, b2) if x is not None], {"t": "end"}]
        r: Record = verdict_of(rows, [S], False)["models"][S]
        return r

    ok1, ok2 = call("B1", [req(bt)]), call("B2", [req(bt)])
    rejected = call("B2", [req(bt, status=400), req(bt, status=400)], ts=0, error="ResultError",
                    result_model="<synthetic>")
    assert outcome(ok1, ok2)["outcome"] == "pass", "pass"
    r = outcome(ok1, rejected)
    assert r["outcome"] == "fail" and r["fail"] == ["between_tools_rejected"] and r["void"] == [], "400 on the arm"
    assert r["between_tools_rejected"] and not r["context_management_rejected"], "flag"
    # probe 2's 400 (it names clear_thinking and thinking): context_management_rejected, not between_tools_rejected
    p2 = "`clear_thinking_20251015` strategy requires `thinking` to be enabled or adaptive"
    r = outcome(ok1, call("B2", [req(bt, status=400, error_message=p2)] * 2, error="ResultError"))
    assert r["outcome"] == "fail" and r["fail"] == ["context_management_rejected"], "a context-management 400"
    assert r["context_management_rejected"] and not r["between_tools_rejected"], "cm flag"
    r = outcome(ok1, call("B2", [req(bt, status=400, error_message="context_management: edits must not be empty")],
                          error="ResultError"))
    assert r["fail"] == ["context_management_rejected"], "a 400 naming context_management"
    r = outcome(ok1, call("B2", [req(bt, status=400, error_message="beta context-management-2025-06-27 needs edits")],
                          error="ResultError"))
    assert r["fail"] == ["context_management_rejected"], "a 400 naming the beta"
    # Opus's run-2 400 names the value: between_tools_rejected
    r = outcome(ok1, call("B2", [req(bt, status=400, error_message='"thinking.type.between_tools" is not supported '
                                     'for this model.')], error="ResultError"))
    assert r["fail"] == ["between_tools_rejected"], "the value refused"
    # the CLI still added the edit (the env did not work): a measured fail of the configuration, with the 400 too
    r = outcome(ok1, call("B2", [req(bt, status=400, error_message=p2, edits=["clear_thinking_20251015"])],
                          error="ResultError"))
    assert r["fail"] == ["clear_thinking_sent", "context_management_rejected"], "edit on the wire and refused"
    r = outcome(ok1, call("B2", [req(bt, edits=["clear_thinking_20251015"])]))
    assert r["outcome"] == "fail" and r["fail"] == ["clear_thinking_sent"], "edit on the wire, answered 200"
    # another edit (tool-result clearing) is reported, not judged
    assert outcome(ok1, call("B2", [req(bt, edits=["clear_tool_uses_20250919"])]))["outcome"] == "pass", "other edit"
    assert edit_types({"edits": [{"type": "clear_thinking_20251015", "keep": "all"}]}) == ["clear_thinking_20251015"]
    assert edit_types(None) is None and edit_types({"edits": "x"}) is None and edit_types({"edits": []}) == []
    # the stub: probe 2's request is refused as the API did; probe 3's is answered without thinking
    cm2 = {"edits": [{"type": "clear_thinking_20251015", "keep": "all"}]}
    assert stub_response({"model": S, "thinking": bt, "context_management": cm2})[0] == 400, "stub: probe 2"
    assert stub_response({"model": S, "thinking": bt})[0] == 200, "stub: probe 3"
    assert stub_response({"model": S, "thinking": {"type": "adaptive"}, "context_management": cm2})[0] == 200
    assert stub_response({"model": OPUS, "thinking": bt})[0] == 400, "stub: Opus refuses the value (run 2)"
    r = outcome(ok1, call("B2", [req(bt, status=400, error_type="api_error")], error="ResultError"))
    assert r["outcome"] == "void" and r["void"] == ["upstream_4xx:400"] and r["fail"] == [], "400 of another type"
    # an account error with the same status and type never becomes a measured fail
    credit = "Your credit balance is too low to access the Anthropic API."
    r = outcome(call("B1", [req(bt, status=400, error_message=credit)] * 2, error="ResultError"),
                call("B2", [req(bt, status=400, error_message=credit)] * 2, error="ResultError"))
    assert r["outcome"] == "void" and r["void"] == ["upstream_4xx:400"] and r["fail"] == [], "credit balance: void"
    r = outcome(ok1, call("B2", [req(bt, status=400, error_message="")], error="ResultError"))
    assert r["outcome"] == "void" and r["void"] == ["upstream_4xx:400"], "400 with no message: void"
    assert outcome(ok1, call("B2", [req(bt, ts=12)], ts=12))["fail"] == ["thinking_nonzero"], "per response"
    assert outcome(ok1, call("B2", [req(bt)], ts=7))["fail"] == ["thinking_nonzero"], "settle path"
    assert "thinking_nonzero" in outcome(ok1, call("B2", [req(bt, blocks={"thinking": 1, "text": 1})]))["fail"]
    assert "thinking_nonzero" in outcome(ok1, call("B2", [req(bt, blocks={"redacted_thinking": 1})]))["fail"]
    # the extra body did not reach the wire: the CLI's own field (adaptive), none, or `disabled`
    adaptive = {"type": "adaptive", "display": "updates"}
    assert outcome(ok1, call("B2", [req(adaptive)]))["fail"] == ["request_not_between_tools"], "extra body inert"
    assert outcome(ok1, call("B2", [req(None)]))["fail"] == ["request_not_between_tools"], "no field"
    assert outcome(ok1, call("B2", [req(bt | {"budget_tokens": 1})]))["fail"] == ["request_not_between_tools"]
    r = outcome(ok1, call("B2", [req(dis, status=400)], error="ResultError"))
    assert r["outcome"] == "fail" and r["fail"] == ["request_not_between_tools"], "disabled on the wire"
    assert outcome(ok1, call("B2", [req(bt)], ts=None))["fail"] == ["thinking_unreported"], "settle path absent"
    assert outcome(ok1, call("B2", [req(bt, ts=None)]))["fail"] == ["thinking_unreported"], "response count absent"
    r = outcome(ok1, call("B2", [req(bt), req(bt)]))
    assert r["outcome"] == "fail" and r["fail"] == ["multiple_requests"], "two 200s: the CLI re-requested"
    r = outcome(ok1, call("B2", [req(bt, status=529)], ts=None, error="upstream_retry"))
    assert r["outcome"] == "void" and r["void"] == ["transient"], "529 only: void"
    r = outcome(ok1, call("B2", [], ts=None, error="ProcessError"))
    assert r["outcome"] == "void" and r["void"] == ["harness_error:ProcessError"], "nothing reached the API: void"
    r = outcome(ok1, call("B2", [req(bt)], ts=0, error="ProcessError"))
    assert r["outcome"] == "fail" and r["fail"] == ["other_error:ProcessError"], "API answered, call failed: fail"
    # an expired token (401) or an unknown model id (404) is never a measured fail
    for st in (401, 403, 404):
        r = outcome(call("B1", [req(bt, status=st)], error="ResultError"),
                    call("B2", [req(bt, status=st)], error="ResultError"))
        assert r["outcome"] == "void" and r["void"] == [f"upstream_4xx:{st}"] and r["fail"] == [], f"{st}: void"
    r = outcome(ok1, call("B2", [req(bt, status=529), req(bt)], ts=0))
    assert r["outcome"] == "void" and r["void"] == ["response_unverified"], "a non-200 inside a success"
    unparsed = req(bt) | {"usage": {}, "settled": False}
    assert outcome(ok1, call("B2", [unparsed]))["void"] == ["response_unverified"], "unparsed 200"
    r = outcome(ok1, call("B2", [req(bt, status=529), req(bt)], ts=None))
    assert r["outcome"] == "void" and r["fail"] == [], "unobserved and unreported: void, not thinking_unreported"
    assert outcome(ok1, None)["void"] == ["calls_missing"], "a missing call: void"
    v = verdict_of([env, ok1, {"t": "skip", "n": 1, "model": S, "label": "B2", "arm": BT, "reason": "cap"},
                    {"t": "end"}], [S], False)
    assert v["models"][S]["void"] == ["calls_missing:cap"], "cap skip"
    assert "model_mismatch" in outcome(call("B1", [req(bt)], result_model="claude-haiku-5-5"), ok2)["void"]
    assert outcome(call("B1", [req(bt)], result_model=None), ok2)["void"] == ["model_unverified"]
    assert outcome(ok1, call("B2", [], ts=0))["void"] == ["no_request_seen"]
    refused = {"forwarded": False, "settled": False, "refused": "model", "thinking": bt}
    r = outcome(ok1, call("B2", [refused, req(bt)]))
    assert r["outcome"] == "void" and r["void"] == ["proxy_refused:model"], "a refused side request: void"
    v = verdict_of([{"t": "env", "sdk": "0.2.186", "cli": CLI_VERSION}, ok1, ok2, {"t": "end"}], [S], False)
    assert v["models"][S]["outcome"] == "void" and v["run_void"] == ["sdk_or_cli_version"], "wrong SDK: void"
    v = verdict_of([env, ok1, ok2], [S], False)
    assert v["models"][S]["outcome"] == "void" and v["run_void"] == ["stream_incomplete"], "stream incomplete"
    bad = call("B1", [req(bt, ts=5)], ts=5)
    v = verdict_of([{"t": "env", "sdk": "0.2.186", "cli": CLI_VERSION}, bad, ok2, {"t": "end"}], [S], False)
    assert v["models"][S]["outcome"] == "void", "a run-level void outranks a measured fail"
    assert outcome(bad, call("B2", [], ts=None, error="ProcessError"))["outcome"] == "fail", "fail outranks void"
    connect_fail = {"forwarded": True, "settled": True, "thinking": bt, "status": None, "usd": 0.0,
                    "error_type": "connect:OSError"}
    assert charge({"error": "ResultError", "requests": [connect_fail]}, 0.5) == 0.0, "connect failure: $0"
    r = outcome(ok1, call("B2", [connect_fail], ts=0, error="ResultError"))
    assert r["outcome"] == "void" and r["void"] == ["harness_error:ResultError"], "connect failure: void"
    # the dry-run check accepts exactly the expected stub outcome
    good = verdict_of([env, *[call(lb, [req(bt)], model=m) for m in MODELS for lb, _ in ARMS], {"t": "end"}],
                      list(MODELS), True)
    good["spend"] = {"settled_usd": 0.004, "counted_usd": 0.004}
    assert check_dry(good) == [], "dry check: pass"
    good["calls"][1]["context_management_edits"] = [["clear_thinking_20251015"]]
    assert check_dry(good) == ["clear_thinking_claude-sonnet-5-5_D2"], "dry check: the edit on the wire"
    good["calls"][0]["request_thinking"] = [adaptive]
    assert check_dry(good) != [], "dry check: the wire field"

    # the cap loop
    rows: list[Record] = []
    run_calls(planned(MODELS), 0.0, lambda p, b: {"requests": []}, rows.append)
    assert [r["t"] for r in rows] == ["skip"] * 2 + ["end"], "nothing left: every call skipped"
    rows = []
    left = run_calls(planned(MODELS), upper, lambda p, b: {"requests": [], "error": "ProcessError"}, rows.append)
    assert sum(1 for r in rows if r["t"] == "call") == 2 and left >= -1e-9, "the upper estimate admits both"
    assert all(r["env_thinking"] == thinking_env(r["model"], BT) for r in rows if r["t"] == "call"), "env recorded"

    # spend accounting
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        host = Path(tmp) / "host"
        host.mkdir(mode=0o700)
        empty = Path(tmp) / "empty"
        empty.mkdir()
        assert spent_before(empty, host) == (0.0, set())
        host_append(host, {"t": "start", "run": "20980101T000000Z", "estimate_upper_usd": 0.8})
        assert spent_before(empty, host) == (0.8, set()), "start only: the whole estimate"
        host_append(host, {"t": "end", "run": "20980101T000000Z", "counted_usd": 0.3,
                           "models": {S: "pass", "claude-opus-5-5": "void"}, "probe": PROBE})
        assert spent_before(empty, host) == (0.3, {S}), "measured sonnet; opus may run again"
        # probe 1's rows carry no `probe` key: their spend counts against the cap, their measured models do not
        # block this probe (run 20261205T212903Z: both models fail, $0.0117)
        host_append(host, {"t": "start", "run": "20261205T212903Z", "estimate_upper_usd": 0.81936})
        host_append(host, {"t": "end", "run": "20261205T212903Z", "counted_usd": 0.0117,
                           "models": {S: "fail", "claude-opus-5-5": "fail"}})
        s, mset = spent_before(empty, host)
        assert abs(s - 0.3117) < 1e-12 and mset == {S}, "probe 1 rows: spend counted, models not measured here"
        # probe 2's rows carry `probe: 2` (run 20261206T145451Z: both models fail, $0): not measured in probe 3
        host_append(host, {"t": "start", "run": "20261206T145451Z", "estimate_upper_usd": 0.54624, "probe": 2})
        host_append(host, {"t": "end", "run": "20261206T145451Z", "counted_usd": 0.0, "probe": 2,
                           "models": {S: "fail", "claude-opus-5-5": "fail"}})
        s, mset = spent_before(empty, host)
        assert abs(s - 0.3117) < 1e-12 and mset == {S}, "probe 2 rows: spend counted, models not measured here"
        # the committed results of probes 1 and 2 (copied by run id, so later runs of probe 3 in results/ do not change
        # this check; the live directory is prepare's job): $0.0117 counted, no model measured in probe 3
        import shutil

        earlier = Path(tmp) / "earlier"
        earlier.mkdir()
        for rid in ("20261205T212903Z", "20261206T145451Z"):
            shutil.copytree(here / "results" / rid, earlier / rid)
        s, mset = spent_before(earlier, Path(tmp) / "nohost")
        assert abs(s - 0.0117) < 1e-9 and mset == set(), f"committed results: {s} {mset}"
        d = Path(tmp) / "20990101T000000Z"
        d.mkdir()
        write_new(d / "budget.json", json.dumps({"estimate_upper_usd": 0.5, "max_reserve_usd": 0.2}))
        assert run_spend(d) == (0.0, 0.5)
        killed = [{"t": "start", "n": 0, "reserve_usd": 0.2}, {"t": "call", "n": 0, "usd": 0.004},
                  {"t": "start", "n": 1, "reserve_usd": 0.2}]
        (d / "spend.jsonl").write_text("".join(dump_line(x) for x in killed) + '{"t": "ca', "utf-8")
        s, c = run_spend(d)
        assert abs(s - 0.004) < 1e-12 and abs(c - 0.404) < 1e-12, "killed run"
        (d / "verdict.json").write_text(json.dumps({"models": {"claude-opus-5-5": {"outcome": "fail"}}}), "utf-8")
        assert spent_before(Path(tmp), host)[1] == {S}, "a local probe-1 verdict does not block this probe"
        (d / "verdict.json").write_text(
            json.dumps({"probe": PROBE, "models": {"claude-opus-5-5": {"outcome": "fail"}}}), "utf-8")
        assert spent_before(Path(tmp), host)[1] == {S, "claude-opus-5-5"}, "local measured run"
    print(f"self-test ok (upper estimate ${upper:.6f}; reserves "
          + ", ".join(f"{m} ${reserve_usd(m):.6f}" for m in MODELS) + ")")


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("self-test")
    pp = sub.add_parser("prepare")
    for a in ("--out", "--results", "--host", "--progress"):
        pp.add_argument(a, required=True)
    pp.add_argument("--dry-run", action="store_true")
    pc = sub.add_parser("call")
    pc.add_argument("--models", required=True)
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
        elif args.cmd == "call":  # pragma: no cover - container only
            models = [m for m in args.models.split(",") if m]
            assert models and all(m in MODELS for m in models), "models"

            def emit(msg: Record) -> None:
                sys.stdout.write(dump_line(msg))
                sys.stdout.flush()

            import claude_agent_sdk
            from claude_agent_sdk import _cli_version

            dry = os.environ.get("THINKING_PROBE_DRY") == "1"
            emit({"t": "env", "sdk": claude_agent_sdk.__version__, "cli": _cli_version.__cli_version__, "dry": dry})
            state = start_proxy(dry)
            run_calls(planned(models), float(os.environ["CAP_REMAINING"]), make_container_caller(state), emit)
        elif args.cmd == "spent":
            settled, counted = run_spend(Path(args.out))
            print(f"{settled:.6f} {counted:.6f}")
        else:
            import signal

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
