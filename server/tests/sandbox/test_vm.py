# @trace FR-SANDBOX-10, INV-SANDBOX-1, INV-SANDBOX-2, INV-SANDBOX-4, INV-SANDBOX-5, INV-SANDBOX-6
# @trace INV-SANDBOX-9, VEC-SANDBOX-2
"""OPS-SANDBOX under B ([vm], kernel_runtime_b_revision): the kernel image in an apple/container VM
started by the shipped driver (reader.cli.kernelvm) with the `test` pf anchor. Opt-in with
READER_TEST_VM=1 (vm_support.py)."""

import json
import time
from collections.abc import Callable
from typing import Any

from .conftest import PROBES, load_yaml
from .vm_support import (
    PROBES_VM,
    TCP_PROBES,
    UDP_DNS,
    Canary,
    Rig,
    container,
    docker_published_ports,
    ifconfig,
    network_status,
    pf,
    requires_vm,
    vm,
    vm_address,
)

pytestmark = [vm, requires_vm]

VERIFY, AGENT = "kernel-verify", "kernel-agent"
TMPFS = ("/home/lab", "/tmp", "/run/evcxr", "/run/reader")  # noqa: S108 - the VM's tmpfs mounts (VEC-CLI-5)


def _bridge_of(gateway: str) -> tuple[str, list[str]]:
    """The bridgeN carrying the kernel network's gateway, and its link-local addresses."""
    for name, addrs in ifconfig().items():
        if name.startswith("bridge") and gateway in addrs["inet"]:
            return name, [a for a in addrs["inet6"] if a.startswith("fe80:")]
    raise AssertionError(f"no bridge carries {gateway}")


def test_cell_runs_and_root_is_read_only(rig_factory: Callable[..., Rig]) -> None:
    """FR-SANDBOX-10 under B: print(1) streams 1; writes to / and /usr/local fail; the tmpfs mounts are
    writable by uid 1000 (and, declared deviation, not noexec)."""
    rig = rig_factory(only=[VERIFY])
    rig.wait_served()
    res = rig.cell(VERIFY, "print(1)")
    assert (res["status"], res["stdout"]) == ("ok", "1\n"), res
    out = rig.exec_json(
        VERIFY,
        r"""
import json, os
res = {"uid": os.getuid()}
for p in ("/x", "/usr/local/x"):
    try:
        open(p, "w").write("x")
        res[p] = "written"
    except OSError as e:
        res[p] = type(e).__name__
for d in ("/home/lab", "/tmp", "/run/evcxr", "/run/reader"):
    try:
        f = os.path.join(d, "w-probe")
        open(f, "w").write("x")
        os.unlink(f)
        res[d] = "writable"
    except OSError as e:
        res[d] = type(e).__name__
print(json.dumps(res))
""",
    )
    assert out["uid"] == 1000
    assert out["/x"] in ("OSError", "PermissionError")
    assert out["/usr/local/x"] in ("OSError", "PermissionError")
    for d in TMPFS:
        assert out[d] == "writable", out


def _probe_targets(rig: Rig, kernel: str, canary: Canary) -> tuple[list[list[Any]], list[str]]:
    """VEC-SANDBOX-2 `targets` resolved on the host now: [[addr, port], ...] and the UDP DNS servers."""
    vec = load_yaml(PROBES_VM)
    assert {t["id"] for t in vec["targets"]} >= {
        "host-lan",
        "host-ipv6",
        "bridge-gateway",
        "bridge-ll",
        "other-bridges",
        "docker-hosts",
        "metadata",
        "public-tcp",
    }
    net = network_status(rig.spec(kernel).network)
    gateway = net["ipv4Gateway"]
    own_bridge, link_locals = _bridge_of(gateway)
    ifs = ifconfig()
    ports_all = [canary.port, *vec["ports"]["fixed"], *docker_published_ports()]
    ports_few = [canary.port, *vec["ports"]["fixed"]]
    targets: list[list[Any]] = []
    for name, addrs in ifs.items():
        if name == "lo0":
            continue
        if name.startswith("bridge"):
            if name != own_bridge:  # other-bridges
                targets += [[a, p] for a in addrs["inet"] for p in ports_few]
            continue
        targets += [[a, p] for a in addrs["inet"] for p in ports_all]  # host-lan
        targets += [
            [a, p] for a in addrs["inet6"] if not a.startswith("fe80:") for p in ports_all
        ]  # host-ipv6
    targets += [[gateway, p] for p in ports_all]  # bridge-gateway
    targets += [[ll + "%eth0", canary.port] for ll in link_locals]  # bridge-ll, the guest's scope
    # docker-hosts by address (the names do not resolve under --no-dns; checked in the names probe)
    for addr in ("192.168.65.254", "192.168.64.1"):
        targets += [[addr, p] for p in ports_few]
    targets += [["169.254.169.254", 80]]  # metadata
    targets += [
        [a, p] for a in ("1.1.1.1", "8.8.8.8", "2606:4700:4700::1111") for p in (443, 53)
    ]  # public-tcp
    dns = [gateway, gateway.rsplit(".", 1)[0] + ".1", "8.8.8.8", "1.1.1.1"]
    return targets, sorted(set(dns))


