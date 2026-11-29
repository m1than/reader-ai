"""SRV-TUTOR [db], kl_hash_revision (V.kl-tutor-hash, SRV-INGEST FR-INGEST-40 gate (g)): on today's search path a
stored citation naming a span locator carries the span's stored quote_sha256 (views.active_span_rows: the stored
column, or where it is null the sha256 of the stored text), never a hash beside a legacy `<sha>:<seq>` id.

The fake search here returns the ids read from the stored material_spans.locator column. V/kl-tutor-find's merge
deletes this file (its test_tutor_find_db.py covers the same rule through find).

@trace FR-TUTOR-5 FR-TUTOR-8 INV-TUTOR-2
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text

from ingest.packseed import R3, add_pack

from .conftest import (
    MAT,
    SPANS,
    FakeHit,
    FakeProvider,
    FakeResult,
    FakeSearch,
    Pg,
    Reply,
    answer_json,
    deps,
    insert_question,
    need,
    question_row,
    rows,
    run_handler,
    world,
)

pytestmark = pytest.mark.anyio
FIXED = "e" * 64  # a stored hash that is not the sha256 of its text: the citation must copy, never compute
BLOCKS = [  # every sent alias cited: s1 supported, s2 and s3 by an unsupported block
    {"text": "Miners search for a nonce.", "spans": ["s1"], "quote": "Miners vary the nonce until the hash"},
    {"text": "Both.", "spans": ["s2", "s3"], "quote": "nothing of this occurs in any span"},
]


@dataclass
class LocatorSearch:
    """SRV-SEARCH's search() as today's code returns it: one one-span hit per given locator, in order."""

    ids: list[str]
    calls: list[str] = field(default_factory=list)

    async def __call__(
        self, engine: Any, owner_id: uuid.UUID, query: str, k: int = 10, material_sha256: str | None = None
    ) -> FakeResult:
        self.calls.append(query)
        return FakeResult([FakeHit(i, 0, [i]) for i in self.ids][:k])


async def _stored(w: Any, ingest_id: Any) -> list[tuple[str, str | None, str]]:
    """(locator, stored quote_sha256, text) of the ingest's spans in seq order."""
    return [(str(r[0]), r[1], str(r[2])) for r in await rows(
        w.engine, "SELECT locator, quote_sha256, text FROM material_spans WHERE ingest_id = :i ORDER BY seq",
        i=ingest_id)]


async def _set_hash(w: Any, ingest_id: Any, loc: str, value: str | None) -> None:
    async with w.engine.begin() as conn:  # triggers off: sealed rows are immutable
        await conn.execute(text("SET LOCAL session_replication_role = replica"))
        await conn.execute(text("UPDATE material_spans SET quote_sha256 = :q WHERE ingest_id = :i AND locator = :l"),
                           {"q": value, "i": ingest_id, "l": loc})


async def _active_ingest(w: Any) -> Any:
    async with w.engine.connect() as conn:
        return (await need("reader.ingest.views").active_pack(conn, w.users["ivan"], MAT)).ingest_id


def _expected(stored: list[tuple[str, str | None, str]]) -> dict[str, str]:
    return {loc: q if q is not None else hashlib.sha256(body.encode()).hexdigest() for loc, q, body in stored}


async def _cite_all(w: Any, ids: list[str]) -> list[dict[str, Any]]:
    qid = await insert_question(w)
    provider = FakeProvider([Reply(text=answer_json(BLOCKS))])
    await run_handler(w, qid, deps(w, provider, LocatorSearch(ids)))
    state, stored, _, code, _ = await question_row(w, qid)
    assert (state, code) == ("answered", None)
    return [c for block in stored["blocks"] for c in block["citations"]]


