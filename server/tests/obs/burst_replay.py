"""SRV-OBS FR-OBS-35's burst replay (test code, never shipped), after spikes/obs-stack/round9.py `load`.

`wal_store` migrates the fresh MLflow volume first, so the store is WAL as in round 9 and the shipped stack.
`run` starts one client container from the server image on the otel and obs networks of a test_images._backend
stack; it sends the load declared in `reader.obs.burst` through Rotel, uploads a bench set, then reads the sampled
ingest latencies and the stored span counts back from MLflow. `watch` samples `docker stats` on the host while the
client runs. `watch_failures` and `verdict` turn what was seen into failures.

@trace FR-OBS-35
"""

from __future__ import annotations

import itertools
import json
import re
import subprocess
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Final

from reader.obs import burst

from .test_images import sh
from .test_images_migrate import DATA, in_volume, migrate

MEMBERS: Final = tuple(burst.LIMITS)
LOAD_SPANS: Final = (burst.LESSONS * burst.JOBS_PER_LESSON * burst.SPANS_PER_JOB
                     + burst.QUESTIONS * burst.SPANS_PER_QUESTION)
BENCH_ANSWERS: Final = 6  # experiment, dataset, records, 3 Runs
MAX_GAP_S: Final = 15.0
STATS_TIMEOUT_S: Final = 60
UNITS: Final = {
    "B": 1, "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3, "TiB": 1024**4,
    "kB": 10**3, "KB": 10**3, "MB": 10**6, "GB": 10**9, "TB": 10**12,
}

BODY = """
import http.client, json, time, urllib.error, urllib.request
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
            return r.status, (json.loads(raw) if raw[:1] in (b"{", b"[") else {})
    except urllib.error.HTTPError as e:
        return e.code, {}
    except (OSError, ValueError, http.client.HTTPException):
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
lat, deadline = [], time.time() + 300  # 300 s for all samples, so a degraded stack still prints its numbers
for tid, ended in sample:
    while time.time() < deadline:
        if stored(tid):  # round 9's rule: the first of its spans is back
            lat.append(time.time() - ended)
            break
        time.sleep(0.5)
got, last, quiet, want, deadline = {}, -1, 0, sum(expected.values()), time.time() + 600
while quiet < 3 and time.time() < deadline:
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


def wal_store(prefix: str, mlflow_image: str) -> str:
    """`{prefix}-data` as the shipped stack has it before MLflow starts: migrated by the image's `mlflow-migrate`
    (FR-OBS-29), so WAL (FR-OBS-28). Returns the store's journal mode."""
    vol = f"{prefix}-data"
    sh("docker", "volume", "create", vol)
    # A fresh volume takes the ownership of the image's /var/lib/mlflow on first mount: emulate it (as the
    # migrate test does).
    sh("docker", "run", "--rm", "--network", "none", "--user", "0", "-v", f"{vol}:{DATA}", "--entrypoint", "sh",
       mlflow_image, "-c", f"chown 10004:10004 {DATA}")
    assert migrate(mlflow_image, vol) == 0
    return in_volume(mlflow_image, vol, f"python -c \"import sqlite3; print(sqlite3.connect('{DATA}/mlflow.db')"
                     ".execute('pragma journal_mode').fetchone()[0])\"").strip()


def note_stats(text: str, prefix: str, peaks: dict[str, int]) -> bool:
    """Raise each member's peak from `docker stats --format '{{.Name}}\\t{{.MemUsage}}'` output; True when every
    member reported a figure. A `--` figure (Docker has no sample yet) is not counted; any other unknown figure
    raises ValueError."""
    seen = set()
    for line in text.splitlines():
        name, _, usage = line.partition("\t")
        member = name.removeprefix(f"{prefix}-")
        figure = usage.split("/")[0].strip()
        if name.startswith(f"{prefix}-") and member in MEMBERS and figure != "--":
            peaks[member] = max(peaks.get(member, 0), parse_mem(figure))
            seen.add(member)
    return seen == set(MEMBERS)


@dataclass
class Watch:
    """What `watch` saw: each member's peak, the monotonic times of the counted samples, and any sampling error."""

    peaks: dict[str, int] = field(default_factory=dict)
    times: list[float] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def watch(prefix: str, seen: Watch, stop: threading.Event) -> None:
    """Sample the members' memory until `stop` is set (each `docker stats --no-stream` call takes 1-2 s). Any
    failure (a timeout, a non-zero exit, an unknown figure) ends the watch and is recorded in `seen.errors`."""
    names = [f"{prefix}-{m}" for m in MEMBERS]
    while not stop.is_set():
        try:
            proc = subprocess.run(
                ["docker", "stats", "--no-stream", "--format", "{{.Name}}\t{{.MemUsage}}", *names],
                capture_output=True, text=True, check=False, timeout=STATS_TIMEOUT_S,
            )
            if proc.returncode != 0:
                raise RuntimeError(f"docker stats exited {proc.returncode}: {proc.stderr[-300:]}")
            if note_stats(proc.stdout, prefix, seen.peaks):
                seen.times.append(time.monotonic())
        except Exception as exc:  # every failure is a recorded error, never a silently partial peak
            seen.errors.append(f"{type(exc).__name__}: {exc}")
            return
        stop.wait(1)


def watch_failures(seen: Watch, start: float, end: float) -> list[str]:
    """The sampling failed, never counted a sample, or left a gap above MAX_GAP_S within the client's run."""
    failures = [f"docker stats: {e}" for e in seen.errors]
    if not seen.times:
        failures.append("no counted docker stats sample")
    points = sorted({start, end, *(t for t in seen.times if start < t < end)})
    gap = max((b - a for a, b in itertools.pairwise(points)), default=0.0)
    if gap > MAX_GAP_S:
        failures.append(f"a {gap:.1f} s gap between docker stats samples (limit {MAX_GAP_S} s)")
    return failures


def pct(xs: list[float], q: float) -> float | None:
    """Round 9's nearest-rank percentile."""
    if not xs:
        return None
    ranked = sorted(xs)
    return round(ranked[min(len(ranked) - 1, max(0, int(-(-q * len(ranked) // 1)) - 1))], 4)


def summarize(raw: Mapping[str, Any], seen: Watch, journal_mode: str) -> dict[str, Any]:
    """The client's numbers with the latency percentiles, the peaks, the sample count and the journal mode."""
    lat = [float(x) for x in raw["latencies"]]
    return {
        **{k: v for k, v in raw.items() if k != "latencies"},
        "ingest_p50_s": pct(lat, 0.5), "ingest_p95_s": pct(lat, 0.95),
        "ingest_max_s": round(max(lat), 2) if lat else None, "peaks": dict(seen.peaks),
        "stats_samples": len(seen.times), "journal_mode": journal_mode,
    }


def verdict(n: Mapping[str, Any]) -> list[str]:
    """FR-OBS-35's failures: a store that is not WAL, a load other than the declared one, a dropped span, an unfound
    sample, p95 above MAX_P95_S, a bench upload other than six 2xx answers, a peak above MAX_PEAK_RATIO of a limit,
    or a member never sampled."""
    failures = []
    if n["journal_mode"] != "wal":
        failures.append(f"journal_mode {n['journal_mode']!r}, not wal")
    if n["spans_sent"] != LOAD_SPANS:
        failures.append(f"sent {n['spans_sent']} spans, not the declared {LOAD_SPANS}")
    if len(n["bench"]) != BENCH_ANSWERS:
        failures.append(f"bench made {len(n['bench'])} requests, not {BENCH_ANSWERS}")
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
