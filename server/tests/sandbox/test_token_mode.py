# @trace FR-SANDBOX-3, FR-SANDBOX-4, FR-SANDBOX-6, FR-SANDBOX-7
"""OPS-SANDBOX token mode (kernel_runtime_b_revision, ADR-0042 "Per-kernel token"): the supervisor
started with `--token-file /run/reader/token` serves nothing until a valid token is delivered, passes it
to Kernel Gateway as `auth_token`, probes the gateway with it, and answers the control endpoint only to a
request with exactly one `Authorization: token <t>` header.

Two levels. The unit cases load sandbox/reader_kernel_entry.py in this process (standard library only)
and drive its argument check, token check, control-request handler and gateway monitor against a local
stub; they need no Docker. The [image] cases run the built image under the `x-kernel` flags plus a
`/run/reader` tmpfs, as the B driver runs it (OPS-CLI VEC-CLI-5 `run-argv`), with the token written
through `docker exec -i` stdin as FR-CLI-28 writes it.
"""

import importlib.util
import json
import re
import secrets
import subprocess
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import ModuleType
from typing import Any

import pytest

from .conftest import (
    CLIENT,
    IMAGE,
    LABEL,
    NONCE,
    PROBES,
    SANDBOX,
    Sandbox,
    docker,
    load_yaml,
    requires_docker_daemon,
    template_flags,
)

TOKEN_PATH = "/run/reader/token"  # noqa: S105 - a path, not a value
TOKEN_ARGS = ("--token-file", TOKEN_PATH)
WRITE_SCRIPT = "umask 077; cat > /run/reader/.token.tmp && mv /run/reader/.token.tmp /run/reader/token"
TOKEN_FORM = re.compile(r"[A-Za-z0-9_-]{43}")


def _token() -> str:
    token = secrets.token_urlsafe(32)
    assert TOKEN_FORM.fullmatch(token)
    return token


# ---- unit: the supervisor module in this process -------------------------------------------------------


