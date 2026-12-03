"""SRV-OBS FR-OBS-35 [unit]: the burst replay's pure parts (burst_replay.py, test code): the load it renders comes
from `reader.obs.burst`, `docker stats` memory parsing and sampling, round 9's percentile, the sampling failures
(an error, no counted sample, a gap above 15 s) and the verdict (a store other than WAL, a load other than the
declared one, a dropped span, p95 above the limit, an unfound sample, a bench upload other than six 2xx answers,
a peak above 80 % of a limit, a member without a sample).

@trace FR-OBS-35
"""

from __future__ import annotations

import subprocess
import threading
from typing import Any

import pytest

from reader.obs import burst

from . import burst_replay as br

MIB = 1024**2
GOOD: dict[str, Any] = {
    "journal_mode": "wal", "spans_sent": 35_560, "spans_stored": 35_560, "ingest_p95_s": 11.5, "sampled": 40,
    "found": 40, "bench": [200, 200, 200, 200, 200, 200],
    "peaks": {"mlflow": 560 * MIB, "rotel": 32 * MIB, "jaeger": 50 * MIB},
}
STATS = "p-mlflow\t560MiB / 1GiB\np-rotel\t32MiB / 256MiB\np-jaeger\t50MiB / 256MiB\nother\t9GiB / 9GiB\n"


def test_the_script_sends_the_declared_load() -> None:
    script = br.script()
    counts = (burst.LESSONS, burst.JOBS_PER_LESSON, burst.SPANS_PER_JOB, burst.QUESTIONS, burst.SPANS_PER_QUESTION)
    assert f"L, J, S, Q, SQ = {', '.join(map(str, counts))}" in script
    assert "max_queue_size=50000" in script and "http://rotel:4318/v1/traces" in script
    assert br.LOAD_SPANS == 35_560  # round 9's count
    compile(script, "<burst>", "exec")  # valid Python


@pytest.mark.parametrize(("text", "expected"), [
    ("560MiB", 560 * MIB), ("1GiB", 1024**3), ("31.5MiB", int(31.5 * MIB)), ("512KiB", 512 * 1024),
    ("0B", 0), ("50MB", 50 * 10**6), ("1.2GB", int(1.2 * 10**9)), ("900kB", 900_000),
])
def test_parse_mem(text: str, expected: int) -> None:
    assert br.parse_mem(text) == expected


def test_parse_mem_refuses_an_unknown_unit() -> None:
    with pytest.raises(ValueError, match="memory"):
        br.parse_mem("12 parsecs")


def test_pct_is_round_9s_nearest_rank() -> None:
    xs = [float(i) for i in range(1, 41)]
    assert br.pct(xs, 0.5) == 20.0
    assert br.pct(xs, 0.95) == 38.0
    assert br.pct([], 0.95) is None


def test_peaks_from_stats_output() -> None:
    peaks: dict[str, int] = {"mlflow": 100 * MIB}
    assert br.note_stats(STATS, "p", peaks) is True
    assert br.note_stats("p-mlflow\t400MiB / 1GiB\n", "p", peaks) is False  # a lower sample keeps the peak
    assert peaks == {"mlflow": 560 * MIB, "rotel": 32 * MIB, "jaeger": 50 * MIB}


def test_a_dash_figure_is_not_counted_and_an_unknown_one_raises() -> None:
    peaks: dict[str, int] = {}
    assert br.note_stats(STATS.replace("50MiB / 256MiB", "-- / --"), "p", peaks) is False
    with pytest.raises(ValueError, match="memory"):
        br.note_stats(STATS.replace("50MiB", "n/a"), "p", peaks)


