"""SRV-OBS [live] (spec/modules/SRV-OBS.yaml, test levels): the traces dashboard against `reader up`.

Run by e2e/live/obs.sh (as `python -I`). Prints one `PASS name`, `FAIL name<TAB>detail` or `SKIP name<TAB>why` line
per check, then `fails=N`; details are status codes, counts and span names only, never a cookie, token or trace
content.

Sessions: one owner row and one `live-check` learner row, each inserted and deleted by its id hash only through the
live library's psql helper; the owner's passkeys and other sessions are never touched (no OWNER_RESET_SQL).
Caddy's public root is read the way `reader trust` reads it and used for this run's TLS only.

Zero credit unless --with-credit: then one tutor question carrying a canary is asked (it stays in the owner's tutor
history), and its trace is checked for the job → agent.call → claude_code.interaction → claude_code.llm_request
chain, VEC-OBS-2's keys and the canary's absence (the live stack has no stub provider).

FR-OBS-36 [live] (V.kl-live): one owner `find` with a canary in the query, zero credit under the shipped policy's
`gate.mode: never_judge` (another gate mode skips it unless --with-credit); its trace must hold the find subtree with
documents, be found by `?q=<policy_version>` and never hold the canary.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import time
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import httpx
from ruamel.yaml import YAML

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from passkey_check import psql  # noqa: E402
from plan_live import session_sql  # noqa: E402
import web_live  # noqa: E402

DASH = "https://localhost:8443"
APP = "https://localhost"
COOKIE = "__Host-reader_session"
LEARNER = "live-check"
SESSION_TTL_MIN = 30
NFR_OBS_1_S = 30  # SRV-OBS NFR-OBS-1: a finished job's trace is visible within 30 s
# The find's full-text searches look at traces started from 300 s before the request (by the host's clock) on: the
# trace's timestamp is the api container's clock, and Docker Desktop's VM clock can lag the host after a sleep.
SEARCH_SLACK_S = 300
SAMPLE = 20  # summary trace ids opened against MLflow
VEC_OBS_2 = HERE.parents[2] / "spec" / "fixtures" / "SRV-OBS" / "cli-span-keys.yaml"
CHAIN = ("job tutor.answer", "agent.call", "claude_code.interaction", "claude_code.llm_request")
VEC_OBS_4 = HERE.parents[2] / "spec" / "fixtures" / "SRV-OBS" / "analytics.yaml"
OURS_RESOURCE = {"service.name", "service.version"}  # FR-OBS-1's resource on our spans


def unknown_trace_tags(
    tag_keys: Iterable[str], resource_keys: Iterable[str], ours_resource: Iterable[str], trace_tags: Iterable[str]
) -> set[str]:
    """The trace tags that are none of: an MLflow tag (`mlflow.` prefix), a VEC-OBS-2 resource key, a FR-OBS-1
    resource key or a VEC-OBS-4 trace tag (FR-OBS-12 d)."""
    allowed = {*resource_keys, *ours_resource, *trace_tags}
    return {k for k in tag_keys if not k.startswith("mlflow.")} - allowed
BLOCKED = (
    "/v1/traces",
    "/V1/traces",
    "//gateway/x",
    "/mcp",
    "/api/2.0/mlflow/gateway/x",
    "/api/3.0/mlflow/gateway/secrets/create",
    "/ajax-api//3.0/mlflow/assistant/x",
    "/ajax-api/3.0/mlflow/assistant/sessions/abc/stream",
    "/ajax-api/2.0/mlflow/gateway-proxy/v1/chat",
)
fails = 0


def rep(ok: bool, name: str, detail: str = "") -> bool:
    global fails
    fails += 0 if ok else 1
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f"\t{detail}" if detail and not ok else ""), flush=True)
    return ok


def skip(name: str, why: str) -> None:
    """A check that could not run on this stack's data: counted apart by obs.sh, never a silent pass."""
    print(f"SKIP {name}\t{why}", flush=True)


