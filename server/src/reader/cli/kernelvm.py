"""The kernel driver under `kernels.runtime: apple-container` (ADR-0042 option B; OPS-CLI FR-CLI-26, -27,
-28).

One apple/container VM per kernel service, each on its own `--internal` network, publishing 8888 and 8889 on
127.0.0.1 only. The driver runs inside the watcher: it starts the VMs, finds each network's vmnet bridge,
loads the pf anchor through the root-owned helper (`sudo -n /usr/local/sbin/reader-kernel-pf`), delivers a
fresh token to the kernel and then to its caller, re-creates a VM whose supervisor exited (the reset), and
every `PF_CHECK_INTERVAL_S` checks that pf still enforces the expected rules, deleting every kernel when it
does not.

Fail closed (INV-CLI-10): no token reaches a kernel unless its bridge was found, the anchor holding its entry
was applied and shown as expected, and no running VM on apple/container's default network was listed during
its start. Tokens live only in this process's memory and on the stdin of the two delivery calls (INV-CLI-2).
"""

from __future__ import annotations

import contextlib
import functools
import json
import logging
import os
import re
import secrets
import socket
import stat
import tarfile
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from reader.cli.errors import CliError
from reader.cli.log import LOGGER, log_event
from reader.cli.runner import CommandFailed, CommandTimeout, Result, Runner

# Bounds (OPS-CLI kernel_runtime_b_revision.bounds; chosen, initial values unless a source is named)
CONTAINER_VERSION: Final = "1.7.1"        # the version the spike measured (RESULT.md Setup)
MAX_KERNEL_SERVICES: Final = 8            # ADR-0042 revisit_when; the helper's entry limit
POLL_INTERVAL_S: Final = 0.5
PF_CHECK_INTERVAL_S: Final = 2
BRIDGE_WAIT_S: Final = 10
BRIDGE_POLL_S: Final = 0.2
START_BACKOFF_S: Final = (1, 2, 4, 8, 16, 30)
BACKOFF_RESET_S: Final = 60               # served this long: the next failure starts the backoff again
CALL_TIMEOUT_S: Final = 10                # FR-CLI-6's structural bound
IMAGE_LOAD_TIMEOUT_S: Final = 300
DELIVERY_RETRIES: Final = 3               # FR-CLI-6
DELIVERY_RETRY_DELAY_S: Final = 1

KERNEL_IMAGE: Final = "reader-kernel:local"
HELPER: Final = "/usr/local/sbin/reader-kernel-pf"
HELPER_PARENTS: Final = ("/usr/local", "/usr/local/sbin", "/etc/sudoers.d")
OWNER_STEP: Final = "run `sudo bash deploy/host/kernel-pf-install.sh` once"
ANCHORS: Final = {"stack": "com.apple/250.reader-kernels", "test": "com.apple/251.reader-kernels-test"}
PROJECT_LABEL: Final = "org.reader-ai.project"
KERNEL_LABEL: Final = "org.reader-ai.kernel"
TOKEN_FILE: Final = "/run/reader/token"  # noqa: S105 - a path inside the VM, not a password
KERNEL_DELIVERY_SCRIPT: Final = (
    "umask 077; cat > /run/reader/.token.tmp && mv /run/reader/.token.tmp /run/reader/token"
)
KERNEL_NAME: Final = re.compile(r"kernel-(?:verify|agent|pair-1|user-[a-z0-9][a-z0-9-]{0,49})")
POOL: Final = (("kernel-verify", "worker"), ("kernel-agent", "worker"), ("kernel-pair-1", "api"))
CALLER_UID: Final = 10001                 # api and worker (OPS-DEPLOY's server image user)
B_FLAGS: Final = (                        # spikes/kernel-microvm run.sh B_FLAGS plus /run/reader (VEC-CLI-5)
    "--user", "1000:1000", "--read-only",
    "--tmpfs", "/home/lab", "--tmpfs", "/tmp", "--tmpfs", "/run/evcxr", "--tmpfs", "/run/reader",  # noqa: S108
    "--cap-drop", "ALL", "--ulimit", "nproc=256:256", "--memory", "2g", "--cpus", "2", "--no-dns",
)
_VERSION: Final = re.compile(r"container CLI version (\S+)")
_INET: Final = re.compile(r"^\s+inet (\d+\.\d+\.\d+\.\d+) netmask (0x[0-9a-f]+)\b")
_BRIDGE: Final = re.compile(r"bridge[0-9]{1,3}")

log = logging.getLogger("reader.cli.kernelvm")


# The plan (FR-CLI-26 b, c; VEC-CLI-5) -------------------------------------------------------------------


@dataclass(frozen=True)
class KernelSpec:
    kernel: str
    vm: str
    network: str
    gateway_port: int
    control_port: int
    caller: str
    caller_uid: int
    forwarder: str
    compose_network: str


def kernel_services(handles: Sequence[str]) -> list[tuple[str, str]]:
    """The declared set in order: the pool, then one kernel per user; (kernel service, caller)."""
    services = [*POOL, *((f"kernel-user-{h}", "api") for h in handles)]
    if len(services) > MAX_KERNEL_SERVICES:
        raise CliError(
            "too_many_kernels",
            f"{len(services)} kernel services; at most {MAX_KERNEL_SERVICES} under kernels.runtime "
            "apple-container (ADR-0042 revisit_when)",
        )
    return services