def _watch(monkeypatch: pytest.MonkeyPatch, *answers: object) -> br.Watch:
    """`watch` over scripted `docker stats` answers (a CompletedProcess or an exception); stops after the last."""
    seen, stop, calls = br.Watch(), threading.Event(), list(answers)

    def fake(*_: object, **__: object) -> subprocess.CompletedProcess[str]:
        answer = calls.pop(0)
        if not calls:
            stop.set()
        if isinstance(answer, BaseException):
            raise answer
        assert isinstance(answer, subprocess.CompletedProcess)
        return answer

    monkeypatch.setattr(subprocess, "run", fake)
    monkeypatch.setattr(stop, "wait", lambda _t: False)
    br.watch("p", seen, stop)
    return seen


def _ok(out: str = STATS, code: int = 0) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], code, out, "boom" if code else "")


def test_watch_counts_complete_samples(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = _watch(monkeypatch, _ok(), _ok(STATS.replace("50MiB / 256MiB", "-- / --")), _ok())
    assert len(seen.times) == 2 and seen.errors == []
    assert seen.peaks["mlflow"] == 560 * MIB


@pytest.mark.parametrize("bad", [
    subprocess.TimeoutExpired(["docker"], 60), _ok("", 1), _ok(STATS.replace("50MiB", "n/a")),
])
def test_watch_records_every_sampling_failure(monkeypatch: pytest.MonkeyPatch, bad: object) -> None:
    seen = _watch(monkeypatch, _ok(), bad, _ok())
    assert len(seen.times) == 1 and len(seen.errors) == 1  # the watch ends at the failure


def test_watch_failures() -> None:
    assert br.watch_failures(br.Watch(times=[1.0, 10.0, 20.0, 29.0]), 0.0, 30.0) == []
    assert any("gap" in f for f in br.watch_failures(br.Watch(times=[1.0, 20.0]), 0.0, 30.0))
    assert any("no counted" in f for f in br.watch_failures(br.Watch(), 0.0, 5.0))
    assert any("TimeoutExpired" in f for f in br.watch_failures(
        br.Watch(times=[1.0], errors=["TimeoutExpired: x"]), 0.0, 2.0))


def test_summarize() -> None:
    raw = {"spans_sent": 3, "latencies": [1.0, 2.0, 3.0], "bench": [200]}
    seen = br.Watch(peaks={"mlflow": 5}, times=[1.0, 2.0])
    got = br.summarize(raw, seen, "wal")
    assert got == {"spans_sent": 3, "bench": [200], "ingest_p50_s": 2.0, "ingest_p95_s": 3.0, "ingest_max_s": 3.0,
                   "peaks": {"mlflow": 5}, "stats_samples": 2, "journal_mode": "wal"}


def test_verdict_passes_round_9s_numbers() -> None:
    assert br.verdict(GOOD) == []


@pytest.mark.parametrize(("change", "word"), [
    ({"journal_mode": "delete"}, "wal"),
    ({"spans_sent": 1_000, "spans_stored": 1_000}, "declared"),
    ({"spans_stored": 35_559}, "dropped"),
    ({"ingest_p95_s": 30.01}, "p95"),
    ({"ingest_p95_s": None}, "p95"),
    ({"found": 39}, "found"),
    ({"bench": [200, 200, 200, 200, 200, 404]}, "bench"),
    ({"bench": [200]}, "bench"),
    ({"peaks": {"mlflow": int(0.81 * 1024**3), "rotel": 1, "jaeger": 1}}, "mlflow"),
    ({"peaks": {"mlflow": 1, "rotel": 1}}, "jaeger"),
])
def test_verdict_fails(change: dict[str, Any], word: str) -> None:
    failures = br.verdict({**GOOD, **change})
    assert failures and any(word in f for f in failures), failures


def test_the_limits_are_the_shipped_ones() -> None:
    edge = {k: int(v * burst.MAX_PEAK_RATIO) for k, v in burst.LIMITS.items()}
    assert br.verdict({**GOOD, "peaks": edge}) == []  # exactly 80 % passes
    assert br.verdict({**GOOD, "ingest_p95_s": float(burst.MAX_P95_S)}) == []