def guarded(name: str, fn: Any, *args: Any, **kwargs: Any) -> Any:
    """Run one group of checks; an exception (a timeout, an unexpected body) is a FAIL line naming the group and the
    exception's type only, and the next group still runs (cleanup runs in main's `finally` either way)."""
    try:
        return fn(*args, **kwargs)
    except Exception as e:  # every failure is a FAIL line, never a traceback after PASS lines
        rep(False, f"{name} ran to the end", type(e).__name__)
        return None


def info(obj: Any) -> None:
    print(f"INFO {json.dumps(obj)}", flush=True)


def _token() -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip("=")


def learner_sql(token: str) -> tuple[str, str]:
    """The INSERT and the DELETE of this run's learner session, by its id hash only."""
    h = hashlib.sha256(token.encode("utf-8")).hexdigest()
    insert = (
        "INSERT INTO sessions (id_sha256, owner_id, expires_at) "
        f"SELECT decode('{h}', 'hex'), id, now() + interval '{SESSION_TTL_MIN} minutes' FROM users "
        f"WHERE handle = '{LEARNER}' AND role = 'learner';"
    )
    return insert, f"DELETE FROM sessions WHERE id_sha256 = decode('{h}', 'hex');"


def one_row(project: str, sql: str) -> bool:
    """The statement ran and touched exactly one row (psql's command tag)."""
    code, out = psql(project, sql)
    return code == 0 and out.strip().splitlines()[-1:] in (["INSERT 0 1"], ["DELETE 1"])


def gate_checks(c: httpx.Client, owner: str, learner: str) -> None:
    def st(path: str, cookie: str | None = None, method: str = "GET", **headers: str) -> int:
        h = {k.replace("_", "-"): v for k, v in headers.items()}
        if cookie:
            h["Cookie"] = f"{COOKIE}={cookie}"
        return c.request(method, DASH + path, headers=h).status_code

    rep(st("/") == 401, "8443 / without a cookie is 401", str(st("/")))
    rep(st("/", learner) == 403, "8443 / with a learner session is 403", str(st("/", learner)))
    s = st("/", owner)
    rep(200 <= s < 300, "8443 / with the owner session is 2xx", str(s))
    cases = [
        ("owner + foreign Origin", {"Origin": "https://evil.example"}, "GET", "/"),
        ("owner + Origin https://localhost", {"Origin": APP}, "GET", "/"),
        ("owner + Origin in upper case", {"Origin": "HTTPS://LOCALHOST:8443"}, "POST", "/x"),
        ("owner POST without Origin", {}, "POST", "/ajax-api/2.0/mlflow/experiments/search"),
        ("owner cross-site navigation",
         {"Sec_Fetch_Site": "cross-site", "Sec_Fetch_Mode": "navigate", "Sec_Fetch_Dest": "document"}, "GET", "/"),
        ("owner same-site fetch",
         {"Sec_Fetch_Site": "same-site", "Sec_Fetch_Mode": "cors", "Sec_Fetch_Dest": "empty"}, "GET", "/"),
        ("owner same-site image",
         {"Sec_Fetch_Site": "same-site", "Sec_Fetch_Mode": "no-cors", "Sec_Fetch_Dest": "image"}, "GET", "/"),
    ]
    for name, headers, method, path in cases:
        s = st(path, owner, method, **headers)
        rep(s == 403, f"8443 {name} is 403", str(s))
    nav = {"Sec_Fetch_Site": "same-site", "Sec_Fetch_Mode": "navigate", "Sec_Fetch_Dest": "document"}
    s = st("/", owner, **nav)
    rep(200 <= s < 300, "8443 owner same-site top-level navigation is 2xx", str(s))
    for path in BLOCKED:
        r = c.get(DASH + path, headers={"Cookie": f"{COOKIE}={owner}"})
        rep(r.status_code == 404 and r.content == b"", f"8443 blocked path {path} is Caddy's empty 404", str(r.status_code))
    r = c.get(DASH + "/", headers={"Cookie": f"{COOKIE}={owner}"})
    leaked = [h for h in r.headers if h.lower() == "set-cookie" or h.lower().startswith("access-control-")]
    rep(not leaked, "8443 carries no Set-Cookie or Access-Control-*", ",".join(leaked))
    rep("content-security-policy" in r.headers, "8443 carries the dashboard CSP")


