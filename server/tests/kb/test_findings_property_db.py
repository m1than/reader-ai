"""SRV-KB INV-KB-7 and INV-KB-9 as properties over random creations, decisions and sector additions.
[db]

Each example runs for a fresh user in one migrated database (bounded examples, derandomized).

@trace INV-KB-7 INV-KB-9
"""

from __future__ import annotations

import asyncio
import secrets
import uuid
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from sqlalchemy import text

from .conftest import Pg, need
from .kbworld import SHA_A, add_material, kb, model, rows
from .test_routes_db import make_world

PATHS = ["t", "t/a", "t/a/x", "t/b", "u", "u/c"]
step = st.one_of(
    st.tuples(
        st.just("create"),
        st.sampled_from(["learner", "mcp", "pipeline", "tutor"]),
        st.lists(st.sampled_from(PATHS), min_size=1, max_size=2, unique=True),
    ),
    st.tuples(st.just("decide"), st.integers(0, 20), st.booleans()),
    st.tuples(st.just("sector"), st.sampled_from(["t", "u"]), st.just([])),
)


async def _user(engine: Any) -> uuid.UUID:
    async with engine.begin() as conn:
        uid: uuid.UUID = (
            await conn.execute(
                text(
                    "INSERT INTO users (handle, role, webauthn_user_id, display_name,"
                    " consent_evaluation, handle_skeleton)"
                    " VALUES (:h, 'learner', :w, :h, false, :h) RETURNING id"
                ),
                {"h": "u" + secrets.token_hex(6), "w": secrets.token_bytes(64)},
            )
        ).scalar_one()
    return uid


async def _example(engine: Any, plan: list[tuple[Any, ...]]) -> None:
    store = need("reader.kb.store")
    owner = await _user(engine)
    spans = await add_material(engine, owner, secrets.token_hex(32), [(1, "Span one."), (2, "Span two.")])
    made: list[uuid.UUID] = []
    for op, a, b in plan:
        try:
            async with engine.begin() as conn:
                if op == "sector":
                    await kb().add_sectors(conn, owner, [(a, a.upper())], origin="user")
                elif op == "create":
                    made.append(
                        await kb().create_finding(
                            conn,
                            owner,
                            model().NewFinding(
                                kind="conclusion",
                                body="b",
                                origin=a,
                                citations=[spans[0][0]],
                                sectors=list(b),
                            ),
                        )
                    )
                elif made:
                    await kb().decide_finding(conn, owner, made[a % len(made)], accept=b)
        except store.KbError:
            pass
    status = dict(await rows(engine, "SELECT id, status FROM kb_findings WHERE owner_id = :o", o=owner))
    reviewed = {i for i, s in status.items() if s == "reviewed"}
    async with engine.connect() as conn:
        listed: set[uuid.UUID] = set()
        for top in await kb().sectors(conn, owner):
            listed |= {r.id for r in (await kb().sector(conn, owner, top.id)).findings}
            assert top.findings == len({r.id for r in (await kb().sector(conn, owner, top.id)).findings})
        assert listed <= reviewed  # INV-KB-7: nothing unreviewed is listed
    stored = dict(await rows(engine, "SELECT id, origin FROM kb_sectors WHERE owner_id = :o", o=owner))
    for sid in stored:  # INV-KB-9: a tree, depth <= 3, parents present
        assert sid.count("/") <= 2
        assert model().parent(sid) is None or model().parent(sid) in stored
    named = [
        s
        for i, in_ in await rows(
            engine, "SELECT id, sectors FROM kb_findings WHERE owner_id = :o AND status = 'reviewed'", o=owner
        )
        for s in in_
    ]
    assert all(s in stored for s in named)  # every sector of a reviewed finding is stored
    for sid, origin in stored.items():  # INV-KB-7: no finding-origin sector without a reviewed finding below
        if origin == "finding":
            assert any(s == sid or s.startswith(sid + "/") for s in named)


@pytest.mark.parametrize("unused", [0])
def test_properties(pg: Pg, tmp_path: Path, unused: int) -> None:
    async def setup() -> Any:
        w = await make_world(pg, tmp_path)
        await w.engine.dispose()  # each example runs in its own event loop with fresh connections
        return w

    w = asyncio.run(setup())

    async def one(plan: list[tuple[Any, ...]]) -> None:
        try:
            await _example(w.engine, plan)
        finally:
            await w.engine.dispose()

    @settings(
        max_examples=25,
        deadline=None,
        derandomize=True,
        database=None,
        suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
    )
    @given(plan=st.lists(step, min_size=1, max_size=12))
    def run(plan: list[tuple[Any, ...]]) -> None:
        asyncio.run(one(plan))

    run()
    assert SHA_A