@pytest.fixture
def entry(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """sandbox/reader_kernel_entry.py as a module; `die` raises SystemExit(code) so exits are observable."""
    spec = importlib.util.spec_from_file_location("reader_kernel_entry_t", SANDBOX / "reader_kernel_entry.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    def die(code: int) -> None:
        raise SystemExit(code)

    monkeypatch.setattr(module, "die", die)
    return module


@pytest.mark.parametrize(
    ("argv", "expected"),
    [([], None), (["--token-file", TOKEN_PATH], TOKEN_PATH)],
)
def test_token_argument_accepted(entry: ModuleType, argv: list[str], expected: str | None) -> None:
    """FR-SANDBOX-4 (e): no argument is docker's mode; `--token-file /run/reader/token` is token mode."""
    assert entry.parse_token_arg(argv) == expected


@pytest.mark.parametrize(
    "argv",
    [
        ["--token-file", "/tmp/x"],  # noqa: S108 - the refused path
        ["--token-file"],
        ["--token-file", TOKEN_PATH, "--extra"],
        ["--token-file=/run/reader/token"],
        ["--other", TOKEN_PATH],
        ["--token-file", "/run/reader/token/../token"],
    ],
)
def test_token_argument_refused_with_exit_2(entry: ModuleType, argv: list[str]) -> None:
    """FR-SANDBOX-4 (e): any other argument or path exits 2 (before the nonce is generated)."""
    with pytest.raises(SystemExit) as caught:
        entry.parse_token_arg(argv)
    assert caught.value.code == 2


def test_token_form(entry: ModuleType) -> None:
    """FR-SANDBOX-4 (e): exactly 43 characters of [A-Za-z0-9_-], optionally one trailing newline."""
    good = _token()
    assert entry.valid_token(good.encode()) == good
    assert entry.valid_token((good + "\n").encode()) == good
    bad = [
        good[:42],
        good + "A",
        good + "\r",
        good + "\r\n",
        good + "\n\n",
        " " + good[1:],
        good[:42] + " ",
        good[:42] + "=",
        good[:42] + "é",
        "",
        "\n",
        (good + "\n") * 2,
        b"\x00".decode() * 43,
    ]
    for value in bad:
        assert entry.valid_token(value.encode("utf-8")) is None, repr(value)
    assert entry.valid_token(b"\xff" * 43) is None


def test_token_read_waits_then_reads_once(entry: ModuleType, tmp_path: Any) -> None:
    """FR-SANDBOX-4 (e): waits for the file (100 ms checks, no upper bound), reads it once; a malformed
    file ends PID 1 with exit 1."""
    path = tmp_path / "token"
    good = _token()
    result: dict[str, object] = {}

    def read() -> None:
        try:
            result["token"] = entry.read_token(str(path))
        except SystemExit as e:  # pragma: no cover - reported by the assertion below
            result["exit"] = e.code

    thread = threading.Thread(target=read, daemon=True)
    thread.start()
    time.sleep(0.5)
    assert thread.is_alive(), "read_token returned before the file existed"
    pending = path.with_name(".token.tmp")
    pending.write_text(good + "\n", encoding="ascii")
    pending.replace(path)
    thread.join(2)
    assert result == {"token": good}
    path.write_bytes(b"x" * 44)
    with pytest.raises(SystemExit) as caught:
        entry.read_token(str(path))
    assert caught.value.code == 1
    path.write_bytes(b"A" * 65)  # longer than the 64-byte read
    with pytest.raises(SystemExit) as caught:
        entry.read_token(str(path))
    assert caught.value.code == 1


class _Conn:
    """A stand-in accepted socket for Supervisor.handle: records what respond() sends."""

    def __init__(self) -> None:
        self.sent = b""

    def settimeout(self, _: float) -> None:
        pass

    def sendall(self, data: bytes) -> None:
        self.sent += data


def _request(method: str, path: str, headers: list[str]) -> bytearray:
    head = [f"{method} {path} HTTP/1.1", "Host: kernel:8889", *headers]
    return bytearray(("\r\n".join(head) + "\r\n\r\n").encode())


def _status(conn: _Conn) -> tuple[int, bytes]:
    head, _, body = conn.sent.partition(b"\r\n\r\n")
    return int(head.split(b" ", 2)[1]), body


@pytest.mark.parametrize(
    "headers",
    [
        [],
        ["Authorization: token " + "A" * 43],
        ["Authorization: Token {t}"],
        ["Authorization: TOKEN {t}"],
        ["Authorization: Bearer {t}"],
        ["Authorization: token {t}", "Authorization: token {t}"],
        ["Authorization: token {t} "],
        ["Authorization: token  {t}"],
        ["Authorization: token {t}x"],
    ],
    ids=["none", "wrong", "Token", "TOKEN", "bearer", "two", "trailing", "double-space", "longer"],
)
@pytest.mark.parametrize(("method", "path"), [("GET", "/control/state"), ("POST", "/control/exit")])
def test_control_refuses_without_exactly_the_token(
    entry: ModuleType, headers: list[str], method: str, path: str
) -> None:
    """FR-SANDBOX-6 (token mode): 401 with an empty body, no state read and no exit, for every request without
    exactly one `Authorization: token <t>` header equal to the token. The scheme is matched exactly
    (`token`)."""
    token = _token()
    sup = entry.Supervisor(token=token)
    conn = _Conn()
    lines = [h.replace("{t}", token) for h in headers]
    assert sup.handle(conn, _request(method, path, lines)) is True
    assert _status(conn) == (401, b"")
    assert sup.exiting is False
    assert sup.nonce.encode() not in conn.sent


def test_control_checks_the_token_before_method_and_path(entry: ModuleType) -> None:
    """FR-SANDBOX-6 (token mode): an unknown path without the token is 401, not 404."""
    sup = entry.Supervisor(token=_token())
    conn = _Conn()
    sup.handle(conn, _request("GET", "/nowhere", []))
    assert _status(conn) == (401, b"")


def test_control_answers_with_the_token(entry: ModuleType) -> None:
    """FR-SANDBOX-6 (token mode): with the token the endpoint answers as approved (the header name is
    case-insensitive)."""
    token = _token()
    sup = entry.Supervisor(token=token)
    conn = _Conn()
    sup.handle(conn, _request("GET", "/control/state", [f"authorization: token {token}"]))
    status, body = _status(conn)
    assert status == 200
    assert json.loads(body) == {"nonce": sup.nonce, "gateway": "starting"}
    conn = _Conn()
    sup.handle(conn, _request("GET", "/nowhere", [f"Authorization: token {token}"]))
    assert _status(conn)[0] == 404
    conn = _Conn()
    sup.handle(conn, _request("POST", "/control/exit", [f"Authorization: token {token}"]))
    assert _status(conn) == (202, b"")
    assert sup.exiting is True


def test_control_without_token_mode_is_unchanged(entry: ModuleType) -> None:
    """Docker's mode (no --token-file): no header needed, any Authorization header ignored."""
    sup = entry.Supervisor()
    for headers in ([], ["Authorization: token whatever"]):
        conn = _Conn()
        sup.handle(conn, _request("GET", "/control/state", headers))
        assert _status(conn)[0] == 200


class _Stub(BaseHTTPRequestHandler):
    """A gateway stand-in for the supervisor's readiness probe (GET /api)."""

    token: str | None = None
    seen: list[str | None] = []  # noqa: RUF012 - per-test, reset by the fixture

    def do_GET(self) -> None:  # http.server's handler name
        auth = self.headers.get_all("Authorization")
        type(self).seen.append(None if auth is None else ",".join(auth))
        ok = self.token is not None and auth == [f"token {self.token}"]
        self.send_response(200 if ok else 401)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *_: object) -> None:
        pass


@pytest.fixture
def stub() -> Iterator[ThreadingHTTPServer]:
    _Stub.seen = []
    _Stub.token = None
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Stub)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