def get_trace(c: httpx.Client, owner: str, trace_id: str) -> dict[str, Any] | None:
    """MLflow's v3 trace (`trace.spans`), or None; `trace_id` with or without its `tr-` prefix."""
    tid = trace_id if trace_id.startswith("tr-") else f"tr-{trace_id}"
    r = c.get(f"{DASH}/ajax-api/3.0/mlflow/traces/get", params={"trace_id": tid},
              headers={"Cookie": f"{COOKIE}={owner}"})
    body = r.json() if r.status_code == 200 else {}
    return body if (body.get("trace") or {}).get("spans") else None


def search_traces(c: httpx.Client, owner: str, n: int = 50) -> list[dict[str, Any]]:
    r = c.post(f"{DASH}/ajax-api/3.0/mlflow/traces/search",
               headers={"Cookie": f"{COOKIE}={owner}", "Origin": DASH},
               json={"locations": [{"type": "MLFLOW_EXPERIMENT", "mlflow_experiment": {"experiment_id": "0"}}],
                     "max_results": n, "order_by": ["timestamp_ms DESC"]})
    return list(r.json().get("traces", [])) if r.status_code == 200 else []


def summary_checks(c: httpx.Client, owner: str, learner: str) -> list[str]:
    s = c.get(f"{APP}/api/obs/summary", headers={"Cookie": f"{COOKIE}={learner}"}).status_code
    rep(s == 403, "/api/obs/summary as a learner is 403", str(s))
    r = c.get(f"{APP}/api/obs/summary", headers={"Cookie": f"{COOKIE}={owner}"})
    if not rep(r.status_code == 200, "/api/obs/summary as the owner is 200", str(r.status_code)):
        return []
    body = r.json()
    ids: list[str] = []
    for run in body["compile_runs"]:
        ids += [s["trace_id"] for s in run["steps"] if s["trace_id"]]
    ids += [q["trace_id"] for q in body["tutor"]["slowest"] if q["trace_id"]]
    for group in body["failures"]["jobs"] + body["failures"]["tutor"]:
        ids += group["trace_ids"]
    ids += [row["trace_id"] for row in body["ingest"]["rows"] if row["trace_id"]]
    ids = list(dict.fromkeys(ids))
    name = "summary trace ids open existing MLflow traces (FR-OBS-10)"
    if not ids:
        skip(name, "the summary gives no trace id (no traced job in the window)")
        return []
    sample = ids[:SAMPLE]
    missing = [t for t in sample if get_trace(c, owner, t) is None]
    rep(not missing, f"the first {len(sample)} of {len(ids)} {name}", f"{len(missing)} missing")
    return sample


def dashboard_target(c: httpx.Client, owner: str) -> str | None:
    """The newest trace MLflow holds (request traces exist at zero credit): the detail, CSP and UI-write target."""
    found = search_traces(c, owner, 5)
    target = found[0]["trace_id"] if found else None
    rep(target is not None and get_trace(c, owner, target) is not None,
        "MLflow's traces/search returns a trace that opens")
    return target


def _keys(attributes: Any) -> set[str]:
    if isinstance(attributes, dict):
        return set(attributes)
    return {a.get("key", "") for a in attributes or [] if isinstance(a, dict)}


