"""`views.active_span_rows`: span id → (page, text, quote_sha256) from the owner's active packs only
(SRV-INGEST INV-INGEST-16, paired with SRV-TUTOR FR-TUTOR-5/-8, V.kl-tutor-find) [db].

@trace INV-INGEST-16
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text

from .conftest import Pg, World, need, world
from .test_overlays_db import activate, vectors
from .test_seqmap_db import R2, R3, ingest_of, sha_of, synthetic_pack

pytestmark = pytest.mark.anyio


def q(body: str) -> str:
    return hashlib.sha256(body.encode()).hexdigest()


async def rows(w: World, ids: list[str], owner: str = "ivan") -> tuple[dict[str, Any], dict[str, Any]]:
    views = need("reader.ingest.views")
    async with w.engine.connect() as conn:
        got = await views.active_span_rows(conn, w.users[owner], ids)
        texts = await views.active_span_texts(conn, w.users[owner], ids)
    return got, texts


async def test_span_rows_hashes_and_scope(pg: Pg, tmp_path: Path) -> None:
    async with world(pg, tmp_path) as w:
        owner = w.users["ivan"]
        sha = sha_of("span-rows")
        legacy = await synthetic_pack(w, sha, R2, [(1, "a"), (1, "b"), (2, "c")])
        await activate(w, legacy)
        r3 = await synthetic_pack(w, sha, R3, [(1, "a"), (1, "b"), (2, "c")])
        i3 = await ingest_of(w, r3)
        seqmap = need("reader.ingest.seqmap")
        async with w.engine.begin() as conn:  # the seq map matches by the legacy hashes, so it is built first
            assert await seqmap.build(conn, owner, await ingest_of(w, legacy), r3) == "accepted"
        # a legacy row whose stored hash was never backfilled (triggers off: sealed rows are immutable)
        async with w.engine.begin() as conn:
            await conn.execute(text("SET LOCAL session_replication_role = replica"))
            await conn.execute(text(
                "UPDATE material_spans SET quote_sha256 = NULL WHERE ingest_id = :i AND seq = 1"),
                {"i": await ingest_of(w, legacy)})
        b3 = str(await w.scalar(
            "SELECT locator FROM material_spans WHERE ingest_id = :i AND text = 'b'", i=i3))
        sealed = await synthetic_pack(w, sha_of("sealed-only"), R3, [(2, "d")])  # sealed, never activated
        d3 = str(await w.scalar("SELECT locator FROM material_spans WHERE ingest_id = :i",
                                i=await ingest_of(w, sealed)))
        stored0 = await w.scalar("SELECT quote_sha256 FROM material_spans WHERE ingest_id = :i AND seq = 0",
                                 i=await ingest_of(w, legacy))

        got, texts = await rows(w, [f"{sha}:0", f"{sha}:1", d3])
        # seq 1's stored hash is null: sha256 of its stored text
        assert got == {f"{sha}:0": (1, "a", stored0 or q("a")), f"{sha}:1": (1, "b", q("b"))}
        assert d3 not in got  # a sealed pack that is not active
        assert texts == {k: v[:2] for k, v in got.items()}  # active_span_texts is the (page, text) projection
        assert (await rows(w, [f"{sha}:0", b3], owner="anna"))[0] == {}  # another owner reads nothing

        manifest, reanchor = need("reader.ingest.manifest"), need("reader.ingest.reanchor")
        async with w.engine.begin() as conn:  # r3 over the legacy pack, as test_spanref_db.replace does
            await manifest.request_activation(conn, owner, r3, {"vectors": await vectors(conn, owner, r3)})
            await reanchor.run(conn, owner, legacy, r3)
            assert await manifest.try_activate(conn, owner, r3) == "appended"
        stored_b3 = await w.scalar(
            "SELECT quote_sha256 FROM material_spans WHERE ingest_id = :i AND locator = :l", i=i3, l=b3)
        got, texts = await rows(w, [b3, d3, f"{sha}:1"])
        assert got == {b3: (1, "b", stored_b3), f"{sha}:1": (1, "b", stored_b3)}  # mapped: r3's hash
        assert texts == {k: v[:2] for k, v in got.items()}

        # SRV-TUTOR code review round 1: a legacy id whose mapped span exists only in the superseded (sealed,
        # no longer active) legacy pack resolves `inactive` and is never served (triggers off: sealed rows).
        locator = need("reader.ingest.locator")
        only_old = locator.page_locators(sha, 9, ["z"])[0]
        async with w.engine.begin() as conn:
            await conn.execute(text("SET LOCAL session_replication_role = replica"))
            await conn.execute(text(
                "INSERT INTO material_spans (ingest_id, owner_id, seq, page, kind, text, x0, y0, x1, y1,"
                " locator, quote_sha256) VALUES (:i, :o, 3, 9, 'text', 'z', 0, 0, 1, 1, :l, :q)"),
                {"i": await ingest_of(w, legacy), "o": owner, "l": only_old, "q": q("z")})
            await conn.execute(text(
                "INSERT INTO span_seq_map (owner_id, from_ingest_id, to_pack_id, seq, locator, quote_sha256)"
                " VALUES (:o, :i, :p, 3, :l, :q)"),
                {"o": owner, "i": await ingest_of(w, legacy), "p": r3, "l": only_old, "q": q("z")})
        async with w.engine.connect() as conn:
            (state,) = await need("reader.ingest.spanref").resolve(conn, owner, [(f"{sha}:3", None)])
        assert state.state == "inactive"
        assert (await rows(w, [f"{sha}:3", only_old]))[0] == {}


async def test_page_rows_of_the_active_pack(pg: Pg, tmp_path: Path) -> None:
    """kl_tutor_find.page_rows (SRV-TUTOR kl_revision_wide FR-TUTOR-5): `active_page_rows` returns the active
    pack's rows of the given pages in reading order, the stored hash or sha256 of the stored text through the
    helper `active_span_rows` shares, rows without a locator omitted, nothing of another owner, material or a
    pack that is not active."""
    views = need("reader.ingest.views")
    async with world(pg, tmp_path) as w:
        owner = w.users["ivan"]
        sha = sha_of("page-rows")
        legacy = await synthetic_pack(w, sha, R2, [(1, "a"), (1, "b"), (2, "c"), (3, "e")])
        await activate(w, legacy)
        il = await ingest_of(w, legacy)
        async with w.engine.begin() as conn:  # sealed rows are immutable: triggers off
            await conn.execute(text("SET LOCAL session_replication_role = replica"))
            await conn.execute(text(
                "UPDATE material_spans SET quote_sha256 = NULL WHERE ingest_id = :i AND seq = 1"), {"i": il})
            await conn.execute(text(
                "UPDATE material_spans SET locator = NULL WHERE ingest_id = :i AND seq = 2"), {"i": il})
            # code review round 1: a stored hash that is not sha256(text) is returned as stored
            await conn.execute(text(
                "UPDATE material_spans SET quote_sha256 = :h WHERE ingest_id = :i AND seq = 3"),
                {"i": il, "h": "f" * 64})
        await synthetic_pack(w, sha, R3, [(1, "NEW")])  # sealed, never activated
        other = sha_of("page-rows-other")
        await activate(w, await synthetic_pack(w, other, R2, [(1, "x")]))
        loc0, stored0 = (await w.rows(
            "SELECT locator, quote_sha256 FROM material_spans WHERE ingest_id = :i AND seq = 0", i=il))[0]
        loc1 = await w.scalar("SELECT locator FROM material_spans WHERE ingest_id = :i AND seq = 1", i=il)
        async with w.engine.connect() as conn:
            got = await views.active_page_rows(conn, owner, sha, [3, 2, 1])
            assert [(r.locator, r.seq, r.page, r.text) for r in got][:2] == [
                (loc0, 0, 1, "a"), (loc1, 1, 1, "b")]
            assert [r.seq for r in got] == [0, 1, 3]  # reading order; seq 2 has no locator
            assert got[0].quote_sha256 == (stored0 or q("a")) and got[1].quote_sha256 == q("b")
            assert got[2].quote_sha256 == "f" * 64 != q("e")
            assert (await views.active_span_rows(conn, owner, [loc1]))[loc1][2] == got[1].quote_sha256
            assert "NEW" not in {r.text for r in got} and "x" not in {r.text for r in got}
            assert await views.active_page_rows(conn, owner, sha, []) == []
            assert await views.active_page_rows(conn, owner, sha, [7]) == []
            assert await views.active_page_rows(conn, w.users["anna"], sha, [1]) == []
            assert await views.active_page_rows(conn, owner, sha_of("page-rows-none"), [1]) == []
