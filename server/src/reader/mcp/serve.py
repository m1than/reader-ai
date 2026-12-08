"""SRV-MCP FR-MCP-6 and -7: the mcp role's two transports, called by `reader-server --role mcp` (SRV-AUTH)."""

from __future__ import annotations

import asyncio
import os
import sys
import uuid

from sqlalchemy.ext.asyncio import AsyncEngine

from reader.auth.policy import Settings
from reader.mcp import http, server, tokens
from reader.mcp.tokens import Principal

TOKEN_ENV = "READER_MCP_TOKEN"  # noqa: S105 - the name of the environment variable, not a secret


def token_present() -> bool:
    """FR-MCP-7: whether READER_MCP_TOKEN is set; the value itself is not read here."""
    return TOKEN_ENV in os.environ


def take_token() -> str | None:
    """FR-MCP-7: the token from the environment, removed from `os.environ` at once."""
    return os.environ.pop(TOKEN_ENV, None)


async def start_stdio(engine: AsyncEngine) -> uuid.UUID | None:
    """FR-MCP-7: take the token, verify it and return only the token's id, or None when it is invalid
    (the caller exits 1). The raw token is a local of this call and is gone when it returns."""
    token = take_token()
    if token is None:
        return None
    async with engine.connect() as conn:
        who = await tokens.verify(conn, token)
    return None if who is None else who.token_id


async def run_stdio(engine: AsyncEngine, token_id: uuid.UUID, stop: asyncio.Event) -> None:
    """Serve the stdio session until it ends or `stop` is set (SIGTERM or SIGINT)."""
    from mcp.server.stdio import stdio_server

    async def principal() -> Principal | None:
        async with engine.connect() as conn:
            return await tokens.recheck(conn, token_id)

    built = server.build(engine, principal=principal)
    async with stdio_server() as (read, write):
        session = asyncio.create_task(built.run(read, write, built.create_initialization_options()))
        stopped = asyncio.create_task(stop.wait())
        try:
            done, _ = await asyncio.wait((session, stopped), return_when=asyncio.FIRST_COMPLETED)
            if session in done:
                await session
            else:
                # The SDK's stdin reader blocks in read() on a thread that cancellation cannot interrupt, so
                # leaving `stdio_server` would wait for the next input line. A stop ends the process here.
                sys.stdout.flush()
                sys.stderr.flush()
                os._exit(0)
        finally:
            stopped.cancel()
            session.cancel()
            await asyncio.gather(stopped, session, return_exceptions=True)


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
