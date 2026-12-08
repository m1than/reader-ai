"""SRV-KB revision 2 store: sectors, findings, review, links, derived state, reads, the book turned
around, the migration and its triggers, owner isolation. [db]

@trace FR-KB-13 FR-KB-14 FR-KB-15 FR-KB-16 FR-KB-17 FR-KB-18 FR-KB-19 FR-KB-21 INV-KB-6 INV-KB-8 INV-KB-9
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import anyio
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from .conftest import Pg, need
from .kbworld import SHA_A, SHA_B, add_material, deactivate, kb, model, new, reactivate, rows, sectors
from .test_routes_db import make_world

pytestmark = pytest.mark.anyio
SPANS = [
    (1, "Hash functions map data to digests."),
    (2, "Signatures prove key ownership."),
    (3, "Merkle trees commit to many leaves."),
    (4, "Scripts lock outputs."),
]


async def _refused(engine: Any, code: str, coro: Any) -> None:
    store = need("reader.kb.store")
    with pytest.raises(store.KbError) as caught:
        async with engine.begin() as conn:
            await coro(conn)
    assert caught.value.code == code


async def _count(engine: Any, table: str) -> int:
    got = await rows(engine, "SELECT count(*) FROM " + table)
    return int(got[0][0])


async def test_sectors_add_refuse_and_race(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    ivan = w.users["ivan"]
    async with w.engine.begin() as conn:
        n = await kb().add_sectors(
            conn, ivan, [("crypto/hash", "Hash"), ("crypto", "Crypto")], origin="taxonomy"
        )
    assert n == 2
    await sectors(w.engine, ivan, ("crypto", "Other title"))  # no-op: keeps title and origin
    got = await rows(w.engine, "SELECT id, title, origin, parent FROM kb_sectors ORDER BY id")
    assert got == [("crypto", "Crypto", "taxonomy", None), ("crypto/hash", "Hash", "taxonomy", "crypto")]
    for items, origin, code in [
        ([("Bad", "t")], "user", "sector_invalid"),
        ([("x", " ")], "user", "sector_invalid"),
        ([("x", "t" * 201)], "user", "sector_invalid"),
        ([("x", "a\x00")], "user", "sector_invalid"),
        ([("x", "t"), ("x", "t")], "user", "sector_invalid"),
        ([("x", "t")], "finding", "sector_invalid"),
        ([("x/y", "t")], "user", "sector_not_found"),
        ([("x", "t"), ("q/r", "t")], "user", "sector_not_found"),
    ]:
        await _refused(w.engine, code, lambda c, i=items, o=origin: kb().add_sectors(c, ivan, i, origin=o))
    assert await _count(w.engine, "kb_sectors") == 2

    async def add() -> None:
        await sectors(w.engine, ivan, ("race", "Race"), ("race/one", "One"))

    async with anyio.create_task_group() as tg:
        for _ in range(20):
            tg.start_soon(add)
    assert await _count(w.engine, "kb_sectors") == 4
    await w.engine.dispose()


async def test_create_finding_rules(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    ivan, anna = w.users["ivan"], w.users["anna"]
    spans = await add_material(w.engine, ivan, SHA_A, SPANS)
    other = await add_material(w.engine, anna, SHA_B, SPANS)
    await sectors(w.engine, ivan, ("crypto", "Crypto"))
    await sectors(w.engine, anna, ("crypto", "Crypto"))
    loc = [s[0] for s in spans]
    store = need("reader.kb.store")
    async with w.engine.begin() as conn:  # a registry with con:a merged into con:b
        b1 = await store.propose(
            conn,
            ivan,
            lesson_id=None,
            concepts=[("con:a", "A"), ("con:b", "B")],
            aliases=[("term-a", "con:a")],
            edges=[],
        )
        await store.decide(conn, ivan, b1, approve=True)
    reviewed = await new(
        w.engine,
        ivan,
        body="  A claim.  ",
        citations=[loc[0], loc[1]],
        sectors=["crypto/hash/sha"],
        concepts=["term-a", "con:b", "con:a"],
    )
    got = await rows(
        w.engine,
        "SELECT body, status, cite_spn, cite_sha, sectors, concepts, decided_at = created_at"
        " FROM kb_findings WHERE id = :i",
        i=reviewed,
    )
    assert got == [
        (
            "A claim.",
            "reviewed",
            [loc[0], loc[1]],
            [spans[0][1], spans[1][1]],
            ["crypto/hash/sha"],
            ["con:a", "con:b"],
            True,
        )
    ]
    assert {r[0] for r in await rows(w.engine, "SELECT id FROM kb_sectors WHERE owner_id = :o", o=ivan)} == {
        "crypto",
        "crypto/hash",
        "crypto/hash/sha",
    }
    assert (await rows(w.engine, "SELECT origin, title FROM kb_sectors WHERE id = 'crypto/hash'"))[0] == (
        "finding",
        "hash",
    )
    proposed = await new(w.engine, ivan, origin="mcp", citations=[loc[2]], sectors=["crypto/merkle"])
    assert (await rows(w.engine, "SELECT status FROM kb_findings WHERE id = :i", i=proposed))[0][
        0
    ] == "proposed"
    assert not await rows(w.engine, "SELECT 1 FROM kb_sectors WHERE id = 'crypto/merkle'")
    before = await _count(w.engine, "kb_findings")
    base: dict[str, Any] = {
        "kind": "conclusion",
        "body": "x",
        "origin": "learner",
        "citations": [loc[0]],
        "sectors": ["crypto"],
    }
    for over, code in [
        ({"kind": "x"}, "finding_invalid"),
        ({"citations": ["not-a-locator"]}, "finding_invalid"),
        ({"citations": [loc[0].replace(":p1:", ":p9:")]}, "finding_invalid"),
        ({"citations": [other[0][0]]}, "finding_invalid"),  # another owner's span
        ({"citations": [SHA_A + ":1"]}, "finding_invalid"),  # a legacy id
        ({"concepts": ["con:unknown"]}, "finding_invalid"),
        ({"verified": True}, "finding_invalid"),
        ({"lesson_id": w.lessons["anna"]}, "finding_invalid"),
        ({"lesson_id": uuid.uuid4()}, "finding_invalid"),
        ({"sectors": ["nowhere/deeper"]}, "sector_not_found"),
    ]:
        args = {**base, **over}
        await _refused(
            w.engine, code, lambda c, a=args: kb().create_finding(c, ivan, model().NewFinding(**a))
        )
    assert await _count(w.engine, "kb_findings") == before
    ok = await new(
        w.engine,
        ivan,
        origin="pipeline",
        verified=True,
        credibility=2,
        citations=[loc[3]],
        lesson_id=w.lessons["ivan"],
        cell_id="c1",
    )
    assert (await rows(w.engine, "SELECT status, verified FROM kb_findings WHERE id = :i", i=ok))[0] == (
        "proposed",
        True,
    )

    async def one(i: int) -> None:
        await new(w.engine, ivan, citations=[loc[i % 4]], sectors=["crypto/new/leaf"], body=f"race {i}")

    async with anyio.create_task_group() as tg:
        for i in range(50):
            tg.start_soon(one, i)
    assert await _count(w.engine, "kb_findings") == before + 51
    await w.engine.dispose()


async def test_review_queue_and_race(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    ivan, anna = w.users["ivan"], w.users["anna"]
    loc = [s[0] for s in await add_material(w.engine, ivan, SHA_A, SPANS)]
    await sectors(w.engine, ivan, ("crypto", "Crypto"))
    a = await new(w.engine, ivan, origin="mcp", citations=[loc[0]], sectors=["crypto/a"], body="first")
    b = await new(w.engine, ivan, origin="mcp", citations=[loc[1]], sectors=["crypto/b"], body="second")
    async with w.engine.connect() as conn:
        q = await kb().queue(conn, ivan)
    assert [r.id for r in q.proposed] == [a, b]
    assert q.proposed_total == 2
    assert q.orphaned == []
    row = q.proposed[0]
    assert (row.kind, row.body, row.origin, row.author, row.status, row.state, row.sectors) == (
        "conclusion",
        "first",
        "mcp",
        "agent",
        "proposed",
        "proposed",
        ("crypto/a",),
    )
    async with w.engine.begin() as conn:
        assert await kb().decide_finding(conn, ivan, a, accept=True) == "reviewed"
    assert await rows(w.engine, "SELECT origin FROM kb_sectors WHERE id = 'crypto/a'") == [("finding",)]
    await _refused(w.engine, "finding_decided", lambda c: kb().decide_finding(c, ivan, a, accept=False))
    await _refused(w.engine, "finding_not_found", lambda c: kb().decide_finding(c, anna, b, accept=True))
    await _refused(
        w.engine, "finding_not_found", lambda c: kb().decide_finding(c, ivan, uuid.uuid4(), accept=True)
    )
    results: list[str] = []

    async def decide(accept: bool) -> None:
        store = need("reader.kb.store")
        try:
            async with w.engine.begin() as conn:
                results.append(await kb().decide_finding(conn, ivan, b, accept=accept))
        except store.KbError as e:
            results.append(e.code)

    async with anyio.create_task_group() as tg:
        for i in range(50):
            tg.start_soon(decide, i % 2 == 0)
    assert sorted(r for r in results if r != "finding_decided") in (["reviewed"], ["rejected"])
    assert results.count("finding_decided") == 49
    await w.engine.dispose()


async def test_links_and_supersedes(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    ivan, anna = w.users["ivan"], w.users["anna"]
    loc = [s[0] for s in await add_material(w.engine, ivan, SHA_A, SPANS)]
    await sectors(w.engine, ivan, ("crypto", "Crypto"), ("chain", "Chain"))
    a, b, c = [await new(w.engine, ivan, citations=[loc[i]], body=f"f{i}") for i in range(3)]
    p = await new(w.engine, ivan, origin="mcp", citations=[loc[3]])
    async with w.engine.begin() as conn:
        first = await kb().link(conn, ivan, "supports", from_finding=a, to_finding=b)
        assert await kb().link(conn, ivan, "supports", from_finding=a, to_finding=b) == first
        await kb().link(conn, ivan, "depends_on", from_sector="crypto", to_sector="chain")
        await kb().link(conn, ivan, "supersedes", from_finding=b, to_finding=c)
    for kw in [
        {"type_": "likes", "from_finding": a, "to_finding": b},
        {"type_": "supports", "from_finding": a},
        {"type_": "supports", "from_finding": a, "to_finding": a},
        {"type_": "supports", "from_sector": "crypto", "to_sector": "chain"},
        {"type_": "supports", "from_finding": a, "to_finding": p},
        {
            "type_": "supports",
            "from_finding": a,
            "to_finding": b,
            "from_sector": "crypto",
            "to_sector": "chain",
        },
        {"type_": "depends_on", "from_sector": "crypto", "to_sector": "missing"},
        {"type_": "supersedes", "from_finding": c, "to_finding": b},
    ]:
        t = kw.pop("type_")
        await _refused(w.engine, "link_invalid", lambda conn, t=t, kw=kw: kb().link(conn, ivan, t, **kw))
    await _refused(
        w.engine, "link_invalid", lambda conn: kb().link(conn, anna, "supports", from_finding=a, to_finding=b)
    )
    async with w.engine.connect() as conn:
        view = await kb().finding(conn, ivan, c)
        assert (view.state, view.superseded_by) == ("superseded", (b,))
        assert [(x.type, x.direction) for x in view.links] == [("supersedes", "in")]
    x, y = (
        await new(w.engine, ivan, citations=[loc[0]], body="x"),
        await new(w.engine, ivan, citations=[loc[1]], body="y"),
    )

    async def sup(src: uuid.UUID, dst: uuid.UUID) -> None:
        store = need("reader.kb.store")
        try:
            async with w.engine.begin() as conn:
                await kb().link(conn, ivan, "supersedes", from_finding=src, to_finding=dst)
        except store.KbError:
            pass

    async with anyio.create_task_group() as tg:
        for i in range(50):
            tg.start_soon(sup, x if i % 2 else y, y if i % 2 else x)
    got = await rows(
        w.engine,
        "SELECT count(*) FROM kb_links WHERE type = 'supersedes' AND from_finding = ANY(:i)",
        i=[x, y],
    )
    assert got == [(1,)]
    await w.engine.dispose()


async def test_liveness_orphaned_and_reanchor(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    ivan = w.users["ivan"]
    spans = await add_material(w.engine, ivan, SHA_A, SPANS)
    loc = [s[0] for s in spans]
    await sectors(w.engine, ivan, ("crypto", "Crypto"))
    f = await new(w.engine, ivan, citations=[loc[0], loc[2]])
    async with w.engine.connect() as conn:
        assert (await kb().finding(conn, ivan, f)).state == "active"
    await deactivate(w.engine, ivan, SHA_A)
    async with w.engine.connect() as conn:
        view = await kb().finding(conn, ivan, f)
        assert view.state == "orphaned"
        assert [c.live for c in view.citations] == [False, False]
        q = await kb().queue(conn, ivan)
        assert [r.id for r in q.orphaned] == [f]
        assert q.orphaned_total == 1
        assert (await kb().sectors(conn, ivan))[0].findings == 0
    await reactivate(w.engine, ivan, SHA_A)
    async with w.engine.connect() as conn:
        assert (await kb().finding(conn, ivan, f)).state == "active"
    from ingest.packseed import R3, add_pack  # a rebuild: same texts, one span inserted before them

    async with w.engine.begin() as conn:
        await add_pack(
            conn,
            ivan,
            SHA_A,
            R3,
            [(1, "text", "A new heading."), *((p, "text", t) for p, t in SPANS)],
            activate=True,
        )
    from reader.ingest import spanref

    async with w.engine.connect() as conn:
        view = await kb().finding(conn, ivan, f)
        expected = [
            r.state in ("active", "reanchored")
            for r in await spanref.resolve(conn, ivan, [(s, h) for s, h in (spans[0], spans[2])])
        ]
        assert [c.live for c in view.citations] == expected
        assert view.state == ("active" if any(expected) else "orphaned")
    await w.engine.dispose()


async def test_reads_and_lesson_findings(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    ivan = w.users["ivan"]
    loc = [s[0] for s in await add_material(w.engine, ivan, SHA_A, SPANS)]
    await sectors(w.engine, ivan, ("crypto", "Crypto"), ("chain", "Chain"))
    f1 = await new(w.engine, ivan, citations=[loc[0]], sectors=["crypto/hash"], body="one")
    f2 = await new(
        w.engine,
        ivan,
        citations=[loc[1]],
        sectors=["crypto", "chain"],
        body="two",
        lesson_id=w.lessons["ivan"],
    )
    await new(w.engine, ivan, origin="mcp", citations=[loc[2]], sectors=["crypto"], body="hidden")
    async with w.engine.begin() as conn:
        await kb().link(conn, ivan, "depends_on", from_sector="chain", to_sector="crypto")
    async with w.engine.connect() as conn:
        top = await kb().sectors(conn, ivan)
        assert [(s.id, s.children, s.findings) for s in top] == [("chain", 0, 1), ("crypto", 1, 2)]
        view = await kb().sector(conn, ivan, "crypto")
        assert [c.id for c in view.children] == ["crypto/hash"]
        assert view.related == ("chain",)
        assert [r.id for r in view.findings] == [f2, f1]
        assert view.findings_total == 2
        assert [r.id for r in await kb().lesson_findings(conn, ivan, w.lessons["ivan"])] == [f2]
        store = need("reader.kb.store")
        for call in (lambda: kb().sectors(conn, ivan, "nowhere"), lambda: kb().sector(conn, ivan, "nowhere")):
            with pytest.raises(store.KbError) as e:
                await call()
            assert e.value.code == "sector_not_found"
        with pytest.raises(store.KbError) as e:
            await kb().finding(conn, w.users["anna"], f1)
        assert e.value.code == "finding_not_found"
    await w.engine.dispose()


async def test_turned_loader(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    ivan = w.users["ivan"]
    outline = [(1, "Part one", 1), (1, "Part two", 3)]
    loc = [s[0] for s in await add_material(w.engine, ivan, SHA_A, SPANS, outline=outline)]
    await sectors(w.engine, ivan, ("crypto", "Crypto"))
    store = need("reader.kb.store")
    async with w.engine.begin() as conn:
        b1 = await store.propose(
            conn,
            ivan,
            lesson_id=None,
            concepts=[("con:a", "A"), ("con:b", "B")],
            aliases=[],
            edges=[("con:a", "con:b", None)],
        )
        await store.decide(conn, ivan, b1, approve=True)
    await new(w.engine, ivan, citations=[loc[0]], concepts=["con:a"], sectors=["crypto/x"])
    await new(w.engine, ivan, citations=[loc[3]], concepts=["con:b"], sectors=["crypto/y"])
    async with w.engine.begin() as conn:  # merge con:b into con:a after the findings were written
        b2 = await store.propose(
            conn, ivan, lesson_id=None, concepts=[], aliases=[("con:b", "con:a")], edges=[]
        )
        await store.decide(conn, ivan, b2, approve=True)
    async with w.engine.connect() as conn:
        got = await kb().turned(conn, ivan, SHA_A)
        assert got["material"] == SHA_A
        assert got["registry_version"] == 2
        assert [(s.seq, s.pages, s.concepts, s.mark) for s in got["sections"]] == [
            (0, (1, 2), ("con:a",), "read"),
            (1, (3, 4), ("con:a",), "read"),
        ]
        with pytest.raises(store.KbError) as e:
            await kb().turned(conn, ivan, SHA_B)
        assert e.value.code == "not_found"
    await w.engine.dispose()


async def test_migration_triggers_and_isolation(pg: Pg, tmp_path: Path) -> None:
    w = await make_world(pg, tmp_path)
    ivan, anna = w.users["ivan"], w.users["anna"]
    loc = [s[0] for s in await add_material(w.engine, ivan, SHA_A, SPANS)]
    await sectors(w.engine, ivan, ("crypto", "Crypto"))
    f = await new(w.engine, ivan, citations=[loc[0]])
    p = await new(w.engine, ivan, origin="mcp", citations=[loc[1]])
    sha = "0" * 64
    for sql in [
        "UPDATE kb_findings SET body = 'changed' WHERE id = :f",
        "UPDATE kb_findings SET status = 'rejected', decided_at = now() WHERE id = :f",
        "UPDATE kb_findings SET status = 'reviewed', decided_at = now(), body = 'x' WHERE id = :p",
        "DELETE FROM kb_findings WHERE id = :f",
        "TRUNCATE kb_findings CASCADE",
        "UPDATE kb_sectors SET title = 'x'",
        "DELETE FROM kb_sectors WHERE id = 'crypto'",
        f"INSERT INTO kb_findings (owner_id, kind, body, origin, status, cite_spn, cite_sha, sectors)"
        f" VALUES (:o, 'conclusion', 'b', 'mcp', 'reviewed', ARRAY['spn:x'], ARRAY['{sha}'],"
        " ARRAY['crypto'])",
        f"INSERT INTO kb_findings (owner_id, kind, body, origin, status, cite_spn, cite_sha, sectors)"
        f" VALUES (:o, 'conclusion', 'b', 'learner', 'proposed', ARRAY['spn:x'], ARRAY['{sha}'],"
        " ARRAY['crypto'])",
        f"INSERT INTO kb_findings (owner_id, kind, body, origin, status, cite_spn, cite_sha, sectors)"
        f" VALUES (:o, 'conclusion', 'b', 'mcp', 'proposed', ARRAY['spn:x', 'spn:x'],"
        f" ARRAY['{sha}', '{sha}'], ARRAY['crypto'])",
        f"INSERT INTO kb_findings"
        f" (owner_id, kind, body, origin, status, verified, cite_spn, cite_sha, sectors)"
        f" VALUES (:o, 'conclusion', 'b', 'mcp', 'proposed', true, ARRAY['spn:x'], ARRAY['{sha}'],"
        f" ARRAY['crypto'])",
    ]:
        with pytest.raises(DBAPIError):
            async with w.engine.begin() as conn:
                await conn.execute(text(sql), {"f": f, "p": p, "o": ivan})
    from reader.auth.manage import owns_data

    async with w.engine.connect() as conn:
        assert await owns_data(conn, ivan)
        store = need("reader.kb.store")
        for call in (lambda: kb().finding(conn, anna, f), lambda: kb().sector(conn, anna, "crypto")):
            with pytest.raises(store.KbError):
                await call()
        assert await kb().sectors(conn, anna) == []
        assert (await kb().queue(conn, anna)).proposed == []
    from reader.kb.migrations import kb_0003

    assert kb_0003.down_revision == "kb_0002"
    await w.engine.dispose()
