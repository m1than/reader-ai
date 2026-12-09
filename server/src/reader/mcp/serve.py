"""SRV-MCP FR-MCP-6 and -7: the mcp role's two transports, called by `reader-server --role mcp` (SRV-AUTH)."""

from __future__ import annotations

import asyncio
import fcntl
import os
import stat
import uuid
from typing import Final, cast

import anyio
from sqlalchemy.ext.asyncio import AsyncEngine

from reader.auth.policy import Settings
from reader.mcp import http, server, tokens
from reader.mcp.tokens import Principal

TOKEN_ENV = "READER_MCP_TOKEN"  # noqa: S105 - the name of the environment variable, not a secret


STDIN_LINE_LIMIT: Final = 1 << 20


def take_digest() -> str | None:
    """FR-MCP-7: read READER_MCP_TOKEN and remove it from `os.environ` at once. Returns the digest of
    a token of the right shape, or None (the caller exits 1); the raw token is a local of this call."""
    token = os.environ.pop(TOKEN_ENV, None)
    if token is None or not tokens.shape_ok(token):
        return None
    return tokens.digest(token)


async def start_stdio(engine: AsyncEngine, token_digest: str | None) -> uuid.UUID | None:
    """FR-MCP-7: verify the digest taken at startup; the token's id, or None when unknown or absent."""
    if token_digest is None:
        return None
    async with engine.connect() as conn:
        who = await tokens.verify_digest(conn, token_digest)
    return None if who is None else who.token_id


class _StdinLines:
    """The lines of stdin, read by the event loop, so that cancelling the session interrupts the read."""

    def __init__(self, reader: asyncio.StreamReader) -> None:
        self._reader = reader

    def __aiter__(self) -> _StdinLines:
        return self

    async def __anext__(self) -> str:
        line = await self._reader.readline()
        if not line:
            raise StopAsyncIteration
        return line.decode("utf-8", errors="replace")


def stdin_is_pipe() -> bool:
    """FR-MCP-7: whether fd 0 is a pipe or a socket (the stdio transport needs one)."""
    mode = os.fstat(0).st_mode
    return stat.S_ISFIFO(mode) or stat.S_ISSOCK(mode)


async def _stdin_lines() -> tuple[_StdinLines, asyncio.ReadTransport]:
    """A dup of fd 0 read through the loop; the transport owns the dup and closes it when closed."""
    loop = asyncio.get_running_loop()
    reader = asyncio.StreamReader(limit=STDIN_LINE_LIMIT)
    pipe = os.fdopen(os.dup(0), "rb", buffering=0)
    transport, _ = await loop.connect_read_pipe(lambda: asyncio.StreamReaderProtocol(reader), pipe)
    return _StdinLines(reader), transport


async def run_stdio(engine: AsyncEngine, token_id: uuid.UUID, stop: asyncio.Event) -> None:
    """Serve the stdio session until stdin closes or `stop` is set (SIGTERM or SIGINT); then return."""
    from mcp.server.stdio import stdio_server

    async def principal() -> Principal | None:
        async with engine.connect() as conn:
            return await tokens.recheck(conn, token_id)

    built = server.build(engine, principal=principal)
    # The SDK diverts fd 0 only when it claims stdin itself; passing `stdin` explicitly skips that claim.
    flags = fcntl.fcntl(0, fcntl.F_GETFL)
    fcntl.fcntl(0, fcntl.F_SETFL, flags | os.O_NONBLOCK)
    try:
        lines, transport = await _stdin_lines()
        stdin = cast("anyio.AsyncFile[str]", lines)

        async def serve() -> None:
            async with stdio_server(stdin=stdin) as (read, write):
                await built.run(read, write, built.create_initialization_options())

        serving = asyncio.create_task(serve())
        stopped = asyncio.create_task(stop.wait())
        try:
            done, _ = await asyncio.wait((serving, stopped), return_when=asyncio.FIRST_COMPLETED)
            if serving in done:
                await serving
        finally:
            stopped.cancel()
            serving.cancel()
            await asyncio.gather(stopped, serving, return_exceptions=True)
            transport.close()
    finally:
        fcntl.fcntl(0, fcntl.F_SETFL, flags)


async def run_http(
    engine: AsyncEngine, settings: Settings, host: str, port: int, stop: asyncio.Event
) -> None:
    import uvicorn

    app = http.app(engine, settings)
    config = uvicorn.Config(app, host=host, port=port, log_config=None, access_log=False, lifespan="on")
    web = uvicorn.Server(config)
    serving = asyncio.create_task(web.serve())
    stopped = asyncio.create_task(stop.wait())
    try:
        done, _ = await asyncio.wait((serving, stopped), return_when=asyncio.FIRST_COMPLETED)
        if stopped in done:
            web.should_exit = True
        await serving
    finally:
        stopped.cancel()
        if not serving.done():
            web.should_exit = True
        await asyncio.gather(stopped, serving, return_exceptions=True)