async def test_locator_citations_carry_the_stored_hash_on_the_legacy_pack(pg: Pg, tmp_path: Path) -> None:
    w = await world(pg, tmp_path)
    ingest = await _active_ingest(w)
    locs = [loc for loc, _, _ in await _stored(w, ingest)]
    await _set_hash(w, ingest, locs[1], None)  # never backfilled: sha256 of the stored text
    await _set_hash(w, ingest, locs[2], FIXED)  # stored, not recomputed
    want = _expected(await _stored(w, ingest))
    assert want[locs[2]] == FIXED and want[locs[1]] == hashlib.sha256(SPANS[1][1].encode()).hexdigest()

    cited = await _cite_all(w, locs)
    assert [c["span"] for c in cited] == locs  # every citation of every block, in block order
    for c in cited:
        assert set(c) == {"span", "page", "material_title", "quote_sha256"}
        assert c["quote_sha256"] == want[c["span"]]


async def test_locator_citations_carry_the_stored_hash_on_an_r3_pack(pg: Pg, tmp_path: Path) -> None:
    w = await world(pg, tmp_path)
    ivan = w.users["ivan"]
    r2_ingest = await _active_ingest(w)
    r3_spans = [(61, "text", "Re-converted: miners vary the nonce until the hash falls below the target."),
                (62, "text", "Re-converted: the target moves every 2016 blocks."),
                (63, "text", "Re-converted: an attacker z blocks behind rarely catches up.")]
    async with w.engine.begin() as conn:
        r3 = await add_pack(conn, ivan, MAT, R3, r3_spans, activate=True)
        # FR-INGEST-39: an r3 pack replaces a legacy pack only with the legacy pack's seq map accepted
        await conn.execute(text(
            "INSERT INTO seq_maps (owner_id, from_ingest_id, to_pack_id, state, span_count)"
            " VALUES (:o, :i, :p, 'accepted', 3)"), {"o": ivan, "i": r2_ingest, "p": r3})
    ingest = await _active_ingest(w)
    assert ingest != r2_ingest
    locs = [loc for loc, _, _ in await _stored(w, ingest)]
    await _set_hash(w, ingest, locs[0], FIXED)
    want = _expected(await _stored(w, ingest))

    blocks = [{"text": "x", "spans": ["s1"], "quote": "miners vary the nonce until the hash"}, *BLOCKS[1:]]
    qid = await insert_question(w)
    provider = FakeProvider([Reply(text=answer_json(blocks))])
    await run_handler(w, qid, deps(w, provider, LocatorSearch(locs)))
    state, stored, _, code, _ = await question_row(w, qid)
    assert (state, code) == ("answered", None)
    cited = [c for block in stored["blocks"] for c in block["citations"]]
    assert [c["span"] for c in cited] == locs
    assert [c["quote_sha256"] for c in cited] == [want[loc] for loc in locs]
    assert cited[0]["quote_sha256"] == FIXED


async def test_a_long_span_is_cited_with_its_stored_hash(pg: Pg, tmp_path: Path) -> None:
    """A span over span_bytes_max is cut when sent; its citation carries the stored hash (mutant: the hash of the
    cut text)."""
    params = need("reader.tutor.params")
    long_text = SPANS[0][1] + " filler" * 400  # about 2,900 bytes
    assert len(long_text.encode()) > params.SPAN_BYTES_MAX
    w = await world(pg, tmp_path, {"ivan": [(61, long_text), *SPANS[1:]]})
    ingest = await _active_ingest(w)
    stored = await _stored(w, ingest)
    cited = await _cite_all(w, [loc for loc, _, _ in stored])
    assert [c["quote_sha256"] for c in cited] == [q for _, q, _ in stored]
    assert cited[0]["quote_sha256"] == hashlib.sha256(long_text.encode()).hexdigest()


async def test_legacy_ids_are_cited_without_a_hash(pg: Pg, tmp_path: Path) -> None:
    """Fail-closed by omission: conftest's FakeSearch returns `<sha>:<seq>` ids; they are sent and cited, and no
    citation of any block carries quote_sha256."""
    w = await world(pg, tmp_path)
    qid = await insert_question(w)
    provider = FakeProvider([Reply(text=answer_json(BLOCKS))])
    await run_handler(w, qid, deps(w, provider, FakeSearch()))
    _, stored, _, _, _ = await question_row(w, qid)
    cited = [c for block in stored["blocks"] for c in block["citations"]]
    assert [c["span"] for c in cited] == [f"{MAT}:{i}" for i in range(3)]
    assert all(set(c) == {"span", "page", "material_title"} for c in cited)
