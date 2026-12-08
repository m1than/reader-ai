"""Helpers for the SRV-MCP tests (not a test module): `need`, a world with knowledge-base data for two users,
tokens, and an in-process MCP client.

@trace FR-MCP-4
"""

from __future__ import annotations

import importlib
import json
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from kb.conftest import Pg
from kb.kbworld import SHA_A, SHA_B, add_material, new, sectors
from kb.test_routes_db import make_world

LONG = ("Персональный текст книги, который нельзя отдавать агентам целиком: " * 8).strip()
PERSONAL = [(1, LONG + " хеш"), (2, "Короткий заголовок раздела"), (3, LONG + " подпись")]
SHAREABLE = [(1, "Open text about hash functions and digests."), (2, "Open text about Schnorr signatures.")]


def need(name: str) -> ModuleType:
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as missing:
        if missing.name and (name == missing.name or name.startswith(missing.name + ".")):
            pytest.fail(f"{name} is not implemented yet (SRV-MCP Red)")
        raise


@dataclass
class World:
    engine: Any
    settings: Any
    users: dict[str, uuid.UUID]
    lessons: dict[str, uuid.UUID]
    personal: list[tuple[str, str]]
    shareable: list[tuple[str, str]]
    findings: dict[str, uuid.UUID]


async def world(pg: Pg, tmp: Path) -> World:
    w = await make_world(pg, tmp)
    ivan, anna = w.users["ivan"], w.users["anna"]
    personal = await add_material(w.engine, ivan, SHA_A, PERSONAL, outline=[(1, "Часть", 1), (2, "Глава", 2)])
    shareable = await add_material(
        w.engine, ivan, SHA_B, SHAREABLE, outline=[(1, "Open part", 1)], license_="shareable"
    )
    await sectors(w.engine, ivan, ("crypto", "Crypto"))
    found = {
        "hash": await new(
            w.engine,
            ivan,
            body="Hash functions are one-way.",
            citations=[personal[0][0]],
            sectors=["crypto/hash"],
            lesson_id=w.lessons["ivan"],
        ),
        "sig": await new(
            w.engine,
            ivan,
            body="Schnorr signatures aggregate.",
            citations=[shareable[1][0]],
            sectors=["crypto/sig"],
        ),
    }
    other = await add_material(w.engine, anna, "c" * 64, SHAREABLE, license_="shareable")
    await sectors(w.engine, anna, ("secret", "Secret"))
    found["anna"] = await new(
        w.engine, anna, body="Anna hash note.", citations=[other[0][0]], sectors=["secret"]
    )
    return World(w.engine, w.settings, w.users, w.lessons, personal, shareable, found)


async def token(w: World, handle: str, scopes: list[str]) -> tuple[str, Any]:
    tokens = need("reader.mcp.tokens")
    async with w.engine.begin() as conn:
        row, secret = await tokens.issue(conn, w.users[handle], "test", scopes)
    return secret, row


async def principal(w: World, handle: str, scopes: list[str]) -> Any:
    tokens = need("reader.mcp.tokens")
    secret, _ = await token(w, handle, scopes)
    async with w.engine.connect() as conn:
        return await tokens.verify(conn, secret)


def shipped_policy() -> tuple[Any, str]:
    """The shipped retrieval policy and its version with no judge slots (no reader.yaml in the test
    process)."""
    from reader.search import policy as policy_mod

    loaded = policy_mod.load()
    return loaded, policy_mod.policy_version(loaded, slots={})


@asynccontextmanager
async def client(w: World, who: Any) -> AsyncIterator[Any]:
    """An in-process MCP client (protocol 2026-07-28) for a fixed principal (or None)."""
    from mcp import Client

    server = need("reader.mcp.server")

    async def current() -> Any:
        return who

    async with Client(
        server.build(w.engine, principal=current, policy=shipped_policy), mode="2026-07-28"
    ) as c:
        yield c


def payload(result: Any) -> Any:
    """A tool result's JSON: the structured content, checked against the text item."""
    text = result.content[0].text
    data = json.loads(text)
    if result.structured_content is not None:
        assert result.structured_content == data
    return data
