# @trace FR-KERNEL-13, FR-KERNEL-5, VEC-KERNEL-2, INV-KERNEL-4, INV-KERNEL-6
"""SRV-KERNEL under ADR-0042's option B: the per-kernel token (kernel_runtime_b_revision).

`reader.kernels.upstream` reads `<TOKEN_DIR>/kernel-token-<host>` on every connection attempt and sends
`Authorization: token <t>` only when the file is valid; a 401 or 403 (REST) or a rejected handshake
(WebSocket) re-reads the file and retries every 250 ms inside the call's 10 s. The reset (FR-KERNEL-5) treats
401s as keep polling and is host-anchored: it succeeds only on an answer obtained with a token other than the
one its exit carried. Local servers stand in for a token-mode kernel (OPS-SANDBOX FR-SANDBOX-3, -6); the token
directory is a temporary directory.
"""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import string
import time
import traceback
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from .conftest import fixture, load

pytestmark = pytest.mark.anyio
ALPHABET = string.ascii_letters + string.digits + "-_"
APPROVED_HEADERS = {"host", "connection", "accept", "content-type", "content-length"}
WS_HEADERS = {"host", "upgrade", "connection", "sec-websocket-key", "sec-websocket-version"}


def token() -> str:
    return secrets.token_urlsafe(32)


@pytest.fixture
def token_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    upstream = load("reader.kernels.upstream")
    monkeypatch.setattr(upstream, "TOKEN_DIR", tmp_path)
    return tmp_path


def write(token_dir: Path, host: str, value: str | bytes) -> None:
    path = token_dir / f"kernel-token-{host}"
    tmp = token_dir / f".kernel-token-{host}.tmp"
    tmp.write_bytes(value.encode() if isinstance(value, str) else value)
    tmp.replace(path)   # atomic, as FR-CLI-6's delivery script replaces it


@dataclass
class Kernel:
    """A token-mode kernel's control endpoint and REST API on one port: every request without
    `Authorization: token <current>` answers 401 (FR-SANDBOX-3, -6); `/control/exit` starts a new start."""

    token: str | None
    nonce: str = field(default_factory=lambda: secrets.token_hex(16))
    status_on_auth_failure: int = 401
    seen: list[dict[str, Any]] = field(default_factory=list)
    on_exit: Any = None

    def authorised(self, headers: dict[str, str]) -> bool:
        return self.token is None or headers.get("authorization") == f"token {self.token}"


