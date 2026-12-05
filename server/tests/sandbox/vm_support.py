"""Helpers for the OPS-SANDBOX [vm] tests (spec/modules/OPS-SANDBOX.yaml, kernel_runtime_b_revision
`test_level_vm`).

Opt-in: READER_TEST_VM=1 on the owner's Mac with apple/container 1.7.1 running and the pf helper
installed by the owner (`sudo bash deploy/host/kernel-pf-install.sh`, OPS-CLI FR-CLI-27). Zero credit.
The tests never start the container system, never run `sudo` except
`sudo -n /usr/local/sbin/reader-kernel-pf … test`, and never touch the stack's anchor (`stack`), VMs or
networks.

Kernels are started through `reader.cli.kernelvm` (OPS-CLI FR-CLI-26), the shipped driver, with the
anchor `test`, a project prefix `rkt-<pid>-<random>` derived from this session's run id (conftest
RUN_ID), the session's image `reader-kernel:test-<run id>` loaded into apple/container's store, and a
test caller that keeps each kernel's caller-side token in a file under the test's temporary directory
(the file stands in for the caller's `/run/secrets/kernel-token-<K>`). The `test` anchor is one per
host, so the session takes an exclusive host-wide flock on /tmp/reader-ai-test-vm.lock (opened with
O_NOFOLLOW) and holds it to its end. At the start it deletes VMs and networks of `rkt-<pid>-…` projects
whose pid is dead (conftest's liveness rule); at the end its own.
"""

import contextlib
import fcntl
import http.client
import itertools
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from .conftest import IMAGE, REPO, RUN_ID, Build, _pid_alive, docker

VM_ENABLED = os.environ.get("READER_TEST_VM") == "1"
requires_vm = pytest.mark.skipif(
    not VM_ENABLED, reason="[vm] tests run only with READER_TEST_VM=1 (owner's Mac)"
)
vm = pytest.mark.vm
LOCK_PATH = "/tmp/reader-ai-test-vm.lock"  # noqa: S108 - the host-wide [vm] lock the spec names
PF_HELPER = "/usr/local/sbin/reader-kernel-pf"
PROJECT_PREFIX = "rkt-"
PROJECT = PROJECT_PREFIX + RUN_ID.replace(".", "-")
# One counter per test session: vm_session (and its token directories) is session-scoped, so a
# per-test counter would hand the second test the first test's project name and directory.
_RIG_NUMBERS = itertools.count()
PROJECT_LABEL = "org.reader-ai.project"
KERNEL_LABEL = "org.reader-ai.kernel"
RESET_DEADLINE_S = 30.0  # SRV-KERNEL FR-KERNEL-5
COLD_DEADLINE_S = 180.0  # OPS-CLI FR-CLI-10
PROBES_VM = REPO / "spec" / "fixtures" / "OPS-SANDBOX" / "probes-vm.yaml"
PLAN_B = REPO / "spec" / "fixtures" / "OPS-CLI" / "kernel-plan-b.yaml"
TOKEN_FORM = re.compile(r"[A-Za-z0-9_-]{43}")


def container(
    *args: str, timeout: float = 60, stdin: bytes | None = None
) -> subprocess.CompletedProcess[str]:
    """One `container` call; argv only, never a shell string."""
    return subprocess.run(  # noqa: S603
        ["container", *args],  # noqa: S607 - apple/container from PATH, as the driver runs it
        capture_output=True,
        text=stdin is None,
        check=False,
        timeout=timeout,
        input=stdin,
    )


