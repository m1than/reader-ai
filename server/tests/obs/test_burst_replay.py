"""SRV-OBS FR-OBS-35 [unit]: the burst replay's pure parts (burst_replay.py, test code): the load it renders comes
from `reader.obs.burst`, `docker stats` memory parsing, round 9's percentile, and the verdict that fails on a dropped
span, p95 above the limit, an unfound sample, a non-2xx bench answer, a peak above 80 % of a limit, or a member
without a sample.

@trace FR-OBS-35
"""

from __future__ import annotations

from typing import Any

import pytest

from reader.obs import burst

from . import burst_replay as br

MIB = 1024**2
GOOD: dict[str, Any] = {
    "spans_sent": 35_560, "spans_stored": 35_560, "ingest_p95_s": 11.5, "sampled": 40, "found": 40,
    "bench": [200, 200, 200, 200, 200, 200],
    "peaks": {"mlflow": 560 * MIB, "rotel": 32 * MIB, "jaeger": 50 * MIB},
}


def test_the_script_sends_the_declared_load() -> None:
    script = br.script()
    counts = (burst.LESSONS, burst.JOBS_PER_LESSON, burst.SPANS_PER_JOB, burst.QUESTIONS, burst.SPANS_PER_QUESTION)
    assert f"L, J, S, Q, SQ = {', '.join(map(str, counts))}" in script
    assert "max_queue_size=50000" in script and "http://rotel:4318/v1/traces" in script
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


def test_peaks_from_a_stats_line() -> None:
    peaks: dict[str, int] = {"mlflow": 100 * MIB}
    br.note_stats("p-mlflow\t560MiB / 1GiB\np-rotel\t32MiB / 256MiB\nother\t9GiB / 9GiB\n", "p", peaks)
    br.note_stats("p-mlflow\t400MiB / 1GiB\n", "p", peaks)  # a lower sample keeps the peak
    assert peaks == {"mlflow": 560 * MIB, "rotel": 32 * MIB}


def test_verdict_passes_round_9s_numbers() -> None:
    assert br.verdict(GOOD) == []


@pytest.mark.parametrize(("change", "word"), [
    ({"spans_stored": 35_559}, "dropped"),
    ({"ingest_p95_s": 30.01}, "p95"),
    ({"ingest_p95_s": None}, "p95"),
    ({"found": 39}, "found"),
    ({"bench": [200, 404]}, "bench"),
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
