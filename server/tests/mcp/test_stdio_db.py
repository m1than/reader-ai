"""SRV-MCP FR-MCP-7: `reader-server --role mcp --stdio` with READER_MCP_TOKEN, over pipes; a revoked
token stops the next call; bad tokens and argument errors; a stop signal ends an idle process. [db]

@trace FR-MCP-7 INV-MCP-3
"""

from __future__ import annotations

import inspect
import json
import os
import select
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from mcp_support import need, token, world

from kb.conftest import Pg

pytestmark = pytest.mark.anyio
# The 2026-07-28 per-request envelope in params._meta (the SDK's modern era; its keys are the SDK's constants)
ENVELOPE = {
    "_meta": {
        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientCapabilities": {},
        "io.modelcontextprotocol/clientInfo": {"name": "reader-tests", "version": "0"},
    }
}


def _env(pg: Pg, tmp: Path, secret: str | None) -> dict[str, str]:
    """SRV-AUTH's documented test hooks (tests/auth/auth_helpers.py cli_env), with the world's reader.yaml."""
    secrets = tmp / "secrets"
    secrets.mkdir(exist_ok=True)
    (secrets / "db-password").write_text(pg.password, encoding="utf-8")
    run = tmp / "run"
    run.mkdir(exist_ok=True)
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(run),
        "READER_CONFIG": str(tmp / "reader.yaml"),
        "READER_SECRETS_ROOT": str(secrets),
        "READER_RUN_DIR": str(run),
        "READER_DB_HOST": pg.host,
        "READER_DB_PORT": str(pg.port),
        "READER_DB_USER": pg.user,
        "READER_DB_NAME": pg.database,
    }
    if secret is not None:
        env["READER_MCP_TOKEN"] = secret
    return env


def _send(proc: Any, message: dict[str, Any]) -> dict[str, Any]:
    proc.stdin.write((json.dumps(message) + "\n").encode())
    proc.stdin.flush()
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        ready, _, _ = select.select([proc.stdout], [], [], 1)
        if ready:
            line = proc.stdout.readline()
            if line.strip():
                return dict(json.loads(line))
    raise AssertionError("no answer on stdout")


def _spawn(env: dict[str, str], *args: str) -> Any:
    return subprocess.Popen(
        [sys.executable, "-m", "reader.serve", "--role", "mcp", *args],
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


async def test_stdio_round_trip_and_revocation(pg: Pg, tmp_path: Path) -> None:
    w = await world(pg, tmp_path)
    secret, row = await token(w, "ivan", ["kb:read"])
    proc = _spawn(_env(pg, tmp_path, secret), "--stdio")
    try:
        disc = _send(proc, {"jsonrpc": "2.0", "id": 0, "method": "server/discover", "params": dict(ENVELOPE)})
        assert "result" in disc or "error" in disc
        listed = _send(proc, {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": dict(ENVELOPE)})
        names = [t["name"] for t in listed["result"]["tools"]]
        assert names == ["brain_map", "find", "open", "propose"]
        call = {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "brain_map", "arguments": {}, **ENVELOPE},
        }
        ok = _send(proc, call)
        assert not ok["result"].get("isError")
        tokens = need("reader.mcp.tokens")
        async with w.engine.begin() as conn:
            await tokens.revoke(conn, w.users["ivan"], row.id)
        refused = _send(proc, {**call, "id": 3})
        assert refused["result"]["isError"]
        assert json.loads(refused["result"]["content"][0]["text"]) == {
            "error": "token_invalid"
        }
    finally:
        proc.kill()
        proc.wait()
    await w.engine.dispose()


@pytest.mark.parametrize("secret", [None, "rpat_" + "A" * 43, "not-a-token"])
async def test_stdio_bad_token(pg: Pg, tmp_path: Path, secret: str | None) -> None:
    w = await world(pg, tmp_path)
    proc = _spawn(_env(pg, tmp_path, secret), "--stdio")
    out, err = proc.communicate(timeout=120)
    assert proc.returncode == 1
    assert out == b""
    assert err.decode().strip().splitlines()[-1] == "reader-server: token_invalid"
    await w.engine.dispose()


async def test_stop_signal_ends_an_idle_stdio_process(pg: Pg, tmp_path: Path) -> None:
    """FR-MCP-7: SIGTERM ends the session even while stdin stays open and nothing is sent."""
    w = await world(pg, tmp_path)
    secret, _ = await token(w, "ivan", ["kb:read"])
    proc = _spawn(_env(pg, tmp_path, secret), "--stdio")
    try:
        _send(proc, {"jsonrpc": "2.0", "id": 0, "method": "server/discover", "params": dict(ENVELOPE)})
        proc.send_signal(signal.SIGTERM)
        assert proc.wait(timeout=60) == 0
    finally:
        proc.kill()
        proc.wait()
    await w.engine.dispose()


async def test_the_token_leaves_the_environment(
    pg: Pg, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """FR-MCP-7: READER_MCP_TOKEN is removed from os.environ at startup, whether the token is valid,
    well-formed but unknown, or malformed; only a valid one yields its token id."""
    w = await world(pg, tmp_path)
    secret, row = await token(w, "ivan", ["kb:read"])
    serve = need("reader.mcp.serve")
    for raw, expected in ((secret, row.id), ("rpat_" + "A" * 43, None), ("not-a-token", None)):
        monkeypatch.setenv("READER_MCP_TOKEN", raw)
        digest = serve.take_digest()
        assert "READER_MCP_TOKEN" not in os.environ
        assert await serve.start_stdio(w.engine, digest) == expected
    await w.engine.dispose()


def test_run_stdio_takes_no_raw_token() -> None:
    """FR-MCP-7: the stdio session is handed the token's id and the stop event, never the token."""
    params = list(inspect.signature(need("reader.mcp.serve").run_stdio).parameters)
    assert params == ["engine", "token_id", "stop"]


def test_stdio_argument_errors(tmp_path: Path) -> None:
    env = dict(os.environ)
    for args in (("--stdio", "--bind", "127.0.0.1:9"),):
        r = subprocess.run(
            [sys.executable, "-m", "reader.serve", "--role", "mcp", *args],
            env=env,
            capture_output=True,
            timeout=60,
            check=False,
        )
        assert r.returncode == 2
    r = subprocess.run(
        [sys.executable, "-m", "reader.serve", "--role", "worker", "--stdio"],
        env=env,
        capture_output=True,
        timeout=60,
        check=False,
    )
    assert r.returncode == 2
