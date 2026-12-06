# @trace FR-SANDBOX-11, FR-SANDBOX-9
"""FR-SANDBOX-11 [vm]: the reset deadline under B, measured, not assumed (ADR-0042 Reset). (a) Ten
resets of one kernel through the stack path (a Docker Desktop container to host.docker.internal:<control
port>, the token re-read from the caller's file on each 401) each within 30 s, a second kernel's nonce
unchanged; (b) four kernels reset at once, three rounds, each within 30 s; (c) a cold start of 8 kernel
services, each served within 180 s. Per reset the driver's step times
(reader.cli.kernelvm.Driver.events()) are written to a JSON report with p50 and max per step.
Opt-in with READER_TEST_VM=1 (vm_support.py)."""

import itertools
import json
import statistics
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from .conftest import IMAGE, LABEL, docker
from .vm_support import (
    COLD_DEADLINE_S,
    RESET_DEADLINE_S,
    Rig,
    container,
    requires_vm,
    vm,
)

pytestmark = [vm, requires_vm]

# The driver's step names, in order (OPS-CLI FR-CLI-26 (g), FR-CLI-27 (c), FR-CLI-28 (b)).
STEPS = (
    "stopped_seen",
    "deleted",
    "created",
    "bridge_found",
    "pf_applied",
    "kernel_token",
    "caller_token",
    "served",
)

# SRV-KERNEL FR-KERNEL-5's loop from a Docker Desktop container: POST /control/exit with the token of the
# caller's file, then GET /control/state re-reading the file on each attempt; success = a new nonce, `up`,
# answered under a token other than the 202's (host anchoring). Prints {"ok", "elapsed", "polls"}.
STACK_RESET = r"""
import json, socket, sys, time
host, port, token_file, deadline = sys.argv[1], int(sys.argv[2]), sys.argv[3], float(sys.argv[4])
def token():
    try:
        return open(token_file).read().strip()
    except OSError:
        return ""
def call(method, path, tok):
    try:
        s = socket.create_connection((host, port), 5)
        s.settimeout(5)
        head = [f"{method} {path} HTTP/1.1", "Host: k", "Connection: close",
                f"Authorization: token {tok}", "Content-Length: 0"]
        s.sendall(("\r\n".join(head) + "\r\n\r\n").encode())
        raw = b""
        while chunk := s.recv(65536):
            raw += chunk
        s.close()
        head, _, body = raw.partition(b"\r\n\r\n")
        return int(head.split(b" ")[1]), body
    except (OSError, ValueError, IndexError):
        return None, b""
t0 = token()
status, body = call("GET", "/control/state", t0)
old = json.loads(body)["nonce"] if status == 200 else None
start = time.monotonic()
status, _ = call("POST", "/control/exit", t0)
if status != 202:
    print(json.dumps({"ok": False, "exit_status": status}))
    sys.exit(0)
polls = 0
while time.monotonic() - start < deadline:
    polls += 1
    tok = token()
    status, body = call("GET", "/control/state", tok)
    if status == 200 and tok != t0:
        state = json.loads(body)
        if state.get("nonce") != old and state.get("gateway") == "up":
            print(json.dumps({"ok": True, "elapsed": time.monotonic() - start, "polls": polls}))
            sys.exit(0)
    time.sleep(0.25)
print(json.dumps({"ok": False, "elapsed": time.monotonic() - start, "polls": polls}))
"""


def _stack_reset(rig: Rig, kernel: str) -> dict[str, Any]:
    spec = rig.spec(kernel)
    proc = docker(
        "run",
        "--rm",
        "--label",
        LABEL,
        "-v",
        f"{rig.token_dir}:/tok:ro",
        "--entrypoint",
        "python3",
        IMAGE,
        "-I",
        "-c",
        STACK_RESET,
        "host.docker.internal",
        str(spec.control_port),
        f"/tok/kernel-token-{kernel}",
        str(RESET_DEADLINE_S),
        timeout=RESET_DEADLINE_S + 60,
    )
    assert proc.returncode == 0, proc.stderr
    result: dict[str, Any] = json.loads(proc.stdout)
    return result