def credit_checks(c: httpx.Client, owner: str) -> None:
    """--with-credit: one tutor question (spends Agent SDK credit; the question stays in the tutor history)."""
    h = {"Cookie": f"{COOKIE}={owner}", "Origin": APP}
    lessons = c.get(f"{APP}/api/lessons", headers=h).json().get("lessons", [])
    # GET /api/lessons (FR-LESSON-7) names the id `lesson_id`; a lesson with a revision has `latest_sha256`.
    lesson = next((x for x in lessons if x.get("latest_sha256")), lessons[0] if lessons else None)
    if not rep(lesson is not None, "credit: a lesson exists to ask about"):
        return
    canary = "obscanary-" + secrets.token_hex(6)
    asked = time.time()
    r = c.post(f"{APP}/api/lessons/{lesson['lesson_id']}/ask", headers=h, json={"question": f"What is a block? ({canary})"})
    if not rep(r.status_code == 202, "credit: the question is accepted", str(r.status_code)):
        return
    qid = r.json()["question_id"]
    state = "queued"
    deadline = time.time() + 300
    while state in ("queued", "running") and time.time() < deadline:
        time.sleep(3)
        q = c.get(f"{APP}/api/lessons/{lesson['lesson_id']}/questions/{qid}", headers=h)
        state = q.json().get("state", "?") if q.status_code == 200 else "?"
    finished = time.time()
    rep(state == "answered", "credit: the question is answered", state)
    trace: dict[str, Any] | None = None
    while trace is None and time.time() < finished + NFR_OBS_1_S:
        for t in search_traces(c, owner):
            got = get_trace(c, owner, t["trace_id"])
            spans = (got or {}).get("trace", {}).get("spans", [])
            roots = [s for s in spans if not s.get("parent_span_id") and s.get("name") == CHAIN[0]]
            if roots and int(roots[0].get("start_time_unix_nano", 0)) >= int((asked - 5) * 1e9):
                trace = got
                break
        if trace is None:
            time.sleep(2)
    if not rep(trace is not None, f"credit: a `{CHAIN[0]}` trace within {NFR_OBS_1_S} s (NFR-OBS-1)"):
        return
    spans = trace["trace"]["spans"]
    by_id = {s["span_id"]: s for s in spans}
    info({"span_names": sorted({s["name"] for s in spans})[:20]})
    for parent, child in zip(CHAIN, CHAIN[1:], strict=False):
        kids = [s for s in spans if s["name"] == child]
        ok = bool(kids) and all(by_id.get(s.get("parent_span_id"), {}).get("name") == parent for s in kids)
        rep(ok, f"credit: {child} is a child of {parent}")
    # FR-OBS-6 (c): the CLI's spans under the real account stay within VEC-OBS-2 (names, attribute and resource keys).
    vec = YAML(typ="safe").load(VEC_OBS_2.read_text(encoding="utf-8"))
    cli = [s for s in spans if s["name"].startswith("claude_code.")]
    names = {s["name"] for s in cli}
    rep(names <= set(vec["spans"]), "credit: the CLI's span names are in VEC-OBS-2", ",".join(sorted(names - set(vec["spans"]))))
    extra: set[str] = set()
    for s in cli:
        allowed = set(vec["spans"].get(s["name"], {}).get("keys", []))
        extra |= {k for k in _keys(s.get("attributes")) if not k.startswith("mlflow.")} - allowed
    rep(not extra, "credit: the CLI's span attribute keys are in VEC-OBS-2", ",".join(sorted(extra)[:10]))
    tags = _keys((trace["trace"].get("trace_info") or {}).get("tags") or {})
    tag_vec = YAML(typ="safe").load(VEC_OBS_4.read_text(encoding="utf-8"))
    unknown = unknown_trace_tags(tags, vec["resource_keys"], OURS_RESOURCE, tag_vec["trace_tags"])
    rep(not unknown, "credit: the trace's tags are VEC-OBS-4 trace tags or VEC-OBS-2/FR-OBS-1 resource keys",
        ",".join(sorted(unknown)))
    rep(canary not in json.dumps(trace), "credit: the canary is absent from the trace JSON")
    # FR-OBS-12 (e): the job.session marker made the lesson the trace's session, not the CLI's own session id.
    meta = (trace["trace"].get("trace_info") or {}).get("trace_metadata") or {}
    rep(meta.get("mlflow.trace.session") == lesson["lesson_id"], "credit: the trace's session is the lesson id",
        str(meta.get("mlflow.trace.session")))
    cost_oracle(trace, "credit: ")


