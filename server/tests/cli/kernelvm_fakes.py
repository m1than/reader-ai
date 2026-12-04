"""A simulated host for OPS-CLI's kernel driver under B (FR-CLI-26, -27, -28): apple/container's VMs and
networks, vmnet bridges, `ifconfig`, the pf helper behind `sudo -n` and the kernels' token files, behind the
Runner protocol. Every call is recorded with its argv, env and stdin; failures are injected per call kind.

Shapes follow VEC-CLI-6 (spec/fixtures/OPS-CLI/container-outputs/): `container ls --all --format json` in
ManagedContainer encoding, `network inspect` with `status.{ipv4Subnet, ipv4Gateway, ipv6Subnet}` and
`config.labels`, `ifconfig` blocks, and the helper's `show` lines.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[3]
OUTPUTS = REPO / "spec" / "fixtures" / "OPS-CLI" / "container-outputs"
HELPER = "/usr/local/sbin/reader-kernel-pf"
PROJECT_LABEL = "org.reader-ai.project"
KERNEL_LABEL = "org.reader-ai.kernel"
VERSION_TEXT = (OUTPUTS / "version.txt").read_bytes()


def output(name: str) -> bytes:
    return (OUTPUTS / name).read_bytes()


@dataclass
class Rec:
    argv: list[str]
    env: dict[str, str] | None
    stdin: bytes | None
    timeout: float | None
    start: float
    end: float = 0.0
    code: int = 0
    out: bytes = b""
    # the VMs at the time of the call: name -> (state, token written into this incarnation)
    snapshot: dict[str, tuple[str, bool]] = field(default_factory=dict)
    default_running: bool = False

    @property
    def kind(self) -> str:
        return kind_of(self.argv)


def kind_of(argv: list[str]) -> str:
    if argv[:1] in (["ifconfig"], ["caller-write"]):
        return argv[0]
    if argv[:3] == ["sudo", "-n", HELPER] and len(argv) > 3:
        return f"pf-{argv[3]}"
    if argv[:1] == ["container"] and len(argv) > 1:
        if argv[1] == "network" and len(argv) > 2:
            return f"network-{argv[2]}"
        if argv[1] in ("system", "image", "builder") and len(argv) > 2:
            return f"{argv[1]}-{argv[2]}"
        return argv[1]
    if argv[:2] == ["docker", "exec"]:
        return "docker-exec"
    return " ".join(argv[:2])


@dataclass
class Vm:
    name: str
    labels: dict[str, str]
    network: str
    state: str = "running"
    token: str | None = None
    argv: list[str] = field(default_factory=list)


class HostWorld:
    """The host as the driver sees it. Thread-safe (the driver runs starts concurrently)."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self.lock = threading.RLock()
        self.calls: list[Rec] = []
        self.vms: dict[str, Vm] = {}
        self.networks: dict[str, dict[str, Any]] = {}
        self.others: list[dict[str, Any]] = []        # non-kernel VMs (default network, builder)
        self.bridge_of: dict[str, str] = {}           # network -> bridgeN while a VM is attached
        self.next_bridge = 101
        self.subnet_index = 0
        self.pf_enabled = True
        self.main_anchor = True
        self.anchor_rules: dict[str, list[str]] = {"stack": [], "test": []}
        self.applied: list[list[str]] = []            # entries of every successful apply
        self.fail: dict[str, int] = {}                # kind -> number of next calls of that kind that fail
        self.fail_always: set[str] = set()
        self.fail_pattern: dict[str, list[bool]] = {}
        self.no_bridge: set[str] = set()              # networks whose bridge never appears
        self.delays: dict[str, float] = {}            # kind -> seconds a call takes (threaded tests)
        self.inspect_override: dict[str, dict[str, str]] = {}
        self.before_call: Callable[[list[str]], None] | None = None
        self.version = VERSION_TEXT
        self.status_running = True
        self.save_layout: str = "oci"                 # what `docker save` writes: oci | docker
        self.images: set[str] = set()

    # helpers for tests

    def add_default_vm(self, name: str, state: str = "running", builder: bool = False) -> None:
        labels = {"com.apple.container.resource.role": "builder"} if builder else {}
        self.others.append({"name": name, "state": state, "labels": labels, "network": "default"})

    def add_network(self, name: str, labels: dict[str, str] | None) -> None:
        with self.lock:
            self.subnet_index += 1
            i = self.subnet_index
            self.networks[name] = {
                "labels": dict(labels or {}),
                "v4": f"192.0.{i}.0/24",
                "gw": f"192.0.{i}.1",
                "v6": f"fd00:db8:0:{i:x}::/64",
            }

    def add_vm(self, name: str, labels: dict[str, str], network: str, state: str = "running") -> None:
        with self.lock:
            self.vms[name] = Vm(name, dict(labels), network, state)
            if state == "running":
                self._attach(network)

    def stop_vm(self, name: str) -> None:
        """The supervisor exited (POST /control/exit, fail-stop or crash): the VM stops."""
        with self.lock:
            vm = self.vms.get(name)
            if vm is not None:
                vm.state = "stopped"
                self._detach(vm.network)

    def kernel_tokens(self) -> dict[str, str | None]:
        with self.lock:
            return {name: vm.token for name, vm in self.vms.items()}

    def by_kind(self, kind: str) -> list[Rec]:
        with self.lock:
            return [c for c in self.calls if c.kind == kind]

    def kinds(self) -> list[str]:
        with self.lock:
            return [c.kind for c in self.calls]

    # internals

    def _attach(self, network: str) -> None:
        if network in self.no_bridge or network not in self.networks:
            return
        if network not in self.bridge_of:
            self.bridge_of[network] = f"bridge{self.next_bridge}"
            self.next_bridge += 1

    def _detach(self, network: str) -> None:
        if not any(v.network == network and v.state == "running" for v in self.vms.values()):
            self.bridge_of.pop(network, None)

    def _ls(self) -> bytes:
        items: list[dict[str, Any]] = []
        for vm in self.vms.values():
            items.append({
                "id": vm.name,
                "configuration": {
                    "id": vm.name, "labels": vm.labels,
                    "networks": [{"network": vm.network, "options": {"hostname": vm.name}}],
                },
                "status": {"state": vm.state, "networks": []},
            })
        for other in self.others:
            items.append({
                "id": other["name"],
                "configuration": {
                    "id": other["name"], "labels": other["labels"],
                    "networks": [{"network": other["network"], "options": {"hostname": other["name"]}}],
                },
                "status": {"state": other["state"], "networks": []},
            })
        return json.dumps(items).encode()

    def _net_json(self, name: str) -> dict[str, Any]:
        net = self.networks[name]
        status = self.inspect_override.get(name) or {
            "ipv4Subnet": net["v4"], "ipv4Gateway": net["gw"], "ipv6Subnet": net["v6"]
        }
        return {"id": name, "config": {"id": name, "mode": "hostOnly", "labels": net["labels"]},
                "status": status, "state": "running"}

    def _ifconfig(self) -> bytes:
        lines = ["lo0: flags=8049<UP,LOOPBACK,RUNNING,MULTICAST> mtu 16384",
                 "\tinet 127.0.0.1 netmask 0xff000000"]
        for network, bridge in sorted(self.bridge_of.items(), key=lambda kv: kv[1]):
            gw = self.networks[network]["gw"]
            lines += [f"{bridge}: flags=8a63<UP,BROADCAST,RUNNING> mtu 1500",
                      f"\tinet {gw} netmask 0xffffff00 broadcast {gw[:-1]}255", "\tstatus: active"]
        return ("\n".join(lines) + "\n").encode()

    def _rules(self, entries: list[str]) -> list[str]:
        out: list[str] = []
        for entry in entries:
            v4, v6, bridge = entry.split(",")
            out += [f"pass out quick inet from any to {v4} flags S/SA keep state",
                    f"block drop in quick on ! lo0 inet from {v4} to any",
                    f"block drop in quick on ! lo0 inet6 from {v6} to any",
                    f"block drop in quick on {bridge} all"]
        return out

    def _apply(self, anchor: str, entries: list[str]) -> tuple[int, bytes, bytes]:
        carried = {self.networks[n]["gw"]: b for n, b in self.bridge_of.items()}
        seen_v4: set[str] = set()
        seen_br: set[str] = set()
        for entry in entries:
            v4, _v6, bridge = entry.split(",")
            if v4 in seen_v4 or bridge in seen_br:
                return 2, b"", b"reader-kernel-pf: duplicate entry\n"
            seen_v4.add(v4)
            seen_br.add(bridge)
            if carried.get(v4[: -len("0/24")] + "1") != bridge:
                return 2, b"", f"reader-kernel-pf: {bridge} does not carry the gateway of {v4}\n".encode()
        self.anchor_rules[anchor] = self._rules(entries)
        self.applied.append(list(entries))
        self.pf_enabled = True
        return 0, b"", b""

    def _show(self, anchor: str) -> bytes:
        lines = [f"Status: {'Enabled' if self.pf_enabled else 'Disabled'}",
                 f"main-anchor: {'present' if self.main_anchor else 'absent'}",
                 *(f"rule: {r}" for r in self.anchor_rules[anchor])]
        return ("\n".join(lines) + "\n").encode()

    def _injected(self, kind: str) -> bool:
        if kind in self.fail_always:
            return True
        pattern = self.fail_pattern.get(kind)
        if pattern:   # per call of this kind: True fails it (e.g. [False, True]: ok, then a failure)
            return pattern.pop(0)
        if self.fail.get(kind, 0) > 0:
            self.fail[kind] -= 1
            return True
        return False

    def answer(self, argv: list[str], stdin: bytes | None) -> tuple[int, bytes, bytes]:
        kind = kind_of(argv)
        if self._injected(kind):
            return 1, b"", b"injected failure\n"
        if kind == "--version":
            return 0, self.version, b""
        if kind == "system-status":
            return (0, output("system-status-running.json"), b"") if self.status_running else (
                1, output("system-status-stopped.json"), b"")
        if kind == "ls":
            return 0, self._ls(), b""
        if kind == "network-ls":
            return 0, json.dumps([self._net_json(n) for n in self.networks]).encode(), b""
        if kind == "network-inspect":
            name = argv[-1]
            if name not in self.networks:
                return 1, b"", f"Error: network not found: {name}\n".encode()
            return 0, json.dumps([self._net_json(name)]).encode(), b""
        if kind == "network-create":
            name = argv[-1]
            labels = dict(
                a.split("=", 1) for a, prev in zip(argv[1:], argv, strict=False) if prev == "--label"
            )
            self.add_network(name, labels)
            return 0, b"", b""
        if kind == "network-delete":
            self.networks.pop(argv[-1], None)
            return 0, b"", b""
        if kind == "run":
            name = argv[argv.index("--name") + 1]
            labels = dict(
                a.split("=", 1) for a, prev in zip(argv[1:], argv, strict=False) if prev == "--label"
            )
            network = argv[argv.index("--network") + 1]
            if name in self.vms:
                return 1, b"", b"Error: exists\n"
            self.vms[name] = Vm(name, labels, network, "running", argv=list(argv))
            self._attach(network)
            return 0, b"", b""
        if kind == "delete":
            name = argv[-1]
            vm = self.vms.pop(name, None)
            if vm is not None:
                self._detach(vm.network)
            return 0, b"", b""
        if kind == "exec":
            vm = self.vms.get(argv[argv.index("--user") + 2])
            if vm is None or vm.state != "running":
                return 1, b"", b"Error: not running\n"
            vm.token = (stdin or b"").decode()
            return 0, b"", b""
        if kind == "ifconfig":
            return 0, self._ifconfig(), b""
        if kind == "pf-apply":
            return self._apply(argv[4], argv[5:])
        if kind == "pf-show":
            return 0, self._show(argv[4]), b""
        if kind == "pf-down":
            self.anchor_rules[argv[4]] = []
            return 0, b"", b""
        if kind == "image-load":
            self.images.add("reader-kernel:local")
            return 0, b"", b""
        if kind == "image-inspect" or (argv[:3] == ["container", "image", "inspect"]):
            return (0, b"[]", b"") if "reader-kernel:local" in self.images else (1, b"", b"not found\n")
        if argv[:3] == ["docker", "image", "inspect"]:
            return 0, b"sha256:abc\n", b""
        if argv[:2] == ["docker", "save"]:
            import io
            import tarfile

            target = Path(argv[argv.index("-o") + 1])
            with tarfile.open(target, "w") as tar:
                names = ["oci-layout", "index.json"] if self.save_layout == "oci" else ["manifest.json"]
                for member in names:
                    info = tarfile.TarInfo(member)
                    data = b"{}"
                    info.size = len(data)
                    tar.addfile(info, io.BytesIO(data))
            return 0, b"", b""
        return 0, b"", b""

    # Runner protocol

    def run(self, argv: Any, *, env: Any, stdin: bytes | None = None, timeout: float | None = None) -> Any:
        from reader.cli.runner import Result

        argv = [str(a) for a in argv]
        if self.before_call is not None:
            self.before_call(argv)
        rec = Rec(argv, None if env is None else dict(env), stdin, timeout, self.clock())
        with self.lock:
            rec.snapshot = {n: (v.state, v.token is not None) for n, v in self.vms.items()}
            rec.default_running = any(o["state"] == "running" for o in self.others)
            self.calls.append(rec)
        delay = self.delays.get(kind_of(argv), 0.0)
        if delay:
            time.sleep(delay)
        with self.lock:
            code, out, err = self.answer(argv, stdin)
        rec.end = self.clock()
        rec.code = code
        rec.out = out
        return Result(code, out, err)

    def stream(self, argv: Any, *, env: Any) -> Any:
        raise AssertionError("the kernel driver never streams")


@dataclass
class Callers:
    """The callers' side of FR-CLI-28: which caller containers run, and the files written into them."""

    running: set[str] = field(default_factory=lambda: {"api", "worker"})
    files: dict[tuple[str, str], str] = field(default_factory=dict)   # (caller, kernel) -> token
    writes: list[tuple[str, str]] = field(default_factory=list)       # (caller, kernel) in call order
    fail_next: int = 0
    lock: threading.Lock = field(default_factory=threading.Lock)
    world: HostWorld | None = None

    def is_running(self, caller: str) -> bool:
        return caller in self.running

    def write(self, spec: Any, token: str) -> bool:
        with self.lock:
            if self.world is not None:   # recorded in the world's call order too
                self.world.calls.append(Rec(["caller-write", spec.caller, spec.kernel], None, None, None,
                                            self.world.clock()))
            self.writes.append((spec.caller, spec.kernel))
            if self.fail_next > 0:
                self.fail_next -= 1
                return False
            self.files[(spec.caller, spec.kernel)] = token
            return True


class FakeTime:
    """A clock whose sleep advances it (single-threaded driver tests)."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += max(seconds, 0.0)
