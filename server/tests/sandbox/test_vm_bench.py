# @trace FR-SANDBOX-12
"""FR-SANDBOX-12 [vm, bench]: the forwarder hop. The cell round trip `1 + 1` through the stack path (a
container on a kernel's internal network → the forwarder (OPS-DEPLOY FR-DEPLOY-17) →
host.docker.internal → the VM), N = 200 after one warm-up, p95 nearest rank, beside a docker-runtime
kernel measured in the same run by the same client: B's p95 ≤ docker's p95 + 25 ms (ADR-0042 rule 2).
Opt-in with READER_TEST_VM=1 (vm_support.py)."""

import ipaddress
import json
import secrets
import uuid
from collections.abc import Callable, Iterator

import pytest

from .conftest import IMAGE, LABEL, REPO, RUN_ID, TEST_SUBNETS, Sandbox, create_network, docker
from .vm_support import (
    Rig,
    nearest_rank_p95,
    requires_vm,
    vm,
)

pytestmark = [vm, pytest.mark.bench, requires_vm]

N = 200
BOUND_MS = 25.0  # ADR-0042 rule 2, the chosen, initial bound the spike applied
FWD_DOCKERFILE = REPO / "deploy" / "images" / "kernel-fwd.Dockerfile"
FWD_IMAGE = f"reader-kernel-fwd:test-{RUN_ID}"

# Round trips from the caller's position (tornado ships in the kernel image): one warm-up, then N cells
# `1 + 1`, each timed from the execute_request to its execute_reply and idle status. argv: host, n, token
# ("-" for none).
BENCH = r"""
import asyncio, json, sys, time, urllib.request, uuid
from tornado.httpclient import HTTPRequest
from tornado.websocket import websocket_connect
host, n, token = sys.argv[1], int(sys.argv[2]), sys.argv[3]
auth = {} if token == "-" else {"Authorization": "token " + token}
req = urllib.request.Request(f"http://{host}:8888/api/kernels", data=b'{"name": "python3"}',
                             headers={"Content-Type": "application/json", **auth}, method="POST")
kid = json.load(urllib.request.urlopen(req, timeout=30))["id"]
async def cell(ws):
    mid = uuid.uuid4().hex
    t = time.perf_counter()
    ws.write_message(json.dumps({"channel": "shell", "header": {"msg_id": mid, "msg_type": "execute_request",
        "session": "b", "username": "b", "version": "5.3"}, "parent_header": {}, "metadata": {},
        "content": {"code": "1 + 1", "silent": False, "store_history": False, "user_expressions": {},
                    "allow_stdin": False, "stop_on_error": True}}))
    replied = idle = False
    while not (replied and idle):
        m = json.loads(await ws.read_message())
        if m.get("parent_header", {}).get("msg_id") != mid:
            continue
        replied = replied or m["header"]["msg_type"] == "execute_reply"
        idle = idle or (m["header"]["msg_type"] == "status" and m["content"]["execution_state"] == "idle")
    return (time.perf_counter() - t) * 1000.0
async def main():
    ws = await websocket_connect(HTTPRequest(f"ws://{host}:8888/api/kernels/{kid}/channels", headers=auth))
    await cell(ws)
    return [await cell(ws) for _ in range(n)]
print(json.dumps(asyncio.run(main())))
"""


@pytest.fixture
def fwd_image() -> Iterator[str]:
    assert FWD_DOCKERFILE.exists(), (
        "deploy/images/kernel-fwd.Dockerfile does not exist (OPS-DEPLOY FR-DEPLOY-17)"
    )
    proc = docker("build", "-t", FWD_IMAGE, "-f", str(FWD_DOCKERFILE), str(REPO), timeout=900)
    assert proc.returncode == 0, proc.stdout[-3000:] + proc.stderr[-3000:]
    yield FWD_IMAGE
    docker("image", "rm", FWD_IMAGE)


def _egress_network(name: str) -> None:
    """A non-internal test network (the forwarder's kfwd-egress stand-in) on an explicit /28 of
    TEST_SUBNETS."""
    base, count = int(TEST_SUBNETS.network_address), TEST_SUBNETS.num_addresses // 16
    for _ in range(20):
        subnet = ipaddress.IPv4Network((base + 16 * secrets.randbelow(count), 28))
        proc = docker("network", "create", "--subnet", str(subnet), "--label", LABEL, name)
        if proc.returncode == 0:
            return
        assert "overlap" in proc.stderr.lower(), proc.stderr
    raise AssertionError(f"network create {name} failed")


def _bench(network: str, host: str, token: str) -> list[float]:
    proc = docker(
        "run",
        "--rm",
        "--label",
        LABEL,
        "--network",
        network,
        "--entrypoint",
        "python3",
        IMAGE,
        "-I",
        "-c",
        BENCH,
        host,
        str(N),
        token,
        timeout=900,
    )
    assert proc.returncode == 0, proc.stderr
    samples: list[float] = json.loads(proc.stdout.strip().splitlines()[-1])
    assert len(samples) == N
    return samples


def test_forwarder_hop_p95_within_bound(
    rig_factory: Callable[..., Rig], sandbox: Sandbox, fwd_image: str
) -> None:
    sandbox.start()  # the docker-runtime kernel, same run, same client
    docker_p95 = nearest_rank_p95(_bench(sandbox._net(), "kernel", "-"))
    rig = rig_factory(handles=["a"], only=["kernel-user-a"])  # a user kernel (ADR-0045: no pair kernel)
    rig.wait_served()
    spec = rig.spec("kernel-user-a")
    tag = uuid.uuid4().hex[:8]
    inner, egress, fwd = f"rk-b-{tag}", f"rk-e-{tag}", f"rk-fwd-{tag}"
    made: list[tuple[str, ...]] = []
    try:
        create_network(inner, LABEL)
        made.append(("network", "rm", inner))
        _egress_network(egress)
        made.append(("network", "rm", egress))
        run = docker(
            "create",
            "--name",
            fwd,
            "--label",
            LABEL,
            "--network",
            inner,
            "--network-alias",
            "kernel-user-a",
            "--user",
            "65532:65532",
            "--read-only",
            "--cap-drop",
            "ALL",
            fwd_image,
            "--alias",
            "kernel-user-a",
            "--map",
            f"8888:{spec.gateway_port}",
            "--map",
            f"8889:{spec.control_port}",
        )
        assert run.returncode == 0, run.stderr
        made.insert(0, ("rm", "-f", fwd))
        assert docker("network", "connect", egress, fwd).returncode == 0
        assert docker("start", fwd).returncode == 0
        b_p95 = nearest_rank_p95(_bench(inner, "kernel-user-a", rig.token("kernel-user-a")))
    finally:
        for args in made:
            docker(*args)
    print(
        f"[bench] p95 docker {docker_p95:.1f} ms, B through the forwarder {b_p95:.1f} ms"
        f" (bound +{BOUND_MS} ms)"
    )
    assert b_p95 <= docker_p95 + BOUND_MS