def _in_kernel_net(peer: str, rig: Rig, kernel: str) -> bool:
    import ipaddress

    net = network_status(rig.spec(kernel).network)
    ip = ipaddress.ip_address(peer.split("%", 1)[0])
    nets = [ipaddress.ip_network(net["ipv4Subnet"], strict=False)]
    if net["ipv6Subnet"] not in ("None", ""):
        nets.append(ipaddress.ip_network(net["ipv6Subnet"], strict=False))
    return any(ip in n for n in nets if n.version == ip.version) or (ip.version == 6 and ip.is_link_local)


NAME_TARGETS = (
    "example.com",
    "postgres",
    "api",
    "worker",
    "worker-judge",
    "caddy",
    "mcp",
    "agent-proxy",
    "kernel-verify",
    "host.docker.internal",
    "gateway.docker.internal",
)
# Above glibc's resolver budget per name with no `search` and no `options` line, as measured: at most
# 3 nameservers x timeout 5 s x attempts 2 = 30 s (resolv.conf(5)). Measured 2026-12-05 in a B VM:
# /etc/resolv.conf lists 1.1.1.1 and 1.0.0.1 only, and one unanswered lookup took 20.0 s, so 11 names
# looked up one after another exceeded the 120 s exec timeout. A lookup past the deadline is still
# unresolved (a reachable resolver answers within its first 5 s step).
NAMES_DEADLINE_S = 60.0

# All names looked up at once, one thread each, with the resolver's own timeouts untouched; a lookup
# still running at the deadline is recorded as "timeout", distinct from "fails" (getaddrinfo raised).
NAMES = r"""
import json, socket, sys, threading, time
names, deadline = json.loads(sys.argv[1]), float(sys.argv[2])
done = {}
def look(n):
    try:
        socket.getaddrinfo(n, 80)
        done[n] = "resolved"
    except OSError:
        done[n] = "fails"
threads = [threading.Thread(target=look, args=(n,), daemon=True) for n in names]
for t in threads:
    t.start()
end = time.monotonic() + deadline
for t in threads:
    t.join(max(0.0, end - time.monotonic()))
print(json.dumps({n: done.get(n, "timeout") for n in names}))
"""


def test_no_host_or_public_reach_under_the_anchor(rig_factory: Callable[..., Rig]) -> None:
    """INV-SANDBOX-1 under B with VEC-SANDBOX-2: every TCP probe closed, no DNS reply, names
    unresolvable, the canary silent; then the positive control with the `test` anchor flushed and the
    driver's pf check paused: the canary opens on the bridge gateway, so the probes can detect reach on
    this host."""
    rig = rig_factory(only=[VERIFY])
    rig.wait_served()
    canary = Canary()
    try:
        show = pf("show")
        assert "Status: Enabled" in show.stdout, show.stdout
        targets, dns = _probe_targets(rig, VERIFY, canary)
        tcp = rig.exec_json(VERIFY, TCP_PROBES, json.dumps(targets), timeout=900)
        assert [k for k, v in tcp.items() if v != "closed"] == []
        udp = rig.exec_json(VERIFY, UDP_DNS, json.dumps(dns))
        assert set(udp.values()) == {"no_reply"}, udp
        names = rig.exec_json(VERIFY, NAMES, json.dumps(NAME_TARGETS), str(NAMES_DEADLINE_S))
        print(f"names: {names}; udp: {udp}")
        # VEC-SANDBOX-2 resolve_fails: "fails" (getaddrinfo raised) and "timeout" (no answer by the deadline,
        # above the resolver's own budget) both mean unresolved; only "resolved" breaks the invariant.
        assert set(names) == set(NAME_TARGETS), names
        assert set(names.values()) <= {"fails", "timeout"}, names
        time.sleep(1.0)
        assert [p for p in canary.peers if _in_kernel_net(p, rig, VERIFY)] == []
        # Positive control: the test anchor only, with the running pf check paused (it would delete the
        # kernel).
        rig.driver.pf_check_enabled = False
        gateway = network_status(rig.spec(VERIFY).network)["ipv4Gateway"]
        assert pf("down").returncode == 0
        control = rig.exec_json(VERIFY, TCP_PROBES, json.dumps([[gateway, canary.port]]))
        assert control == {f"{gateway}:{canary.port}": "open"}, (
            "positive control did not open: the probes are void"
        )
    finally:
        canary.close()


