"""SRV-OBS FR-OBS-35's burst replay (test code, never shipped), after spikes/obs-stack/round9.py `load`.

`run` starts one client container from the server image on the otel and obs networks of a test_images._backend
stack; it sends the load declared in `reader.obs.burst` through Rotel, uploads a bench set, then reads the sampled
ingest latencies and the stored span counts back from MLflow. `watch` samples `docker stats` on the host while the
client runs. `verdict` turns the numbers into failures.

@trace FR-OBS-35
"""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Mapping
from typing import Any, Final

from reader.obs import burst

from .test_images import sh

MEMBERS: Final = tuple(burst.LIMITS)
UNITS: Final = {
    "B": 1, "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3, "TiB": 1024**4,
    "kB": 10**3, "KB": 10**3, "MB": 10**6, "GB": 10**9, "TB": 10**12,
}

BODY = """
import json, time, urllib.error, urllib.request
from opentelemetry import context as otel_context, trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import SpanKind
MLFLOW = "http://mlflow:5000"
def rest(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(MLFLOW + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw[:1] in b"{[" else {})
    except urllib.error.HTTPError as e:
        return e.code, {}
    except OSError:
        return 0, {}
def stored(tid):
    s, b = rest("GET", "/api/3.0/mlflow/traces/get?trace_id=tr-" + tid)
    return len((b.get("trace") or {}).get("spans") or []) if s == 200 else 0
p = TracerProvider(resource=Resource({"service.name": "reader-worker", "service.version": "0.1.0"}))
p.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint="http://rotel:4318/v1/traces"),
                                        max_queue_size=50000, max_export_batch_size=512, schedule_delay_millis=1000))
tracer = p.get_tracer("reader")
def job(kind, spans):
    root = tracer.start_span("job " + kind, context=otel_context.Context(), kind=SpanKind.CONSUMER, attributes={
        "reader.job.kind": kind, "mlflow.spanType": "CHAIN", "mlflow.traceTag.reader.load": "burst",
        "mlflow.traceTag.mlflow.traceName": "job " + kind})
    with trace.use_span(root):
        for i in range(spans - 1):
            tracer.start_span("claude_code.llm_request", attributes={
                "input_tokens": 50, "output_tokens": 400, "cache_read_tokens": 30000, "duration_ms": 900 + i,
                "model": "claude-sonnet-5-5", "span.type": "claude_code.llm_request"}).end()
    root.end()
    return format(root.get_span_context().trace_id, "032x")
expected, sample = {}, []
t = time.time()
for lesson in range(L):
    for j in range(J):
        tid = job("pipeline.stage", S)
        expected[tid] = S
        if j == 0 and lesson % 3 == 0:
            sample.append((tid, time.time()))
    time.sleep(0.2)  # round 9: a whole book compressed to seconds
for q in range(Q):
    tid = job("tutor.answer", SQ)
    expected[tid] = SQ
    if q % 5 == 0:
        sample.append((tid, time.time()))
p.force_flush()
send_s = time.time() - t
bench = []
s, b = rest("POST", "/api/2.0/mlflow/experiments/create", {"name": "bench"})
bench.append(s)
exp = b.get("experiment_id")
s, b = rest("POST", "/api/3.0/mlflow/datasets/create", {"name": "tutor-bench-burst", "experiment_ids": [exp]})
bench.append(s)
ds = (b.get("dataset") or {}).get("dataset_id")
recs = [{"inputs": {"question_id": "v" + str(i).zfill(2), "chapter": 1 + i % 23},
         "expectations": {"gold_pages": [i]}} for i in range(40)]
bench.append(rest("POST", "/api/3.0/mlflow/datasets/" + str(ds) + "/records", {"records": json.dumps(recs)})[0])
for i in range(3):
    bench.append(rest("POST", "/api/2.0/mlflow/runs/create", {"experiment_id": exp, "run_name": "bench " + str(i)})[0])
lat = []
for tid, ended in sample:
    while time.time() - ended < 300:
        if stored(tid):
            lat.append(time.time() - ended)
            break
        time.sleep(0.5)
got, last, quiet, want = {}, -1, 0, sum(expected.values())
while quiet < 3:
    for tid, n in expected.items():
        if got.get(tid, 0) < n:
            got[tid] = stored(tid)
    total = sum(got.values())
    if total == want:
        break
    quiet = quiet + 1 if total == last else 0
    last = total
    time.sleep(5)
print(json.dumps({"spans_sent": want, "spans_stored": total, "traces": len(expected), "send_s": round(send_s, 1),
                  "latencies": lat, "sampled": len(sample), "found": len(lat), "bench": bench}))
"""


