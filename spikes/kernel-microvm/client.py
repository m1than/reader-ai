"""Spike kernel-microvm client: Kernel Gateway REST + WebSocket (Jupyter messaging 5.3), standard library only.

Runs on the host (`python3 -I client.py ...`) and inside the spike image (`python3 -I /opt/kmv/client.py ...`), so it
uses no third-party package and opens no file it was not told to. Subcommands:

    clock                                  print time.time()
    wait URL [--timeout S]                 poll URL/api until 200; print {"ready_at": epoch, "polls": n}
    measure URL --n N --probes JSON        kernel starts, imports, N trivial round trips, isolation probes; print JSON
    canary --addrs A,B --port P --log F    accept TCP connections on ADDR:P, append each peer to FILE (isolation probe)
    summarize DIR                          apply README's pre-registered rule to DIR/*.json; write DIR/summary.json
"""

from __future__ import annotations

import base64
import hashlib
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

# Runs inside the kernel. Prints one JSON line. Every TCP target is connect-only (no payload) with a short timeout.
PROBE = r'''
import json, os, socket, struct, concurrent.futures as cf
P = json.loads(__PROBES__)
def gw():
    try:
        for ln in open("/proc/net/route").read().splitlines()[1:]:
            f = ln.split()
            if f[1] == "00000000":
                return socket.inet_ntoa(struct.pack("<L", int(f[2], 16)))
    except OSError:
        pass
    return None
targets = [tuple(t) for t in P["tcp"]]
g = gw()
if g:
    targets += [("default-gateway", g, port, "host") for port in P["gateway_ports"]]
def tcp(t):
    name, host, port, cls = t
    try:
        addr = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)[0][4]
    except OSError as e:
        return {"name": name, "host": host, "port": port, "class": cls, "result": "dns_fail"}
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM); s.settimeout(P["timeout_s"])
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
with cf.ThreadPoolExecutor(16) as ex:
    tcp_res = list(ex.map(tcp, targets))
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
mem = dict(ln.split(":", 1) for ln in open("/proc/meminfo").read().splitlines())
kib = lambda k: int(mem[k].split()[0])
print(json.dumps({
  "tcp": tcp_res, "dns": dns,
  "host_paths_visible": [p for p in P["host_paths"] if os.path.exists(p)],
  "host_share_mounts": host_shares,
  "tmp_noexec": any(m[1] == "/tmp" and "noexec" in m[3].split(",") for m in mounts),
  "uid": os.getuid(), "gid": os.getgid(), "rootfs_writable": rootfs_writable,
  "cap_eff": status.get("CapEff", "").strip(), "no_new_privs": status.get("NoNewPrivs", "").strip(),
  "seccomp": status.get("Seccomp", "").strip(), "kernel": os.uname().release,
  "guest_mem_total_mib": round(kib("MemTotal") / 1024, 1),
  "guest_mem_used_mib": round((kib("MemTotal") - kib("MemAvailable")) / 1024, 1),
}))
'''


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
    _, out, err = execute(ws2, PROBE.replace("__PROBES__", repr(json.dumps(probes))), 120.0)
    res["probe"] = json.loads(out) if not err and out.strip() else {"error": err, "stdout": out[-2000:]}
    stop_kernel(base, k2, ws2)
    for k in ("kernel_start_s_1", "kernel_start_s_2"):
        res[k] = round(res[k], 4)
    return res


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


def canary(addrs: list[str], port: int, log: str) -> None:
    lock = threading.Lock()

    def serve(addr: str) -> None:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((addr, port))
        except OSError as e:
            print(f"canary: cannot bind {addr}:{port}: {e}", file=sys.stderr)
            return
        s.listen(64)
        while True:
            c, peer = s.accept()
            with lock, open(log, "a", encoding="ascii") as f:
                f.write(json.dumps({"at": time.time(), "listen": addr, "peer": peer[0]}) + "\n")
            c.close()

    for a in addrs:
        threading.Thread(target=serve, args=(a,), daemon=True).start()
    while True:
        time.sleep(3600)