def _monitor(entry: ModuleType, sup: Any, seconds: float) -> None:
    thread = threading.Thread(target=sup.monitor, daemon=True)
    thread.start()
    end = time.monotonic() + seconds
    while time.monotonic() < end and not sup.gateway_seen:
        time.sleep(0.05)
    sup.exiting = True  # ends the monitor loop
    thread.join(2)


def test_monitor_counts_only_a_200_obtained_with_the_token(
    entry: ModuleType, stub: ThreadingHTTPServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """FR-SANDBOX-3 (token mode): the readiness probe sends the token; a 401 never counts as `up`."""
    monkeypatch.setattr(entry, "GATEWAY_PORT", stub.server_address[1])
    token = _token()
    sup = entry.Supervisor(token=token)
    _Stub.token = None  # the stub answers 401 to everything
    _monitor(entry, sup, 1.5)
    assert sup.gateway_seen is False
    assert sup.state in ("starting", "exiting")
    assert _Stub.seen
    assert set(_Stub.seen) == {f"token {token}"}
    sup = entry.Supervisor(token=token)
    _Stub.token = token
    _monitor(entry, sup, 3.0)
    assert sup.gateway_seen is True


def test_monitor_without_token_mode_sends_no_header(
    entry: ModuleType, stub: ThreadingHTTPServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(entry, "GATEWAY_PORT", stub.server_address[1])
    sup = entry.Supervisor()
    _monitor(entry, sup, 1.0)
    assert _Stub.seen
    assert set(_Stub.seen) == {None}


def test_gateway_gets_the_token_as_an_argument_not_the_environment(
    entry: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """FR-SANDBOX-3: `--KernelGatewayApp.auth_token=<t>` replaces the empty one; the environment is
    FR-SANDBOX-8's."""
    captured: dict[str, Any] = {}

    class Popen:
        def __init__(self, argv: list[str], **kw: Any) -> None:
            captured["argv"], captured["env"] = argv, kw["env"]
            self.pid = 0

    monkeypatch.setattr(entry.subprocess, "Popen", Popen)
    token = _token()
    entry.Supervisor(token=token).start_gateway()
    auth = [a for a in captured["argv"] if a.startswith("--KernelGatewayApp.auth_token=")]
    assert auth == [f"--KernelGatewayApp.auth_token={token}"]
    assert sorted(captured["env"]) == ["HOME", "HOSTNAME", "LANG", "PATH"]
    assert token not in json.dumps(captured["env"])
    entry.Supervisor().start_gateway()
    assert [a for a in captured["argv"] if a.startswith("--KernelGatewayApp.auth_token=")] == [
        "--KernelGatewayApp.auth_token="
    ]


# ---- [image]: the built image in token mode ------------------------------------------------------------

# A raw HTTP/1.1 request from the caller's position: exact header lines, so duplicate headers and scheme
# case can be sent. Prints the status code (null when no status line came back) and the body.
RAW = r"""
import json, socket, sys
host, port, method, path = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4]
headers, body = json.loads(sys.argv[5]), sys.argv[6]
data = b"" if body == "-" else body.encode()
lines = [f"{method} {path} HTTP/1.1", f"Host: {host}:{port}", "Connection: close", *headers]
if body != "-":
    lines += ["Content-Type: application/json", f"Content-Length: {len(data)}"]
out = {"status": None, "body": "", "error": None}
try:
    s = socket.create_connection((host, port), 5)
    s.settimeout(10)
    s.sendall(("\r\n".join(lines) + "\r\n\r\n").encode() + data)
    raw = b""
    while True:
        chunk = s.recv(65536)
        if not chunk:
            break
        raw += chunk
        if b"\r\n\r\n" in raw:  # a refused upgrade may keep the connection open: stop at the body's end
            head_, _, rest_ = raw.partition(b"\r\n\r\n")
            if raw.startswith(b"HTTP/1.1 101"):
                break
            lengths = [ln.split(b":", 1)[1].strip() for ln in head_.split(b"\r\n")
                       if ln.lower().startswith(b"content-length:")]
            if lengths and lengths[0].isdigit() and len(rest_) >= int(lengths[0]):
                break
    head, _, rest = raw.partition(b"\r\n\r\n")
    first = head.split(b"\r\n", 1)[0].split(b" ")
    if len(first) >= 2 and first[1].isdigit():
        out["status"] = int(first[1])
        out["body"] = rest.decode(errors="replace")
except OSError as e:
    out["error"] = type(e).__name__
print(json.dumps(out))
"""

UPGRADE = [
    "Upgrade: websocket",
    "Connection: Upgrade",
    "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==",
    "Sec-WebSocket-Version: 13",
]

# Connects to kernel:8888 and kernel:8889 every 250 ms for the given seconds; reports any connect that opened.
LISTEN_SCAN = r"""
import json, socket, sys, time
host, seconds = sys.argv[1], float(sys.argv[2])
opened, tries = [], 0
end = time.monotonic() + seconds
while time.monotonic() < end:
    for port in (8888, 8889):
        tries += 1
        try:
            socket.create_connection((host, port), 0.5).close()
            opened.append(port)
        except OSError:
            pass
    time.sleep(0.25)
print(json.dumps({"opened": opened, "tries": tries}))
"""

# Inside the kernel container: is any Kernel Gateway process running (cmdline scan of /proc)?
GATEWAY_PROCS = r"""
import json, os
found = []
for pid in os.listdir("/proc"):
    if pid.isdigit() and pid != str(os.getpid()):  # this scan's own command line holds the words
        try:
            cmd = open(f"/proc/{pid}/cmdline", "rb").read().replace(b"\0", b" ").decode(errors="replace")
        except OSError:
            continue
        if "kernelgateway" in cmd or "ipykernel" in cmd:
            found.append(cmd.split(" ")[0] + (" ipykernel" if "ipykernel" in cmd else ""))
print(json.dumps(found))
"""

STATE_T = r"""
import json, sys, urllib.request
req = urllib.request.Request("http://127.0.0.1:8889/control/state",
                             headers={"Authorization": "token " + sys.argv[1]})
try:
    with urllib.request.urlopen(req, timeout=2) as r:
        print(r.read().decode())
except Exception as e:
    print(json.dumps({"error": type(e).__name__}))
"""

_ARGS_LINE = "host, code, env, wait_s = sys.argv[1], sys.argv[2], json.loads(sys.argv[3]), float(sys.argv[4])"
_POST_HEADERS = 'headers={"Content-Type": "application/json"}, method="POST")'
_WS_LINE = 'ws = await websocket_connect(f"ws://{host}:8888/api/kernels/{kid}/channels")'
for _line in (_ARGS_LINE, _POST_HEADERS, _WS_LINE):
    if _line not in CLIENT:
        raise AssertionError(f"conftest CLIENT changed: {_line!r} not found")
# conftest's CLIENT with the token on the kernel creation and on the WebSocket upgrade (argv[5]).
CLIENT_T = (
    CLIENT.replace(
        _ARGS_LINE, _ARGS_LINE + "\nAUTH = 'token ' + sys.argv[5]\nfrom tornado.httpclient import HTTPRequest"
    )
    .replace(
        _POST_HEADERS, 'headers={"Content-Type": "application/json", "Authorization": AUTH}, method="POST")'
    )
    .replace(
        _WS_LINE,
        'ws = await websocket_connect(HTTPRequest(f"ws://{host}:8888/api/kernels/{kid}/channels", '
        'headers={"Authorization": AUTH}))',
    )
)


def _flags(restart: bool) -> list[str]:
    flags = template_flags()
    if not restart:
        i = flags.index("--restart")
        del flags[i : i + 2]
    return [*flags, "--tmpfs", "/run/reader:size=64k"]


def start_tm(sb: Sandbox, *, restart: bool = True, args: tuple[str, ...] = TOKEN_ARGS) -> None:
    """The kernel container in token mode (no token yet): the x-kernel flags plus /run/reader, as B
    runs it."""
    assert sb.build.ok, f"image {IMAGE} did not build:\n{sb.build.log}"
    net = sb._net()
    proc = docker(
        "run",
        "-d",
        "--name",
        sb.name,
        "--label",
        LABEL,
        "--network",
        net,
        "--network-alias",
        "kernel",
        *_flags(restart),
        IMAGE,
        *args,
    )
    assert proc.returncode == 0, proc.stderr
    sb.containers.append(sb.name)


def write_token(sb: Sandbox, data: bytes) -> subprocess.CompletedProcess[bytes]:
    """FR-CLI-28's kernel-side write: the value on stdin only, a constant script, as uid 1000."""
    return subprocess.run(  # noqa: S603
        ["docker", "exec", "-i", "-u", "1000:1000", sb.name, "sh", "-c", WRITE_SCRIPT],  # noqa: S607
        input=data,
        capture_output=True,
        check=False,
        timeout=30,
    )


def state_t(sb: Sandbox, token: str) -> dict[str, Any]:
    try:
        proc = docker("exec", "-u", "1000:1000", sb.name, "python3", "-I", "-c", STATE_T, token, timeout=5)
    except subprocess.TimeoutExpired:
        return {"error": "exec-timeout"}
    if proc.returncode != 0 or not proc.stdout.strip():
        return {"error": "exec"}
    result: dict[str, Any] = json.loads(proc.stdout)
    return result


def wait_up(sb: Sandbox, token: str, timeout: float = 90) -> dict[str, Any]:
    end = time.monotonic() + timeout
    last: dict[str, Any] = {}
    while time.monotonic() < end:
        last = state_t(sb, token)
        if last.get("gateway") == "up":
            return last
        time.sleep(0.25)
    raise AssertionError(f"not up within {timeout} s in token mode; last state {last}")


def raw(
    sb: Sandbox, port: int, method: str, path: str, headers: list[str], body: str | None = None
) -> dict[str, Any]:
    proc = sb.probe(
        RAW, "kernel", str(port), method, path, json.dumps(headers), "-" if body is None else body
    )
    assert proc.returncode == 0, proc.stderr
    result: dict[str, Any] = json.loads(proc.stdout)
    return result


def exit_code(sb: Sandbox, timeout: float = 30) -> int:
    proc = docker("wait", sb.name, timeout=timeout)
    assert proc.returncode == 0, proc.stderr
    return int(proc.stdout.strip())


@requires_docker_daemon
def test_nothing_listens_until_the_token_is_delivered(sandbox: Sandbox) -> None:
    """FR-SANDBOX-4 (e): fail-closed start. 8888 and 8889 refuse for 5 s, no gateway process exists; after the
    delivery both answer and the state comes up."""
    start_tm(sandbox)
    time.sleep(1.0)
    scan = sandbox.probe(LISTEN_SCAN, "kernel", "5", timeout=60)
    assert scan.returncode == 0, scan.stderr
    result = json.loads(scan.stdout)
    assert result["tries"] >= 20
    assert result["opened"] == []
    assert json.loads(sandbox.exec_ok(GATEWAY_PROCS)) == []
    token = _token()
    written = write_token(sandbox, (token + "\n").encode())
    assert written.returncode == 0, written.stderr
    state = wait_up(sandbox, token)
    assert NONCE.match(state["nonce"])
    assert raw(sandbox, 8888, "GET", "/api", [f"Authorization: token {token}"])["status"] == 200
    assert raw(sandbox, 8889, "GET", "/control/state", [f"Authorization: token {token}"])["status"] == 200


@requires_docker_daemon
@pytest.mark.parametrize("kind", ["42", "44", "cr"])
def test_malformed_token_ends_the_container_with_exit_1(sandbox: Sandbox, kind: str) -> None:
    """FR-SANDBOX-4 (e): a malformed token ends PID 1 with exit 1 without listening (fail-stop)."""
    start_tm(sandbox, restart=False)
    token = _token()
    data = {"42": token[:42], "44": token + "A", "cr": token + "\r\n"}[kind].encode()
    write_token(sandbox, data)  # may fail: the container can exit while the write ends
    assert exit_code(sandbox) == 1
    logs = docker("logs", sandbox.name)
    assert token[:42] not in logs.stdout + logs.stderr


@requires_docker_daemon
def test_token_file_other_path_exits_2(sandbox: Sandbox) -> None:
    """FR-SANDBOX-4 (e): `--token-file /tmp/x` exits 2."""
    start_tm(sandbox, restart=False, args=("--token-file", "/tmp/x"))  # noqa: S108 - the refused path
    assert exit_code(sandbox) == 2


@requires_docker_daemon
def test_gateway_requires_the_token(sandbox: Sandbox) -> None:
    """FR-SANDBOX-3 (token mode): REST and the channels upgrade without the header and with a wrong token
    are 401; with the token 200, 201 and 101. OPTIONS without the header starts no kernel and returns no
    kernel data."""
    start_tm(sandbox)
    token = _token()
    assert write_token(sandbox, token.encode()).returncode == 0
    wait_up(sandbox, token)
    right, wrong = [f"Authorization: token {token}"], [f"Authorization: token {_token()}"]
    options = raw(sandbox, 8888, "OPTIONS", "/api/kernels", [])
    kernels = [p for p in json.loads(sandbox.exec_ok(GATEWAY_PROCS)) if "ipykernel" in p]
    assert kernels == [], f"OPTIONS started a kernel (answer {options['status']})"
    assert '"id"' not in options["body"], options
    body = json.dumps({"name": "python3"})
    for headers in ([], wrong):
        assert raw(sandbox, 8888, "GET", "/api", headers)["status"] == 401
        assert raw(sandbox, 8888, "POST", "/api/kernels", headers, body)["status"] == 401
    assert not any("ipykernel" in p for p in json.loads(sandbox.exec_ok(GATEWAY_PROCS)))
    assert raw(sandbox, 8888, "GET", "/api", right)["status"] == 200
    created = raw(sandbox, 8888, "POST", "/api/kernels", right, body)
    assert created["status"] == 201, created
    kid = json.loads(created["body"])["id"]
    channels = f"/api/kernels/{kid}/channels"
    for headers in ([], wrong):
        assert raw(sandbox, 8888, "GET", channels, [*UPGRADE, *headers])["status"] == 401
    assert raw(sandbox, 8888, "GET", channels, [*UPGRADE, *right])["status"] == 101
    print(f"OPTIONS /api/kernels without the token answered {options['status']}")  # recorded (FR-SANDBOX-3)


@requires_docker_daemon
def test_control_endpoint_requires_exactly_the_token(sandbox: Sandbox) -> None:
    """FR-SANDBOX-6 (token mode), from the caller's position: without the header, with a wrong token,
    with two headers and with another scheme case, GET /control/state and POST /control/exit answer 401
    and the nonce stays; with the token they answer as approved."""
    start_tm(sandbox)
    token = _token()
    assert write_token(sandbox, token.encode()).returncode == 0
    nonce = wait_up(sandbox, token)["nonce"]
    refused = [
        [],
        [f"Authorization: token {_token()}"],
        [f"Authorization: token {token}", f"Authorization: token {token}"],
        [f"Authorization: Token {token}"],
    ]
    for headers in refused:
        for method, path in (("GET", "/control/state"), ("POST", "/control/exit")):
            answer = raw(sandbox, 8889, method, path, headers)
            assert (answer["status"], answer["body"]) == (401, ""), (headers, answer)
    time.sleep(3.0)  # an accepted exit would have ended PID 1 within 2 s
    assert state_t(sandbox, token) == {"nonce": nonce, "gateway": "up"}
    answer = raw(sandbox, 8889, "GET", "/control/state", [f"Authorization: token {token}"])
    assert answer["status"] == 200
    assert json.loads(answer["body"]) == {"nonce": nonce, "gateway": "up"}
    assert raw(sandbox, 8889, "POST", "/control/exit", [f"Authorization: token {token}"])["status"] == 202


@requires_docker_daemon
def test_health_command_in_token_mode(sandbox: Sandbox) -> None:
    """FR-SANDBOX-7 (token mode): reader-kernel-health sends the token and exits 0 with `up`."""
    start_tm(sandbox)
    token = _token()
    assert write_token(sandbox, token.encode()).returncode == 0
    wait_up(sandbox, token)
    proc = sandbox.run("/usr/local/bin/reader-kernel-health")
    assert (proc.returncode, proc.stdout.strip()) == (0, "up")


@requires_docker_daemon
def test_kernel_environment_unchanged_in_token_mode(sandbox: Sandbox) -> None:
    """FR-SANDBOX-3: the token is an argument, so a kernel's os.environ names still equal VEC-SANDBOX-1
    env-names."""
    start_tm(sandbox)
    token = _token()
    assert write_token(sandbox, token.encode()).returncode == 0
    wait_up(sandbox, token)
    expected = next(p for p in load_yaml(PROBES)["probes"] if p["id"] == "env-names")["value"]
    code = (
        "import os, json\nprint(json.dumps([sorted(os.environ), any("
        + repr(token)
        + " in v for v in os.environ.values())]))"
    )
    proc = sandbox.probe(CLIENT_T, "kernel", code, "null", "120", token, timeout=180)
    assert proc.returncode == 0, proc.stderr
    res = json.loads(proc.stdout.strip().splitlines()[-1])
    assert res["status"] == "ok", res
    names, leaked = json.loads(res["stdout"])
    assert names == sorted(expected)
    assert leaked is False