def _attr(span: dict[str, Any], key: str) -> Any:
    raw = span.get("attributes") or {}
    if isinstance(raw, list):
        raw = {a.get("key"): next(iter((a.get("value") or {}).values()), None) for a in raw if isinstance(a, dict)}
    value = raw.get(key)
    if isinstance(value, dict) and isinstance(value.get("values"), list):  # MLflow 3.18's kvlist
        return {i["key"]: next(iter(i["value"].values())) for i in value["values"]}
    if isinstance(value, str) and value[:1] == "{":
        return json.loads(value)
    return value


def cost_oracle(trace: dict[str, Any], prefix: str = "") -> bool:
    """FR-OBS-12 (c), the catalog oracle: reader-mlflow's zero catalog prices every CLI `llm_request` at 0, so the
    trace's cost is the ledger's `agent.call` amounts only. False when the trace has no CLI span."""
    spans = trace["trace"]["spans"]
    llm = [s for s in spans if s.get("name") == "claude_code.llm_request"]
    if not llm:
        return False
    priced = [(_attr(s, "mlflow.llm.cost") or {}).get("total_cost", 0) for s in llm]
    rep(all(p == 0 for p in priced), f"{prefix}every claude_code.llm_request costs 0 (the replaced catalog)",
        str(priced[:5]))
    ours = sum((_attr(s, "mlflow.llm.cost") or {}).get("total_cost", 0) for s in spans if s.get("name") == "agent.call")
    total = json.loads(((trace["trace"].get("trace_info") or {}).get("trace_metadata") or {}).get(
        "mlflow.trace.cost", "{}") or "{}").get("total_cost", 0)
    rep(abs(total - ours) < 1e-9, f"{prefix}the trace cost equals the agent.call (ledger) amounts", f"{total} != {ours}")
    return True


def catalog_checks(c: httpx.Client, owner: str) -> None:
    """Zero credit: the cost oracle on the newest traces that hold CLI spans (from earlier paid runs)."""
    for t in search_traces(c, owner, 50):
        got = get_trace(c, owner, t["trace_id"])
        if got is not None and cost_oracle(got):
            return
    skip("every claude_code.llm_request costs 0 (the replaced catalog)", "no trace with CLI spans in the newest 50")


LESSONS_SPENT_SQL = (
    "SELECT coalesce(sum(CASE WHEN s.kind = 'settle' THEN s.settled_usd WHEN s.kind = 'reserve' AND NOT EXISTS "
    "(SELECT 1 FROM agent_spend x WHERE x.reservation_id = s.id) THEN s.usd ELSE 0 END), 0) FROM agent_spend s "
    "WHERE s.owner_id = (SELECT id FROM users WHERE role = 'owner' ORDER BY created_at LIMIT 1) "
    "AND s.lesson_id IS NOT NULL AND s.created_at >= now() - interval '7 days';"
)


def lessons_checks(c: httpx.Client, owner: str, project: str) -> None:
    """FR-OBS-17 on the live stack: each row links to MLflow on 8443, and the rows' totals equal the ledger's spend
    on lessons in the window (deleted lessons included) when nothing was truncated."""
    r = c.get(f"{APP}/api/obs/summary", headers={"Cookie": f"{COOKIE}={owner}"})
    lessons = (r.json() if r.status_code == 200 else {}).get("lessons") or {}
    rows = lessons.get("rows") or []
    if not rows:
        skip("cost per lesson matches the ledger (FR-OBS-17)", "no lesson spend in the window")
        return
    rep(all(row["mlflow_url"].startswith(DASH + "/") for row in rows), "lessons: every row links to MLflow on 8443")
    rep(all(isinstance(row.get("deleted"), bool) for row in rows), "lessons: every row says whether it is deleted")
    if lessons.get("truncated"):
        skip("cost per lesson matches the ledger (FR-OBS-17)", "the view is truncated")
        return
    code, out = psql(project, LESSONS_SPENT_SQL)
    lines = [x.strip() for x in out.splitlines() if x.strip() and x.strip()[0].isdigit()]
    if code != 0 or not lines:
        skip("cost per lesson matches the ledger (FR-OBS-17)", "the ledger sum could not be read")
        return
    ledger = float(lines[0])
    rows_total = round(sum(row["total_usd"] for row in rows), 6)
    rep(abs(rows_total - ledger) < 1e-6, "lessons: the rows' totals equal the ledger's spend on lessons",
        f"{rows_total} != {ledger}")