def _step_times(rig: Rig, since: float) -> dict[str, dict[str, float]]:
    """Per kernel, the seconds from the previous step to each step after `since` (one reset's sequence)."""
    events = [e for e in rig.driver.events() if e[0] >= since]
    out: dict[str, dict[str, float]] = {}
    for kernel in {e[1] for e in events}:
        mine = sorted((t, step) for t, k, step in events if k == kernel)
        steps: dict[str, float] = {}
        for (t_prev, _), (t, step) in itertools.pairwise(mine):
            steps.setdefault(step, t - t_prev)
        out[kernel] = steps
    return out


def _summary(samples: list[dict[str, float]]) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    for step in (*STEPS, "total"):
        values = [s[step] for s in samples if step in s]
        if values:
            out[step] = {"p50": statistics.median(values), "max": max(values), "n": len(values)}
    return out


@pytest.fixture
def report(tmp_path_factory: pytest.TempPathFactory) -> Any:
    path = Path(tmp_path_factory.getbasetemp()) / "vm-reset-report.json"
    data: dict[str, Any] = json.loads(path.read_text()) if path.exists() else {}

    def write(key: str, value: Any) -> None:
        data[key] = value
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        print(f"[vm] report {key} written to {path}")

    return write


def test_ten_resets_of_one_kernel_through_the_stack_path(
    rig_factory: Callable[..., Rig], report: Any
) -> None:
    """(a): ten resets in a row, each ≤ 30 s; the untouched second kernel keeps its nonce throughout (a
    reset never trips the running pf check)."""
    rig = rig_factory(only=["kernel-user-a", "kernel-verify"], handles=["a"])
    rig.wait_served()
    other = rig.state("kernel-verify")["nonce"]
    samples: list[dict[str, float]] = []
    for i in range(10):
        since = time.monotonic()
        result = _stack_reset(rig, "kernel-user-a")
        assert result["ok"], (i, result)
        assert result["elapsed"] <= RESET_DEADLINE_S, (i, result)
        steps = _step_times(rig, since).get("kernel-user-a", {})
        samples.append({**steps, "total": result["elapsed"]})
        assert rig.state("kernel-verify")["nonce"] == other, f"the second kernel was reset at round {i}"
    assert rig.driver.states()["kernel-verify"].state == "served"
    report("single", {"samples": samples, "summary": _summary(samples)})


def test_four_kernels_reset_at_once(rig_factory: Callable[..., Rig], report: Any) -> None:
    """(b): the declared pool plus two users reset at the same instant, three rounds, each reset ≤ 30 s."""
    rig = rig_factory(handles=["a", "b"])
    rig.wait_served()
    kernels = [k.kernel for k in rig.kernels]
    assert len(kernels) == 4
    rounds: list[dict[str, Any]] = []
    for r in range(3):
        since = time.monotonic()
        results: dict[str, dict[str, Any]] = {}
        barrier = threading.Barrier(len(kernels))

        def one(
            kernel: str, barrier: threading.Barrier = barrier, results: dict[str, Any] = results
        ) -> None:
            barrier.wait()
            results[kernel] = _stack_reset(rig, kernel)

        threads = [threading.Thread(target=one, args=(k,)) for k in kernels]
        for t in threads:
            t.start()
        for t in threads:
            t.join(RESET_DEADLINE_S + 90)
        for kernel in kernels:
            assert results[kernel]["ok"], (r, kernel, results)
            assert results[kernel]["elapsed"] <= RESET_DEADLINE_S, (r, kernel, results)
        rounds.append({"results": results, "steps": _step_times(rig, since)})
    samples = [
        {**rd["steps"].get(k, {}), "total": rd["results"][k]["elapsed"]} for rd in rounds for k in kernels
    ]
    report("concurrent", {"rounds": rounds, "summary": _summary(samples)})


def test_cold_start_of_eight_kernel_services(rig_factory: Callable[..., Rig], report: Any) -> None:
    """(c): the driver with 8 services (max_kernel_services) and no VM: every kernel served within 180 s; the
    footprint of the 8 VMs recorded (judged only against ADR-0042 revisit_when)."""
    start = time.monotonic()
    rig = rig_factory(handles=["a", "b", "c", "d", "e", "f"])
    assert len(rig.kernels) == 8
    rig.wait_served(timeout=COLD_DEADLINE_S - (time.monotonic() - start))
    elapsed = time.monotonic() - start
    assert elapsed <= COLD_DEADLINE_S
    stats = container("stats", "--no-stream", "--format", "json", *[k.vm for k in rig.kernels], timeout=60)
    report("cold", {"elapsed_s": elapsed, "stats": stats.stdout if stats.returncode == 0 else stats.stderr})