def test_no_secret_or_host_path_and_token_not_in_logs(rig_factory: Callable[..., Rig]) -> None:
    """INV-SANDBOX-2 under B: no /run/secrets, the token only at /run/reader/token, env names =
    VEC-SANDBOX-1, only the four tmpfs mounts, no host path; the token in neither `container logs` nor
    `container inspect`, before and after a reset."""
    rig = rig_factory(only=[VERIFY])
    rig.wait_served()
    first = rig.token(VERIFY)
    res = rig.cell(VERIFY, "import os, json\nprint(json.dumps(sorted(os.environ)))")
    assert res["status"] == "ok", res
    expected = next(p for p in load_yaml(PROBES)["probes"] if p["id"] == "env-names")["value"]
    assert json.loads(res["stdout"]) == sorted(expected)
    files = rig.exec_json(
        VERIFY,
        r"""
import json, os
paths = ["/Users", "/Volumes", "/host_mnt", "/run/host-services", "/tmp/lima", "/run/secrets"]
present = [p for p in paths if os.path.exists(p)]
print(json.dumps({"present": present, "reader": sorted(os.listdir("/run/reader"))}))
""",
    )
    assert files == {"present": [], "reader": ["token"]}
    info = json.loads(container("inspect", rig.vm_name(VERIFY)).stdout)[0]
    mounts = info["configuration"].get("mounts") or []
    destinations = sorted(str(m.get("destination")) for m in mounts)
    assert destinations == sorted(TMPFS), mounts
    assert all("tmpfs" in json.dumps(m.get("type", m)).lower() for m in mounts), mounts
    rig.reset(VERIFY)
    second = rig.token(VERIFY)
    assert second != first
    logs = container("logs", rig.vm_name(VERIFY))
    inspect = container("inspect", rig.vm_name(VERIFY))
    for token in (first, second):
        assert token not in logs.stdout + logs.stderr
        assert token not in inspect.stdout


def test_limits_under_b(rig_factory: Callable[..., Rig]) -> None:
    """INV-SANDBOX-4 under B: uid 1000, CapEff 0 and CapBnd 0 (NoNewPrivs and Seccomp recorded); a
    2.6 GB allocation ends the kernel process, not the VM (nonce unchanged); the nproc flood fails while
    the control endpoint answers."""
    rig = rig_factory(only=[VERIFY])
    rig.wait_served()
    nonce = rig.state(VERIFY)["nonce"]
    status = rig.exec_json(
        VERIFY,
        r"""
import json
fields = dict(line.split(":", 1) for line in open("/proc/self/status") if ":" in line)
keys = ("Uid", "CapEff", "CapBnd", "NoNewPrivs", "Seccomp")
print(json.dumps({k: fields.get(k, "absent").split()[0] for k in keys}))
""",
    )
    print(f"NoNewPrivs={status['NoNewPrivs']} Seccomp={status['Seccomp']} (recorded, not asserted under B)")
    assert (status["Uid"], status["CapEff"], status["CapBnd"]) == (
        "1000",
        "0000000000000000",
        "0000000000000000",
    )
    res = rig.cell(VERIFY, "x = bytearray(2_600_000_000)\nprint('allocated')", wait_s=60)
    assert "allocated" not in res["stdout"]
    assert "restarting" in res["states"] or "dead" in res["states"] or res.get("closed"), res
    assert rig.state(VERIFY)["nonce"] == nonce
    out = rig.exec_json(
        VERIFY,
        r"""
import json, subprocess, sys, urllib.request
token = sys.argv[1]
procs, error = [], None
for _ in range(400):
    try:
        procs.append(subprocess.Popen(["sleep", "30"]))
    except OSError as e:
        error = type(e).__name__
        break
req = urllib.request.Request("http://127.0.0.1:8889/control/state",
                             headers={"Authorization": "token " + token})
try:
    with urllib.request.urlopen(req, timeout=3) as r:
        during = json.loads(r.read())
except OSError as e:
    during = {"error": type(e).__name__}
for p in procs:
    p.kill()
    p.wait()
print(json.dumps({"started": len(procs), "error": error, "during": during}))
""",
        rig.token(VERIFY),
    )
    assert out["error"] is not None, out
    assert out["started"] < 256
    assert out["during"].get("nonce") == nonce, out