def plan(project: str, handles: Sequence[str], base: int) -> tuple[KernelSpec, ...]:
    out: list[KernelSpec] = []
    for i, (kernel, caller) in enumerate(kernel_services(handles)):
        short = kernel.removeprefix("kernel-")
        out.append(KernelSpec(
            kernel=kernel, vm=f"{project}-{kernel}", network=f"{project}-net-{kernel}",
            gateway_port=base + 2 * i, control_port=base + 2 * i + 1, caller=caller, caller_uid=CALLER_UID,
            forwarder=f"fwd-{short}", compose_network=f"sb-{short}",
        ))
    return tuple(out)


def run_argv(spec: KernelSpec, project: str, image: str) -> list[str]:
    return [
        "container", "run", "-d", "--name", spec.vm,
        "--label", f"{PROJECT_LABEL}={project}", "--label", f"{KERNEL_LABEL}={spec.kernel}",
        *B_FLAGS,
        "--network", spec.network,
        "-p", f"127.0.0.1:{spec.gateway_port}:8888", "-p", f"127.0.0.1:{spec.control_port}:8889",
        image, "--token-file", TOKEN_FILE,
    ]


def delete_argv(vm: str) -> list[str]:
    return ["container", "delete", "--force", vm]


def network_create_argv(spec: KernelSpec, project: str) -> list[str]:
    return ["container", "network", "create", "--internal",
            "--label", f"{PROJECT_LABEL}={project}", "--label", f"{KERNEL_LABEL}={spec.kernel}", spec.network]


def kernel_delivery_argv(vm: str) -> list[str]:
    return ["container", "exec", "-i", "--user", "1000:1000", vm, "sh", "-c", KERNEL_DELIVERY_SCRIPT]


def pf_argv(command: str, anchor: str, entries: Sequence[str] = ()) -> list[str]:
    return ["sudo", "-n", HELPER, command, anchor, *entries]


def new_token() -> str:
    """FR-CLI-28 (a): 43 characters of [A-Za-z0-9_-]; held in memory only."""
    return secrets.token_urlsafe(32)


# Parsers (VEC-CLI-6) ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class VmInfo:
    name: str
    state: str
    labels: Mapping[str, str]
    networks: tuple[str, ...] | None   # None: not parseable (counts as the default network, fail closed)

    @property
    def on_default(self) -> bool:
        return self.networks is None or "default" in self.networks

    def owned(self, project: str) -> str | None:
        """The kernel service this VM is, when both labels and the name match (FR-CLI-26 g), else None."""
        kernel = self.labels.get(KERNEL_LABEL)
        if self.labels.get(PROJECT_LABEL) != project or not isinstance(kernel, str):
            return None
        if not KERNEL_NAME.fullmatch(kernel) or self.name != f"{project}-{kernel}":
            return None
        return kernel


def _networks_of(item: Mapping[str, Any]) -> tuple[str, ...] | None:
    for source in (item.get("configuration"), item.get("status")):
        attached = source.get("networks") if isinstance(source, Mapping) else None
        if isinstance(attached, list):
            names = [n.get("network") if isinstance(n, Mapping) else n for n in attached]
            if all(isinstance(n, str) for n in names) and (names or source is item.get("status")):
                return tuple(str(n) for n in names)
    return None


def parse_ls(raw: bytes | str) -> list[VmInfo]:
    data = json.loads(raw)
    if not isinstance(data, list):
        raise ValueError("container ls did not return a list")
    out: list[VmInfo] = []
    for item in data:
        if not isinstance(item, Mapping):
            raise ValueError("container ls item is not an object")
        configuration = item.get("configuration")
        configuration = configuration if isinstance(configuration, Mapping) else {}
        status = item.get("status")
        state = status.get("state") if isinstance(status, Mapping) else status
        name = item.get("id") or configuration.get("id")
        labels = configuration.get("labels")
        out.append(VmInfo(
            name=str(name), state=str(state),
            labels={str(k): str(v) for k, v in labels.items()} if isinstance(labels, Mapping) else {},
            networks=_networks_of(item),
        ))
    return out


def default_network_running(vms: Sequence[VmInfo]) -> bool:
    """FR-CLI-26 (e): any running VM on apple/container's default network (the builder is one)."""
    return any(v.state == "running" and v.on_default for v in vms)


@dataclass(frozen=True)
class NetInfo:
    name: str
    v4: str
    v6: str
    gateway: str
    labels: Mapping[str, str] = field(default_factory=dict)


def _net(item: Mapping[str, Any]) -> NetInfo:
    raw_status = item.get("status")
    status: Mapping[str, Any] = raw_status if isinstance(raw_status, Mapping) else {}
    labels: Any = {}
    for key in ("config", "configuration"):
        section = item.get(key)
        if isinstance(section, Mapping) and isinstance(section.get("labels"), Mapping):
            labels = section["labels"]
    return NetInfo(
        name=str(item.get("id", "")), v4=str(status.get("ipv4Subnet", "")),
        v6=str(status.get("ipv6Subnet", "")),
        gateway=str(status.get("ipv4Gateway", "")), labels={str(k): str(v) for k, v in labels.items()},
    )


def parse_network(raw: bytes | str) -> NetInfo:
    data = json.loads(raw)
    if not isinstance(data, list) or len(data) != 1 or not isinstance(data[0], Mapping):
        raise ValueError("container network inspect did not return one network")
    return _net(data[0])


