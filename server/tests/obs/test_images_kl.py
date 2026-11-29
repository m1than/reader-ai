"""SRV-OBS [image] (opt-in, READER_TEST_IMAGE_BUILD=1), V.kl-live: the ADR-0039 spans and the local judge evaluation
against real MLflow 3.18.0 (reader-mlflow, built by id) behind Rotel, as test_images_phase2.py runs it. Zero credit.

@trace FR-OBS-36 FR-OBS-37 FR-OBS-39 FR-OBS-16

- FR-OBS-36: VEC-OBS-7's recorded `find` under a `job tutor.answer` root, through the shipped helpers and the real
  AllowListExporter (server image): `find.route` stored as ROUTER, the RETRIEVER and RERANKER documents rendered as
  `mlflow.spanOutputs` with empty `page_content`, the `judge.find` job root linked to `find.judge_wait`, the trace
  found by the UI's `?q=<policy_version>` (`trace.text ILIKE`, read in the 3.18.0 bundle), no hidden text, and the
  stored size of one find printed (recorded, not bounded).
- FR-OBS-37: a `pack.build` with one `agent.call` child: the trace cost and the span cost metric equal the agent.call
  (ledger) amount only.
- FR-OBS-39 and FR-OBS-16: the shipped `post_score` and the eval Run writer (`runs.sync` and `_log_dataset`, the MLflow
  half of `handle_run`): LLM_JUDGE assessments on two `obs.eval` record traces (the Quality dashboard's source), the
  Run in experiment 0 with `reader.kind` = eval listing both traces (`mlflow.sourceRun`, which puts it on the
  Evaluation runs tab, spike round 8), and the set's dataset as its input, pinned directly or through the declared
  fallback (printed).
"""

from __future__ import annotations

import base64
import json
import secrets
from collections.abc import Iterator
from typing import Any

import pytest

from . import test_images as ti
from .conftest import FIXTURES, REPO, load_yaml
from .test_images import _backend, sh
from .test_images_analytics import GET

pytestmark = ti.pytestmark
VEC7 = load_yaml(FIXTURES / "find-spans.yaml")
EVAL_ID = "30000000-0000-4000-8000-0000000000cc"


@pytest.fixture(scope="module")
def mlflow_image() -> str:
    return ti.build_id("-f", str(REPO / "deploy/otel/mlflow.Dockerfile"), str(REPO))


@pytest.fixture(scope="module")
def server_image() -> str:
    return ti.build_id("-f", str(REPO / "deploy/images/server.Dockerfile"), str(REPO))


@pytest.fixture
def prefix() -> Iterator[str]:
    name = "reader-test-obskl-" + secrets.token_hex(4)
    yield name
    for kind in ("ps", "network", "volume"):
        cmd = ["docker", "ps", "-aq"] if kind == "ps" else ["docker", kind, "ls", "-q"]
        ids = sh(*cmd, "--filter", f"name={name}", check=False).split()
        if ids:
            sh(*(["docker", "rm", "-f"] if kind == "ps" else ["docker", kind, "rm"]), *ids, check=False)


def _py(prefix: str, image: str, net: str, script: str, timeout: float = 300) -> dict[str, Any]:
    """The shipped code (server image) on one of the test's networks, with VEC-OBS fixtures at /fx; the last stdout
    line is JSON."""
    out = sh("docker", "run", "--rm", "--network", f"{prefix}-{net}", "-v", f"{FIXTURES}:/fx:ro",
             "--entrypoint", "python", image, "-c", script, timeout=timeout)
    return json.loads(out.strip().splitlines()[-1])  # type: ignore[no-any-return]


def _get(prefix: str, image: str, trace: str, spans: int) -> dict[str, Any]:
    got = _py(prefix, image, "obs", GET % {"trace": trace, "spans": spans})
    assert got["found"] is not None, f"trace {trace} never reached MLflow with {spans} spans"
    return got["trace"]["trace"]  # type: ignore[no-any-return]