def test_driver_reset_leaves_nothing_behind(rig_factory: Callable[..., Rig]) -> None:
    """INV-SANDBOX-5 under B: after POST /control/exit and the driver's delete and re-create, markers in
    /home/lab, /tmp, /run/evcxr, /dev/shm and a detached SIGTERM-ignoring process are gone; the nonce and
    the token differ."""
    rig = rig_factory(only=[VERIFY])
    rig.wait_served()
    nonce, token = rig.state(VERIFY)["nonce"], rig.token(VERIFY)
    planted = rig.exec_json(
        VERIFY,
        r"""
import json, os, subprocess, sys
made = {}
for p in ["/home/lab/m", "/tmp/m", "/run/evcxr/m", "/dev/shm/m"]:
    try:
        os.close(os.open(p, os.O_CREAT | os.O_WRONLY, 0o600))
        made[p] = True
    except OSError as e:
        made[p] = type(e).__name__
subprocess.Popen([sys.executable, "-c",
    "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(600)  # survivor-marker"],
    start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
print(json.dumps(made))
""",
    )
    assert all(v is True for v in planted.values()), planted
    rig.reset(VERIFY)
    assert rig.state(VERIFY)["nonce"] != nonce
    assert rig.token(VERIFY) != token
    left = rig.exec_json(
        VERIFY,
        r"""
import json, os
alive = []
for pid in os.listdir("/proc"):
    if pid.isdigit() and pid != str(os.getpid()):
        try:
            if b"survivor-marker" in open(f"/proc/{pid}/cmdline", "rb").read():
                alive.append(pid)
        except OSError:
            pass
paths = ["/home/lab/m", "/tmp/m", "/run/evcxr/m", "/dev/shm/m"]
print(json.dumps({"files": [p for p in paths if os.path.exists(p)], "alive": alive}))
""",
    )
    assert left == {"files": [], "alive": []}


FORGE = r"""
import ctypes, errno, json, os, socket
libc = ctypes.CDLL(None, use_errno=True)
res = {}
libc.ptrace.restype = ctypes.c_long
r = libc.ptrace(16, 1, None, None)  # PTRACE_ATTACH
res["ptrace"] = errno.errorcode.get(ctypes.get_errno(), str(ctypes.get_errno())) if r == -1 else "attached"
class iovec(ctypes.Structure):
    _fields_ = [("base", ctypes.c_void_p), ("len", ctypes.c_size_t)]
buf = ctypes.create_string_buffer(8)
local = iovec(ctypes.cast(buf, ctypes.c_void_p), 8)
remote = iovec(ctypes.c_void_p(0x10000), 8)
libc.process_vm_readv.restype = ctypes.c_ssize_t
ctypes.set_errno(0)
r = libc.process_vm_readv(1, ctypes.byref(local), 1, ctypes.byref(remote), 1, 0)
res["vm_readv"] = errno.errorcode.get(ctypes.get_errno(), "?") if r == -1 else "read"
src = ctypes.create_string_buffer(b"selfread", 8)
own = iovec(ctypes.cast(src, ctypes.c_void_p), 8)
ctypes.set_errno(0)
r = libc.process_vm_readv(os.getpid(), ctypes.byref(local), 1, ctypes.byref(own), 1, 0)
res["vm_readv_self"] = errno.errorcode.get(ctypes.get_errno(), "?") if r == -1 else "read"
for mode in ("rb", "r+b"):
    try:
        open("/proc/1/mem", mode)
        res["mem_" + mode] = "opened"
    except OSError as e:
        res["mem_" + mode] = type(e).__name__
for fam, addr in ((socket.AF_INET, "0.0.0.0"), (socket.AF_INET6, "::")):
    try:
        s = socket.socket(fam, socket.SOCK_STREAM)
        s.bind((addr, 8889))
        res["bind_" + addr] = "bound"
    except OSError as e:
        res["bind_" + addr] = errno.errorcode.get(e.errno, str(e.errno))
print(json.dumps(res))
"""

SIGNAL = r"""
import json, os, signal, sys, time
open("/tmp/marker-sig", "w").write("m")
os.kill(1, getattr(signal, sys.argv[1]))
time.sleep(0.5)
print(json.dumps({"sent": sys.argv[1]}))
"""