def parse_networks(raw: bytes | str) -> list[NetInfo]:
    data = json.loads(raw)
    if not isinstance(data, list):
        raise ValueError("container network ls did not return a list")
    return [_net(item) for item in data if isinstance(item, Mapping)]


def bridges_carrying(ifconfig: str, gateway: str) -> list[str]:
    """The `bridgeN` interfaces whose IPv4 address is `gateway` with netmask 0xffffff00 (FR-CLI-26 d)."""
    found: list[str] = []
    interface = ""
    for line in ifconfig.splitlines():
        if line and not line[0].isspace():
            interface = line.split(":", 1)[0]
            continue
        match = _INET.match(line)
        if (match and match.group(1) == gateway and match.group(2) == "0xffffff00"
                and _BRIDGE.fullmatch(interface)):
            found.append(interface)
    return found


def expected_rules(entries: Sequence[str]) -> list[str]:
    """The helper's four rules per entry, in load order (FR-CLI-27 b)."""
    rules: list[str] = []
    for entry in entries:
        v4, v6, bridge = entry.split(",")
        rules += [
            f"pass out quick inet from any to {v4} keep state",
            f"block drop in quick on ! lo0 inet from {v4} to any",
            f"block drop in quick on ! lo0 inet6 from {v6} to any",
            f"block drop in quick on {bridge} all",
        ]
    return rules


def _normal(rule: str) -> str:
    """pfctl prints a stateful pass rule with its default `flags S/SA`; the comparison ignores it."""
    return " ".join(rule.replace(" flags S/SA ", " ").split())


def show_ok(text: str, entries: Sequence[str]) -> bool:
    """`show` says pf is Enabled, the main ruleset has `anchor "com.apple/*"`, and the anchor holds exactly
    the rules of `entries` (FR-CLI-27 c, e)."""
    lines = text.splitlines()
    rules = [_normal(line[len("rule: "):]) for line in lines if line.startswith("rule: ")]
    return (
        "Status: Enabled" in lines
        and "main-anchor: present" in lines
        and rules == [_normal(r) for r in expected_rules(entries)]
    )


# Host checks used by `reader up` and `reader doctor` (FR-CLI-8 1b, FR-CLI-15) -----------------------------


def _call(runner: Runner, env: Mapping[str, str], argv: Sequence[str], *, stdin: bytes | None = None,
          timeout: float = CALL_TIMEOUT_S) -> Result | None:
    try:
        return runner.run(list(argv), env=env, stdin=stdin, timeout=timeout)
    except CommandFailed, CommandTimeout:
        return None


def check_preconditions(runner: Runner, env: Mapping[str, str]) -> None:
    """FR-CLI-26 (a): apple/container at exactly CONTAINER_VERSION, its system service running."""
    check_version(runner, env)
    check_running(runner, env)


def check_version(runner: Runner, env: Mapping[str, str]) -> None:
    version = _call(runner, env, ["container", "--version"])
    match = _VERSION.search(version.out.decode("utf-8", "replace")) if version and version.code == 0 else None
    if match is None or match.group(1) != CONTAINER_VERSION:
        raise CliError("container_unsupported", f"apple/container {CONTAINER_VERSION} is required on PATH")


def check_running(runner: Runner, env: Mapping[str, str]) -> None:
    status = _call(runner, env, ["container", "system", "status", "--format", "json"])
    running = False
    if status is not None and status.code == 0:
        with contextlib.suppress(ValueError):
            data = json.loads(status.out)
            running = isinstance(data, Mapping) and data.get("status") == "running"
    if not running:
        raise CliError("container_stopped", "apple/container is not running: run `container system start`")


def list_vms(runner: Runner, env: Mapping[str, str]) -> list[VmInfo]:
    listed = _call(runner, env, ["container", "ls", "--all", "--format", "json"])
    if listed is None or listed.code != 0:
        raise CliError("container_unreachable", "container ls failed")
    try:
        return parse_ls(listed.out or b"[]")
    except ValueError:
        raise CliError("container_unreachable", "container ls returned unparseable output") from None


def check_default_network(runner: Runner, env: Mapping[str, str]) -> None:
    if default_network_running(list_vms(runner, env)):
        raise CliError(
            "default_network_vm",
            "a VM runs on apple/container's default network (the builder is one); stop it first: "
            "kernels on host-only networks would be detached from their bridges",
        )


def check_helper(
    runner: Runner, env: Mapping[str, str], source: Path, *,
    lstat: Callable[[str], Any] = os.lstat, read: Callable[[str], bytes] = lambda p: Path(p).read_bytes(),
) -> None:
    """FR-CLI-27 (d): the installed helper is the checkout's, root-owned under root-owned parents, and sudo
    runs it without a password."""
    try:
        st = lstat(HELPER)
    except OSError:
        st = None
    if st is None or not stat.S_ISREG(st.st_mode):
        raise CliError("pf_helper_missing", f"{HELPER} is not installed: {OWNER_STEP}")
    owner = (st.st_uid, st.st_gid, stat.S_IMODE(st.st_mode))
    if owner != (0, 0, 0o755) or read(HELPER) != source.read_bytes():
        raise CliError(
            "pf_helper_stale", f"{HELPER} differs from deploy/host/reader-kernel-pf.sh: {OWNER_STEP}"
        )
    for parent in HELPER_PARENTS:
        try:
            pst = lstat(parent)
        except OSError:
            pst = None
        if pst is None or pst.st_uid != 0 or stat.S_IMODE(pst.st_mode) & 0o022:
            raise CliError(
                "pf_helper_parent",
                f"{parent} must be owned by root and not group- or other-writable; fix it, then {OWNER_STEP}",
            )
    shown = _call(runner, env, pf_argv("show", "stack"))
    if shown is None or shown.code != 0:
        raise CliError("pf_helper_sudo", f"`sudo -n {HELPER} show stack` failed: {OWNER_STEP}")


