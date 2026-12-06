# @trace FR-DEPLOY-17, FR-DEPLOY-18, FR-DEPLOY-19, VEC-DEPLOY-4
"""OPS-DEPLOY: the kernel forwarder of runtime B (ADR-0042 Reach).

[config]: the `x-kernel-fwd` template, the Dockerfile's build inputs, the script's imports and constants, its
argument refusals run on the host, and the B override rendered with compose.yaml (FR-DEPLOY-18, VEC-DEPLOY-4).
[unit]: the relay's close in-process on the host (FR-DEPLOY-19).
[image]: the built image relays two fixed ports to a listener that stands in for `host.docker.internal`,
listens only on its alias address, closes the 65th connection, refuses bad arguments and stays within its
limits.
"""

import ast
import asyncio
import contextlib
import importlib.util
import json
import os
import re
import socket
import subprocess
import sys
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from types import ModuleType
from typing import Any

import pytest

from .conftest import (
    COMPOSE,
    DEPLOY,
    KERNEL_FWD_DOCKERFILE,
    KERNEL_FWD_PY,
    OVERRIDE_B,
    b_render,
    forwarders,
    kernel_services,
    load_yaml,
    networks_of,
    requires_docker_cli,
    requires_docker_daemon,
    run_ok,
)

TAGGED_DIGEST = re.compile(r"^[^@:]+:[^@:/]+@sha256:[0-9a-f]{64}$")
DESTINATION = "host.docker.internal"
TEMPLATE: dict[str, Any] = {
    "image": "reader-kernel-fwd:local",
    "build": {"context": "..", "dockerfile": "deploy/images/kernel-fwd.Dockerfile"},
    "pull_policy": "build",
    "user": "65532:65532",
    "read_only": True,
    "cap_drop": ["ALL"],
    "security_opt": ["no-new-privileges:true"],
    "mem_limit": "64m",
    "memswap_limit": "64m",
    "cpus": 0.5,
    "pids_limit": 64,
    "restart": "always",
    "init": True,
    "healthcheck": {
        "test": ["CMD", "python3", "-I", "/opt/reader/kernel_fwd.py", "--health"],
        "interval": "2s", "timeout": "2s", "retries": 3, "start_period": "60s",  # FR-DEPLOY-11's timing
    },
}
# FR-DEPLOY-18 with OPS-CLI FR-CLI-26's ports for host_port_base 18800 (VEC-CLI-5): service i gets base + 2i
# and base + 2i + 1.
EXPECTED_B = {
    "fwd-verify": ("kernel-verify", "sb-verify", 18800),
    "fwd-agent": ("kernel-agent", "sb-agent", 18802),
    "fwd-user-ivan": ("kernel-user-ivan", "sb-user-ivan", 18804),
}
CALLERS = {"fwd-verify": "worker", "fwd-agent": "worker", "fwd-user-ivan": "api"}


def _command(kernel: str, gateway: int) -> list[str]:
    return ["--alias", kernel, "--map", f"8888:{gateway}", "--map", f"8889:{gateway + 1}"]


# [config] ---------------------------------------------------------------------------------------------------


def test_x_kernel_fwd_template_literals() -> None:
    source = load_yaml(COMPOSE)
    assert source["x-kernel-fwd"] == TEMPLATE
    assert "profiles" not in source["x-kernel-fwd"]
    # forwarders exist only in the B override
    assert not any(name.startswith("fwd-") for name in source["services"])


def _instructions(keyword: str) -> list[str]:
    lines = KERNEL_FWD_DOCKERFILE.read_text(encoding="utf-8").splitlines()
    return [ln.split(None, 1)[1] for ln in lines if ln.split()[:1] and ln.split()[0].upper() == keyword]


def test_dockerfile_one_pinned_distroless_stage_copying_only_the_script() -> None:
    assert KERNEL_FWD_DOCKERFILE.exists(), "deploy/images/kernel-fwd.Dockerfile does not exist"
    froms = _instructions("FROM")
    assert len(froms) == 1, froms
    ref = froms[0].split()[0]
    assert TAGGED_DIGEST.match(ref), ref
    assert "distroless" in ref, ref
    assert "python3" in ref, ref
    assert not _instructions("ADD")
    assert not _instructions("RUN")  # the base has no shell; nothing runs at build time
    copies = [c.split() for c in _instructions("COPY")]
    assert copies == [["deploy/images/kernel_fwd.py", "/opt/reader/kernel_fwd.py"]], copies
    assert _instructions("USER") == ["65532:65532"] or _instructions("USER") == ["65532"]
    entrypoints = [json.loads(e) for e in _instructions("ENTRYPOINT")]
    assert entrypoints == [["python3", "-I", "/opt/reader/kernel_fwd.py"]]


