"""SRV-KB FR-KB-20: the Findings port for SRV-SEARCH's find (L4 cards) and `card(fnd:)` for `open`."""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from typing import Final

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from reader.ingest import packs, views
from reader.kb import model
from reader.kb.findings import FindingRow, ReadContext, active_rows
from reader.kb.store import KbError
from reader.search import params
from reader.search.cards import Card, Cite, Source
from reader.search.find import Caller, Finding
from reader.search.fusion import tsquery_text
from reader.search.policy import Policy

PERSONAL_USE: Final = "personal-use"


def _uuid(card_id: str) -> uuid.UUID | None:
    if not isinstance(card_id, str) or not card_id.startswith("fnd:"):
        return None
    raw = card_id[4:]
    try:
        parsed = uuid.UUID(raw)
    except ValueError:
        return None
    return parsed if str(parsed) == raw else None


async def _cites(
    conn: AsyncConnection, owner_id: uuid.UUID, ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, list[tuple[str, str]]]:
    rows = await conn.execute(
        text("SELECT id, cite_spn, cite_sha FROM kb_findings WHERE owner_id = :o AND id = ANY(:i)"),
        {"o": owner_id, "i": list(ids)},
    )
    return {r[0]: list(zip(r[1], r[2], strict=True)) for r in rows}


async def _next(
    conn: AsyncConnection, owner_id: uuid.UUID, fid: uuid.UUID, active: set[uuid.UUID]
) -> tuple[str, ...]:
    rows = await conn.execute(
        text(
            "SELECT CASE WHEN from_finding = :f THEN to_finding ELSE from_finding END FROM kb_links"
            " WHERE owner_id = :o AND (from_finding = :f OR to_finding = :f) ORDER BY created_at, id"
        ),
        {"o": owner_id, "f": fid},
    )
    out = list(dict.fromkeys(f"fnd:{r[0]}" for r in rows if r[0] in active))
    return tuple(out[: model.CARD_NEXT])


async def _source(
    conn: AsyncConnection, owner_id: uuid.UUID, material: str | None, heads: Mapping[str, views.Pack]
) -> tuple[Source, str]:
    pack = heads.get(material or "")
    if material is None or pack is None:
        return Source(
            id=f"src:{material or ''}", role=None, as_of=None, reliability=None, license=PERSONAL_USE
        ), ""
    values = await packs.profile_for_pack(conn, owner_id, pack.pack_id) or {}
    return Source(
        id=f"src:{material}",
        role=values.get("role"),
        as_of=values.get("as_of"),
        reliability=values.get("reliability"),
        license=str(values.get("license") or PERSONAL_USE),
    ), pack.pack_id


async def _card(
    conn: AsyncConnection,
    owner_id: uuid.UUID,
    row: FindingRow,
    cites: list[tuple[str, str]],
    ctx: ReadContext,
    heads: Mapping[str, views.Pack],
    active: set[uuid.UUID],
    score: float = 0.0,
    covers: frozenset[str] = frozenset(),
) -> Card:
    live = [c for c in cites if c in ctx.live]
    ordered = live + [c for c in cites if c not in ctx.live]
    first = live[0][0] if live else None
    material = first.split(":")[1] if first else None
    source, pack_id = await _source(conn, owner_id, material, heads)
    return Card(
        id=f"fnd:{row.id}",
        layer="L4",
        title=f"{row.kind} · {row.sectors[0]}",
        text=row.body,
        cite=tuple(Cite(spn=s, quote_sha256=h) for s, h in ordered[: model.CARD_CITES]),
        source=source,
        next=await _next(conn, owner_id, row.id, active),
        score=score,
        covers=covers,
        pack_id=pack_id,
        entitled=True,
    )


async def card(conn: AsyncConnection, owner_id: uuid.UUID, card_id: str) -> Card:
    fid = _uuid(card_id)
    if fid is None:
        raise KbError("not_found")
    rows, ctx = await active_rows(conn, owner_id)
    active = {r.id for r in rows}
    row = next((r for r in rows if r.id == fid), None)
    if row is None:
        raise KbError("not_found")
    cites = (await _cites(conn, owner_id, [fid]))[fid]
    return await _card(conn, owner_id, row, cites, ctx, await views.active_packs(conn, owner_id), active)


class KbFindings:
    """FR-KB-20: the caller's active findings matching the query, as L4 cards."""

    def __init__(self, conn: AsyncConnection, policy: Policy) -> None:
        self.conn, self.policy = conn, policy

    async def _lexemes(self, query: str) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for cfg in params.FTS_CONFIGS:
            got = (
                await self.conn.execute(
                    text("SELECT tsvector_to_array(to_tsvector(CAST(:c AS regconfig), :q))"),
                    {"c": cfg, "q": query},
                )
            ).scalar_one()
            if got:
                out[cfg] = sorted(got)
        return out

    async def for_query(self, caller: Caller, channel: str, query: str) -> Sequence[Finding]:
        owner = caller.user_id
        rows, ctx = await active_rows(self.conn, owner)
        if not rows:
            return []
        lexemes = await self._lexemes(query)
        scores: dict[uuid.UUID, float] = {}
        covers: dict[uuid.UUID, set[str]] = {}
        ids = [r.id for r in rows]
        for cfg, words in lexemes.items():
            got = await self.conn.execute(
                text(
                    "SELECT id, ts_rank_cd(to_tsvector(CAST(:c AS regconfig), body),"
                    " to_tsquery(CAST(:c AS regconfig), :q), 32),"
                    " tsvector_to_array(to_tsvector(CAST(:c AS regconfig), body)) FROM kb_findings"
                    " WHERE owner_id = :o AND id = ANY(:i)"
                    " AND to_tsvector(CAST(:c AS regconfig), body) @@ to_tsquery(CAST(:c AS regconfig), :q)"
                ),
                {"c": cfg, "q": tsquery_text(words), "o": owner, "i": ids},
            )
            for fid, rank, vector in got:
                scores[fid] = max(scores.get(fid, 0.0), float(rank))
                covers.setdefault(fid, set()).update(f"l:{w}" for w in words if w in set(vector or ()))
        chosen = sorted(scores, key=lambda f: (-scores[f], str(f)))[: int(self.policy.data["candidates_max"])]
        if not chosen:
            return []
        by_id = {r.id: r for r in rows}
        cites = await _cites(self.conn, owner, chosen)
        heads = await views.active_packs(self.conn, owner)
        active = set(by_id)
        out: list[Finding] = []
        for fid in chosen:
            c = await _card(
                self.conn,
                owner,
                by_id[fid],
                cites[fid],
                ctx,
                heads,
                active,
                min(scores[fid], 0.999999),
                frozenset(covers.get(fid, set())),
            )
            out.append(Finding(card=c, reviewed=True))
        return out