def check_networks(
    runner: Runner, env: Mapping[str, str], kernels: Sequence[KernelSpec], project: str
) -> None:
    """FR-CLI-26 (b): an existing kernel network without both labels stops `up` (`foreign_object`)."""
    listed = _call(runner, env, ["container", "network", "ls", "--format", "json"])
    if listed is None or listed.code != 0:
        raise CliError("container_unreachable", "container network ls failed")
    try:
        networks = {n.name: n for n in parse_networks(listed.out or b"[]")}
    except ValueError:
        raise CliError("container_unreachable", "container network ls returned unparseable output") from None
    for spec in kernels:
        net = networks.get(spec.network)
        labels = (net.labels.get(PROJECT_LABEL), net.labels.get(KERNEL_LABEL)) if net is not None else None
        if labels is not None and labels != (project, spec.kernel):
            raise CliError("foreign_object", f"network {spec.network} exists without this project's labels")


def ensure_image(runner: Runner, env: Mapping[str, str], run_dir: Path) -> None:
    """FR-CLI-26 (f): load reader-kernel:local into apple/container from an OCI archive of Docker's image when
    the id changed or it is missing; never `container build` (its builder VM takes the default network)."""
    inspected = _call(runner, env, ["docker", "image", "inspect", KERNEL_IMAGE, "--format", "{{.Id}}"])
    if inspected is None or inspected.code != 0 or not inspected.out.strip():
        raise CliError("kernel_image_missing", f"{KERNEL_IMAGE} is not in Docker (did the build run?)")
    image_id = inspected.out.decode("utf-8", "replace").strip()
    record = run_dir / "kernel-image-id"
    recorded = record.read_text(encoding="utf-8").strip() if record.is_file() else None
    present = _call(runner, env, ["container", "image", "inspect", KERNEL_IMAGE])
    if recorded == image_id and present is not None and present.code == 0:
        return
    archive = run_dir / "kernel-image.tar"
    try:
        saved = _call(runner, env, ["docker", "save", KERNEL_IMAGE, "-o", str(archive)],
                      timeout=IMAGE_LOAD_TIMEOUT_S)
        if saved is None or saved.code != 0:
            raise CliError("kernel_image_load", "docker save of the kernel image failed")
        try:
            with tarfile.open(archive) as tar:
                oci = "oci-layout" in tar.getnames()
        except (OSError, tarfile.TarError):
            oci = False
        if not oci:
            raise CliError("kernel_image_format", "docker save did not write an OCI image layout")
        loaded = _call(runner, env, ["container", "image", "load", "--input", str(archive)],
                       timeout=IMAGE_LOAD_TIMEOUT_S)
        if loaded is None or loaded.code != 0:
            raise CliError("kernel_image_load", "container image load failed")
        record.write_text(image_id + "\n", encoding="utf-8")
    finally:
        archive.unlink(missing_ok=True)


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


# The driver (FR-CLI-26 d, e, g, h; FR-CLI-27 c, e; FR-CLI-28) ---------------------------------------------


@dataclass
class KernelState:
    kernel: str
    vm: str
    network: str
    state: str = "stopped"        # starting | served | failed | stopped
    bridge: str | None = None
    since: float = 0.0
    last_error: str | None = None

    def row(self) -> dict[str, Any]:
        return {"kernel": self.kernel, "vm": self.vm, "state": self.state, "network": self.network,
                "bridge": self.bridge, "since": self.since, "last_error": self.last_error}


@dataclass
class _Kernel:
    spec: KernelSpec
    status: KernelState
    held: NetInfo | None = None
    in_flight: bool = False
    token: str | None = field(default=None, repr=False)   # the current token: kernel-side write succeeded
    pending_caller: bool = False
    generation: int = 0          # bumped when a start is scheduled
    failures: int = 0
    next_at: float = 0.0
    served_at: float | None = None


