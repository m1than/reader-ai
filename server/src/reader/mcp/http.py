"""SRV-MCP FR-MCP-6: the Streamable HTTP app at /mcp with the SDK's bearer middleware over FR-MCP-2.

A request without a valid token is answered 401 before any MCP processing; scopes are checked per call by the
server (FR-MCP-4). The verifier keeps no token string: `AccessToken.token` is empty.
"""

from __future__ import annotations

import uuid
from typing import Final
from urllib.parse import urlsplit

from pydantic import AnyHttpUrl
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.applications import Starlette

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.transport_security import TransportSecuritySettings
from reader.auth.policy import Settings
from reader.mcp import server as mcp_server
from reader.mcp import tokens
from reader.mcp.tokens import Principal

BODY_BYTES: Final = 65536


class Verifier:
    """FR-MCP-2 per request; the SDK's TokenVerifier protocol."""

    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    async def verify_token(self, token: str) -> AccessToken | None:
        async with self.engine.connect() as conn:
            who = await tokens.verify(conn, token)
        if who is None:
            return None
        return AccessToken(
            token="",
            client_id=str(who.token_id),
            scopes=list(who.scopes),
            subject=str(who.owner_id),
            claims={"role": who.role},
        )


async def http_principal() -> Principal | None:
    access = get_access_token()
    if access is None or access.subject is None:
        return None
    role = str((access.claims or {}).get("role", ""))
    return Principal(uuid.UUID(access.client_id), uuid.UUID(access.subject), role, tuple(access.scopes))


def app(engine: AsyncEngine, settings: Settings, *, policy: mcp_server.PolicyFn | None = None) -> Starlette:
    origin = settings.origin.rstrip("/")
    host = urlsplit(origin).netloc
    hostname = urlsplit(origin).hostname or host
    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=sorted({host, hostname, f"{hostname}:*"}),
        allowed_origins=[origin],
    )
    built = mcp_server.build(engine, principal=http_principal, policy=policy)
    result: Starlette = built.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        max_request_body_size=BODY_BYTES,
        transport_security=security,
        auth=AuthSettings(issuer_url=AnyHttpUrl(origin), resource_server_url=None, required_scopes=[]),
        token_verifier=Verifier(engine),
    )
    return result