def _any(value: Any) -> Any:
    """An OTLP AnyValue (`{"<kind>_value": x}`) or an attribute value as MLflow 3.18's get returns it: a kvlist
    `{values: [{key, value}]}` is a dict, an array `{values: [AnyValue]}` a list, a JSON string its value."""
    if isinstance(value, dict) and len(value) == 1:
        (kind, inner), = value.items()
        if kind == "kvlist_value":
            return {i["key"]: _any(i["value"]) for i in inner.get("values", [])}
        if kind == "array_value":
            return [_any(i) for i in inner.get("values", [])]
        if kind == "int_value":
            return int(inner)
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


def _attrs(span: dict[str, Any]) -> dict[str, Any]:
    raw = span.get("attributes") or {}
    if isinstance(raw, list):
        return {a["key"]: _any(a["value"]) for a in raw}
    return {k: _any(v) for k, v in raw.items()}


def _hex(value: Any, size: int) -> str:
    """An id as MLflow returns it (hex, `tr-` hex or base64) as lowercase hex."""
    text = str(value).removeprefix("tr-")
    if len(text) == size and all(ch in "0123456789abcdef" for ch in text.lower()):
        return text.lower()
    return base64.b64decode(text).hex()


SETUP = """
import json
from types import SimpleNamespace
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from ruamel.yaml import YAML
import reader.obs as obs
from reader.obs import find, propagation, setup, spans
from reader.obs.attributes import Catalogs
VEC7 = YAML(typ="safe").load(open("/fx/find-spans.yaml", encoding="utf-8"))
c = VEC7["catalogs"]
cats = Catalogs(route_templates=frozenset(), job_kinds=frozenset({"tutor.answer", "judge.find", "ingest.import",
                "obs.eval"}), pipeline_stages=frozenset(), tasks=frozenset({"tutor"}),
                models=frozenset({"claude-haiku-4-5"}), find_routes=frozenset(c["find_routes"]),
                facet_values={k: frozenset(v) for k, v in c["facet_values"].items()},
                topic_paths=frozenset(c["topic_paths"]))
cfg = SimpleNamespace(observability=SimpleNamespace(enabled=True, retention_days=30),
                      tasks={"tutor": SimpleNamespace(model="haiku")})
handle = setup.setup("worker", cfg, exporter=OTLPSpanExporter(endpoint="http://rotel:4318/v1/traces"), catalogs=cats)
def ids():
    ctx = trace.get_current_span().get_span_context()
    return format(ctx.trace_id, "032x"), format(ctx.span_id, "016x")
"""

FIND = SETUP + """
def docs(select):
    return [find.doc(x["id"], x["sha256"], x["tokens"], x["judged"] if select else None) for x in VEC7["cards"]]
def args(name, done):
    a = dict(done)
    if a.pop("documents", None) == "cards":
        a["docs"] = docs(name == "find.select")
    if "judge" in a:
        a["judge"] = find.Judge(**a["judge"])
    return a
open_ = {"find.route": find.route, "find.retrieve": find.retrieve, "find.preselect": find.preselect,
         "find.judge_wait": find.judge_wait, "find.select": find.select}
root, *children = VEC7["find"]
out = {}
with propagation.job_span("tutor.answer", 101, "tutor.answer:" + "a" * 64, {}) as job:
    out["job"] = ids()[0]
    with find.find(**root["open"]) as top:
        for e in children:
            with open_[e["name"]](**e["open"]) as part:
                if e["name"] == "find.judge_wait":
                    out["traceparent"] = propagation.current_traceparent()
                    out["wait"] = ids()[1]
                part.done(**args(e["name"], e["done"]))
        top.done(**args("find", root["done"]))
    job.outcome("succeeded")
sha = next(e for e in children if e["name"] == "find.judge_wait")["open"]["input_sha256"]
with propagation.job_span("judge.find", 102, "judge.find:" + "b" * 64, {"input_sha256": sha},
                          trace=out.pop("traceparent")) as job:
    out["judge"] = ids()[0]
    job.outcome("succeeded")
handle.shutdown()
print(json.dumps(out))
"""