POLICY = HERE.parents[2] / "server" / "src" / "reader" / "search" / "policy" / "policy.json"
FIND_SPANS = ("find", "find.route", "find.preselect", "find.select")
FIND_TYPES = {"find": "TOOL", "find.route": "ROUTER", "find.retrieve": "RETRIEVER", "find.preselect": "RERANKER",
              "find.select": "RERANKER"}
FIND_Q = "Что такое BIP-32 и как устроены иерархические детерминированные кошельки?"


def _any(value: Any) -> Any:
    """An attribute value as MLflow 3.18's get returns it (as test_images_kl.py decodes it): a kvlist is a dict, an
    array (`mlflow.spanOutputs`) a list, a JSON string its value."""
    if isinstance(value, dict) and len(value) == 1:
        (kind, inner), = value.items()
        if kind == "kvlist_value":
            return {i["key"]: _any(i["value"]) for i in inner.get("values", [])}
        if kind == "array_value":
            return [_any(i) for i in inner.get("values", [])]
        if kind.endswith("_value"):
            return _any(inner)
    if isinstance(value, dict) and set(value) == {"values"} and isinstance(value["values"], list):
        items = value["values"]
        if all(isinstance(i, dict) and "key" in i for i in items):
            return {i["key"]: _any(i["value"]) for i in items}
        return [_any(i) for i in items]
    if isinstance(value, str) and value[:1] in "{[\"":
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


def _find_attr(span: dict[str, Any], key: str) -> Any:
    raw = span.get("attributes") or {}
    if isinstance(raw, list):
        raw = {a.get("key"): a.get("value") for a in raw if isinstance(a, dict)}
    return _any(raw.get(key))


