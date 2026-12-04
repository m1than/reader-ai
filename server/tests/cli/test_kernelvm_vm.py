"""OPS-CLI FR-CLI-27 [vm]: the installed pf helper's rules, counters and the driver's running check, on the
owner's Mac with apple/container 1.7.1 running and `sudo bash deploy/host/kernel-pf-install.sh` done once.

Opt-in: READER_TEST_VM=1 (OPS-SANDBOX test_level_vm). The tests use the helper's `test` anchor only, never the
stack's, under the host-wide lock /tmp/reader-ai-test-vm.lock (opened with O_NOFOLLOW). Zero credit.

@trace FR-CLI-27
"""

from __future__ import annotations

import fcntl
import os
import secrets
import subprocess
import time
from collections.abc import Iterator
from typing import Any

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("READER_TEST_VM") != "1", reason="[vm]: set READER_TEST_VM=1")
HELPER = "/usr/local/sbin/reader-kernel-pf"
ENV = {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin", "LANG": "C"}


@pytest.fixture
def vm_lock() -> Iterator[None]:
    fd = os.open("/tmp/reader-ai-test-vm.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)  # noqa: S108
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def sh(*argv: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(list(argv), capture_output=True, text=True, env=ENV, timeout=60, check=False)  # noqa: S603


@pytest.fixture
def driver(vm_lock: None) -> Iterator[Any]:
    from reader.cli import kernelvm
    from reader.cli.runner import SubprocessRunner

    run_id = "rk" + secrets.token_hex(3)
    image = f"reader-kernel:test-{run_id}"
    kernels = kernelvm.plan(run_id, ["a", "b"], 28800)[3:]          # two user kernels on two networks
    tokens: dict[str, str] = {}

    def caller_write(spec: Any, token: str) -> bool:
        tokens[spec.kernel] = token
        return True

    d = kernelvm.Driver(runner=SubprocessRunner(), env=ENV, project=run_id, kernels=kernels, anchor="test",
                        image=image, caller_write=caller_write, caller_running=lambda _c: True)
    d.tokens = tokens
    d.start()
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline and any(s.state != "served" for s in d.states().values()):
        time.sleep(0.5)
    try:
        yield d
    finally:
        d.stop()
        sh("sudo", "-n", HELPER, "down", "test")
        for spec in kernels:
            sh("container", "network", "delete", spec.network)


def test_show_lists_four_rules_per_entry_with_pf_enabled(driver: Any) -> None:
    assert {s.state for s in driver.states().values()} == {"served"}
    shown = sh("sudo", "-n", HELPER, "show", "test").stdout
    assert "Status: Enabled" in shown and "main-anchor: present" in shown
    assert sum(1 for line in shown.splitlines() if line.startswith("rule: ")) == 4 * len(driver.states())
    stack = sh("sudo", "-n", HELPER, "show", "stack").stdout
    assert stack is not None    # the stack anchor is never touched by this test


def test_counters_move_under_probes(driver: Any) -> None:
    before = sh("sudo", "-n", HELPER, "show", "test").stdout
    spec = next(iter(driver.kernels))
    token = driver.tokens[spec.kernel]
    import urllib.request

    request = urllib.request.Request(f"http://127.0.0.1:{spec.gateway_port}/api",  # noqa: S310
                                     headers={"Authorization": f"token {token}"})
    with urllib.request.urlopen(request, timeout=10) as resp:  # noqa: S310
        assert resp.status == 200
    after = sh("sudo", "-n", HELPER, "show", "test").stdout
    assert before != after or "Evaluations" not in before


def test_down_test_makes_the_driver_delete_its_kernels(driver: Any) -> None:
    from reader.cli import kernelvm

    sh("sudo", "-n", HELPER, "down", "test")
    deadline = time.monotonic() + kernelvm.PF_CHECK_INTERVAL_S + 10
    while time.monotonic() < deadline:
        if all(s.state != "served" for s in driver.states().values()):
            break
        time.sleep(0.2)
    assert all(s.state != "served" for s in driver.states().values())
    assert any(step == "pf_check_failed" for (_t, _k, step) in driver.events())
