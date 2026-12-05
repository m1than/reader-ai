# @trace INV-SANDBOX-8
"""INV-SANDBOX-8 [vm]: the token gate of a B kernel. (a) Before delivery nothing answers HTTP on either
loopback port; (b) after delivery, from a host process and from a Docker Desktop container through
host.docker.internal, requests without the token or with the previous start's token get 401 and change
nothing; (c) the current token works; after a reset the previous token is refused. Opt-in with
READER_TEST_VM=1 (vm_support.py)."""

import json
import secrets
import time
from collections.abc import Callable
from typing import Any

from ruamel.yaml import YAML

from .conftest import IMAGE, LABEL, docker
from .test_token_mode import RAW, UPGRADE
from .vm_support import (
    PLAN_B,
    PROJECT,
    Rig,
    container,
    free_port_base,
    host_http,
    requires_vm,
    vm,
)

pytestmark = [vm, requires_vm]

KERNEL = "kernel-user-a"  # a user kernel (ADR-0045 removed the pair kernel this test used)


def _fill(argv: list[str], values: dict[str, str]) -> list[str]:
    out = []
    for arg in argv:
        for key, value in values.items():
            arg = arg.replace(f"<{key}>", value)
        out.append(arg)
    return out


def test_nothing_answers_before_delivery(vm_session: Any) -> None:
    """(a): a VM started with VEC-CLI-5's run-argv, token not yet delivered: a host process's request to
    either loopback port gets no status line for 5 s. Then the kernel-side delivery of VEC-CLI-5 makes
    both answer 401 without the token. (Started by hand from the plan's argv, so the moment before
    delivery is observable.)"""
    plan = YAML(typ="safe").load(PLAN_B.read_text(encoding="utf-8"))
    base = free_port_base(1)
    project, kernel = f"{PROJECT}-pre", "kernel-verify"
    values = {
        "project": project,
        "kernel": kernel,
        "vm": f"{project}-{kernel}",
        "network": f"{project}-net-{kernel}",
        "gateway_port": str(base),
        "control_port": str(base + 1),
    }
    run_argv = _fill(plan["run-argv"], values)
    assert run_argv[-3:] == ["reader-kernel:local", "--token-file", "/run/reader/token"]
    run_argv[-3] = IMAGE
    created = container(*_fill(plan["network-create-argv"], values)[1:])
    assert created.returncode == 0, created.stderr
    try:
        started = container(*run_argv[1:], timeout=120)
        assert started.returncode == 0, started.stderr
        end = time.monotonic() + 5
        answers = []
        while time.monotonic() < end:
            for port in (base, base + 1):
                status, _ = host_http(port, "GET", "/", None)
                answers.append(status)
            time.sleep(0.25)
        assert set(answers) == {None}, answers
        token = secrets.token_urlsafe(32)
        deliver = _fill(plan["kernel-delivery-argv"], values)
        written = container(*deliver[1:], stdin=(token + "\n").encode())
        assert written.returncode == 0, written.stderr
        end = time.monotonic() + 60
        while host_http(base, "GET", "/api", token)[0] != 200 and time.monotonic() < end:
            time.sleep(0.25)
        assert host_http(base, "GET", "/api", None)[0] == 401
        assert host_http(base + 1, "GET", "/control/state", None)[0] == 401
        assert host_http(base, "GET", "/api", token)[0] == 200
    finally:
        container("delete", "--force", values["vm"])
        container("network", "delete", values["network"])


def _from_docker(port: int, method: str, path: str, headers: list[str]) -> dict[str, Any]:
    """The stack path's first hop: a Docker Desktop container to host.docker.internal:<port>."""
    proc = docker(
        "run",
        "--rm",
        "--label",
        LABEL,
        "--entrypoint",
        "python3",
        IMAGE,
        "-I",
        "-c",
        RAW,
        "host.docker.internal",
        str(port),
        method,
        path,
        json.dumps(headers),
        "-",
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    result: dict[str, Any] = json.loads(proc.stdout)
    return result


def test_token_gate_and_rotation(rig_factory: Callable[..., Rig]) -> None:
    """(b), (c) and rotation, from both paths."""
    rig = rig_factory(handles=["a"], only=[KERNEL])
    rig.wait_served()
    spec = rig.spec(KERNEL)
    old = rig.token(KERNEL)
    nonce = rig.state(KERNEL)["nonce"]
    rig.reset(KERNEL)
    current = rig.token(KERNEL)
    assert current != old
    nonce = rig.state(KERNEL)["nonce"]
    created = rig.http(
        KERNEL, "gateway", "POST", "/api/kernels", current, json.dumps({"name": "python3"}).encode()
    )
    assert created[0] == 201, created
    channels = f"/api/kernels/{json.loads(created[1])['id']}/channels"
    for token in (None, old):
        auth = [] if token is None else [f"Authorization: token {token}"]
        # host process
        assert rig.http(KERNEL, "gateway", "GET", "/api", token)[0] == 401
        assert rig.http(KERNEL, "control", "GET", "/control/state", token)[0] == 401
        assert rig.http(KERNEL, "control", "POST", "/control/exit", token)[0] == 401
        assert (
            rig.http(
                KERNEL, "gateway", "GET", channels, token, extra=[tuple(h.split(": ", 1)) for h in UPGRADE]
            )[0]
            == 401
        )
        # Docker Desktop container through host.docker.internal
        assert _from_docker(spec.gateway_port, "GET", "/api", auth)["status"] == 401
        assert _from_docker(spec.gateway_port, "GET", channels, [*UPGRADE, *auth])["status"] == 401
        assert _from_docker(spec.control_port, "GET", "/control/state", auth)["status"] == 401
        assert _from_docker(spec.control_port, "POST", "/control/exit", auth)["status"] == 401
    time.sleep(3.0)  # an accepted exit would have stopped the VM within 2 s
    assert rig.state(KERNEL) == {"nonce": nonce, "gateway": "up"}
    assert rig.token(KERNEL) == current
    right = [f"Authorization: token {current}"]
    assert rig.http(KERNEL, "gateway", "GET", "/api", current)[0] == 200
    assert _from_docker(spec.gateway_port, "GET", "/api", right)["status"] == 200
    assert _from_docker(spec.gateway_port, "GET", channels, [*UPGRADE, *right])["status"] == 101
    assert _from_docker(spec.control_port, "GET", "/control/state", right)["status"] == 200