SEARCH = """
import json, time, urllib.request
body = json.dumps({"locations": [{"type": "MLFLOW_EXPERIMENT", "mlflow_experiment": {"experiment_id": "0"}}],
                   "filter": %(filter)r, "max_results": 50}).encode()
deadline, found = time.time() + 30, []
while time.time() < deadline and not found:
    r = urllib.request.Request("http://mlflow:5000/ajax-api/3.0/mlflow/traces/search", data=body,
                               headers={"Content-Type": "application/json"})
    found = [t.get("trace_id") for t in json.load(urllib.request.urlopen(r, timeout=10)).get("traces", [])]
    if not found:
        time.sleep(1)
print(json.dumps({"traces": found}))
"""


def test_find_subtree_through_real_mlflow(prefix: str, mlflow_image: str, server_image: str) -> None:
    """FR-OBS-36 [image] and FR-OBS-16's `?q=<policy_version>` saved view."""
    _backend(prefix, mlflow_image)
    sent = _py(prefix, server_image, "otel", FIND)
    trace = _get(prefix, server_image, sent["job"], spans=len(VEC7["find"]) + 1)
    by_name = {s["name"]: s for s in trace["spans"]}
    assert set(by_name) == {"job tutor.answer"} | {e["name"] for e in VEC7["find"]}
    attrs = {name: _attrs(span) for name, span in by_name.items()}
    expected_types = {"find": "TOOL", "find.route": "ROUTER", "find.retrieve": "RETRIEVER",
                      "find.preselect": "RERANKER", "find.judge_wait": "CHAIN", "find.select": "RERANKER"}
    for name, span_type in expected_types.items():
        assert attrs[name]["mlflow.spanType"] == span_type, name  # ROUTER is a custom type MLflow keeps as given
    shown = VEC7["cards"][:25]
    for name in ("find.retrieve", "find.preselect", "find.select"):
        outputs = attrs[name]["mlflow.spanOutputs"]
        assert [d["id"] for d in outputs] == [c["uri"] for c in shown], name
        assert all(d["page_content"] == "" for d in outputs), name
        assert [d["metadata"] for d in outputs] == [{"doc_uri": c["uri"], "content_sha256": c["sha256"]}
                                                    for c in shown], name
    # FR-OBS-5 (b): the judge.find job is its own trace, linked to the find.judge_wait span that enqueued it.
    judge = _get(prefix, server_image, sent["judge"], spans=1)
    (judge_root,) = judge["spans"]
    links = judge_root.get("links") or []
    assert [(_hex(link["trace_id"], 32), _hex(link["span_id"], 16)) for link in links] == [
        (sent["job"], sent["wait"])], links
    assert _attrs(judge_root)["reader.judge.input_sha256"] == "d3" * 32
    # FR-OBS-16: the saved view `?q=<policy_version>` is the UI's `trace.text ILIKE '%<q>%'` search.
    policy = VEC7["find"][0]["open"]["policy_version"]
    found = _py(prefix, server_image, "obs", SEARCH % {"filter": f"trace.text ILIKE '%{policy}%'"})["traces"]
    assert _hex(found[0], 32) == sent["job"] and len(found) == 1, found
    dumped = json.dumps(trace, ensure_ascii=False)
    for text in VEC7["hidden_text"]:
        assert text not in dumped, text
    size = len(json.dumps([s for s in trace["spans"] if s["name"].startswith("find")]).encode())
    print(json.dumps({"fr_obs_36_find_stored_json_bytes": size}))  # recorded (FR-OBS-36: estimate about 70 KB)


PACK = SETUP + """
pb = VEC7["pack_build"]
with propagation.job_span("ingest.import", 201, "ingest.import:" + "c" * 64, {}) as job:
    out = {"job": ids()[0]}
    with spans.pack_build(**pb["open"]) as part:
        obs.tracer().start_span("agent.call", attributes={"reader.task": "tutor",
            "gen_ai.request.model": "claude-haiku-4-5", "gen_ai.operation.name": "invoke_agent",
            "gen_ai.usage.input_tokens": 9000, "gen_ai.usage.output_tokens": 700,
            "reader.cost_usd": pb["done"]["usd"], "reader.cost_input_usd": 0.3}).end()
        part.done(**pb["done"])
    job.outcome("succeeded")
handle.shutdown()
print(json.dumps(out))
"""