def script() -> str:
    """The client's program: the load's counts from `reader.obs.burst`, then round 9's body."""
    counts = (burst.LESSONS, burst.JOBS_PER_LESSON, burst.SPANS_PER_JOB, burst.QUESTIONS, burst.SPANS_PER_QUESTION)
    return f"L, J, S, Q, SQ = {', '.join(map(str, counts))}\n" + BODY


def run(prefix: str, image: str, timeout: float = 1800) -> dict[str, Any]:
    """Run the client on `{prefix}-otel` (Rotel) and `{prefix}-obs` (MLflow); its last line is its numbers."""
    name = f"{prefix}-burst"
    sh("docker", "create", "--name", name, "--network", f"{prefix}-otel", "--entrypoint", "python", image,
       "-c", script())
    sh("docker", "network", "connect", f"{prefix}-obs", name)
    out = sh("docker", "start", "-a", name, timeout=timeout)
    return json.loads(out.strip().splitlines()[-1])  # type: ignore[no-any-return]


def parse_mem(text: str) -> int:
    """Bytes from a `docker stats` MemUsage figure such as `560MiB` or `1.2GB`."""
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*([A-Za-z]+)", text.strip())
    if match is None or match.group(2) not in UNITS:
        raise ValueError(f"not a docker stats memory figure: {text!r}")
    return int(float(match.group(1)) * UNITS[match.group(2)])


def note_stats(text: str, prefix: str, peaks: dict[str, int]) -> None:
    """Raise each member's peak from `docker stats --format '{{.Name}}\\t{{.MemUsage}}'` output."""
    for line in text.splitlines():
        name, _, usage = line.partition("\t")
        member = name.removeprefix(f"{prefix}-")
        if name.startswith(f"{prefix}-") and member in MEMBERS:
            peaks[member] = max(peaks.get(member, 0), parse_mem(usage.split("/")[0]))


def watch(prefix: str, peaks: dict[str, int], errors: list[str], stop: threading.Event) -> None:
    """Sample the members' memory until `stop` is set (each `docker stats --no-stream` call takes 1-2 s). A sample
    that does not parse ends the watch and is recorded in `errors`, so the peaks are never silently partial."""
    names = [f"{prefix}-{m}" for m in MEMBERS]
    while not stop.is_set():
        out = sh("docker", "stats", "--no-stream", "--format", "{{.Name}}\t{{.MemUsage}}", *names,
                 check=False, timeout=60)
        try:
            note_stats(out, prefix, peaks)
        except ValueError as exc:
            errors.append(str(exc))
            return
        stop.wait(1)


def pct(xs: list[float], q: float) -> float | None:
    """Round 9's nearest-rank percentile."""
    if not xs:
        return None
    ranked = sorted(xs)
    return round(ranked[min(len(ranked) - 1, max(0, int(-(-q * len(ranked) // 1)) - 1))], 4)


def summarize(raw: Mapping[str, Any], peaks: Mapping[str, int]) -> dict[str, Any]:
    lat = [float(x) for x in raw["latencies"]]
    return {
        **{k: v for k, v in raw.items() if k != "latencies"},
        "ingest_p50_s": pct(lat, 0.5), "ingest_p95_s": pct(lat, 0.95),
        "ingest_max_s": round(max(lat), 2) if lat else None, "peaks": dict(peaks),
    }


def verdict(n: Mapping[str, Any]) -> list[str]:
    """FR-OBS-35's failures: a dropped span, an unfound sample, p95 above MAX_P95_S, a non-2xx bench answer, a peak
    above MAX_PEAK_RATIO of a limit, or a member never sampled."""
    failures = []
    dropped = n["spans_sent"] - n["spans_stored"]
    if dropped:
        failures.append(f"dropped {dropped} of {n['spans_sent']} spans")
    if n["found"] != n["sampled"]:
        failures.append(f"found {n['found']} of {n['sampled']} sampled traces")
    p95 = n["ingest_p95_s"]
    if p95 is None or p95 > burst.MAX_P95_S:
        failures.append(f"ingest p95 {p95} s above {burst.MAX_P95_S} s")
    bad = [s for s in n["bench"] if not 200 <= s < 300]
    if bad:
        failures.append(f"bench answers {bad}")
    for member, limit in burst.LIMITS.items():
        peak = n["peaks"].get(member)
        if peak is None:
            failures.append(f"{member}: no docker stats sample")
        elif peak > burst.MAX_PEAK_RATIO * limit:
            failures.append(f"{member} peak {peak} B above {burst.MAX_PEAK_RATIO:.0%} of {limit} B")
    return failures