def find_checks(c: httpx.Client, owner: str, with_credit: bool) -> None:
    """SRV-OBS FR-OBS-36 [live]: one owner-channel `find` with a canary in the query. Zero credit under the shipped
    policy (`gate.mode` never_judge: no judge call); with another gate mode it runs only with --with-credit. The
    request's trace holds the find subtree, documents on the select span, the policy version as text
    (`?q=<policy_version>`, FR-OBS-16) and never the canary."""
    gate = json.loads(POLICY.read_text(encoding="utf-8"))["gate"]["mode"]
    if gate != "never_judge" and not with_credit:
        skip("find: the owner-channel find's trace (FR-OBS-36)",
             f"policy gate.mode is {gate}: a judge call may spend credit; rerun with --with-credit")
        return
    canary = "findcanary" + secrets.token_hex(6)
    # Identity, not time: a fresh identifier makes this request's `reader.find.filter.identifiers_sha256` unique, and
    # the trace is the one MLflow's full-text search finds by that hash (SRV-SEARCH extracts identifiers with the
    # policy's rules; reader.obs.find hashes them).
    rfc = f"RFC-{10000 + secrets.randbelow(90000)}"
    q = f"{FIND_Q} {rfc} {canary}"
    rules = json.loads(POLICY.read_text(encoding="utf-8"))["question_rules"]["identifier"]
    extracted = list(dict.fromkeys(m.group(0) for p in rules for m in re.finditer(p, q)))
    from reader.obs.find import identifiers_sha256

    marker = identifiers_sha256(extracted)
    asked = time.time()
    r = c.post(f"{APP}/api/find", headers={"Cookie": f"{COOKIE}={owner}", "Origin": APP}, json={"q": q})
    if not rep(r.status_code == 200, "find: POST /api/find as the owner is 200", str(r.status_code)):
        return
    body = r.json()
    if gate == "never_judge":
        rep(body.get("judge_ran") is False, "find: no judge ran (zero credit)", str(body.get("judge_skip")))
    trace: dict[str, Any] | None = None
    # Full text bounded by time, as the UI's `?q=` runs under its time range: an unbounded `trace.text ILIKE` scans
    # every stored span in MLflow's SQLite store (measured 2026-12-07 on the owner's stack: no answer in 300 s, while
    # the single MLflow worker stays busy; with the bound, under 0.1 s).
    since = f"trace.timestamp_ms > {int((asked - SEARCH_SLACK_S) * 1000)}"
    search = {"locations": [{"type": "MLFLOW_EXPERIMENT", "mlflow_experiment": {"experiment_id": "0"}}],
              "filter": f"{since} AND trace.text ILIKE '%{marker}%'", "max_results": 5}
    while trace is None and time.time() < asked + NFR_OBS_1_S:
        s = c.post(f"{DASH}/ajax-api/3.0/mlflow/traces/search", json=search,
                   headers={"Cookie": f"{COOKIE}={owner}", "Origin": DASH})
        found = s.json().get("traces", []) if s.status_code == 200 else []
        if len(found) == 1:
            got = get_trace(c, owner, found[0]["trace_id"])
            if got is not None and any(sp.get("name") == "find.select" for sp in got["trace"]["spans"]):
                trace = got
        if trace is None:
            time.sleep(2)
    if not rep(trace is not None, f"find: its trace is in MLflow within {NFR_OBS_1_S} s (NFR-OBS-1)",
               f"searched traces from {SEARCH_SLACK_S} s before the request by the host clock"):
        return
    spans = trace["trace"]["spans"]
    names = {s["name"] for s in spans}
    rep(set(FIND_SPANS) <= names, "find: the subtree find, find.route, find.preselect, find.select",
        ",".join(sorted(set(FIND_SPANS) - names)))
    wrong = [s["name"] for s in spans if s["name"] in FIND_TYPES
             and _find_attr(s, "mlflow.spanType") != FIND_TYPES[s["name"]]]
    rep(not wrong, "find: span types TOOL, ROUTER, RETRIEVER, RERANKER", ",".join(wrong))
    name = "find: find.select renders its documents with empty page_content"
    if body.get("cards"):
        select = next((s for s in spans if s["name"] == "find.select"), {})
        docs = _find_attr(select, "mlflow.spanOutputs") or []
        ok = len(docs) == min(25, len(body["cards"])) and all(d.get("page_content") == "" for d in docs)
        rep(ok, name, f"{len(docs)} documents for {len(body['cards'])} cards")
    else:
        skip(name, "the find returned no card")
    rep(canary not in json.dumps(trace, ensure_ascii=False), "find: the query canary is absent from the trace JSON")
    policy = str(body.get("policy_version", ""))
    r = c.post(f"{DASH}/ajax-api/3.0/mlflow/traces/search", headers={"Cookie": f"{COOKIE}={owner}", "Origin": DASH},
               json={"locations": [{"type": "MLFLOW_EXPERIMENT", "mlflow_experiment": {"experiment_id": "0"}}],
                     "filter": f"{since} AND trace.text ILIKE '%{policy}%'", "max_results": 50})
    found = [t.get("trace_id") for t in (r.json().get("traces", []) if r.status_code == 200 else [])]
    rep(len(policy) == 64 and (trace["trace"].get("trace_info") or {}).get("trace_id") in found,
        "find: ?q=<policy_version> finds the trace (FR-OBS-16)", str(r.status_code))


JAEGER = "https://localhost:8444"


