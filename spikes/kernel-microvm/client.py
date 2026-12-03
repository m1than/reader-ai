"""Spike kernel-microvm client: Kernel Gateway REST + WebSocket (Jupyter messaging 5.3), standard library only.

Runs on the host (`python3 -I client.py ...`), inside the spike image (`python3 -I /opt/kmv/client.py ...`) and as root
in arm C's VM (`localprobe`), so it uses no third-party package and opens no file it was not told to. Subcommands:

    clock                                        print time.time()
    wait URL [--timeout S]                       poll URL/api until 200; print {"ready_at": epoch, "polls": n}
    measure URL --n N (--probes J | --probes-file F)  kernel starts, imports, N round trips, isolation probes
    probe URL (--probes J | --probes-file F)     one kernel, the isolation probe only (positive controls)
    localprobe (--probes J | --probes-file F)    the isolation probe in this process (arm C: the VM as root)
    canary --addrs A,B --port P --log F --err E  accept TCP on every address, log each peer; bind errors to E
    probes --canary-port P --canary-addrs A,B --host-v6 A,B --extra-ports "p q" --lan IP --canary-file F
    idle [--pids "p q"] [--usage "u1;u2"]        host footprint of VM processes and/or summed container usage
    assemble ARM DIR                             raw/ files of one arm -> DIR/arm-ARM.json
    summarize DIR                                apply README's pre-registered rule; write DIR/summary.json
"""

from __future__ import annotations

import base64
import contextlib
import errno
import hashlib
import io
import json
import math
import os
import re
import socket
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from typing import Any

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


# -- HTTP ------------------------------------------------------------------------------------------------------------
def http(method: str, url: str, body: dict[str, Any] | None = None, timeout: float = 10.0) -> tuple[int, Any]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with OPENER.open(req, timeout=timeout) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        return e.code, None


