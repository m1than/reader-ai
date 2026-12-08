"""SRV-KB FR-KB-20: the Findings port for SRV-SEARCH's find, the L4 card and `card(fnd:)`, and the
pool re-cap after the port (the paired find.py line). [db], except the re-cap case [unit].

@trace FR-KB-20 INV-KB-7
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from .conftest import Pg, need
from .kbworld import SHA_A, SHA_B, add_material, deactivate, kb, new, sectors
from .test_routes_db import make_world

SPANS = [
    (1, "Hash functions map data to digests."),
    (2, "Signatures prove key ownership."),
    (3, "Merkle trees commit to many leaves."),
    (4, "Scripts lock outputs."),
]


def _port() -> Any:
    return need("reader.kb.port")


def _caller(user: uuid.UUID) -> Any:
    find = need("reader.search.find")
    return find.Caller(user_id=user, roles=("owner",), provider=False)


@pytest.mark.anyio
async def test_for_query_and_card(pg: Pg, tmp_path: Path) -> None:
    from reader.search import cards
    from reader.search import policy as policy_mod

    w = await make_world(pg, tmp_path)
    ivan = w.users["ivan"]
    a = await add_material(w.engine, ivan, SHA_A, SPANS)
    b = await add_material(w.engine, ivan, SHA_B, SPANS, license_="shareable")
    await sectors(w.engine, ivan, ("crypto", "Crypto"))
    hash_f = await new(
        w.engine,
        ivan,
        body="Hash functions are one-way compression.",
        citations=[a[0][0]],
        sectors=["crypto/hash"],
    )
    sig = await new(w.engine, ivan, body="Schnorr signatures aggregate keys.", citations=[a[1][0]])
    # two materials, the first later removed: live citations come first, source and pack from the live one
    mixed = await new(
        w.engine,
        ivan,
        body="Hash trees and signatures together.",
        citations=[a[2][0], a[3][0], b[0][0], b[1][0]],
    )
    await new(w.engine, ivan, origin="mcp", body="Hash proposals stay hidden.", citations=[a[0][0]])
    async with w.engine.begin() as conn:
        await kb().link(conn, ivan, "supports", from_finding=sig, to_finding=hash_f)
    policy = policy_mod.load()
    async with w.engine.connect() as conn:
        port = _port().KbFindings(conn, policy)
        got = await port.for_query(_caller(ivan), "mcp", "hash signatures unrelatedword")
        ids = [f.card.id for f in got]
        assert set(ids) == {f"fnd:{hash_f}", f"fnd:{sig}", f"fnd:{mixed}"}  # OR matching, partial overlap
        assert all(f.reviewed and f.card.layer == "L4" and 0 <= f.card.score < 1 for f in got)
        assert [f.card.score for f in got] == sorted((f.card.score for f in got), reverse=True)
        h = next(f.card for f in got if f.card.id == f"fnd:{hash_f}")
        assert h.title == "conclusion · crypto/hash"
        assert h.text == "Hash functions are one-way compression."
        assert "l:hash" in h.covers
        assert h.source.id == f"src:{SHA_A}"
        assert h.source.license == "personal-use"
        assert h.cite[0].spn == a[0][0]
        assert h.cite[0].quote is None
        assert h.next == (f"fnd:{sig}",)
        assert h.entitled
        body = cards.to_json(h, False)
        assert body["id"] == f"fnd:{hash_f}"
        assert "quote" not in body["cite"][0]
        assert len(await port.for_query(_caller(w.users["anna"]), "mcp", "hash")) == 0
    await deactivate(w.engine, ivan, SHA_A)
    async with w.engine.connect() as conn:
        card = await _port().card(conn, ivan, f"fnd:{mixed}")
        assert [c.spn for c in card.cite] == [b[0][0], b[1][0], a[2][0]]  # live first, then dead, at most 3
        assert card.source.id == f"src:{SHA_B}"
        assert card.source.license == "shareable"
        assert card.pack_id
        store = need("reader.kb.store")
        for bad in (f"fnd:{hash_f}", "fnd:nope", f"fnd:{uuid.uuid4()}", f"top:{hash_f}"):
            with pytest.raises(store.KbError) as e:
                await _port().card(conn, ivan, bad)
            assert e.value.code == "not_found"
    await w.engine.dispose()


def test_pool_recap_after_the_port(monkeypatch: pytest.MonkeyPatch) -> None:
    """Paired find.py change: 50 L1 candidates plus 50 findings reach step 7 as at most 50 cards."""
    find = need("reader.search.find")
    cards = need("reader.search.cards")
    policy_mod = need("reader.search.policy")
    import copy

    data = copy.deepcopy(dict(policy_mod.load().data))
    for kind in ("exact", "thematic", "current_state", "fact_check"):
        data["routes"][f"mcp.{kind}"]["layers"] = ["L1", "L4"]
    policy = policy_mod.Policy(data, "f" * 64)

    def card(i: str, score: float, layer: str) -> Any:
        return cards.Card(
            id=i,
            layer=layer,
            title="",
            text="t",
            cite=(),
            source=cards.Source(
                id="src:" + "c" * 64, role=None, as_of=None, reliability=None, license="shareable"
            ),
            score=score,
        )

    class Corpus:
        async def candidates(self, *a: Any) -> Any:
            return find.Candidates(
                [card(f"l{i:02}", 0.9 - i / 1000, "L1") for i in range(50)],
                False,
                "b" * 64,
                frozenset(),
                frozenset({"L1"}),
            )

        async def neighbours(self, *a: Any) -> Mapping[str, Sequence[Any]]:
            return {}

    class Findings:
        async def for_query(self, *a: Any) -> Any:
            return [find.Finding(card(f"fnd:{i:02}", 0.95 - i / 1000, "L4"), True) for i in range(50)]

    seen: list[int] = []
    real = find.greedy.budgeted

    def spy(pool: Sequence[str], *a: Any, **k: Any) -> Any:
        seen.append(len(pool))
        return real(pool, *a, **k)

    monkeypatch.setattr(find.greedy, "budgeted", spy)
    deps = find.Deps(corpus=Corpus(), policy=policy, policy_version=lambda: "p" * 64, findings=Findings())
    out = asyncio.run(find.find(find.Caller(uuid.uuid4(), ("owner",), False), "mcp", "q", deps=deps))
    assert seen
    assert max(seen) <= 50
    assert any(c["id"].startswith("fnd:") for c in out["cards"])