def test_dockerignore_admits_only_the_script() -> None:
    ignore = DEPLOY / "images" / "kernel-fwd.Dockerfile.dockerignore"
    lines = [ln.strip() for ln in ignore.read_text(encoding="utf-8").splitlines()
             if ln.strip() and not ln.startswith("#")]
    assert lines == ["*", "!deploy/images/kernel_fwd.py"]


def _tree() -> ast.Module:
    assert KERNEL_FWD_PY.exists(), "deploy/images/kernel_fwd.py does not exist"
    return ast.parse(KERNEL_FWD_PY.read_text(encoding="utf-8"))


def test_script_imports_only_the_standard_library() -> None:
    modules: set[str] = set()
    for node in ast.walk(_tree()):
        if isinstance(node, ast.Import):
            modules |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, ast.dump(node)
            assert node.module, ast.dump(node)
            modules.add(node.module.split(".")[0])
    assert "asyncio" in modules
    assert modules <= set(sys.stdlib_module_names) | {"__future__"}, modules - set(sys.stdlib_module_names)


def test_destination_is_one_constant_and_never_an_argument() -> None:
    text = KERNEL_FWD_PY.read_text(encoding="utf-8")
    assert text.count(DESTINATION) == 1
    strings = [n.value for n in ast.walk(_tree()) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    options = {s for s in strings if re.fullmatch(r"--[a-z-]+", s)}
    assert options == {"--alias", "--map", "--health"}, options


BAD_ARGS = [
    [],
    ["--alias", "kernel-verify"],
    ["--alias", "kernel-verify", "--map", "8888:18800"],
    ["--alias", "kernel-verify", "--map", "8888:18800", "--map", "8888:18801"],
    ["--alias", "kernel-verify", "--map", "8888:18800", "--map", "8890:18801"],
    ["--alias", "kernel-verify", "--map", "8888:80", "--map", "8889:18801"],
    ["--alias", "kernel-verify", "--map", "8888:18800", "--map", "8889:65536"],
    ["--alias", "kernel-verify", "--map", "8888:18800", "--map", "8889:x"],
    ["--alias", "kernel-verify", "--map", "8888:18800", "--map", "8889:18801", "--extra"],
    ["--alias", "kernel-verify", "--map", "8888:18800", "--map", "8889:18801", "--host", "example.org"],
    ["--alias", "", "--map", "8888:18800", "--map", "8889:18801"],
    ["--health", "--alias", "kernel-verify"],
    ["--health", "x"],
]


@pytest.mark.parametrize("args", BAD_ARGS, ids=lambda a: " ".join(a) or "none")
def test_wrong_arguments_exit_2(args: list[str]) -> None:
    assert KERNEL_FWD_PY.exists(), "deploy/images/kernel_fwd.py does not exist"
    proc = subprocess.run(  # noqa: S603
        [sys.executable, "-I", str(KERNEL_FWD_PY), *args], capture_output=True, timeout=30, check=False,
    )
    assert proc.returncode == 2, (args, proc.returncode, proc.stderr)


@requires_docker_cli
def test_b_override_fixture_forwarders_equal_the_template_plus_command_and_networks() -> None:
    fixture = load_yaml(OVERRIDE_B)
    services = fixture["services"]
    assert {n for n in services if n.startswith("fwd-")} == set(EXPECTED_B)
    for name, (kernel, network, gateway) in EXPECTED_B.items():
        body = services[name]
        assert {k: v for k, v in body.items() if k not in ("command", "networks")} == TEMPLATE, name
        assert body["command"] == _command(kernel, gateway)
        assert body["networks"] == {network: {"aliases": [kernel]}, "kfwd-egress": {}}
    assert not any(n.startswith("kernel-") for n in services)
    assert "secrets" not in fixture


@requires_docker_cli
def test_b_render_forwarders_networks_and_no_kernel_service() -> None:
    model = b_render()
    assert not kernel_services(model)
    fwds = forwarders(model)
    assert set(fwds) == set(EXPECTED_B)
    for name, (kernel, network, gateway) in EXPECTED_B.items():
        svc = fwds[name]
        assert svc["command"] == _command(kernel, gateway)
        assert networks_of(svc) == {network, "kfwd-egress"}
        assert svc["networks"][network]["aliases"] == [kernel]
        members = {n for n, s in model["services"].items() if network in networks_of(s)}
        assert members == {name, CALLERS[name]}, (name, members)
    kfwd = model["networks"]["kfwd-egress"]
    assert not kfwd.get("internal")
    assert kfwd["driver_opts"] == {"com.docker.network.bridge.enable_icc": "false"}
    assert kfwd["ipam"]["config"] == [{"subnet": "10.230.9.0/24"}]
    assert {n for n, s in model["services"].items() if "kfwd-egress" in networks_of(s)} == set(EXPECTED_B)
    assert model["networks"]["sb-user-ivan"].get("internal") is True
    assert "sb-user-ivan" in networks_of(model["services"]["api"])


# [unit] -----------------------------------------------------------------------------------------------------


@pytest.fixture
def fwd(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """kernel_fwd.py loaded from its path, its destination host pointed at this host's loopback."""
    spec = importlib.util.spec_from_file_location("kernel_fwd_under_test", KERNEL_FWD_PY)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "DESTINATION", "127.0.0.1")
    return module


def _socketpair_capacity(chunk: int) -> int:
    """Bytes a socket pair holds before a non-blocking send would block: what the client's socket can take
    while the client reads nothing."""
    a, b = socket.socketpair()
    a.setblocking(False)
    sent = 0
    with a, b, contextlib.suppress(BlockingIOError):
        while True:
            sent += a.send(bytes(chunk))
    return sent


def _read_to_end(sock: socket.socket, timeout: float) -> tuple[bytes, bool]:
    """(the bytes read, whether the stream ended) within `timeout` s of silence."""
    sock.settimeout(timeout)
    got = bytearray()
    try:
        while chunk := sock.recv(65536):
            got += chunk
    except OSError:
        return bytes(got), False
    return bytes(got), True


# The tail beyond the client socket's measured capacity: the middle of the window above 0 and up to the stream
# writer's 64 KiB high-water mark, under which the forwarder's copy never waits in drain() (FR-DEPLOY-19).
TAIL = 32 * 1024


@dataclass
class Relayed:
    sent: bytes
    received: bytes = b""
    ended: bool = False  # the client's stream ended (not a read timeout)
    returned_s: float | None = None  # seconds from start until relay() returned
    open_while_waiting: int = -1  # the open count when the client started reading
    open_after: int = -1


async def _relay_tail(fwd: ModuleType, wait_s: float) -> Relayed:
    """One relayed connection whose upstream answers more than the client's socket holds, so a tail sits in
    the forwarder's buffer when both directions have ended. The client half-closes and reads nothing until
    relay() returns or `wait_s` pass, then reads to the end."""
    out = Relayed(os.urandom(_socketpair_capacity(fwd.CHUNK) + TAIL))

    async def upstream(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.read()
        writer.write(out.sent)
        await writer.drain()
        writer.close()
        await writer.wait_closed()

    server = await asyncio.start_server(upstream, "127.0.0.1", 0)
    async with server:
        listener = fwd.Listener("127.0.0.1", 0, server.sockets[0].getsockname()[1])
        a, b = socket.socketpair()
        with b, listener.sock:
            b.shutdown(socket.SHUT_WR)
            listener.open = 1  # as accept_loop counts it
            start = time.monotonic()
            task = asyncio.create_task(listener.relay(a))
            task.add_done_callback(lambda _: setattr(out, "returned_s", time.monotonic() - start))
            await asyncio.wait({task}, timeout=wait_s)
            out.open_while_waiting = listener.open
            out.received, out.ended = await asyncio.to_thread(_read_to_end, b, 10.0)
            await asyncio.wait_for(task, 15)
    out.open_after = listener.open
    return out


def test_relay_delivers_the_buffered_tail_before_closing(fwd: ModuleType) -> None:
    got = asyncio.run(_relay_tail(fwd, wait_s=2.0))
    assert got.returned_s is not None
    assert got.returned_s > 2.0, "relay() returned while its tail was unread"
    assert got.open_while_waiting == 1, "the slot was freed while a socket was still open"
    assert got.ended
    assert len(got.received) == len(got.sent), f"sent {len(got.sent)}, received {len(got.received)}"
    assert got.received == got.sent
    assert got.open_after == 0


def test_relay_aborts_a_tail_nobody_reads_after_the_close_timeout(
    fwd: ModuleType, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(fwd, "CLOSE_TIMEOUT_S", 0.5, raising=False)
    got = asyncio.run(_relay_tail(fwd, wait_s=0.5 + 3.0))
    assert got.returned_s is not None
    assert 0.5 <= got.returned_s < 0.5 + 3.0, got.returned_s
    assert got.open_while_waiting == 0
    assert got.open_after == 0
    assert got.ended
    assert len(got.received) < len(got.sent), "the tail was not aborted"
    assert got.sent.startswith(got.received)


def test_closed_aborts_only_the_transport_still_open(
    fwd: ModuleType, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One writer's tail is read and its transport closes itself; the other's peer reads nothing. On CPython
    3.13 an abort of the first raises, so the oracle is that abort is never called on it."""
    monkeypatch.setattr(fwd, "CLOSE_TIMEOUT_S", 2.0, raising=False)  # the reading thread's margin under load
    size = _socketpair_capacity(fwd.CHUNK) + TAIL

    async def scenario() -> tuple[list[str], int, int, int]:
        aborted: list[str] = []
        pairs = [socket.socketpair() for _ in range(2)]
        writers = []
        for name, (mine, _) in zip(("flushed", "stuck"), pairs, strict=True):
            mine.setblocking(False)
            _, writer = await asyncio.open_connection(sock=mine)
            real_abort = writer.transport.abort

            def spy(name: str = name, real_abort: Any = real_abort) -> None:
                aborted.append(name)
                real_abort()

            monkeypatch.setattr(writer.transport, "abort", spy)
            writer.write(bytes(size))
            writer.close()  # with a tail buffered
            writers.append(writer)
        (flushed, flushed_peer), (stuck, stuck_peer) = pairs
        with flushed_peer, stuck_peer:
            reading = asyncio.create_task(asyncio.to_thread(_read_to_end, flushed_peer, 5.0))
            await fwd._closed(writers)
            read, _ = await reading
        return aborted, len(read), flushed.fileno(), stuck.fileno()

    aborted, read, flushed_fd, stuck_fd = asyncio.run(scenario())
    assert read == size
    assert aborted == ["stuck"]
    assert flushed_fd == -1
    assert stuck_fd == -1


# [image] ----------------------------------------------------------------------------------------------------

IMAGE = "reader-kernel-fwd:test"
ALIAS = "kernel-test"
# The listener standing in for host.docker.internal: port 18801 echoes, port 18802 echoes each byte plus one,
# so the client can tell which mapping it went through while checking every byte.
LISTENER = r"""
import socket, threading
def serve(port, shift):
    s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("0.0.0.0", port)); s.listen(256)
    table = bytes((i + shift) % 256 for i in range(256))
    while True:
        c, _ = s.accept()
        def pump(c=c):
            while data := c.recv(65536):
                c.sendall(data.translate(table))
            c.close()
        threading.Thread(target=pump, daemon=True).start()
threading.Thread(target=serve, args=(18802, 1), daemon=True).start()
serve(18801, 0)
"""
# 1 MiB each way through 8888 (identity) and 8889 (plus one), sent and received concurrently.
RELAY = r"""
import os, socket, threading
payload = os.urandom(1 << 20)
def check(port, shift):
    c = socket.create_connection(("kernel-test", port), timeout=10)
    threading.Thread(target=lambda: (c.sendall(payload), c.shutdown(socket.SHUT_WR)), daemon=True).start()
    got = bytearray()
    while len(got) < len(payload) and (chunk := c.recv(65536)):
        got += chunk
    c.close()
    return bytes(got) == payload.translate(bytes((i + shift) % 256 for i in range(256)))
print("relay", check(8888, 0), check(8889, 1))
"""
# 64 connections held open, then a 65th that must be closed at once; holds the 64 until told to stop.
HOLD = r"""
import socket, sys, time
held = [socket.create_connection(("kernel-test", 8888), timeout=10) for _ in range(64)]
for c in held:
    c.sendall(b"x")
    assert c.recv(1) == b"x"
extra = socket.create_connection(("kernel-test", 8888), timeout=10)
extra.settimeout(3)
try:
    closed = extra.recv(1) == b""
except (TimeoutError, OSError) as e:
    closed = isinstance(e, ConnectionResetError)
print("held", closed, flush=True)
time.sleep(8)
print("alive", all((c.sendall(b"y"), c.recv(1))[1] == b"y" for c in held), flush=True)
"""
# Listening TCP sockets (state 0A) in the forwarder's network namespace, as dotted IPv4:port.
LISTENING = r"""
import socket, struct
out = []
for line in open("/proc/net/tcp").read().splitlines()[1:]:
    f = line.split()
    if f[3] == "0A":
        addr, port = f[1].split(":")
        out.append(f"{socket.inet_ntoa(struct.pack('<I', int(addr, 16)))}:{int(port, 16)}")
print(" ".join(sorted(out)))
"""
SHELLS = ["/bin/sh", "/bin/bash", "/bin/dash", "/busybox/sh"]
DOCKER_DNS = "127.0.0.11"


def _docker(*args: str, check: bool = True, timeout: float = 120) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(  # noqa: S603
        ["docker", *args], capture_output=True, text=True, timeout=timeout, check=False,  # noqa: S607
    )
    if check:
        assert proc.returncode == 0, (args, proc.stderr)
    return proc


@pytest.fixture(scope="module")
def image() -> Iterator[str]:
    assert KERNEL_FWD_DOCKERFILE.exists(), "deploy/images/kernel-fwd.Dockerfile does not exist"
    run_ok("docker", "build", "-q", "-f", str(KERNEL_FWD_DOCKERFILE), "-t", IMAGE, str(DEPLOY.parent))
    yield IMAGE
    _docker("image", "rm", IMAGE, check=False)


def _ip(container: str, network: str) -> str:
    fmt = "{{(index .NetworkSettings.Networks \"" + network + "\").IPAddress}}"
    return _docker("inspect", "-f", fmt, container).stdout.strip()


@pytest.fixture(scope="module")
def relay(image: str) -> Iterator[dict[str, str]]:
    """Two networks: `a` holds the forwarder (alias kernel-test) and the clients; `b` the listener, which the
    forwarder reaches as host.docker.internal through an --add-host on the forwarder only."""
    run = uuid.uuid4().hex[:8]
    net_a, net_b = f"kfwd-test-a-{run}", f"kfwd-test-b-{run}"
    listener, fwd = f"kfwd-test-listener-{run}", f"kfwd-test-fwd-{run}"
    names = {"net_a": net_a, "net_b": net_b, "listener": listener, "fwd": fwd, "image": image}
    try:
        _docker("network", "create", "--internal", net_a)
        _docker("network", "create", "--internal", net_b)
        _docker("run", "-d", "--name", listener, "--network", net_b, "--entrypoint", "python3", image,
                "-I", "-c", LISTENER)
        target = _ip(listener, net_b)
        assert target
        ready = "import socket\nfor p in 18801, 18802: socket.create_connection(('127.0.0.1', p), 1).close()"
        deadline = time.monotonic() + 30
        while _docker("exec", listener, "python3", "-I", "-c", ready, check=False).returncode != 0:
            assert time.monotonic() < deadline, _docker("logs", listener, check=False).stderr
            time.sleep(0.2)
        _docker("create", "--name", fwd, "--network", net_a, "--network-alias", ALIAS,
                "--add-host", f"{DESTINATION}:{target}", "--user", "65532:65532", "--read-only",
                "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true", "--memory", "64m",
                "--memory-swap", "64m", "--pids-limit", "64", "--init", image,
                "--alias", ALIAS, "--map", "8888:18801", "--map", "8889:18802")
        _docker("network", "connect", net_b, fwd)
        _docker("start", fwd)
        names["fwd_a"], names["fwd_b"] = _ip(fwd, net_a), _ip(fwd, net_b)
        deadline = time.monotonic() + 30
        while _docker("exec", fwd, "python3", "-I", "/opt/reader/kernel_fwd.py", "--health",
                      check=False).returncode != 0:
            assert time.monotonic() < deadline, _docker("logs", fwd, check=False).stderr
            time.sleep(0.5)
        yield names
    finally:
        _docker("rm", "-f", fwd, listener, check=False)
        _docker("network", "rm", net_a, net_b, check=False)


def _client(names: dict[str, str], network: str, script: str, timeout: float = 120) -> str:
    return _docker("run", "--rm", "--network", network, "--entrypoint", "python3", names["image"], "-I", "-c",
                   script, timeout=timeout).stdout


@requires_docker_daemon
def test_image_has_no_shell(image: str) -> None:
    probe = f"import os; print([p for p in {SHELLS!r} if os.path.lexists(p)])"
    out = _docker("run", "--rm", "--network", "none", "--entrypoint", "python3", image, "-I", "-c", probe)
    assert out.stdout.strip() == "[]"
    assert _docker("run", "--rm", "--network", "none", "--entrypoint", "/bin/sh", image, "-c", "true",
                   check=False).returncode != 0
    user = _docker("image", "inspect", "-f", "{{.Config.User}}", image).stdout.strip()
    assert user in ("65532", "65532:65532")


@requires_docker_daemon
def test_relays_both_ports_byte_exact(relay: dict[str, str]) -> None:
    assert _client(relay, relay["net_a"], RELAY).split() == ["relay", "True", "True"]


@requires_docker_daemon
def test_listens_only_on_the_alias_address(relay: dict[str, str]) -> None:
    found = _docker("exec", relay["fwd"], "python3", "-I", "-c", LISTENING).stdout.split()
    # Docker's embedded DNS resolver listens on 127.0.0.11 in every container's namespace on a user network.
    listening = [entry for entry in found if not entry.startswith(f"{DOCKER_DNS}:")]
    assert sorted(listening) == sorted([f"{relay['fwd_a']}:8888", f"{relay['fwd_a']}:8889"]), listening
    probe = (f"import socket\ntry:\n socket.create_connection(({relay['fwd_b']!r}, 8888), timeout=3)\n"
             " print('open')\nexcept OSError:\n print('closed')")
    assert _client(relay, relay["net_b"], probe).strip() == "closed"


@requires_docker_daemon
def test_65th_connection_closed_and_limits_held(relay: dict[str, str], record_property: Any) -> None:
    client = f"kfwd-test-hold-{uuid.uuid4().hex[:8]}"
    _docker("run", "-d", "--name", client, "--network", relay["net_a"], "--entrypoint", "python3",
            relay["image"], "-I", "-c", HOLD)
    try:
        deadline = time.monotonic() + 60
        while "held" not in (logs := _docker("logs", client, check=False).stdout):
            assert time.monotonic() < deadline, _docker("logs", client, check=False).stderr
            time.sleep(0.5)
        assert "held True" in logs, logs
        stats = _docker("stats", "--no-stream", "--format", "{{json .}}", relay["fwd"]).stdout
        row = json.loads(stats)
        used = row["MemUsage"].split("/")[0].strip()
        pids = int(row["PIDs"])
        record_property("forwarder_mem_under_64_connections", used)
        record_property("forwarder_pids_under_64_connections", pids)
        print(f"forwarder under 64 connections: memory {used}, pids {pids}")
        value, unit = re.fullmatch(r"([0-9.]+)\s*([KMG]i?B|B)", used).groups()  # type: ignore[union-attr]
        scale = {"B": 1, "KiB": 1 << 10, "MiB": 1 << 20, "GiB": 1 << 30, "kB": 1e3, "MB": 1e6, "GB": 1e9}
        assert float(value) * scale[unit] < 64 * (1 << 20)
        assert pids < 64
        _docker("wait", client, timeout=60)
        assert "alive True" in _docker("logs", client).stdout
    finally:
        _docker("rm", "-f", client, check=False)


@requires_docker_daemon
def test_wrong_arguments_exit_2_in_the_image(image: str) -> None:
    for args in (BAD_ARGS[0], BAD_ARGS[5], BAD_ARGS[9]):
        assert _docker("run", "--rm", "--network", "none", image, *args, check=False).returncode == 2, args


@requires_docker_daemon
def test_unresolvable_alias_exits_1(relay: dict[str, str]) -> None:
    proc = _docker("run", "--rm", "--network", relay["net_a"], relay["image"], "--alias", "kernel-nosuch",
                   "--map", "8888:18801", "--map", "8889:18802", check=False, timeout=60)
    assert proc.returncode == 1, proc.stderr