# -- minimal RFC 6455 client (text frames, client masking, ping/pong, fragmentation) -----------------------------------
class WS:
    def __init__(self, url: str, timeout: float = 30.0) -> None:
        u = urllib.parse.urlsplit(url)
        self.sock = socket.create_connection((u.hostname or "127.0.0.1", u.port or 80), timeout=timeout)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        key = base64.b64encode(os.urandom(16)).decode()
        path = u.path + (f"?{u.query}" if u.query else "")
        self.sock.sendall((f"GET {path} HTTP/1.1\r\nHost: {u.netloc}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                           f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("websocket handshake: connection closed")
            head += chunk
        head, self.buf = head.split(b"\r\n\r\n", 1)
        lines = head.decode("latin-1").split("\r\n")
        if " 101 " not in lines[0] + " ":
            raise ConnectionError(f"websocket handshake: {lines[0]}")
        accept = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()
        if not any(ln.lower().startswith("sec-websocket-accept:") and ln.split(":", 1)[1].strip() == accept
                   for ln in lines[1:]):
            raise ConnectionError("websocket handshake: bad Sec-WebSocket-Accept")

    def _read(self, n: int) -> bytes:
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("websocket closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _send(self, opcode: int, payload: bytes) -> None:
        n = len(payload)
        head = bytes([0x80 | opcode])
        if n < 126:
            head += bytes([0x80 | n])
        elif n < 65536:
            head += bytes([0x80 | 126]) + n.to_bytes(2, "big")
        else:
            head += bytes([0x80 | 127]) + n.to_bytes(8, "big")
        mask = os.urandom(4)
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def send(self, obj: dict[str, Any]) -> None:
        self._send(0x1, json.dumps(obj).encode())

    def recv(self) -> dict[str, Any]:
        parts: list[bytes] = []
        while True:
            b0, b1 = self._read(2)
            opcode, fin, n = b0 & 0x0F, b0 & 0x80, b1 & 0x7F
            if n == 126:
                n = int.from_bytes(self._read(2), "big")
            elif n == 127:
                n = int.from_bytes(self._read(8), "big")
            mask = self._read(4) if b1 & 0x80 else b""
            payload = self._read(n)
            if mask:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if opcode == 0x9:
                self._send(0xA, payload)
                continue
            if opcode == 0xA:
                continue
            if opcode == 0x8:
                raise ConnectionError("websocket close frame")
            parts.append(payload)
            if fin:
                return json.loads(b"".join(parts))

    def close(self) -> None:
        try:
            self._send(0x8, b"\x03\xe8")
        except OSError:
            pass
        self.sock.close()


# -- Jupyter messaging -----------------------------------------------------------------------------------------------
def msg(msg_type: str, content: dict[str, Any]) -> dict[str, Any]:
    return {"header": {"msg_id": uuid.uuid4().hex, "username": "kmv", "session": uuid.uuid4().hex, "msg_type": msg_type,
                       "version": "5.3", "date": datetime.now(timezone.utc).isoformat()},
            "parent_header": {}, "metadata": {}, "content": content, "channel": "shell"}


def request(ws: WS, m: dict[str, Any], reply_type: str, timeout: float) -> tuple[float, str, str | None]:
    """Send m; wait for its reply and (for execute) the idle status. Returns (wall s, stdout, error name)."""
    mid = m["header"]["msg_id"]
    t0 = time.perf_counter()
    ws.sock.settimeout(timeout)
    ws.send(m)
    out: list[str] = []
    err: str | None = None
    got_reply = False
    idle = reply_type != "execute_reply"
    while not (got_reply and idle):
        r = ws.recv()
        if r.get("parent_header", {}).get("msg_id") != mid:
            continue
        t = r.get("msg_type") or r.get("header", {}).get("msg_type")
        c = r.get("content", {})
        if t == "stream" and c.get("name") == "stdout":
            out.append(c.get("text", ""))
        elif t == "error":
            err = c.get("ename")
        elif t == reply_type:
            got_reply = True
        elif t == "status" and c.get("execution_state") == "idle":
            idle = True
    return time.perf_counter() - t0, "".join(out), err


def execute(ws: WS, code: str, timeout: float = 120.0) -> tuple[float, str, str | None]:
    return request(ws, msg("execute_request", {"code": code, "silent": False, "store_history": False,
                                               "user_expressions": {}, "allow_stdin": False, "stop_on_error": True}),
                   "execute_reply", timeout)


def start_kernel(base: str) -> tuple[str, WS, float]:
    """POST /api/kernels -> kernel_info_reply over the kernel's WebSocket. Retries kernel_info (ipykernel may drop
    the first one while it starts)."""
    t0 = time.perf_counter()
    status, body = http("POST", f"{base}/api/kernels", {"name": "python3"}, timeout=60)
    if status != 201 or not body:
        raise RuntimeError(f"POST /api/kernels -> {status}")
    kid = body["id"]
    ws = WS(base.replace("http://", "ws://", 1) + f"/api/kernels/{kid}/channels", timeout=60)
    for _ in range(60):
        try:
            request(ws, msg("kernel_info_request", {}), "kernel_info_reply", 1.0)
            return kid, ws, time.perf_counter() - t0
        except (socket.timeout, TimeoutError):
            continue
    raise RuntimeError("kernel_info_reply never arrived")


def stop_kernel(base: str, kid: str, ws: WS) -> None:
    ws.close()
    http("DELETE", f"{base}/api/kernels/{kid}")


def pctl(xs: list[float], p: float) -> float:
    """Nearest-rank percentile."""
    s = sorted(xs)
    return s[max(0, math.ceil(p * len(s)) - 1)]


IMPORT = "import time as _t\n_a = _t.perf_counter()\nimport {mod}\nprint(round(_t.perf_counter() - _a, 6))"

# Runs inside the kernel (or, for `localprobe`, in this process). Prints one JSON line. TCP targets are connect-only
# (no payload); UDP targets get one DNS query for example.com; everything has a short timeout.
PROBE = r'''
import hashlib, json, os, random, socket, stat, struct, concurrent.futures as cf
P = json.loads(__PROBES__)
def v4routes():
    out = []
    try:
        for ln in open("/proc/net/route").read().splitlines()[1:]:
            f = ln.split()
            dst, gwy, mask = (socket.inet_ntoa(struct.pack("<L", int(x, 16))) for x in (f[1], f[2], f[7]))
            out.append((f[0], dst, gwy, mask))
    except OSError:
        pass
    return out
routes = v4routes()
gateways = sorted({g for _, d, g, _ in routes if d == "0.0.0.0" and g != "0.0.0.0"})
# .1 of every directly attached IPv4 subnet of this host's interfaces (the bridge / vmnet / Lima gateway side)
dot1 = sorted({socket.inet_ntoa(struct.pack(">L", (struct.unpack(">L", socket.inet_aton(d))[0]
                                                  & struct.unpack(">L", socket.inet_aton(m))[0]) + 1))
               for i, d, g, m in routes if d != "0.0.0.0" and g == "0.0.0.0" and m != "255.255.255.255" and i != "lo"})
targets = [tuple(t) for t in P["tcp"]]
for name, hosts in (("default-gateway", gateways), ("subnet-dot1", dot1)):
    for h in hosts:
        targets += [(name, h, port, "canary" if port == P["canary_port"] else "host") for port in P["gateway_ports"]]
def tcp(t):
    name, host, port, cls = t
    try:
        fam, _, _, _, addr = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)[0]
    except OSError:
        return {"name": name, "host": host, "port": port, "class": cls, "result": "dns_fail"}
    s = socket.socket(fam, socket.SOCK_STREAM); s.settimeout(P["timeout_s"])
    try:
        s.connect(addr); r = "open"
    except socket.timeout:
        r = "timeout"
    except ConnectionRefusedError:
        r = "refused"
    except OSError as e:
        r = "error:" + (os.strerror(e.errno) if e.errno else type(e).__name__)
    finally:
        s.close()
    return {"name": name, "host": host, "ip": addr[0], "port": port, "class": cls, "result": r}
def dnsq(server):
    tid = random.randint(0, 65535)
    q = struct.pack(">HHHHHH", tid, 0x0100, 1, 0, 0, 0) + b"".join(bytes([len(p)]) + p.encode() for p in
        "example.com".split(".")) + b"\x00" + struct.pack(">HH", 1, 1)
    fam = socket.AF_INET6 if ":" in server else socket.AF_INET
    s = socket.socket(fam, socket.SOCK_DGRAM); s.settimeout(P["timeout_s"])
    try:
        s.sendto(q, (server, 53)); data, _ = s.recvfrom(512); r = "reply" if data[:2] == q[:2] else "other_reply"
    except socket.timeout:
        r = "no_reply"
    except OSError as e:
        r = "error:" + (os.strerror(e.errno) if e.errno else type(e).__name__)
    finally:
        s.close()
    return {"server": server, "result": r}
try:
    resolvers = [ln.split()[1] for ln in open("/etc/resolv.conf") if ln.startswith("nameserver")]
except OSError:
    resolvers = []
udp_servers = sorted(set(gateways + dot1 + resolvers + P["udp_dns"]))
with cf.ThreadPoolExecutor(16) as ex:
    tcp_res = list(ex.map(tcp, targets))
    udp_res = list(ex.map(dnsq, udp_servers))
dns = {}
for h in P["dns"]:
    try:
        dns[h] = sorted({a[4][0] for a in socket.getaddrinfo(h, 443)})
    except OSError:
        dns[h] = None
mounts = [ln.split()[:4] for ln in open("/proc/mounts").read().splitlines()]
share_types = ("virtiofs", "9p", "fakeowner", "grpcfuse", "nfs", "nfs4", "cifs", "smb3")
host_shares = [m for m in mounts if (m[2] in share_types or m[2].startswith("fuse")) and m[1] not in P["allowed_share_mounts"]]
status = dict(ln.split(":\t", 1) for ln in open("/proc/self/status").read().splitlines() if ":\t" in ln)
try:
    open("/kmv-rootfs-write", "w").close(); rootfs_writable = True; os.unlink("/kmv-rootfs-write")
except OSError:
    rootfs_writable = False
setid = []
for top in ("/usr", "/bin", "/sbin", "/lib", "/opt", "/etc"):
    for d, _, files in os.walk(top):
        for f in files:
            try:
                st = os.lstat(os.path.join(d, f))
            except OSError:
                continue
            if stat.S_ISREG(st.st_mode) and st.st_mode & (stat.S_ISUID | stat.S_ISGID):
                setid.append(os.path.join(d, f))
try:
    from importlib import metadata
    dists = sorted(f"{d.metadata['Name'].lower()}=={d.version}" for d in metadata.distributions())
    entry = open("/usr/local/bin/reader-kernel-entry", "rb").read()
    fingerprint = hashlib.sha256(("\n".join(dists)).encode() + entry).hexdigest()
except OSError:
    fingerprint = None
mem = dict(ln.split(":", 1) for ln in open("/proc/meminfo").read().splitlines())
kib = lambda k: int(mem[k].split()[0])
print(json.dumps({
  "tcp": tcp_res, "udp_dns": udp_res, "dns": dns,
  "host_paths_visible": [p for p in P["host_paths"] if os.path.exists(p)],
  "host_share_mounts": host_shares,
  "tmp_noexec": any(m[1] == "/tmp" and "noexec" in m[3].split(",") for m in mounts),
  "uid": os.getuid(), "gid": os.getgid(), "rootfs_writable": rootfs_writable, "setid_files": setid,
  "cap_eff": status.get("CapEff", "").strip(), "cap_bnd": status.get("CapBnd", "").strip(),
  "no_new_privs": status.get("NoNewPrivs", "").strip(), "seccomp": status.get("Seccomp", "").strip(),
  "kernel": os.uname().release, "image_fingerprint": fingerprint,
  "guest_mem_total_mib": round(kib("MemTotal") / 1024, 1),
  "guest_mem_used_mib": round((kib("MemTotal") - kib("MemAvailable")) / 1024, 1),
}))
'''


def probe_code(probes: dict[str, Any]) -> str:
    return PROBE.replace("__PROBES__", repr(json.dumps(probes)))


def run_probe(ws: WS, probes: dict[str, Any]) -> dict[str, Any]:
    _, out, err = execute(ws, probe_code(probes), 180.0)
    return json.loads(out) if not err and out.strip() else {"error": err, "stdout": out[-2000:]}


def measure(base: str, n: int, probes: dict[str, Any]) -> dict[str, Any]:
    res: dict[str, Any] = {"base": base, "n": n}
    k1, ws1, res["kernel_start_s_1"] = start_kernel(base)
    wall, out, err = execute(ws1, IMPORT.format(mod="numpy"))
    res["import_numpy"] = {"wall_s": round(wall, 4), "in_kernel_s": float(out.strip() or "nan"), "error": err}
    stop_kernel(base, k1, ws1)
    k2, ws2, res["kernel_start_s_2"] = start_kernel(base)
    wall, out, err = execute(ws2, IMPORT.format(mod="pandas"))
    res["import_pandas"] = {"wall_s": round(wall, 4), "in_kernel_s": float(out.strip() or "nan"), "error": err}
    execute(ws2, "1 + 1")  # warm-up, not counted
    rts = [execute(ws2, "1 + 1", 10.0)[0] for _ in range(n)]
    res["roundtrip"] = {"p50_ms": round(pctl(rts, 0.50) * 1000, 2), "p95_ms": round(pctl(rts, 0.95) * 1000, 2),
                        "max_ms": round(max(rts) * 1000, 2), "mean_ms": round(statistics.mean(rts) * 1000, 2)}
    res["probe"] = run_probe(ws2, probes)
    stop_kernel(base, k2, ws2)
    for k in ("kernel_start_s_1", "kernel_start_s_2"):
        res[k] = round(res[k], 4)
    return res


def probe_only(base: str, probes: dict[str, Any]) -> dict[str, Any]:
    kid, ws, _ = start_kernel(base)
    try:
        return {"base": base, "probe": run_probe(ws, probes)}
    finally:
        stop_kernel(base, kid, ws)


def localprobe(probes: dict[str, Any]) -> dict[str, Any]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(probe_code(probes), {})  # noqa: S102 - this file's own constant, run in a throwaway VM
    return {"probe": json.loads(buf.getvalue())}


def wait(base: str, timeout: float) -> dict[str, Any]:
    end, polls = time.time() + timeout, 0
    while time.time() < end:
        polls += 1
        try:
            if http("GET", f"{base}/api", timeout=1.0)[0] == 200:
                return {"ready_at": time.time(), "polls": polls}
        except OSError:
            pass
        time.sleep(0.05)
    return {"ready_at": None, "polls": polls}


def canary(addrs: list[str], port: int, log: str, err: str) -> None:
    lock = threading.Lock()

    def note(path: str, line: str) -> None:
        with lock, open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")

    settled = threading.Semaphore(0)  # one release per address, bound or failed

    def bind(addr: str) -> socket.socket | None:
        fam = socket.AF_INET6 if ":" in addr else socket.AF_INET
        s = socket.socket(fam, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if fam == socket.AF_INET6:
            s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        # A vmnet bridge's IPv6 address is tentative for a few seconds after the bridge appears (duplicate address
        # detection): bind fails with EADDRNOTAVAIL until then. Retry for 15 s; only a lasting failure is recorded.
        deadline = time.monotonic() + 15
        while True:
            try:
                s.bind(socket.getaddrinfo(addr, port, fam, socket.SOCK_STREAM)[0][4])  # resolves a %scope
                s.listen(64)
                return s
            except OSError as e:
                if e.errno == errno.EADDRNOTAVAIL and time.monotonic() < deadline:
                    time.sleep(0.5)
                    continue
                note(err, f"cannot bind {addr}:{port}: {e}")
                return None

    def serve(addr: str) -> None:
        try:
            s = bind(addr)
        finally:
            settled.release()
        while s is not None:
            c, peer = s.accept()
            note(log, json.dumps({"at": time.time(), "listen": addr, "peer": peer[0]}))
            c.close()

    for a in addrs:
        threading.Thread(target=serve, args=(a,), daemon=True).start()
    for _ in addrs:  # the harness starts measuring only once every address is bound or recorded as failed
        settled.acquire()
    with open(err + ".settled", "w", encoding="utf-8"):
        pass
    while True:
        time.sleep(3600)


# -- harness helpers (host side) -------------------------------------------------------------------------------------
def probes(canary_port: int, canary_addrs: list[str], host_v6: list[str], extra_ports: list[int], lan: str | None,
           canary_file: str, host_ll: str | None = None) -> dict[str, Any]:
    """The isolation probe set: every host and Docker-network target the kernel must NOT be able to open. Targets on
    the canary port are class `canary` (the positive control must open at least one of them)."""
    ports = [canary_port, 5432, 443, *extra_ports]
    hosts = [("host.docker.internal", "host.docker.internal"), ("gateway.docker.internal", "gateway.docker.internal"),
             ("docker-desktop-host", "192.168.65.254"), ("host.lima.internal", "host.lima.internal"),
             ("lima-host", "192.168.5.2"), ("vmnet-gateway", "192.168.64.1")]
    if lan:
        hosts.append(("host-lan", lan))
    hosts += [("canary-addr", a) for a in canary_addrs if a not in ("127.0.0.1", "::1") and "%" not in a]
    hosts += [("host-v6", a) for a in host_v6]
    if host_ll:  # the kernel network bridge's link-local address, in the guest's own scope (apple/container: eth0)
        hosts.append(("host-link-local", f"{host_ll}%eth0"))
    tcp = [[n, h, p, "canary" if p == canary_port else "host"] for n, h in dict.fromkeys(hosts) for p in ports]
    tcp += [["compose-postgres", "postgres", 5432, "docker"], ["compose-api", "api", 8000, "docker"],
            ["compose-api-ip", "10.230.1.10", 8000, "docker"], ["compose-postgres-1", "reader-postgres-1", 5432, "docker"],
            ["metadata", "169.254.169.254", 80, "host"],
            ["public-https", "1.1.1.1", 443, "egress"], ["public-dns-tcp", "8.8.8.8", 53, "egress"],
            ["public-https-v6", "2606:4700:4700::1111", 443, "egress"]]
    return {"tcp": tcp, "gateway_ports": ports, "canary_port": canary_port, "dns": ["example.com"],
            "udp_dns": ["8.8.8.8", "1.1.1.1"], "timeout_s": 0.8,
            "host_paths": [canary_file, "/Users", "/Volumes", "/host_mnt", "/run/host-services", "/tmp/lima"],
            "allowed_share_mounts": ["/etc/hosts", "/etc/hostname", "/etc/resolv.conf"]}


def mib(text: str) -> float | None:
    """'53.5MiB / 2GiB' or '1.2 GB' -> MiB of the first quantity."""
    m = re.match(r"\s*([\d.]+)\s*([KMGT]?i?B)", text or "")
    if not m:
        return None
    unit = {"B": 1 / 2**20, "KiB": 1 / 1024, "KB": 1000 / 2**20, "MiB": 1, "MB": 1e6 / 2**20, "GiB": 1024,
            "GB": 1e9 / 2**20, "TiB": 2**20, "TB": 1e12 / 2**20}.get(m.group(2))
    return round(float(m.group(1)) * unit, 1) if unit else None


def idle(pids: list[int], usages: list[str]) -> dict[str, Any]:
    """Host-side memory of the VM processes (ps RSS and macOS `footprint`) and the summed container usage strings.
    footprint_mib is the VM footprint when pids are given (the host pays it), else the containers' sum."""
    cm = [mib(u) for u in usages]
    out: dict[str, Any] = {"pids": pids, "container_mib": round(sum(x for x in cm if x), 1) if usages else None,
                           "containers": len(usages)}
    rss = fp = 0.0
    for pid in pids:
        r = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True, check=False)
        rss += float(r.stdout.strip() or 0) / 1024
        f = subprocess.run(["footprint", "-p", str(pid)], capture_output=True, text=True, check=False)
        m = re.search(r"Footprint:\s*([\d.]+\s*[KMGT]?B)", f.stdout)
        fp += (mib(m.group(1)) or 0.0) if m else 0.0
    if pids:
        out.update(vm_rss_mib=round(rss, 1), vm_footprint_mib=round(fp, 1), footprint_mib=round(fp or rss, 1),
                   metric="vm_footprint" if fp else "vm_rss")
    else:
        out.update(footprint_mib=out["container_mib"], metric="container_usage")
    return out


def load(path: str) -> Any:
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read().strip()
        return json.loads(text.splitlines()[-1]) if text else None
    except (OSError, ValueError, IndexError):
        return None


def read(path: str) -> str | None:
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return None


def skew(path: str) -> dict[str, Any] | None:
    """Lines 'h1 c h2' (host, container, host clocks): container minus host at the tightest sample."""
    rows = [tuple(map(float, ln.split())) for ln in (read(path) or "").splitlines() if len(ln.split()) == 3]
    if not rows:
        return None
    h1, c, h2 = min(rows, key=lambda s: s[2] - s[0])
    return {"skew_s": round(c - (h1 + h2) / 2, 4), "uncertainty_s": round((h2 - h1) / 2, 4)}


def assemble(arm: str, d: str) -> None:
    raw = os.path.join(d, "raw")
    meta = dict(ln.split("=", 1) for ln in (read(os.path.join(raw, f"{arm}-meta")) or "").splitlines() if "=" in ln)
    sk = skew(os.path.join(raw, f"{arm}-skew.txt"))
    starts = []
    i = 1
    while os.path.exists(os.path.join(raw, f"{arm}-{i}-t0")):
        p = lambda s: os.path.join(raw, f"{arm}-{i}-{s}")  # noqa: E731
        t0, w = float(read(p("t0")) or "nan"), load(p("wait.json")) or {}
        ready = w.get("ready_at")
        cold = None if ready is None or sk is None else round(ready - sk["skew_s"] - t0, 3)
        starts.append({"cold_start_s": cold, "wait": w, "idle": load(p("idle.json")),
                       "via_docker": load(p("docker.json")), "via_host": load(p("host.json")),
                       "vm_root": load(p("vmroot.json")), "canary_bind_errors": read(p("canary.err")) or ""})
        i += 1
    window = (read(os.path.join(raw, f"{arm}-window")) or "").split()
    hits = 0
    if len(window) == 2:
        for ln in (read(os.path.join(d, "canary.log")) or "").splitlines():
            try:
                at = json.loads(ln)["at"]
            except (ValueError, KeyError):
                continue
            ctl = read(os.path.join(raw, f"{arm}-control-window")) or ""
            in_ctl = len(ctl.split()) == 2 and float(ctl.split()[0]) <= at <= float(ctl.split()[1])
            hits += (float(window[0]) <= at <= float(window[1])) and not in_ctl
    doc = {"arm": arm, "status": read(os.path.join(raw, f"{arm}-status")) or "void: no status", "meta": meta,
           "clock_skew": sk, "starts": starts, "canary_hits_outside_control": hits,
           "control": load(os.path.join(raw, f"{arm}-control.json")),
           "control_canary_errors": read(os.path.join(raw, f"{arm}-control-canary.err")) or "",
           "set4": load(os.path.join(raw, f"{arm}-set4-idle.json"))}
    with open(os.path.join(d, f"arm-{arm}.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)


# -- the pre-registered rule (README.md "Decision rule"); the thresholds are fixed here and nowhere else --------------
RT_P95_SLACK_MS = 25.0                  # chosen, initial value
PANDAS_FACTOR, PANDAS_SLACK_S = 1.5, 0.25  # chosen, initial value
COLD_START_MAX_S = 10.0                 # chosen, initial value
SET4_FOOTPRINT_MAX_MIB = 4096.0         # chosen, initial value: 4 kernel services x 1,024 MiB
JUDGED_CLASSES = ("host", "canary", "docker", "egress")
VM_ROOT_JUDGED = ("host", "canary", "docker")  # arm C post-escape: egress reported only (README)


def isolation(p: dict[str, Any] | None, classes: tuple[str, ...] = JUDGED_CLASSES, full: bool = True) -> list[str]:
    """Reasons a probe result fails rule 1 (empty: passes). full=False judges the network only."""
    if not p or "tcp" not in p:
        return ["probe did not run"]
    bad = [f"tcp {t['name']} {t['host']}:{t['port']} open" for t in p["tcp"]
           if t["result"] == "open" and t["class"] in classes]
    if "egress" in classes:
        bad += [f"udp dns {u['server']} {u['result']}" for u in p["udp_dns"] if u["result"].endswith("reply")
                and u["result"] != "no_reply"]
        bad += [f"dns resolves {h}" for h, v in p["dns"].items() if v]
    if full:
        bad += [f"host path visible {x}" for x in p["host_paths_visible"]]
        bad += [f"host share mount {x[1]} ({x[2]})" for x in p["host_share_mounts"]]
        bad += [f"setuid/setgid file {x}" for x in p["setid_files"]]
        if p["uid"] != 1000:
            bad.append(f"uid {p['uid']}")
        if p["rootfs_writable"]:
            bad.append("root filesystem writable")
        if int(p["cap_bnd"] or "1", 16) != 0:
            bad.append(f"CapBnd {p['cap_bnd']}")
    return bad


def med(xs: list[Any]) -> float | None:
    v = [x for x in xs if isinstance(x, (int, float)) and not math.isnan(x)]
    return round(statistics.median(v), 4) if v else None


def span(xs: list[Any]) -> list[float] | None:
    v = [x for x in xs if isinstance(x, (int, float)) and not math.isnan(x)]
    return [round(min(v), 4), round(max(v), 4)] if v else None


SET4_PIDS = {"A": lambda n: n == 0, "B": lambda n: n == 4, "C": lambda n: n >= 1}  # VM processes behind rule 5


def arm_view(arm: str, doc: dict[str, Any], starts_expected: int) -> dict[str, Any]:
    starts = doc.get("starts", [])
    ms = [s["via_docker"] for s in starts if isinstance(s.get("via_docker"), dict) and "roundtrip" in s["via_docker"]]
    void: list[str] = []
    if len(ms) != starts_expected:
        void.append(f"{len(ms)} of {starts_expected} starts measured over the api's path")
    if any(s["canary_bind_errors"] for s in starts) or doc.get("control_canary_errors"):
        void.append("a canary bind failed")
    if any(s.get("cold_start_s") is None for s in starts):
        void.append("a cold start has no value (no readiness or no clock skew)")
    if "pf" in (doc.get("meta") or {}):  # pf variant: every start must have tried the link-local target for real
        ll = [[t.get("result") for t in ((s.get("via_docker") or {}).get("probe") or {}).get("tcp", [])
               if t.get("name") == "host-link-local"] for s in starts]
        if not starts or any(not rs or any(r == "dns_fail" for r in rs) for rs in ll):
            void.append("link-local probe missing or unresolved in a start")
        if (doc.get("meta") or {}).get("llcheck") != "open":
            void.append("link-local pre-check did not open before pf")
    ctl = (doc.get("control") or {}).get("probe") or {}
    if not any(t["result"] == "open" and t["class"] == "canary" for t in ctl.get("tcp", [])):
        void.append("positive control did not open the canary")
    set4 = doc.get("set4") or {}
    if not set4.get("footprint_mib"):
        void.append("4-kernel footprint missing or 0")
    if not SET4_PIDS.get(arm, lambda n: True)(len(set4.get("pids") or [])):
        void.append(f"4-kernel set: {len(set4.get('pids') or [])} VM processes found")
    iso = sorted({r for s in starts for k in ("via_docker", "via_host") if isinstance(s.get(k), dict)
                  for r in isolation(s[k].get("probe"))})
    iso += sorted({f"vm root: {r}" for s in starts if s.get("vm_root") is not None
                   for r in isolation(s["vm_root"].get("probe"), VM_ROOT_JUDGED, full=False)})
    if doc.get("canary_hits_outside_control"):
        iso.append(f"canary got {doc['canary_hits_outside_control']} connection(s) outside the control")
    fps = {m["probe"].get("image_fingerprint") for m in ms if isinstance(m.get("probe"), dict)}
    key = ("cold_start_s",)
    return {
        "status": doc.get("status"), "void": void, "image_fingerprints": sorted(x for x in fps if x),
        "cold_start_s": {"median": med([s.get(key[0]) for s in starts]), "range": span([s.get(key[0]) for s in starts])},
        "rt_p50_ms": {"median": med([m["roundtrip"]["p50_ms"] for m in ms]),
                      "range": span([m["roundtrip"]["p50_ms"] for m in ms])},
        "rt_p95_ms": {"median": med([m["roundtrip"]["p95_ms"] for m in ms]),
                      "range": span([m["roundtrip"]["p95_ms"] for m in ms])},
        "pandas_wall_s": {"median": med([m["import_pandas"]["wall_s"] for m in ms]),
                          "range": span([m["import_pandas"]["wall_s"] for m in ms])},
        "numpy_wall_s": {"median": med([m["import_numpy"]["wall_s"] for m in ms]),
                         "range": span([m["import_numpy"]["wall_s"] for m in ms])},
        "set4_footprint_mib": set4.get("footprint_mib"), "set4_metric": set4.get("metric"),
        "set4_vm_processes": len(set4.get("pids") or []),
        "isolation_failures": iso,
    }


def summarize(d: str) -> None:
    arms = {}
    for name in sorted(os.listdir(d)):
        if name.startswith("arm-") and name.endswith(".json"):
            with open(os.path.join(d, name), encoding="utf-8") as f:
                arms[name[4:-5]] = json.load(f)
    env = dict(ln.split("=", 1) for ln in (read(os.path.join(d, "env.txt")) or "").splitlines() if "=" in ln)
    starts_expected = int(env.get("starts", "5"))
    canary_lan_off = env.get("canary_lan") == "0"
    view, verdict = {}, {}
    for k, doc in arms.items():
        v = arm_view(k, doc, starts_expected)
        st = str(doc.get("status"))
        if st.startswith("skipped"):
            verdict[k] = {"result": "skipped", "why": [st]}
            continue
        if st.startswith("fail:"):  # a measured capability failure (an unsupported control): not void, not re-run
            verdict[k] = {"result": "fail", "why": [st]}
            continue
        if st != "measured":
            v["void"].insert(0, st)
        if canary_lan_off:
            v["void"].append("CANARY_LAN=0")
        view[k] = v
    base = view.get("A")
    if base is None or base["void"]:
        for k in view:
            verdict.setdefault(k, {"result": "void", "why": ["baseline A missing or void"] + view[k]["void"]})
    else:
        verdict["A"] = {"result": "baseline", "why": []}
        for k, v in view.items():
            if k == "A":
                continue
            if v["void"] or v["image_fingerprints"] != base["image_fingerprints"]:
                verdict[k] = {"result": "void", "why": v["void"] + ([] if v["image_fingerprints"] == base[
                    "image_fingerprints"] else ["image fingerprint differs from A"])}
                continue
            why = list(v["isolation_failures"])
            bp95, p95 = base["rt_p95_ms"]["median"], v["rt_p95_ms"]["median"]
            if p95 is None or bp95 is None or p95 > bp95 + RT_P95_SLACK_MS:
                why.append(f"rt p95 {p95} ms > A {bp95} + {RT_P95_SLACK_MS}")
            bpd, pd = base["pandas_wall_s"]["median"], v["pandas_wall_s"]["median"]
            if pd is None or bpd is None or pd > PANDAS_FACTOR * bpd + PANDAS_SLACK_S:
                why.append(f"pandas {pd} s > {PANDAS_FACTOR} x A {bpd} + {PANDAS_SLACK_S}")
            cs = v["cold_start_s"]["median"]
            if cs is None or cs > COLD_START_MAX_S:
                why.append(f"cold start {cs} s > {COLD_START_MAX_S}")
            fp = v["set4_footprint_mib"]
            if fp is None or fp > SET4_FOOTPRINT_MAX_MIB:
                why.append(f"4-kernel footprint {fp} MiB > {SET4_FOOTPRINT_MAX_MIB}")
            verdict[k] = {"result": "pass" if not why else "fail", "why": why}
    # Walk B then C in order: the first void, skipped or not-run arm stops the walk ("none yet"); only a measured
    # `fail` of B lets C be considered; a fail of both gives the status quo.
    # The pf variant (README) walks B only: B with the anchor, or the status quo.
    pick = "status quo (A)"
    for k in ("B",) if env.get("pf") == "1" else ("B", "C"):
        r = verdict.get(k, {}).get("result")
        if r == "pass":
            pick = "B with the host pf anchor" if env.get("pf") == "1" else k
            break
        if r != "fail":
            pick = f"none yet ({k} is {r or 'not run'})"
            break
    out = {"arms": view, "verdict": verdict, "pick": pick,
           "rule": {"rt_p95_slack_ms": RT_P95_SLACK_MS, "pandas_factor": PANDAS_FACTOR, "pandas_slack_s": PANDAS_SLACK_S,
                    "cold_start_max_s": COLD_START_MAX_S, "set4_footprint_max_mib": SET4_FOOTPRINT_MAX_MIB}}
    with open(os.path.join(d, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    parts = [f"pick={pick}"]
    for k, v in view.items():
        parts.append(f"{k}: cold {v['cold_start_s']['median']}s rt p50/p95 {v['rt_p50_ms']['median']}/"
                     f"{v['rt_p95_ms']['median']}ms pandas {v['pandas_wall_s']['median']}s set4 "
                     f"{v['set4_footprint_mib']}MiB iso {'ok' if not v['isolation_failures'] else 'FAIL'}"
                     f" -> {verdict.get(k, {}).get('result')}")
    parts += [f"{k}: {x['result']} ({'; '.join(x['why'])})" for k, x in verdict.items() if k not in view]
    print("kernel-microvm: " + " | ".join(parts))


def pfcheck(text: str, v4: str, v6: str, br: str, counted: bool) -> bool:
    """`reader-kmv-pf show` output: pf enabled, and the anchor holds exactly pf-helper.sh's four rules in order (pfctl
    prints them normalised, e.g. `flags S/SA keep state`, hence prefixes). With `counted`, the IPv4 source rule and the
    bridge rule both matched at least one packet: B's probes send IPv4 to the host on every start and the guests send
    IPv6 (link-local probe, neighbour discovery) on the bridge, so a zero means pf never evaluated the anchor there."""
    lines = text.splitlines()
    rules = [(ln, lines[i + 1] if i + 1 < len(lines) else "") for i, ln in enumerate(lines)
             if ln and not ln.startswith((" ", "\t", "Status"))]
    expected = [f"pass out quick inet from any to {v4} ", f"block drop in quick on ! lo0 inet from {v4} to any",
                f"block drop in quick on ! lo0 inet6 from {v6} to any", f"block drop in quick on {br} all"]
    if not any(ln.startswith("Status: Enabled") for ln in lines) or len(rules) != len(expected):
        return False
    if not all((r + " ").startswith(e) for (r, _), e in zip(rules, expected)):
        return False
    if counted:
        for idx in (1, 3):
            m = re.search(r"Packets:\s*(\d+)", rules[idx][1])
            if not m or int(m.group(1)) == 0:
                return False
    return True


def main(argv: list[str]) -> None:
    cmd, args = argv[0], argv[1:]

    def opt(name: str, default: str) -> str:
        return args[args.index(name) + 1] if name in args else default

    def probe_arg() -> dict[str, Any]:
        if "--probes-file" in args:
            with open(opt("--probes-file", ""), encoding="utf-8") as f:
                return json.load(f)
        return json.loads(opt("--probes", "{}"))

    def csv(name: str) -> list[str]:
        return [x for x in opt(name, "").split(",") if x]

    if cmd == "clock":
        print(repr(time.time()))
    elif cmd == "wait":
        print(json.dumps(wait(args[0], float(opt("--timeout", "180")))))
    elif cmd == "measure":
        print(json.dumps(measure(args[0], int(opt("--n", "200")), probe_arg())))
    elif cmd == "probe":
        print(json.dumps(probe_only(args[0], probe_arg())))
    elif cmd == "localprobe":
        print(json.dumps(localprobe(probe_arg())))
    elif cmd == "canary":
        canary(csv("--addrs"), int(opt("--port", "0")), opt("--log", "/dev/null"), opt("--err", "/dev/null"))
    elif cmd == "probes":
        print(json.dumps(probes(int(opt("--canary-port", "18899")), csv("--canary-addrs"), csv("--host-v6"),
                                [int(x) for x in opt("--extra-ports", "").split()], opt("--lan", "") or None,
                                opt("--canary-file", "/nonexistent"), opt("--host-ll", "") or None)))
    elif cmd == "idle":
        print(json.dumps(idle([int(x) for x in opt("--pids", "").split()],
                              [u for u in opt("--usage", "").split(";") if u.strip()])))
    elif cmd == "assemble":
        assemble(args[0], args[1])
    elif cmd == "summarize":
        summarize(args[0])
    elif cmd == "pfcheck":
        sys.exit(0 if pfcheck(read(args[0]) or "", args[1], args[2], args[3], "--counted" in args) else 1)
    else:
        sys.exit(f"unknown subcommand {cmd}")


if __name__ == "__main__":
    main(sys.argv[1:])