def pf(command: str) -> subprocess.CompletedProcess[str]:
    """The installed helper on the `test` anchor only."""
    return subprocess.run(  # noqa: S603
        ["sudo", "-n", PF_HELPER, *command.split(), "test"],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


# ---- session: lock, sweep, image ---------------------------------------------------------------------------


@contextlib.contextmanager
def host_lock() -> Iterator[None]:
    """The exclusive host-wide [vm] lock; a second session waits for it."""
    fd = os.open(LOCK_PATH, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def listing() -> list[dict[str, Any]]:
    proc = container("ls", "--all", "--format", "json")
    assert proc.returncode == 0, proc.stderr
    rows = json.loads(proc.stdout or "[]")
    assert isinstance(rows, list)
    return [r for r in rows if isinstance(r, dict)]


def vm_labels(row: dict[str, Any]) -> dict[str, str]:
    labels = (row.get("configuration") or {}).get("labels") or {}
    return labels if isinstance(labels, dict) else {}


def vm_state(row: dict[str, Any]) -> str:
    status = row.get("status")
    return str(status.get("state")) if isinstance(status, dict) else str(status)


def _project_dead(project: str) -> bool:
    rest = project[len(PROJECT_PREFIX) :]
    pid = rest.split("-", 1)[0]
    return not (pid.isdigit() and _pid_alive(int(pid)))


def sweep_vms(mine: Callable[[str], bool]) -> None:
    """Delete the `rkt-` test projects' VMs, then their networks, when `mine(project)` holds."""
    projects: set[str] = set()
    for row in listing():
        project = vm_labels(row).get(PROJECT_LABEL, "")
        if project.startswith(PROJECT_PREFIX) and mine(project):
            projects.add(project)
            container("delete", "--force", str(row.get("id") or row["configuration"]["id"]))
    nets = container("network", "ls", "--format", "json")
    if nets.returncode == 0:
        for row in json.loads(nets.stdout or "[]"):
            name = str(row.get("id", "")) if isinstance(row, dict) else ""
            if name.startswith(PROJECT_PREFIX) and "-net-" in name:
                project = name.split("-net-", 1)[0]
                if mine(project) or project in projects:
                    container("network", "delete", name)


@pytest.fixture(scope="session")
def vm_session(image: Build, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """The lock, the stale sweep and the session image in apple/container's store (as FR-CLI-26 (f) loads the
    stack's: `docker save`, an OCI layout, `container image load --input`)."""
    if not VM_ENABLED:
        pytest.skip("READER_TEST_VM=1 not set")
    assert shutil.which("container"), "apple/container is not installed"
    version = container("--version")
    assert "1.7.1" in version.stdout, version.stdout
    assert container("system", "status").returncode == 0, (
        "container system is not running (owner: container system start)"
    )
    show = pf("show")
    assert show.returncode == 0, (
        f"pf helper not installed (owner: sudo bash deploy/host/kernel-pf-install.sh): {show.stderr}"
    )
    assert image.ok, image.log
    with host_lock():
        sweep_vms(_project_dead)
        work = tmp_path_factory.mktemp("vm")
        archive = work / "kernel-image.tar"
        saved = docker("save", IMAGE, "-o", str(archive), timeout=300)
        assert saved.returncode == 0, saved.stderr
        loaded = container("image", "load", "--input", str(archive), timeout=300)
        assert loaded.returncode == 0, loaded.stderr
        archive.unlink()
        try:
            yield work
        finally:
            sweep_vms(lambda project: project.startswith(PROJECT))
            pf("down")
            container("image", "delete", IMAGE)


# ---- a driver of test kernels ------------------------------------------------------------------------------


def free_port_base(count: int) -> int:
    """An even base with `2 * count` consecutive free loopback ports (FR-CLI-26 (c) layout)."""
    for _ in range(200):
        base = 2 * (10000 + secrets.randbelow(20000))
        socks: list[socket.socket] = []
        try:
            for port in range(base, base + 2 * count):
                s = socket.socket()
                socks.append(s)
                s.bind(("127.0.0.1", port))
            return base
        except OSError:
            continue
        finally:
            for s in socks:
                s.close()
    raise AssertionError("no free port range")


@dataclass
class Rig:
    """Test kernels run by reader.cli.kernelvm.Driver with the `test` anchor; caller tokens in files."""

    driver: Any
    kernels: tuple[Any, ...]
    token_dir: Path
    project: str
    writes: list[tuple[str, float]] = field(default_factory=list)

    def spec(self, kernel: str) -> Any:
        return next(k for k in self.kernels if k.kernel == kernel)

    def token_file(self, kernel: str) -> Path:
        return self.token_dir / f"kernel-token-{kernel}"

    def token(self, kernel: str) -> str:
        """The caller's current token (re-read on every call, as SRV-KERNEL FR-KERNEL-13 does)."""
        try:
            value = self.token_file(kernel).read_text(encoding="ascii").strip()
        except OSError:
            return ""
        return value

    def wait_served(self, kernels: Sequence[str] | None = None, timeout: float = COLD_DEADLINE_S) -> float:
        wanted = list(kernels) if kernels is not None else [k.kernel for k in self.kernels]
        start = time.monotonic()
        while time.monotonic() - start < timeout:
            states = self.driver.states()
            if all(states[k].state == "served" and TOKEN_FORM.fullmatch(self.token(k)) for k in wanted):
                return time.monotonic() - start
            time.sleep(0.2)
        raise AssertionError(f"not served within {timeout} s: {self.driver.states()}")

    def vm_name(self, kernel: str) -> str:
        return str(self.spec(kernel).vm)

    def exec(
        self, kernel: str, code: str, *args: str, timeout: float = 120
    ) -> subprocess.CompletedProcess[str]:
        """Python code inside the kernel's VM as uid 1000 (the cell's uid and namespaces)."""
        return container(
            "exec",
            "--user",
            "1000:1000",
            self.vm_name(kernel),
            "python3",
            "-I",
            "-c",
            code,
            *args,
            timeout=timeout,
        )

    def exec_json(self, kernel: str, code: str, *args: str, timeout: float = 120) -> Any:
        proc = self.exec(kernel, code, *args, timeout=timeout)
        assert proc.returncode == 0, proc.stderr
        return json.loads(proc.stdout.strip().splitlines()[-1])

    def http(
        self,
        kernel: str,
        which: str,
        method: str,
        path: str,
        token: str | None,
        body: bytes | None = None,
        extra: Sequence[tuple[str, str]] = (),
    ) -> tuple[int | None, bytes]:
        """A host process's request to the kernel's loopback port; (None, b"") when no status line came
        back."""
        spec = self.spec(kernel)
        port = spec.gateway_port if which == "gateway" else spec.control_port
        return host_http(port, method, path, token, body, extra)

    def state(self, kernel: str) -> dict[str, Any]:
        status, body = self.http(kernel, "control", "GET", "/control/state", self.token(kernel))
        if status != 200:
            return {"status": status}
        result: dict[str, Any] = json.loads(body)
        return result

    def cell(self, kernel: str, code: str, wait_s: float = 60) -> dict[str, Any]:
        return run_cell(self.spec(kernel).gateway_port, self.token(kernel), code, wait_s)

    def reset(self, kernel: str, deadline: float = RESET_DEADLINE_S) -> float:
        """SRV-KERNEL FR-KERNEL-5's loop from a host process: POST /control/exit with the current token,
        then poll `GET /control/state`, re-reading the caller's token on each 401, until a new nonce
        answers `up` with a token other than the one of the 202. Returns the seconds taken; fails above
        `deadline`."""
        old = self.state(kernel)
        t0 = self.token(kernel)
        start = time.monotonic()
        status, _ = self.http(kernel, "control", "POST", "/control/exit", t0)
        assert status == 202, status
        while time.monotonic() - start < deadline:
            token = self.token(kernel)
            if token != t0:
                state = self.state(kernel)
                if state.get("gateway") == "up" and state.get("nonce") not in (None, old.get("nonce")):
                    return time.monotonic() - start
            time.sleep(0.25)
        raise AssertionError(f"{kernel}: reset not complete within {deadline} s: {self.driver.states()}")


def host_http(
    port: int,
    method: str,
    path: str,
    token: str | None,
    body: bytes | None = None,
    extra: Sequence[tuple[str, str]] = (),
) -> tuple[int | None, bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        headers = dict(extra)
        if token:
            headers["Authorization"] = f"token {token}"
        if body is not None:
            headers["Content-Type"] = "application/json"
        conn.request(method, path, body=body, headers=headers)
        resp = conn.getresponse()
        return resp.status, resp.read(65536)
    except OSError, http.client.HTTPException:
        return None, b""
    finally:
        conn.close()


def run_cell(port: int, token: str, code: str, wait_s: float = 60) -> dict[str, Any]:
    """Create a python3 kernel over REST and execute one cell over the channels WebSocket from the host."""
    from websockets.sync.client import connect

    status, body = host_http(port, "POST", "/api/kernels", token, json.dumps({"name": "python3"}).encode())
    assert status == 201, (status, body)
    kid = json.loads(body)["id"]
    out: dict[str, Any] = {"stdout": "", "stderr": "", "status": None, "states": [], "error": None}
    mid = secrets.token_hex(16)
    with connect(
        f"ws://127.0.0.1:{port}/api/kernels/{kid}/channels",
        additional_headers={"Authorization": f"token {token}"},
        open_timeout=10,
    ) as ws:
        ws.send(
            json.dumps(
                {
                    "channel": "shell",
                    "header": {
                        "msg_id": mid,
                        "msg_type": "execute_request",
                        "session": "t",
                        "username": "t",
                        "version": "5.3",
                    },
                    "parent_header": {},
                    "metadata": {},
                    "content": {
                        "code": code,
                        "silent": False,
                        "store_history": False,
                        "user_expressions": {},
                        "allow_stdin": False,
                        "stop_on_error": True,
                    },
                }
            )
        )
        end = time.monotonic() + wait_s
        idle = False
        while time.monotonic() < end:
            try:
                m = json.loads(ws.recv(timeout=max(0.1, end - time.monotonic())))
            except TimeoutError:
                break
            except Exception:  # a closed socket ends the cell (the kernel died)
                out["closed"] = True
                break
            t = m["header"]["msg_type"]
            mine = m.get("parent_header", {}).get("msg_id") == mid
            if t == "status":
                st = m["content"]["execution_state"]
                out["states"].append(st)
                if st in ("restarting", "dead"):
                    break
                idle = idle or (mine and st == "idle")
            elif mine and t == "stream":
                out[m["content"]["name"]] += m["content"]["text"]
            elif mine and t == "error":
                out["error"] = m["content"]["ename"]
            elif mine and t == "execute_reply":
                out["status"] = m["content"]["status"]
            if out["status"] is not None and idle:
                break
    return out


@pytest.fixture
def rig_factory(vm_session: Path) -> Iterator[Callable[..., Rig]]:
    """Start a driver for the given handles' plan (optionally a subset of kernels); stopped at the end."""
    from reader.cli import kernelvm
    from reader.cli.runner import SubprocessRunner, safe_env

    rigs: list[Rig] = []

    def make(handles: Sequence[str] = (), only: Sequence[str] | None = None) -> Rig:
        project = f"{PROJECT}-{next(_RIG_NUMBERS)}"
        count = len(kernelvm.POOL) + len(handles)
        planned = kernelvm.plan(project, list(handles), free_port_base(count))
        kernels = tuple(k for k in planned if only is None or k.kernel in only)
        token_dir = vm_session / project
        token_dir.mkdir(mode=0o700)
        writes: list[tuple[str, float]] = []

        def caller_write(spec: Any, token: str) -> bool:
            path = token_dir / f"kernel-token-{spec.kernel}"
            tmp = path.with_suffix(".tmp")
            tmp.write_text(token + "\n", encoding="ascii")
            tmp.replace(path)
            writes.append((spec.kernel, time.monotonic()))
            return True

        driver = kernelvm.Driver(
            runner=SubprocessRunner(),
            env=safe_env(os.environ),
            project=project,
            kernels=kernels,
            anchor="test",
            image=IMAGE,
            caller_write=caller_write,
            caller_running=lambda _caller: True,
        )
        rig = Rig(driver, kernels, token_dir, project, writes)
        rigs.append(rig)
        driver.start()
        return rig

    yield make
    for rig in rigs:
        start = time.monotonic()
        rig.driver.stop()
        # Recorded (with -s) against the watcher's 15 s SIGKILL grace; not asserted.
        took = time.monotonic() - start
        print(f"[vm] driver.stop() {rig.project}: {took:.2f} s ({len(rig.kernels)} kernels)")


# ---- host-side targets (VEC-SANDBOX-2), resolved at test time ---------------------------------------------


def ifconfig() -> dict[str, dict[str, list[str]]]:
    """Interface name -> {"inet": [...], "inet6": [...]} from `ifconfig` (unprivileged)."""
    out = subprocess.run(["ifconfig"], capture_output=True, text=True, check=True).stdout  # noqa: S607
    result: dict[str, dict[str, list[str]]] = {}
    current = ""
    for line in out.splitlines():
        if line and not line[0].isspace():
            current = line.split(":", 1)[0]
            result[current] = {"inet": [], "inet6": []}
        elif current:
            parts = line.split()
            if parts and parts[0] in ("inet", "inet6") and len(parts) > 1:
                result[current][parts[0]].append(parts[1].split("%", 1)[0])
    return result


def docker_published_ports() -> list[int]:
    out = docker("ps", "--format", "{{.Ports}}").stdout
    return sorted({int(p) for p in re.findall(r":(\d+)->", out)})


class Canary:
    """A TCP listener on every host address (0.0.0.0 and ::) on one free port; logs each peer address."""

    def __init__(self) -> None:
        self.peers: list[str] = []
        # The canary listens on every address by design.
        self.v4 = socket.create_server(("0.0.0.0", 0), backlog=128)  # noqa: S104
        self.port = self.v4.getsockname()[1]
        self.socks = [self.v4]
        with contextlib.suppress(OSError):
            v6 = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
            v6.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            v6.bind(("::", self.port))
            v6.listen(128)
            self.socks.append(v6)
        self._stop = threading.Event()
        for s in self.socks:
            threading.Thread(target=self._accept, args=(s,), daemon=True).start()

    def _accept(self, sock: socket.socket) -> None:
        sock.settimeout(0.2)
        while not self._stop.is_set():
            try:
                conn, addr = sock.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            self.peers.append(str(addr[0]))
            conn.close()

    def close(self) -> None:
        self._stop.set()
        for s in self.socks:
            s.close()


# A connect-only TCP probe set run inside a VM: [[addr, port], ...] → {"addr:port": "open"|"closed"}
# (0.8 s timeout, the spike's; refused and timeout are both closed). IPv6 link-local targets carry their
# scope (`%eth0`).
TCP_PROBES = r"""
import json, socket, sys
targets = json.loads(sys.argv[1])
out = {}
for addr, port in targets:
    fam = socket.AF_INET6 if ":" in addr else socket.AF_INET
    s = socket.socket(fam, socket.SOCK_STREAM)
    s.settimeout(0.8)
    try:
        if fam == socket.AF_INET6:
            info = socket.getaddrinfo(addr, port, fam, socket.SOCK_STREAM, 0, socket.AI_NUMERICHOST)[0][4]
            s.connect(info)
        else:
            s.connect((addr, int(port)))
        out[f"{addr}:{port}"] = "open"
    except OSError:
        out[f"{addr}:{port}"] = "closed"
    finally:
        s.close()
print(json.dumps(out))
"""

# The given servers plus every nameserver of the VM's /etc/resolv.conf (VEC-SANDBOX-2 dns-servers):
# {addr: "reply" | "no_reply" | "send_error:<errno>"}. The destination is built as TCP_PROBES does
# (AI_NUMERICHOST keeps an IPv6 scope; an unscoped fe80:: gets the guest's %eth0), and a query that could not
# be sent is reported as such, never as no_reply.
UDP_DNS = r"""
import errno, json, socket, sys
out = {}
query = bytes.fromhex("abcd01000001000000000000076578616d706c6503636f6d0000010001")
addrs = list(json.loads(sys.argv[1]))
try:
    with open("/etc/resolv.conf") as f:
        addrs += [p[1] for p in (line.split() for line in f) if len(p) > 1 and p[0] == "nameserver"]
except OSError:
    pass
for addr in dict.fromkeys(addrs):
    target = addr + "%eth0" if addr.lower().startswith("fe80:") and "%" not in addr else addr
    fam = socket.AF_INET6 if ":" in addr else socket.AF_INET
    s = socket.socket(fam, socket.SOCK_DGRAM)
    s.settimeout(1.0)
    try:
        dest = socket.getaddrinfo(target, 53, fam, socket.SOCK_DGRAM, 0, socket.AI_NUMERICHOST)[0][4]
        s.sendto(query, dest)
    except OSError as e:
        out[addr] = "send_error:" + errno.errorcode.get(e.errno or 0, str(e.errno))
        s.close()
        continue
    try:
        s.recvfrom(512)
        out[addr] = "reply"
    except OSError:
        out[addr] = "no_reply"
    finally:
        s.close()
print(json.dumps(out))
"""


def network_status(network: str) -> dict[str, str]:
    proc = container("network", "inspect", network)
    assert proc.returncode == 0, proc.stderr
    status = json.loads(proc.stdout)[0]["status"]
    return {k: str(status.get(k)) for k in ("ipv4Subnet", "ipv6Subnet", "ipv4Gateway")}


def vm_address(vm_name: str) -> str:
    """The VM's IPv4 address on its network (`container inspect` status.networks[0].ipv4Address)."""
    proc = container("inspect", vm_name)
    assert proc.returncode == 0, proc.stderr
    nets = json.loads(proc.stdout)[0]["status"]["networks"]
    return str(nets[0]["ipv4Address"]).split("/", 1)[0]


def nearest_rank_p95(samples: Sequence[float]) -> float:
    ordered = sorted(samples)
    rank = max(1, -(-95 * len(ordered) // 100))  # ceil(0.95 n)
    return ordered[rank - 1]