class _StartFailed(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


Submit = Callable[[Callable[[], None]], Any]


class Driver:
    def __init__(
        self,
        *,
        runner: Runner,
        env: Mapping[str, str],
        project: str,
        kernels: Sequence[KernelSpec],
        caller_write: Callable[[KernelSpec, str], bool],
        caller_running: Callable[[str], bool],
        anchor: str = "stack",
        image: str = KERNEL_IMAGE,
        token_factory: Callable[[], str] = new_token,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], object] | None = None,
        submit: Submit | None = None,
        on_change: Callable[[list[dict[str, Any]]], None] | None = None,
    ) -> None:
        if anchor not in ANCHORS:
            raise ValueError("anchor must be stack or test")
        self.runner, self.env, self.project = runner, dict(env), project
        self.anchor, self.image = anchor, image
        self.kernels = tuple(kernels)
        self.caller_write, self.caller_running = caller_write, caller_running
        self.token_factory = token_factory
        self.clock = clock
        self._stopping = threading.Event()
        self.sleep: Callable[[float], object] = sleep if sleep is not None else self._stopping.wait
        self._executor: ThreadPoolExecutor | None = None
        if submit is None:
            self._executor = ThreadPoolExecutor(max_workers=MAX_KERNEL_SERVICES, thread_name_prefix="kernel")
            submit = self._executor.submit
        self.submit: Submit = submit
        self.on_change = on_change
        self.pf_check_enabled = True
        self.expected: list[str] | None = None          # the entry list of the last successful apply
        self._lock = threading.RLock()                  # state
        self._helper = threading.RLock()                # helper calls and the pf check (FR-CLI-27)
        self._k = {s.kernel: _Kernel(s, KernelState(s.kernel, s.vm, s.network)) for s in self.kernels}
        self._events: list[tuple[float, str, str]] = []
        self._epoch = 0                                 # bumped by every all-kernel failure
        self._last_check = clock()
        self._blocked = False
        self._thread: threading.Thread | None = None

    # introspection

    def states(self) -> dict[str, KernelState]:
        with self._lock:
            return {k: KernelState(**v.status.row()) for k, v in self._k.items()}

    def events(self) -> list[tuple[float, str, str]]:
        with self._lock:
            return list(self._events)

    def current_tokens(self, caller: str) -> list[tuple[str, str]]:
        """FR-CLI-28 (c): the current token of every kernel `caller` holds (kernel-side write succeeded)."""
        with self._lock:
            return [(k.spec.kernel, k.token) for k in self._k.values() if k.spec.caller == caller and k.token]

    def _event(self, kernel: str, step: str) -> None:
        with self._lock:
            self._events.append((self.clock(), kernel, step))

    def _set(self, k: _Kernel, state: str, error: str | None = None) -> None:
        with self._lock:
            if k.status.state != state or k.status.last_error != error:
                k.status.state, k.status.last_error, k.status.since = state, error, self.clock()
        self._publish()

    def _publish(self) -> None:
        if self.on_change is not None:
            with self._lock:
                rows = [k.status.row() for k in self._k.values()]
            self.on_change(rows)

    # calls

    def _run(self, argv: Sequence[str], *, stdin: bytes | None = None) -> Result | None:
        return _call(self.runner, self.env, argv, stdin=stdin)

    def _list(self) -> list[VmInfo] | None:
        listed = self._run(["container", "ls", "--all", "--format", "json"])
        if listed is None or listed.code != 0:
            return None
        try:
            return parse_ls(listed.out or b"[]")
        except ValueError:
            return None

    def _mine(self, vms: Sequence[VmInfo]) -> dict[str, VmInfo]:
        return {kernel: v for v in vms if (kernel := v.owned(self.project)) is not None}

    def _delete(self, vm: str, kernel: str) -> bool:
        """`container delete --force`; True when it succeeded. A kernel whose delete failed keeps its anchor
        entry (its bridge stays held), so a VM still running never loses its rules (INV-CLI-10)."""
        done = self._run(delete_argv(vm))
        if done is None or done.code != 0:
            log_event(LOGGER, "kernel_delete_failed", logging.ERROR, kernel=kernel)
            return False
        self._event(kernel, "deleted")
        k = self._k.get(kernel)
        if k is not None and k.spec.vm == vm:
            with self._lock:
                k.status.bridge = None
        return True

    def _inspect(self, name: str) -> NetInfo | None:
        shown = self._run(["container", "network", "inspect", name])
        if shown is None or shown.code != 0:
            return None
        try:
            return parse_network(shown.out)
        except ValueError:
            return None

    # driver start (FR-CLI-26 b; FR-CLI-27 c: leftover deletes, then the 0-entry apply, then the starts)

    def prepare(self) -> None:
        vms = self._list()
        if vms is None:
            raise CliError("container_unreachable", "container ls failed")
        declared = {s.kernel for s in self.kernels}
        for kernel, vm in self._mine(vms).items():
            # every project VM: its token died with the earlier watcher. A leftover that cannot be deleted
            # keeps the anchor as the earlier watcher left it (no 0-entry apply), and nothing starts.
            if not self._delete(vm.name, kernel):
                raise CliError("leftover_delete_failed", f"cannot delete the leftover VM {vm.name}")
        listed = self._run(["container", "network", "ls", "--format", "json"])
        networks: list[NetInfo] = []
        if listed is not None and listed.code == 0:
            with contextlib.suppress(ValueError):
                networks = parse_networks(listed.out or b"[]")
        for net in networks:
            kernel = net.labels.get(KERNEL_LABEL, "")
            if (net.labels.get(PROJECT_LABEL) == self.project and kernel not in declared
                    and KERNEL_NAME.fullmatch(kernel) and net.name == f"{self.project}-net-{kernel}"):
                self._run(["container", "network", "delete", net.name])
        with self._helper:
            self._apply_locked([])
        for k in self._k.values():
            held = self._inspect(k.spec.network)
            if held is None:
                created = self._run(network_create_argv(k.spec, self.project))
                if created is None or created.code != 0:
                    raise CliError("network_create_failed", f"cannot create network {k.spec.network}")
                held = self._inspect(k.spec.network)
            if held is None:
                raise CliError("network_create_failed", f"cannot inspect network {k.spec.network}")
            labels = (held.labels.get(PROJECT_LABEL), held.labels.get(KERNEL_LABEL))
            if labels != (self.project, k.spec.kernel):
                raise CliError(
                    "foreign_object", f"network {k.spec.network} exists without this project's labels"
                )
            k.held = held
        self._publish()

    # the poll (FR-CLI-26 e, g; FR-CLI-28 b; FR-CLI-27 e)

    def step(self) -> None:
        if self._stopping.is_set():
            return
        # The pf check first, so slow per-kernel calls below never push it past its interval (FR-CLI-27 e).
        if self.pf_check_enabled and self.clock() - self._last_check >= PF_CHECK_INTERVAL_S:
            self._last_check = self.clock()
            self._pf_check()
        # Every kernel's state is taken before the listing: a kernel judged below was idle before the listing
        # and is still the same start (generation) when judged, so a start that finished after the listing is
        # never mistaken for a stopped VM (FR-CLI-26 g).
        with self._lock:
            before = {name: (k.in_flight, k.generation) for name, k in self._k.items()}
        vms = self._list()
        if vms is None:
            return
        if default_network_running(vms):
            self._default_network(vms)
            return
        self._blocked = False
        mine = self._mine(vms)
        now = self.clock()
        to_start: list[_Kernel] = []
        for name, k in self._k.items():
            with self._lock:
                if before[name][0] or k.in_flight or k.generation != before[name][1]:
                    continue
                state = k.status.state
            vm = mine.get(k.spec.kernel)
            if state in ("served", "starting") and (vm is None or vm.state != "running"):
                self._event(k.spec.kernel, "stopped_seen")
                if vm is not None:
                    self._delete(vm.name, k.spec.kernel)
                self._forget(k)
                self._reapply()
                to_start.append(k)
            elif state in ("stopped", "failed") and now >= k.next_at:
                if vm is None or self._delete(vm.name, k.spec.kernel):
                    to_start.append(k)
                    if vm is not None:
                        self._reapply()
            elif state == "starting" and k.pending_caller and k.token:
                self._caller(k)
            if state == "served" and k.served_at is not None and now - k.served_at >= BACKOFF_RESET_S:
                k.failures = 0
        for k in to_start:
            with self._lock:
                k.in_flight = True
                k.generation += 1
            self.submit(functools.partial(self._start, k))

    def _reapply(self) -> None:
        """Re-apply the anchor from a fresh listing; without a listing the anchor keeps its rules
        (INV-CLI-10)."""
        with self._helper:
            vms = self._list()
            if vms is not None:
                self._apply_locked(self._entries_locked(vms))

    def _forget(self, k: _Kernel) -> None:
        """Drop the kernel's token; its bridge (anchor entry) goes only with a successful delete."""
        with self._lock:
            k.token, k.pending_caller, k.served_at = None, False, None

    def _default_network(self, vms: Sequence[VmInfo]) -> None:
        """FR-CLI-26 (e): start nothing, delete every kernel VM, `failed: default_network_vm` until none
        runs."""
        with self._lock:
            self._epoch += 1
            first = not self._blocked
            self._blocked = True
        if first:
            self._event("*", "default_network_vm")
        for kernel, vm in self._mine(vms).items():
            self._delete(vm.name, kernel)
        for k in self._k.values():
            self._forget(k)
            with self._lock:
                idle = not k.in_flight
            if idle:
                self._set(k, "failed", "default_network_vm")
        self._reapply()   # empty unless a delete failed

    def _caller(self, k: _Kernel) -> None:
        """FR-CLI-28 (b): the caller write, only while the caller runs; `served` once both writes
        succeeded."""
        token = k.token
        if token is None or not self.caller_running(k.spec.caller):
            return
        if self.caller_write(k.spec, token):
            with self._lock:
                k.pending_caller = False
                k.served_at = self.clock()
            self._event(k.spec.kernel, "caller_token")
            self._event(k.spec.kernel, "served")
            self._set(k, "served")

    def caller_started(self, caller: str) -> None:
        """A caller container started: the watcher re-delivers through caller_write (FR-CLI-28 c)."""
        for k in self._k.values():
            if k.spec.caller == caller and k.token:
                with self._lock:
                    k.pending_caller = True
                self._caller(k)

    def delivered(self, caller: str, written: Sequence[tuple[str, str]]) -> None:
        """The watcher wrote these (kernel, token) pairs into `caller` itself (its start event): a kernel
        whose current token is still the written one is served."""
        tokens = dict(written)
        for k in self._k.values():
            current = k.token is not None and tokens.get(k.spec.kernel) == k.token
            if k.spec.caller == caller and k.pending_caller and current:
                with self._lock:
                    k.pending_caller = False
                    k.served_at = self.clock()
                self._event(k.spec.kernel, "caller_token")
                self._event(k.spec.kernel, "served")
                self._set(k, "served")

    # a start (FR-CLI-26 d)

    def _start(self, k: _Kernel) -> None:
        epoch = self._epoch
        try:
            self._set(k, "starting")
            self._start_steps(k, epoch)
        except _StartFailed as failed:
            self._fail(k, failed.code)
        except Exception as error:  # a start must never die silently in the executor
            log_event(
                LOGGER, "kernel_start_error", logging.ERROR, kernel=k.spec.kernel, error=type(error).__name__
            )
            self._fail(k, "start_error")
        finally:
            with self._lock:
                k.in_flight = False

    def _check_live(self, epoch: int) -> None:
        if self._stopping.is_set():
            raise _StartFailed("stopping")
        if self._epoch != epoch:
            raise _StartFailed("pf_not_active" if not self._blocked else "default_network_vm")

    def _start_steps(self, k: _Kernel, epoch: int) -> None:
        vms = self._list()
        if vms is None:
            raise _StartFailed("container_unreachable")
        if default_network_running(vms):
            raise _StartFailed("default_network_vm")
        if k.spec.kernel in self._mine(vms):
            raise _StartFailed("vm_exists")   # an earlier delete failed; _fail deletes it again
        with self._lock:
            k.status.bridge = None             # no VM: no entry until this start finds its bridge
        net = self._inspect(k.spec.network)
        if net is None or k.held is None:
            raise _StartFailed("network_missing")
        if (net.v4, net.v6, net.gateway) != (k.held.v4, k.held.v6, k.held.gateway):
            raise _StartFailed("network_changed")
        self._check_live(epoch)
        started = self._run(run_argv(k.spec, self.project, self.image))
        if started is None or started.code != 0:
            raise _StartFailed("run_failed")
        self._event(k.spec.kernel, "created")
        bridge = self._wait_bridge(k.held.gateway)
        with self._lock:
            k.status.bridge = bridge
        self._event(k.spec.kernel, "bridge_found")
        with self._helper:
            self._check_live(epoch)
            problem = self._apply_and_show_locked(require=k)
        if problem is not None:
            raise _StartFailed(problem)
        self._event(k.spec.kernel, "pf_applied")
        self._check_live(epoch)
        token = self.token_factory()
        if not self._write_kernel(k.spec.vm, token):
            raise _StartFailed("kernel_token")
        with self._lock:
            k.token, k.pending_caller = token, True
        del token
        self._event(k.spec.kernel, "kernel_token")
        self._caller(k)

    def _wait_bridge(self, gateway: str) -> str:
        deadline = self.clock() + BRIDGE_WAIT_S
        while True:
            shown = self._run(["ifconfig"])
            text = shown.out.decode("utf-8", "replace") if shown and shown.code == 0 else ""
            found = bridges_carrying(text, gateway) if text else []
            if len(found) == 1:
                return found[0]
            if self.clock() >= deadline or self._stopping.is_set():
                raise _StartFailed("no_bridge")
            self.sleep(BRIDGE_POLL_S)

    def _write_kernel(self, vm: str, token: str) -> bool:
        """FR-CLI-28 (b): the kernel first; the value only on stdin; FR-CLI-6's retries."""
        data = token.encode("ascii")
        for attempt in range(1 + DELIVERY_RETRIES):
            if attempt:
                if self._stopping.is_set():
                    return False
                self.sleep(DELIVERY_RETRY_DELAY_S)
            done = self._run(kernel_delivery_argv(vm), stdin=data)
            if done is not None and done.code == 0:
                return True
        return False

    def _fail(self, k: _Kernel, code: str) -> None:
        """Any failure deletes the VM, drops its entry, records `failed` and schedules the next attempt."""
        listed = self._list()
        if listed is not None:   # unknown listing: keep its entry; the next poll deletes and restarts it
            vm = self._mine(listed).get(k.spec.kernel)
            if vm is not None:
                self._delete(vm.name, k.spec.kernel)   # only a VM whose name and labels match (FR-CLI-26 g)
            else:
                with self._lock:
                    k.status.bridge = None
        self._forget(k)
        self._reapply()
        with self._lock:
            k.failures += 1
            k.next_at = self.clock() + START_BACKOFF_S[min(k.failures, len(START_BACKOFF_S)) - 1]
        self._event(k.spec.kernel, "failed")
        if code != "stopping":
            log_event(LOGGER, "kernel_start_failed", logging.WARNING, kernel=k.spec.kernel, code=code)
        self._set(k, "stopped" if code == "stopping" else "failed", None if code == "stopping" else code)

    # the anchor (FR-CLI-27 c); every method ending in _locked runs under self._helper

    def _entries_locked(self, vms: Sequence[VmInfo]) -> list[str]:
        """The entries of a known listing; callers without one apply nothing (the anchor keeps its rules)."""
        mine = self._mine(vms)
        entries: list[str] = []
        for k in self._k.values():
            with self._lock:
                bridge = k.status.bridge
            vm = mine.get(k.spec.kernel)
            if bridge and k.held is not None and vm is not None and vm.state == "running":
                entries.append(f"{k.held.v4},{k.held.v6},{bridge}")
        return entries

    def _apply_locked(self, entries: list[str]) -> bool:
        done = self._run(pf_argv("apply", self.anchor, entries))
        if done is not None and done.code == 0:
            self.expected = list(entries)
            return True
        return False

    def _apply_and_show_locked(self, require: _Kernel | None) -> str | None:
        vms = self._list()
        if vms is None:
            return "container_unreachable"
        if default_network_running(vms):
            return "default_network_vm"
        entries = self._entries_locked(vms)
        mine_entry = None
        if require is not None and require.held is not None:
            mine_entry = f"{require.held.v4},{require.held.v6},{require.status.bridge}"
            if mine_entry not in entries:
                return "pf_not_active"
        if not self._apply_locked(entries):
            relisted = self._list()
            retry = self._entries_locked(relisted) if relisted is not None else entries
            if retry == entries or (mine_entry is not None and mine_entry not in retry):
                return "pf_not_active"   # the anchor keeps its previous rules; the pf check finds the cause
            if not self._apply_locked(retry):
                return "pf_not_active"
        shown = self._run(pf_argv("show", self.anchor))
        if shown is None or shown.code != 0 or self.expected is None:
            return "pf_not_active"
        if not show_ok(shown.out.decode("utf-8", "replace"), self.expected):
            return "pf_not_active"
        return None

    def _pf_check(self) -> None:
        """FR-CLI-27 (e): pf Enabled, the main anchor present, exactly the expected rules, and each running
        entry's bridge still carrying its gateway; otherwise every kernel VM is deleted."""
        with self._helper:
            vms = self._list()
            if vms is None or not self._mine(vms):
                return
            shown = self._run(pf_argv("show", self.anchor))
            listing = self._run(["ifconfig"])
            # Re-listed after the show and the bridge listing: a VM that stopped before them is not running
            # here, so its missing bridge is a normal stop, never a failure (a stopped VM never runs again
            # under the same entry: a restart is a new start).
            relisted = self._list()
            if relisted is None:
                return
            current = self._entries_locked(relisted)
            stopped = (self.expected is not None and current != self.expected
                       and set(current) <= set(self.expected))
            if stopped and (self._apply_locked(current) or self._retry_apply_locked(current)):
                shown = self._run(pf_argv("show", self.anchor))
                relisted = self._list()   # judged against the VMs as they are after this apply
                if relisted is None:
                    return
                current = self._entries_locked(relisted)
            ok = (shown is not None and shown.code == 0 and self.expected is not None
                  and show_ok(shown.out.decode("utf-8", "replace"), self.expected))
            # Every running kernel that holds a token must be in the expected set (a dropped entry fails).
            mine = self._mine(relisted)
            for k in self._k.values():
                vm = mine.get(k.spec.kernel)
                with self._lock:
                    entry = (f"{k.held.v4},{k.held.v6},{k.status.bridge}"
                             if k.token and k.held is not None and k.status.bridge else None)
                if entry is not None and vm is not None and vm.state == "running":
                    ok = ok and self.expected is not None and entry in self.expected
            text = listing.out.decode("utf-8", "replace") if listing and listing.code == 0 else ""
            for entry in current if ok else []:
                v4, _v6, bridge = entry.split(",")
                if bridges_carrying(text, v4[: -len("0/24")] + "1") != [bridge]:
                    ok = False
            if not ok:
                self._fail_all_locked(relisted)

    def _retry_apply_locked(self, entries: list[str]) -> bool:
        relisted = self._list()
        retry = self._entries_locked(relisted) if relisted is not None else entries
        return retry != entries and self._apply_locked(retry)

    def _fail_all_locked(self, vms: Sequence[VmInfo]) -> None:
        with self._lock:
            self._epoch += 1
        self._event("*", "pf_check_failed")
        log_event(LOGGER, "kernel_pf_check_failed", logging.ERROR, anchor=self.anchor)
        for kernel, vm in self._mine(vms).items():
            self._delete(vm.name, kernel)
        for k in self._k.values():
            self._forget(k)
            with self._lock:
                idle = not k.in_flight
                if idle:
                    k.failures += 1
                    k.next_at = self.clock() + START_BACKOFF_S[min(k.failures, len(START_BACKOFF_S)) - 1]
            if idle:
                self._set(k, "failed", "pf_not_active")
        self._reapply()   # empty unless a delete failed

    # lifecycle (FR-CLI-26 h)

    def start(self) -> None:
        def loop() -> None:
            attempt = 0
            while not self._stopping.is_set():   # a failed prepare is retried with the start backoff
                try:
                    self.prepare()
                    break
                except CliError as error:
                    for k in self._k.values():
                        self._set(k, "failed", error.code)
                    self._stopping.wait(START_BACKOFF_S[min(attempt, len(START_BACKOFF_S) - 1)])
                    attempt += 1
            while not self._stopping.is_set():
                try:
                    self.step()
                except Exception as error:  # the poll never dies silently
                    log_event(LOGGER, "kernel_poll_error", logging.ERROR, error=type(error).__name__)
                self._stopping.wait(POLL_INTERVAL_S)

        self._thread = threading.Thread(target=loop, name="kernel-driver", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """SIGTERM: nothing new starts; in-flight starts are abandoned; every kernel VM of the project is
        deleted; then the anchor gets 0 entries."""
        self._stopping.set()
        if self._thread is not None:
            self._thread.join(CALL_TIMEOUT_S)
        if self._executor is not None:
            self._executor.shutdown(wait=True, cancel_futures=True)
        vms = self._list()
        if vms is None:   # one retry of an unknown listing; an empty one is an answer
            vms = self._list()
        for kernel, vm in self._mine(vms or []).items():
            self._delete(vm.name, kernel)
        if vms is not None:   # without a listing the anchor keeps its rules (a VM may still run)
            self._reapply()
        for k in self._k.values():
            self._forget(k)
            self._set(k, "stopped")


def write_states(path: Path) -> Callable[[list[dict[str, Any]]], None]:
    """FR-CLI-13: run/kernels.json, mode 0600, replaced by rename on every change; never a token."""
    lock = threading.Lock()

    def write(rows: list[dict[str, Any]]) -> None:
        data = json.dumps(rows).encode()
        tmp = path.with_name(f".{path.name}.tmp")
        with lock:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            try:
                os.write(fd, data)
            finally:
                os.close(fd)
            os.replace(tmp, path)

    return write


def read_states(path: Path) -> list[dict[str, Any]] | None:
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else None