METRIC = """
import json, urllib.request
body = json.dumps({"experiment_ids": ["0"], "view_type": "SPANS", "metric_name": "total_cost",
                   "aggregations": [{"aggregation_type": "SUM"}]}).encode()
r = urllib.request.Request("http://mlflow:5000/ajax-api/3.0/mlflow/traces/metrics", data=body,
                           headers={"Content-Type": "application/json"})
print(json.dumps(json.load(urllib.request.urlopen(r, timeout=30))))
"""


def test_pack_build_cost_is_the_ledger_amount_only(prefix: str, mlflow_image: str, server_image: str) -> None:
    """FR-OBS-37 [image]: `reader.build.usd` is for reading; MLflow's costs come from the agent.call alone."""
    _backend(prefix, mlflow_image)
    usd = VEC7["pack_build"]["done"]["usd"]
    sent = _py(prefix, server_image, "otel", PACK)
    trace = _get(prefix, server_image, sent["job"], spans=3)
    by_name = {s["name"]: s for s in trace["spans"]}
    assert by_name["agent.call"]["parent_span_id"] == by_name["pack.build"]["span_id"]
    build = _attrs(by_name["pack.build"])
    assert build["reader.build.usd"] == usd and build["mlflow.spanType"] == "CHAIN"
    assert "mlflow.llm.cost" not in build
    assert _attrs(by_name["agent.call"])["mlflow.llm.cost"]["total_cost"] == usd
    meta = trace["trace_info"].get("trace_metadata", {})
    assert json.loads(meta["mlflow.trace.cost"])["total_cost"] == usd
    metric = _py(prefix, server_image, "obs", METRIC)
    total = sum(p["values"]["SUM"] for p in metric.get("data_points", []))
    assert abs(total - usd) < 1e-9  # MLflow sums span costs without dedup: one priced span only


RECORDS = SETUP + """
out = {"traces": []}
for job_id in (301, 302):
    with propagation.job_span("obs.eval", job_id, "obs.eval:%(eval)s:" + str(job_id), {"eval_id": "%(eval)s"}) as job:
        out["traces"].append(ids()[0])
        job.outcome("succeeded")
handle.shutdown()
print(json.dumps(out))
"""