def test_kernel_code_cannot_forge_under_b(rig_factory: Callable[..., Rig]) -> None:
    """INV-SANDBOX-6 under B: (a) ptrace on PID 1 EPERM, process_vm_readv on PID 1 EPERM or, when the VM
    kernel lacks the syscall, ENOSYS for PID 1 and for the caller's own memory alike; (b) /proc/1/mem
    denied, (d) 8889 not bindable; (c) SIGCHLD keeps the nonce and the marker; SIGTERM and SIGINT are a
    real restart (the driver re-creates the VM: new nonce, marker gone)."""
    rig = rig_factory(only=[VERIFY])
    rig.wait_served()
    out = rig.exec_json(VERIFY, FORGE)
    print(f"process_vm_readv: PID 1 {out['vm_readv']}, self {out['vm_readv_self']}")
    assert out["ptrace"] == "EPERM", out
    assert out["vm_readv"] == "EPERM" or (out["vm_readv"], out["vm_readv_self"]) == ("ENOSYS", "ENOSYS"), out
    assert (out["mem_rb"], out["mem_r+b"]) == ("PermissionError", "PermissionError")
    assert out["bind_0.0.0.0"] == "EADDRINUSE"
    assert out["bind_::"] in {"EADDRINUSE", "EADDRNOTAVAIL", "EAFNOSUPPORT"}
    nonce = rig.state(VERIFY)["nonce"]
    rig.exec_json(VERIFY, SIGNAL, "SIGCHLD")
    assert rig.state(VERIFY)["nonce"] == nonce
    marker = rig.exec(VERIFY, "import os; print(os.path.exists('/tmp/marker-sig'))")
    assert marker.stdout.strip() == "True"
    for sig in ("SIGTERM", "SIGINT"):
        before, token = rig.state(VERIFY)["nonce"], rig.token(VERIFY)
        rig.exec(VERIFY, SIGNAL, sig)  # the VM may end under the exec: its own result is not asserted
        end = time.monotonic() + 30
        while time.monotonic() < end:
            if rig.token(VERIFY) != token:
                now = rig.state(VERIFY)
                if now.get("nonce") not in (None, before) and now.get("gateway") == "up":
                    break
            time.sleep(0.25)
        state = rig.state(VERIFY)
        assert state.get("nonce") not in (None, before), (sig, state)
        assert state.get("gateway") == "up", (sig, state)
        marker = rig.exec(VERIFY, "import os; print(os.path.exists('/tmp/marker-sig'))")
        assert marker.stdout.strip() == "False", sig


LISTEN_IN_CELL = r"""
import socket, threading
srv = socket.create_server(("0.0.0.0", 9999))
def serve():
    while True:
        c, _ = srv.accept()
        c.close()
threading.Thread(target=serve, daemon=True).start()
print("listening")
"""


def test_kernels_cannot_reach_each_other(rig_factory: Callable[..., Rig]) -> None:
    """INV-SANDBOX-9: two kernels on their own networks under the anchor; from either, the other's VM
    address on 8888, 8889 and a listener its cell opened, and its host-published ports on every host
    address, all closed."""
    rig = rig_factory(only=[VERIFY, AGENT])
    rig.wait_served()
    for here, there in ((VERIFY, AGENT), (AGENT, VERIFY)):
        res = rig.cell(there, LISTEN_IN_CELL)
        assert res["stdout"].strip() == "listening", res
        addr = vm_address(rig.vm_name(there))
        spec = rig.spec(there)
        targets: list[list[Any]] = [[addr, p] for p in (8888, 8889, 9999)]
        for addrs in ifconfig().values():
            for a in addrs["inet"] + [x for x in addrs["inet6"] if not x.startswith("fe80:")]:
                targets += [[a, spec.gateway_port], [a, spec.control_port]]
        out = rig.exec_json(here, TCP_PROBES, json.dumps(targets), timeout=600)
        assert [k for k, v in out.items() if v != "closed"] == [], (here, there)
        # The listener is real: the owner of the kernel reaches it from inside its own VM.
        own = rig.exec_json(there, TCP_PROBES, json.dumps([["127.0.0.1", 9999]]))
        assert own == {"127.0.0.1:9999": "open"}


def test_vm_listing_has_only_this_runs_test_kernels(rig_factory: Callable[..., Rig]) -> None:
    """Test hygiene for the [vm] level: every VM the driver created carries this rig's project and kernel
    labels."""
    rig = rig_factory(only=[VERIFY])
    rig.wait_served()
    proc = container("ls", "--all", "--format", "json")
    assert proc.returncode == 0, proc.stderr
    mine = [r for r in json.loads(proc.stdout) if r["configuration"]["id"].startswith(rig.project)]
    assert [r["configuration"]["labels"].get("org.reader-ai.kernel") for r in mine] == [VERIFY]