@asynccontextmanager
async def control_server(kernel: Kernel) -> AsyncIterator[int]:
    async def serve(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            head = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1").split("\r\n")
        except asyncio.IncompleteReadError:
            writer.close()
            return
        method, path, _ = head[0].split(" ", 2)
        raw = [h for h in head[1:] if h]
        headers = {k.strip().lower(): v.strip() for k, _, v in (h.partition(":") for h in raw)}
        await reader.readexactly(int(headers.get("content-length", "0")))
        kernel.seen.append({"method": method, "path": path, "headers": headers, "raw": raw})
        if not kernel.authorised(headers):
            status, body = kernel.status_on_auth_failure, b""
        elif path == "/control/state":
            status, body = 200, json.dumps({"nonce": kernel.nonce, "gateway": "up"}).encode()
        elif path == "/control/exit":
            status, body = 202, b""
            if kernel.on_exit is not None:
                kernel.on_exit()
        elif path == "/api":
            status, body = 200, b'{"version": "x"}'
        else:
            status, body = 404, b""
        writer.write(f"HTTP/1.1 {status} X\r\nContent-Length: {len(body)}\r\n\r\n".encode() + body)
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(serve, "127.0.0.1", 0)
    try:
        yield server.sockets[0].getsockname()[1]
    finally:
        server.close()


# FR-KERNEL-13: the header


async def test_no_file_sends_no_authorization_header(token_dir: Path) -> None:
    upstream = load("reader.kernels.upstream")
    kernel = Kernel(token=None)
    async with control_server(kernel) as port:
        reply = await upstream.http("GET", "127.0.0.1", port, "/control/state")
    assert reply.status == 200
    assert set(kernel.seen[0]["headers"]) <= APPROVED_HEADERS


async def test_valid_file_sends_exactly_one_authorization_header(token_dir: Path) -> None:
    upstream = load("reader.kernels.upstream")
    t = token()
    for value in (t, t + "\n"):
        write(token_dir, "127.0.0.1", value)
        kernel = Kernel(token=t)
        async with control_server(kernel) as port:
            reply = await upstream.http("POST", "127.0.0.1", port, "/api", {"name": "python3"})
        assert reply.status == 200
        headers = kernel.seen[0]["headers"]
        assert set(headers) - APPROVED_HEADERS == {"authorization"}   # INV-KERNEL-4: the api's one header
        assert headers["authorization"] == f"token {t}"
        assert sum(1 for h in kernel.seen[0]["raw"] if h.lower().startswith("authorization:")) == 1


@pytest.mark.parametrize("bad", [
    "a" * 42, "a" * 44, "a" * 42 + "\r", "a" * 21 + " " + "a" * 21, ("a" * 43 + "\n").ljust(65, "a"),
    "a" * 43 + "\n\n", "a" * 42 + "!", "\n" + "a" * 43, "",
], ids=["42", "44", "cr", "space", "65-bytes", "two-newlines", "bad-char", "leading-newline", "empty"])
async def test_malformed_file_sends_no_header(token_dir: Path, bad: str) -> None:
    upstream = load("reader.kernels.upstream")
    write(token_dir, "127.0.0.1", bad)
    kernel = Kernel(token=None)
    async with control_server(kernel) as port:
        await upstream.http("GET", "127.0.0.1", port, "/control/state")
    assert "authorization" not in kernel.seen[0]["headers"]


async def test_unreadable_file_sends_no_header(token_dir: Path) -> None:
    upstream = load("reader.kernels.upstream")
    (token_dir / "kernel-token-127.0.0.1").mkdir()   # a directory: reading fails
    kernel = Kernel(token=None)
    async with control_server(kernel) as port:
        await upstream.http("GET", "127.0.0.1", port, "/control/state")
    assert "authorization" not in kernel.seen[0]["headers"]


def test_lookup_is_keyed_by_the_endpoint_host(token_dir: Path) -> None:
    upstream = load("reader.kernels.upstream")
    verify, user = token(), token()
    write(token_dir, "kernel-verify", verify)
    write(token_dir, "kernel-user-ivan", user + "\n")
    assert upstream.read_token(upstream.Endpoint("kernel-verify").host) == verify   # SRV-PIPELINE's verifier
    assert upstream.read_token("kernel-user-ivan") == user
    assert upstream.read_token("kernel-agent") is None
    assert token_dir == upstream.TOKEN_DIR


def test_default_token_dir_is_run_secrets() -> None:
    upstream = load("reader.kernels.upstream")
    assert Path("/run/secrets") == upstream.TOKEN_DIR
    assert upstream.TOKEN_RETRY_S == 0.25


# FR-KERNEL-13: re-read and retry on 401/403


@pytest.mark.parametrize("refusal", [401, 403])
async def test_refused_call_rereads_until_the_file_changes(token_dir: Path, refusal: int) -> None:
    upstream = load("reader.kernels.upstream")
    old, new = token(), token()
    write(token_dir, "127.0.0.1", old)
    kernel = Kernel(token=new, status_on_auth_failure=refusal)

    async def rotate() -> None:
        await asyncio.sleep(0.8)
        write(token_dir, "127.0.0.1", new)

    async with control_server(kernel) as port:
        started = time.monotonic()
        rotation = asyncio.ensure_future(rotate())
        reply = await upstream.http("GET", "127.0.0.1", port, "/control/state")
        await rotation
        elapsed = time.monotonic() - started
    assert reply.status == 200
    assert 0.8 <= elapsed < 10
    tokens = [s["headers"].get("authorization") for s in kernel.seen]
    assert tokens[-1] == f"token {new}"
    assert set(tokens[:-1]) == {f"token {old}"}
    assert 2 <= len(tokens) <= 2 + int(0.8 / 0.25) + 1   # one attempt per 250 ms


async def test_never_replaced_file_fails_as_upstream_error_at_the_timeout(
    token_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upstream = load("reader.kernels.upstream")
    monkeypatch.setattr(upstream, "HTTP_TIMEOUT_S", 1.0)   # the 10 s bound, shortened for the test
    write(token_dir, "127.0.0.1", token())
    kernel = Kernel(token=token())
    async with control_server(kernel) as port:
        started = time.monotonic()
        with pytest.raises(upstream.UpstreamError):
            await upstream.http("GET", "127.0.0.1", port, "/control/state")
        elapsed = time.monotonic() - started
    assert 1.0 <= elapsed < 1.6
    assert len(kernel.seen) >= 3


async def test_other_statuses_are_not_retried(token_dir: Path) -> None:
    upstream = load("reader.kernels.upstream")
    kernel = Kernel(token=None)
    async with control_server(kernel) as port:
        assert (await upstream.http("GET", "127.0.0.1", port, "/missing")).status == 404
    assert len(kernel.seen) == 1


# FR-KERNEL-13: the WebSocket upgrade


@asynccontextmanager
async def token_ws_server(state: dict[str, Any]) -> AsyncIterator[tuple[int, list[dict[str, str]]]]:
    from websockets.asyncio.server import serve

    seen: list[dict[str, str]] = []

    def check(connection: Any, request: Any) -> Any:
        headers = {k.lower(): v for k, v in request.headers.raw_items()}
        seen.append(headers)
        if state["token"] is not None and headers.get("authorization") != f"token {state['token']}":
            return connection.respond(401, "")
        return None

    async def handler(ws: Any) -> None:
        await ws.send("hello")
        await asyncio.sleep(0.5)

    async with serve(handler, "127.0.0.1", 0, process_request=check) as server:
        yield next(iter(server.sockets)).getsockname()[1], seen


async def test_ws_upgrade_carries_the_token_and_retries_a_rejection(token_dir: Path) -> None:
    upstream = load("reader.kernels.upstream")
    old, new = token(), token()
    write(token_dir, "127.0.0.1", old)
    state: dict[str, Any] = {"token": new}

    async def rotate() -> None:
        await asyncio.sleep(0.6)
        write(token_dir, "127.0.0.1", new)

    async with token_ws_server(state) as (port, seen):
        rotation = asyncio.ensure_future(rotate())
        conn = await upstream.ws_connect(upstream.Endpoint("127.0.0.1", port, 1), "k")
        await rotation
        assert await conn.recv() == "hello"
        await conn.close()
    assert seen[-1]["authorization"] == f"token {new}"
    assert set(seen[-1]) == WS_HEADERS | {"authorization"}
    assert len(seen) >= 2


async def test_ws_upgrade_without_file_has_the_approved_headers(token_dir: Path) -> None:
    upstream = load("reader.kernels.upstream")
    async with token_ws_server({"token": None}) as (port, seen):
        conn = await upstream.ws_connect(upstream.Endpoint("127.0.0.1", port, 1), "k")
        await conn.close()
    assert set(seen[0]) == WS_HEADERS


async def test_ws_rejection_never_lifted_fails_as_upstream_error(
    token_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upstream = load("reader.kernels.upstream")
    monkeypatch.setattr(upstream, "HTTP_TIMEOUT_S", 1.0)
    write(token_dir, "127.0.0.1", token())
    async with token_ws_server({"token": token()}) as (port, seen):
        with pytest.raises(upstream.UpstreamError):
            await upstream.ws_connect(upstream.Endpoint("127.0.0.1", port, 1), "k")
    assert len(seen) >= 3


# FR-KERNEL-5 and VEC-KERNEL-2: the reset under B


def _service(port: int) -> Any:
    service = load("reader.kernels.service")
    upstream = load("reader.kernels.upstream")
    return service.KernelService(lambda handle: upstream.Endpoint("127.0.0.1", port, port))


def _token_case(case_id: str) -> dict[str, Any]:
    cases = fixture("reset.yaml")["token_resets"]
    return next(c for c in cases if c["id"] == case_id)


async def test_reset_token_rotation(token_dir: Path) -> None:
    """VEC-KERNEL-2 `reset-token-rotation`: the new kernel holds a token the caller has not received yet (401s
    keep polling); the reset completes when the driver writes the caller's file."""
    case = _token_case("reset-token-rotation")
    old, new = token(), token()
    write(token_dir, "127.0.0.1", old)
    kernel = Kernel(token=old)
    first = kernel.nonce

    def exited() -> None:   # the driver deleted the VM and started a fresh one with the new token
        kernel.token, kernel.nonce = new, secrets.token_hex(16)

    kernel.on_exit = exited

    async def deliver() -> None:
        while kernel.token != new:  # noqa: ASYNC110 - polls a plain attribute the server flips
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.25 * case["polls_refused"])
        write(token_dir, "127.0.0.1", new)

    async with control_server(kernel) as port:
        svc = _service(port)
        svc.user("ivan").started = True
        delivery = asyncio.ensure_future(deliver())
        await svc.reset("ivan")
        await delivery
    assert svc.user("ivan").nonce == kernel.nonce != first
    assert svc.user("ivan").usable is True
    refused = [s for s in kernel.seen if s["headers"].get("authorization") == f"token {old}"
               and s["path"] == "/control/state"]
    assert len(refused) >= case["polls_refused"] - 1   # the stale token met 401s that kept the reset polling


@pytest.mark.parametrize("file_changes", [True, False], ids=["file-changes", "never"])
async def test_reset_forged_nonce(
    token_dir: Path, monkeypatch: pytest.MonkeyPatch, file_changes: bool
) -> None:
    """VEC-KERNEL-2 `reset-forged-nonce`: a new nonce with `gateway: up` answered under the exit's token keeps
    polling; the reset succeeds only after the caller's file changes, else fails at the deadline."""
    case = _token_case("reset-forged-nonce")
    service = load("reader.kernels.service")
    monkeypatch.setattr(service, "RESET_DEADLINE_S", 2.0)   # the 30 s deadline, shortened for the test
    old, new = token(), token()
    write(token_dir, "127.0.0.1", old)
    kernel = Kernel(token=old)

    def forged() -> None:   # a subverted PID 1: answers 202, then a fresh nonce under the same token
        kernel.nonce = secrets.token_hex(16)

    kernel.on_exit = forged

    async def real_reset() -> None:
        await asyncio.sleep(1.0)
        kernel.token, kernel.nonce = new, secrets.token_hex(16)
        write(token_dir, "127.0.0.1", new)

    async with control_server(kernel) as port:
        svc = _service(port)
        svc.user("ivan").started = True
        if file_changes:
            later = asyncio.ensure_future(real_reset())
            await svc.reset("ivan")
            await later
            assert svc.user("ivan").nonce == kernel.nonce
            assert case["expect"]["with_file_change"] == "ok"
        else:
            with pytest.raises(service.ServiceError) as caught:
                await svc.reset("ivan")
            assert (caught.value.status, caught.value.code) == (503, "kernel_unavailable")
            assert svc.user("ivan").usable is False
            assert case["expect"]["without"] == "kernel_unavailable"
    forged_answers = [s for s in kernel.seen if s["path"] == "/control/state"
                      and s["headers"].get("authorization") == f"token {old}"]
    assert len(forged_answers) >= 2   # the forged `up` answers were seen and did not complete the reset


async def test_reset_without_token_file_is_as_approved(token_dir: Path) -> None:
    kernel = Kernel(token=None)
    kernel.on_exit = lambda: setattr(kernel, "nonce", secrets.token_hex(16))
    async with control_server(kernel) as port:
        svc = _service(port)
        svc.user("ivan").started = True
        await svc.reset("ivan")
    assert svc.user("ivan").nonce == kernel.nonce


def test_vector_lists_both_token_cases() -> None:
    ids = {c["id"] for c in fixture("reset.yaml")["token_resets"]}
    assert ids == {"reset-token-rotation", "reset-forged-nonce"}


# INV-KERNEL-6: the token never reaches a log, an exception text or a span


async def test_token_absent_from_logs_exceptions_and_spans(
    token_dir: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    upstream = load("reader.kernels.upstream")
    monkeypatch.setattr(upstream, "HTTP_TIMEOUT_S", 0.8)
    canary = "CANARY" + "x" * 37
    assert len(canary) == 43
    write(token_dir, "127.0.0.1", canary)
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracer = provider.get_tracer("test")
    texts: list[str] = []
    caplog.set_level(logging.DEBUG)
    kernel = Kernel(token=token())   # every attempt is refused: retries, then a failure
    async with control_server(kernel) as port:
        with tracer.start_as_current_span("call") as span:
            try:
                await upstream.http("GET", "127.0.0.1", port, "/control/state")
            except upstream.UpstreamError as error:
                span.record_exception(error)
                texts += [str(error), repr(error), "".join(traceback.format_exception(error))]
            try:
                await upstream.ws_connect(upstream.Endpoint("127.0.0.1", port, port), "k")
            except upstream.UpstreamError as error:
                span.record_exception(error)
                texts += [str(error), repr(error), "".join(traceback.format_exception(error))]
    assert any(s["headers"].get("authorization") == f"token {canary}" for s in kernel.seen)
    assert len(texts) == 6
    surfaces = [*texts, caplog.text]
    for finished in exporter.get_finished_spans():
        surfaces.append(json.dumps(dict(finished.attributes or {}), default=str))
        surfaces += [json.dumps(dict(e.attributes or {}), default=str) for e in finished.events]
    assert all(canary not in s for s in surfaces)
    reply = upstream.Reply(200, b"", upstream.token_id(canary))
    assert canary not in repr(reply)