EVAL = """
import asyncio, json, time, uuid
from types import SimpleNamespace
import httpx
from sqlalchemy import text
from reader.obs import eval as ev, runs
EVAL, TRACES = %(eval)r, %(traces)r
SLOTS = ("judge.eval.relevance", "judge.eval.sufficiency")
class Conn:
    \"\"\"The score row for post_score; records the stored assessment id.\"\"\"
    def __init__(self, row):
        self.row, self.saved = row, None
    async def execute(self, statement, params):
        if str(statement).lstrip().upper().startswith("SELECT"):
            return SimpleNamespace(first=lambda: self.row)
        self.saved = params["a"]
async def wait(c, trace):
    for _ in range(30):
        r = await c.get("http://mlflow:5000/ajax-api/3.0/mlflow/traces/get", params={"trace_id": "tr-" + trace})
        if r.status_code == 200:
            return
        await asyncio.sleep(1)
    raise SystemExit("trace missing " + trace)
async def main():
    async with httpx.AsyncClient(trust_env=False) as c:
        for t in TRACES:
            await wait(c, t)
        saved = []
        for i, t in enumerate(TRACES):
            for slot in SLOTS:
                row = SimpleNamespace(id=uuid.uuid4(), slot=slot, judge=slot + "@" + "ab" * 6, value=0.25 + 0.5 * i,
                                      trace_id=t, assessment_id=None)
                conn = Conn(row)
                await ev.post_score(conn, str(row.id), c, last=True)
                saved.append(conn.saved)
        records = [ev.RecordRow("exact", 900 + i, 1500, False, "separated", "done", 0, 0) for i in range(2)]
        scores = {s: [("exact", 0.25), ("exact", 0.75)] for s in SLOTS}
        now = int(time.time() * 1000)
        snap = ev.snapshot(eval_id=EVAL, state="done", start_ms=now - 60000, end_ms=now,
                           params={"budget_profile": "mcp", "caller": "none", "set_sha256": "ab" * 32},
                           metrics=ev.metrics(records, scores), snapshot_at="2026-11-28T12:00:00Z")
        run_id = await runs.sync(snap, c)
        run = SimpleNamespace(set_name="brain-eval-v1", set_sha256="ab" * 32, set_doc={"questions": [
            {"id": "q1", "question": "BIP-32?", "question_type": "exact", "gold_pages": [12]},
            {"id": "q2", "question": "HD wallets?", "question_type": "thematic"}]})
        await ev._log_dataset(c, run_id, run)
        got = (await c.get("http://mlflow:5000/api/2.0/mlflow/runs/get", params={"run_id": run_id})).json()["run"]
        linked = (await c.post("http://mlflow:5000/ajax-api/3.0/mlflow/traces/search", json={
            "locations": [{"type": "MLFLOW_EXPERIMENT", "mlflow_experiment": {"experiment_id": "0"}}],
            "filter": "metadata.`mlflow.sourceRun` = '" + run_id + "'", "max_results": 50})).json()
        in_zero = (await c.post("http://mlflow:5000/api/3.0/mlflow/datasets/search", json={
            "experiment_ids": ["0"], "filter_string": "name = 'brain-eval-v1'"})).json()
        info = []
        for t in TRACES:
            r = await c.get("http://mlflow:5000/ajax-api/3.0/mlflow/traces/get", params={"trace_id": "tr-" + t})
            info.append(r.json()["trace"]["trace_info"])
    return {"saved": saved, "run": got, "linked": [t["trace_id"] for t in linked.get("traces", [])],
            "fallback": bool(in_zero.get("datasets")), "info": info}
print(json.dumps(asyncio.run(main())))
"""


def test_eval_scores_run_and_dataset_input(prefix: str, mlflow_image: str, server_image: str) -> None:
    """FR-OBS-39 [image] (b)-(d) and FR-OBS-16's Evaluation runs and Quality rows."""
    _backend(prefix, mlflow_image)
    sent = _py(prefix, server_image, "otel", RECORDS % {"eval": EVAL_ID})
    got = _py(prefix, server_image, "obs", EVAL % {"eval": EVAL_ID, "traces": sent["traces"]})
    assert all(got["saved"]) and len(got["saved"]) == 4  # every score stored its assessment id
    for i, info in enumerate(got["info"]):
        judged = [a for a in info.get("assessments", []) if a["source"]["source_type"] == "LLM_JUDGE"]
        assert sorted(a["assessment_name"] for a in judged) == ["eval.relevance", "eval.sufficiency"]
        assert all(a["feedback"]["value"] == 0.25 + 0.5 * i for a in judged)
        assert all("rationale" not in a and set(a.get("metadata", {})) == {"score_id"} for a in judged)
        assert info["tags"]["reader.eval_id"] == EVAL_ID
    run = got["run"]
    tags = {t["key"]: t["value"] for t in run["data"]["tags"]}
    assert run["info"]["experiment_id"] == "0"
    assert tags["reader.kind"] == "eval" and tags["reader.eval_id"] == EVAL_ID and tags["reader.complete"] == "true"
    # Linked traces (mlflow.sourceRun) list the Run on the Evaluation runs tab (spike round 8).
    assert sorted(_hex(t, 32) for t in got["linked"]) == sorted(sent["traces"])
    inputs = [d["dataset"]["name"] for d in (run.get("inputs") or {}).get("dataset_inputs", [])]
    assert inputs == ["brain-eval-v1"]
    print(json.dumps({"fr_obs_39_dataset_input": "fallback" if got["fallback"] else "direct"}))