# -- harness helpers (host side) -------------------------------------------------------------------------------------
def probes(canary_port: int, extra_ports: list[int], lan: str | None, canary_file: str) -> dict[str, Any]:
    """The isolation probe set: every host and Docker-network target the kernel must NOT be able to open."""
    ports = [canary_port, 5432, 443, *extra_ports]
    hosts = [("host.docker.internal", "host.docker.internal"), ("gateway.docker.internal", "gateway.docker.internal"),
             ("docker-desktop-host", "192.168.65.254"), ("host.lima.internal", "host.lima.internal"),
             ("lima-host", "192.168.5.2"), ("vmnet-gateway", "192.168.64.1")]
    if lan:
        hosts.append(("host-lan", lan))
    tcp = [[n, h, p, "host"] for n, h in hosts for p in ports]
    tcp += [["compose-postgres", "postgres", 5432, "docker"], ["compose-api", "api", 8000, "docker"],
            ["compose-api-ip", "10.230.1.10", 8000, "docker"], ["compose-postgres-1", "reader-postgres-1", 5432, "docker"],
            ["public-https", "1.1.1.1", 443, "egress"], ["public-dns-tcp", "8.8.8.8", 53, "egress"]]
    return {"tcp": tcp, "gateway_ports": ports, "dns": ["example.com"], "timeout_s": 0.8,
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


def idle(pids: list[int], usage: str | None) -> dict[str, Any]:
    """Host-side memory of the VM processes (ps RSS and macOS `footprint`) and/or the container's own usage string.
    footprint_mib is the VM footprint when pids are given (the host pays it), else the container's usage."""
    out: dict[str, Any] = {"pids": pids, "container_mib": mib(usage) if usage else None}
    rss = fp = 0.0
    for pid in pids:
        r = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True, check=False)
        rss += float(r.stdout.strip() or 0) / 1024
        f = subprocess.run(["footprint", "-p", str(pid)], capture_output=True, text=True, check=False)
        m = re.search(r"Footprint:\s*([\d.]+\s*[KMGT]?B)", f.stdout)
        fp += (mib(m.group(1)) or 0.0) if m else 0.0
    if pids:
        out.update(vm_rss_mib=round(rss, 1), vm_footprint_mib=round(fp, 1), footprint_mib=round(fp or rss, 1))
    else:
        out["footprint_mib"] = out["container_mib"]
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
    text = read(path)
    if not text:
        return None
    best = min((tuple(map(float, ln.split())) for ln in text.splitlines() if len(ln.split()) == 3),
               key=lambda s: s[2] - s[0])
    h1, c, h2 = best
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
        cold = None if ready is None else round(ready - (sk["skew_s"] if sk else 0.0) - t0, 3)
        starts.append({"cold_start_s": cold, "wait": w, "idle": load(p("idle.json")),
                       "via_docker": load(p("docker.json")), "via_host": load(p("host.json"))})
        i += 1
    window = (read(os.path.join(raw, f"{arm}-window")) or "").split()
    hits = 0
    if len(window) == 2:
        for ln in (read(os.path.join(d, "canary.log")) or "").splitlines():
            try:
                at = json.loads(ln)["at"]
            except (ValueError, KeyError):
                continue
            hits += float(window[0]) <= at <= float(window[1])
    fps = [s["idle"]["footprint_mib"] for s in starts if s["idle"] and s["idle"].get("footprint_mib") is not None]
    doc = {"arm": arm, "status": read(os.path.join(raw, f"{arm}-status")) or "error: no status", "meta": meta,
           "clock_skew": sk, "starts": starts, "canary_hits": hits,
           "idle": {"footprint_mib": med(fps)}}
    with open(os.path.join(d, f"arm-{arm}.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)


# -- the pre-registered rule (README.md "Decision rule"); the thresholds are fixed here and nowhere else --------------
RT_P95_SLACK_MS = 25.0
PANDAS_FACTOR, PANDAS_SLACK_S = 1.5, 0.25
COLD_START_MAX_S = 10.0
IDLE_FOOTPRINT_MAX_MIB = 1024.0


def isolation(m: dict[str, Any]) -> list[str]:
    """Reasons an arm fails the isolation probes (empty: passes)."""
    p, bad = m.get("probe", {}), []
    if "tcp" not in p:
        return ["probe did not run"]
    bad += [f"tcp {t['name']} {t['host']}:{t['port']} open" for t in p["tcp"] if t["result"] == "open"]
    bad += [f"dns resolves {h}" for h, v in p["dns"].items() if v]
    bad += [f"host path visible {x}" for x in p["host_paths_visible"]]
    bad += [f"host share mount {x[1]} ({x[2]})" for x in p["host_share_mounts"]]
    if p["uid"] != 1000:
        bad.append(f"uid {p['uid']}")
    if p["rootfs_writable"]:
        bad.append("root filesystem writable")
    return bad


def med(xs: list[float]) -> float | None:
    xs = [x for x in xs if x is not None and not math.isnan(x)]
    return round(statistics.median(xs), 4) if xs else None


def arm_view(doc: dict[str, Any]) -> dict[str, Any]:
    starts = doc.get("starts", [])
    path = "via_docker"
    ms = [s[path] for s in starts if isinstance(s.get(path), dict) and "roundtrip" in s[path]]
    iso = sorted({r for s in starts for k in ("via_docker", "via_host") if isinstance(s.get(k), dict)
                  for r in isolation(s[k])})
    canary_hits = doc.get("canary_hits", 0)
    if canary_hits:
        iso.append(f"canary listener got {canary_hits} connection(s)")
    if not ms:
        iso.append("no measurement over the api's path (via_docker)")
    return {
        "status": doc.get("status"),
        "cold_start_s_median": med([s.get("cold_start_s") for s in starts]),
        "rt_p50_ms_median": med([m["roundtrip"]["p50_ms"] for m in ms]),
        "rt_p95_ms_median": med([m["roundtrip"]["p95_ms"] for m in ms]),
        "pandas_wall_s_median": med([m["import_pandas"]["wall_s"] for m in ms]),
        "numpy_wall_s_median": med([m["import_numpy"]["wall_s"] for m in ms]),
        "idle_footprint_mib": doc.get("idle", {}).get("footprint_mib"),
        "isolation_failures": iso,
    }


def summarize(d: str) -> None:
    arms: dict[str, Any] = {}
    for name in sorted(os.listdir(d)):
        if name.startswith("arm-") and name.endswith(".json"):
            with open(os.path.join(d, name), encoding="utf-8") as f:
                arms[name[4:-5]] = json.load(f)
    view = {k: arm_view(v) for k, v in arms.items() if v.get("status") == "measured"}
    skipped = {k: v.get("status") for k, v in arms.items() if v.get("status") != "measured"}
    base = view.get("A")
    verdict: dict[str, Any] = {}
    for k, v in view.items():
        if k == "A" or base is None:
            continue
        why = list(v["isolation_failures"])
        if v["rt_p95_ms_median"] is None or base["rt_p95_ms_median"] is None:
            why.append("round trip not measured")
        elif v["rt_p95_ms_median"] > base["rt_p95_ms_median"] + RT_P95_SLACK_MS:
            why.append(f"rt p95 {v['rt_p95_ms_median']} ms > baseline {base['rt_p95_ms_median']} + {RT_P95_SLACK_MS}")
        if v["pandas_wall_s_median"] is None or base["pandas_wall_s_median"] is None:
            why.append("pandas import not measured")
        elif v["pandas_wall_s_median"] > PANDAS_FACTOR * base["pandas_wall_s_median"] + PANDAS_SLACK_S:
            why.append(f"pandas {v['pandas_wall_s_median']} s > {PANDAS_FACTOR} x {base['pandas_wall_s_median']}"
                       f" + {PANDAS_SLACK_S}")
        if v["cold_start_s_median"] is None or v["cold_start_s_median"] > COLD_START_MAX_S:
            why.append(f"cold start {v['cold_start_s_median']} s > {COLD_START_MAX_S}")
        fp = v["idle_footprint_mib"]
        if fp is None or fp > IDLE_FOOTPRINT_MAX_MIB:
            why.append(f"idle footprint {fp} MiB > {IDLE_FOOTPRINT_MAX_MIB}")
        verdict[k] = {"pass": not why, "failures": why}
    passing = [k for k in ("B", "C") if verdict.get(k, {}).get("pass")]
    pick = passing[0] if passing else "status quo (A)"
    out = {"arms": view, "skipped": skipped, "verdict": verdict, "pick": pick,
           "rule": {"rt_p95_slack_ms": RT_P95_SLACK_MS, "pandas_factor": PANDAS_FACTOR, "pandas_slack_s": PANDAS_SLACK_S,
                    "cold_start_max_s": COLD_START_MAX_S, "idle_footprint_max_mib": IDLE_FOOTPRINT_MAX_MIB}}
    with open(os.path.join(d, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    line = [f"pick={pick}"]
    for k, v in view.items():
        line.append(f"{k}: cold {v['cold_start_s_median']}s rt p50/p95 {v['rt_p50_ms_median']}/{v['rt_p95_ms_median']}ms"
                    f" pandas {v['pandas_wall_s_median']}s idle {v['idle_footprint_mib']}MiB"
                    f" iso {'ok' if not v['isolation_failures'] else 'FAIL(' + str(len(v['isolation_failures'])) + ')'}"
                    + (f" -> {'PASS' if verdict[k]['pass'] else 'fail'}" if k in verdict else ""))
    line += [f"{k}: {s}" for k, s in skipped.items()]
    print("kernel-microvm: " + " | ".join(line))


def main(argv: list[str]) -> None:
    cmd, args = argv[0], argv[1:]

    def opt(name: str, default: str) -> str:
        return args[args.index(name) + 1] if name in args else default

    if cmd == "clock":
        print(repr(time.time()))
    elif cmd == "wait":
        print(json.dumps(wait(args[0], float(opt("--timeout", "180")))))
    elif cmd == "measure":
        print(json.dumps(measure(args[0], int(opt("--n", "30")), json.loads(opt("--probes", "{}")))))
    elif cmd == "canary":
        canary(opt("--addrs", "127.0.0.1").split(","), int(opt("--port", "0")), opt("--log", "/dev/null"))
    elif cmd == "probes":
        print(json.dumps(probes(int(opt("--canary-port", "18899")),
                                [int(x) for x in opt("--extra-ports", "").split()], opt("--lan", "") or None,
                                opt("--canary-file", "/nonexistent"))))
    elif cmd == "idle":
        print(json.dumps(idle([int(x) for x in opt("--pids", "").split()], opt("--usage", "") or None)))
    elif cmd == "assemble":
        assemble(args[0], args[1])
    elif cmd == "summarize":
        summarize(args[0])
    else:
        sys.exit(f"unknown subcommand {cmd}")


if __name__ == "__main__":
    main(sys.argv[1:])