def jaeger_checks(c: httpx.Client, owner: str, learner: str, target: str | None) -> None:
    """FR-OBS-19 and FR-OBS-9's per-site gate on 8444: the gate, the read-only edge, the strip of a client's
    X-Reader-Site, and the dashboard's newest trace looked up in Jaeger."""
    def st(path: str, cookie: str | None = None, method: str = "GET", **headers: str) -> int:
        h = dict(headers)
        if cookie:
            h["Cookie"] = f"{COOKIE}={cookie}"
        return c.request(method, JAEGER + path, headers=h).status_code

    rep(st("/") == 401, "8444 / without a cookie is 401", str(st("/")))
    rep(st("/", learner) == 403, "8444 / with a learner session is 403", str(st("/", learner)))
    s = st("/search", owner)
    rep(200 <= s < 300, "8444 /search with the owner session is 2xx", str(s))
    s = st("/", owner, "GET", Origin=DASH)
    rep(s == 403, "8444 with the MLflow site's Origin is 403 (per-site gate)", str(s))
    s = st("/", owner, "GET", Origin=DASH, **{"X-Reader-Site": "mlflow"})
    rep(s == 403, "8444 ignores a client-sent X-Reader-Site", str(s))
    for method, path, want in (("POST", "/api/transform", 404), ("POST", "/api/archive/" + "0" * 32, 404),
                               ("PUT", "/", 405), ("DELETE", "/api/traces", 405)):
        s = st(path, owner, method, Origin=JAEGER)
        rep(s == want, f"8444 {method} {path} is {want} (read-only edge)", str(s))
    r = c.get(JAEGER + "/", headers={"Cookie": f"{COOKIE}={owner}"})
    leaked = [h for h in r.headers if h.lower() == "set-cookie" or h.lower().startswith("access-control-")]
    rep(not leaked, "8444 carries no Set-Cookie or Access-Control-*", ",".join(leaked))
    if target is None:
        skip("the newest MLflow trace opens in Jaeger", "no trace in MLflow")
        return
    tid = target.removeprefix("tr-")
    r = c.get(f"{JAEGER}/api/traces/{tid}", headers={"Cookie": f"{COOKIE}={owner}"})
    data = (r.json().get("data") or []) if r.status_code == 200 else []
    if r.status_code == 404 or not data:
        skip("the newest MLflow trace opens in Jaeger", f"not in Jaeger's window ({r.status_code}); it restarts empty")
        return
    rep(bool(data[0].get("spans")), "the newest MLflow trace opens in Jaeger with its spans")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default="reader")
    ap.add_argument("--out", required=True)
    ap.add_argument("--with-credit", action="store_true")
    ap.add_argument("--browser", default=None, help="the Playwright script (obs_browser.mjs)")
    a = ap.parse_args()
    out = Path(a.out)
    root = out / "caddy-root.crt"
    spki = web_live.fetch_root(a.project, root)
    if not rep(bool(spki), "Caddy's public root read (as `reader trust` reads it)"):
        print(f"fails={fails}")
        return 1
    owner, learner = _token(), _token()
    o_ins, o_del = session_sql(owner)
    l_ins, l_del = learner_sql(learner)
    created = [rep(one_row(a.project, o_ins), "owner session row created (one row, by id)")]
    created.append(rep(one_row(a.project, l_ins), "learner session row created (one row, by id)"))
    try:
        if all(created):
            with httpx.Client(verify=str(root), timeout=30, follow_redirects=False) as c:
                guarded("gate checks", gate_checks, c, owner, learner)
                ids = guarded("summary checks", summary_checks, c, owner, learner) or []
                target = guarded("dashboard target", dashboard_target, c, owner)
                guarded("lessons checks", lessons_checks, c, owner, a.project)
                guarded("catalog checks", catalog_checks, c, owner)
                guarded("find checks", find_checks, c, owner, a.with_credit)
                guarded("jaeger checks", jaeger_checks, c, owner, learner, target)
                (out / "summary-trace-ids.json").write_text(json.dumps(ids))
                (out / "dashboard-trace.json").write_text(json.dumps(target))
                if a.with_credit:
                    guarded("credit checks", credit_checks, c, owner)
            if a.browser:
                env = {
                    "PATH": web_live.node_path(), "HOME": os.environ.get("HOME", ""),
                    "READER_URL": APP, "READER_CA_SPKI": spki or "",
                    "NODE_EXTRA_CA_CERTS": str(root), "SHOTS": str(out), "READER_SESSION": owner,
                }
                argv = ["node", a.browser]
                done = guarded("browser checks", subprocess.run, argv, env=env, timeout=900, check=False)
                if done is not None:
                    rep(done.returncode == 0, "browser checks exited cleanly", str(done.returncode))
    finally:
        rep(one_row(a.project, o_del), "owner session row deleted (one row, by id)")
        rep(one_row(a.project, l_del), "learner session row deleted (one row, by id)")
    print(f"fails={fails}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
