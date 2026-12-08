"""SRV-KB revision 2 store: sectors (FR-KB-13), findings (FR-KB-14), review (FR-KB-15), links (FR-KB-16), the
derived state (FR-KB-17), reads (FR-KB-18) and the book turned around's loader (FR-KB-19).

Every query filters on the owner. Functions run in the caller's transaction (READ COMMITTED). Errors are the
registry's `KbError` codes.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from reader.ingest import locator, spanref, views
from reader.kb import model
from reader.kb.model import NewFinding, is_sector_id, lineage, parent, storable
from reader.kb.registry import Registry, acyclic, resolve
from reader.kb.store import KbError, load

_FIELDS = (
    "id, kind, body, origin, status, verified, credibility, lesson_id, cell_id, cite_spn, cite_sha, sectors,"
    " concepts, created_at, decided_at"
)


@dataclass(frozen=True)
class SectorRow:
    id: str
    title: str
    origin: str
    children: int
    findings: int


@dataclass(frozen=True)
class FindingRow:
    id: uuid.UUID
    kind: str
    body: str
    origin: str
    author: str
    status: str
    state: str
    verified: bool
    credibility: int | None
    lesson_id: uuid.UUID | None
    cell_id: str | None
    sectors: tuple[str, ...]
    concepts: tuple[str, ...]
    created_at: datetime
    decided_at: datetime | None


@dataclass(frozen=True)
class Citation:
    spn: str
    quote_sha256: str
    live: bool
    page: int | None


@dataclass(frozen=True)
class LinkView:
    id: uuid.UUID
    type: str
    direction: str
    other: Mapping[str, str]


@dataclass(frozen=True)
class FindingView(FindingRow):
    superseded_by: tuple[uuid.UUID, ...] = ()
    citations: tuple[Citation, ...] = ()
    links: tuple[LinkView, ...] = ()


@dataclass(frozen=True)
class SectorView:
    id: str
    title: str
    origin: str
    parent: str | None
    children: list[SectorRow]
    related: tuple[str, ...]
    findings: list[FindingRow]
    findings_total: int


@dataclass(frozen=True)
class Queue:
    proposed: list[FindingRow]
    orphaned: list[FindingRow]
    proposed_total: int
    orphaned_total: int


@dataclass(frozen=True)
class _Raw:
    id: uuid.UUID
    kind: str
    body: str
    origin: str
    status: str
    verified: bool
    credibility: int | None
    lesson_id: uuid.UUID | None
    cell_id: str | None
    cites: tuple[tuple[str, str], ...]
    sectors: tuple[str, ...]
    concepts: tuple[str, ...]
    created_at: datetime
    decided_at: datetime | None


def _raw(r: Any) -> _Raw:
    return _Raw(
        r[0],
        str(r[1]),
        str(r[2]),
        str(r[3]),
        str(r[4]),
        bool(r[5]),
        None if r[6] is None else int(r[6]),
        r[7],
        r[8],
        tuple(zip(r[9], r[10], strict=True)),
        tuple(r[11]),
        tuple(r[12]),
        r[13],
        r[14],
    )


def _lock_key(namespace: bytes, owner_id: uuid.UUID) -> int:
    """FR-KB-10's form in another namespace: sha256's first 8 bytes, signed big-endian."""
    digest = hashlib.sha256(namespace + str(owner_id).encode("ascii")).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


# ---- FR-KB-13: sectors ----


async def _stored(conn: AsyncConnection, owner_id: uuid.UUID, ids: Iterable[str]) -> set[str]:
    wanted = sorted(set(ids))
    if not wanted:
        return set()
    rows = await conn.execute(
        text("SELECT id FROM kb_sectors WHERE owner_id = :o AND id = ANY(:i)"), {"o": owner_id, "i": wanted}
    )
    return {str(r[0]) for r in rows}


async def _insert_sectors(
    conn: AsyncConnection, owner_id: uuid.UUID, items: Sequence[tuple[str, str]], origin: str
) -> int:
    added = 0
    for sid, title in sorted(items, key=lambda x: x[0].count("/")):
        got = await conn.execute(
            text(
                "INSERT INTO kb_sectors (owner_id, id, title, origin) VALUES (:o, :i, :t, :g) ON CONFLICT DO NOTHING"
            ),
            {"o": owner_id, "i": sid, "t": title, "g": origin},
        )
        added += got.rowcount or 0
    return added


async def add_sectors(
    conn: AsyncConnection, owner_id: uuid.UUID, items: Sequence[tuple[str, str]], *, origin: str
) -> int:
    """FR-KB-13; returns how many rows were new."""
    ids = [i for i, _ in items]
    if (
        origin not in model.SECTOR_ORIGINS
        or not items
        or len(set(ids)) != len(ids)
        or not all(isinstance(i, str) and is_sector_id(i) for i in ids)
        or not all(
            isinstance(t, str) and 0 < len(t.strip()) <= model.SECTOR_TITLE_CHARS and storable(t)
            for _, t in items
        )
    ):
        raise KbError("sector_invalid")
    parents = {p for i in ids if (p := parent(i)) is not None and p not in ids}
    if parents - await _stored(conn, owner_id, parents):
        raise KbError("sector_not_found")
    return await _insert_sectors(conn, owner_id, [(i, t.strip()) for i, t in items], origin)


async def _grow(conn: AsyncConnection, owner_id: uuid.UUID, sectors: Iterable[str]) -> None:
    """The missing levels of a reviewed finding's sector paths, origin `finding` (FR-KB-14, -15)."""
    wanted = {x for s in sectors for x in lineage(s)}
    missing = wanted - await _stored(conn, owner_id, wanted)
    await _insert_sectors(conn, owner_id, [(s, s.rsplit("/", 1)[-1]) for s in missing], "finding")


# ---- FR-KB-14: creating a finding ----


async def create_finding(conn: AsyncConnection, owner_id: uuid.UUID, new: NewFinding) -> uuid.UUID:
    if not model.shape_ok(new):
        raise KbError("finding_invalid")
    cites = list(new.citations)
    for c in cites:
        try:
            locator.parse(c)
        except locator.LocatorError:
            raise KbError("finding_invalid") from None
        if locator.is_legacy_id(c):
            raise KbError("finding_invalid")
    spans = await views.active_span_rows(conn, owner_id, cites)
    if set(spans) != set(cites):
        raise KbError("finding_invalid")
    registry = await load(conn, owner_id)
    concepts: list[str] = []
    for term in new.concepts:
        canonical = resolve(registry, term)
        if canonical is None:
            raise KbError("finding_invalid")
        if canonical not in concepts:
            concepts.append(canonical)
    if new.lesson_id is not None:
        mine = await conn.execute(
            text("SELECT 1 FROM lessons WHERE id = :l AND owner_id = :o"), {"l": new.lesson_id, "o": owner_id}
        )
        if mine.first() is None:
            raise KbError("finding_invalid")
    tops = {s.split("/", 1)[0] for s in new.sectors}
    if tops - await _stored(conn, owner_id, tops):
        raise KbError("sector_not_found")
    status = model.INITIAL_STATUS[new.origin]
    finding: uuid.UUID = (
        await conn.execute(
            text(
                "INSERT INTO kb_findings (owner_id, kind, body, origin, status, verified, credibility, lesson_id, cell_id,"
                " cite_spn, cite_sha, sectors, concepts, decided_at)"
                " VALUES (:o, :k, :b, :g, :s, :v, :c, :l, :cell, :spn, :sha, :sec, :con,"
                " CASE WHEN :s = 'reviewed' THEN now() END) RETURNING id"
            ),
            {
                "o": owner_id,
                "k": new.kind,
                "b": model.clean(new.body),
                "g": new.origin,
                "s": status,
                "v": new.verified,
                "c": new.credibility,
                "l": new.lesson_id,
                "cell": new.cell_id,
                "spn": cites,
                "sha": [spans[c][2] for c in cites],
                "sec": list(new.sectors),
                "con": concepts,
            },
        )
    ).scalar_one()
    if status == "reviewed":
        await _grow(conn, owner_id, new.sectors)
    return finding


# ---- FR-KB-15: review ----


async def decide_finding(
    conn: AsyncConnection, owner_id: uuid.UUID, finding_id: uuid.UUID, *, accept: bool
) -> str:
    row = (
        await conn.execute(
            text(
                "SELECT sectors FROM kb_findings WHERE id = :i AND owner_id = :o AND status = 'proposed' FOR UPDATE"
            ),
            {"i": finding_id, "o": owner_id},
        )
    ).first()
    if row is None:
        exists = (
            await conn.execute(
                text("SELECT 1 FROM kb_findings WHERE id = :i AND owner_id = :o"),
                {"i": finding_id, "o": owner_id},
            )
        ).first()
        raise KbError("finding_decided" if exists is not None else "finding_not_found")
    status = "reviewed" if accept else "rejected"
    await conn.execute(
        text("UPDATE kb_findings SET status = :s, decided_at = now() WHERE id = :i AND owner_id = :o"),
        {"s": status, "i": finding_id, "o": owner_id},
    )
    if accept:
        await _grow(conn, owner_id, row[0])
    return status


# ---- FR-KB-16: links ----

_SUPERSEDES = "SELECT from_finding, to_finding FROM kb_links WHERE owner_id = :o AND type = 'supersedes'"


async def _reviewed(conn: AsyncConnection, owner_id: uuid.UUID, ids: Sequence[uuid.UUID]) -> bool:
    got = await conn.execute(
        text("SELECT count(*) FROM kb_findings WHERE owner_id = :o AND id = ANY(:i) AND status = 'reviewed'"),
        {"o": owner_id, "i": list(ids)},
    )
    return int(got.scalar_one()) == len(set(ids))


async def link(
    conn: AsyncConnection,
    owner_id: uuid.UUID,
    type_: str,
    *,
    from_finding: uuid.UUID | None = None,
    to_finding: uuid.UUID | None = None,
    from_sector: str | None = None,
    to_sector: str | None = None,
) -> uuid.UUID:
    findings = (
        from_finding is not None and to_finding is not None and from_sector is None and to_sector is None
    )
    sectors = (
        from_sector is not None and to_sector is not None and from_finding is None and to_finding is None
    )
    if type_ not in model.LINK_TYPES or not (findings or sectors):
        raise KbError("link_invalid")
    if findings:
        assert from_finding is not None and to_finding is not None
        if from_finding == to_finding or not await _reviewed(conn, owner_id, [from_finding, to_finding]):
            raise KbError("link_invalid")
        if type_ == "supersedes":
            await conn.execute(
                text("SELECT pg_advisory_xact_lock(:k)"),
                {"k": _lock_key(b"reader.kb.supersedes\0", owner_id)},
            )
            edges = [(str(a), str(b)) for a, b in await conn.execute(text(_SUPERSEDES), {"o": owner_id})]
            _, dropped = acyclic(edges, [(str(from_finding), str(to_finding))])
            if dropped:
                raise KbError("link_invalid")
    else:
        assert from_sector is not None and to_sector is not None
        if (
            type_ != "depends_on"
            or from_sector == to_sector
            or not is_sector_id(from_sector)
            or not is_sector_id(to_sector)
            or len(await _stored(conn, owner_id, [from_sector, to_sector])) != 2
        ):
            raise KbError("link_invalid")
    params = {
        "o": owner_id,
        "t": type_,
        "ff": from_finding,
        "tf": to_finding,
        "fs": from_sector,
        "ts": to_sector,
    }
    await conn.execute(
        text(
            "INSERT INTO kb_links (owner_id, type, from_finding, to_finding, from_sector, to_sector)"
            " VALUES (:o, :t, :ff, :tf, :fs, :ts) ON CONFLICT DO NOTHING"
        ),
        params,
    )
    found: uuid.UUID = (
        await conn.execute(
            text(
                "SELECT id FROM kb_links WHERE owner_id = :o AND type = :t AND from_finding IS NOT DISTINCT FROM :ff"
                " AND to_finding IS NOT DISTINCT FROM :tf AND from_sector IS NOT DISTINCT FROM :fs"
                " AND to_sector IS NOT DISTINCT FROM :ts"
            ),
            params,
        )
    ).scalar_one()
    return found


# ---- FR-KB-17: derived state ----


async def liveness(
    conn: AsyncConnection, owner_id: uuid.UUID, cites: Iterable[tuple[str, str]]
) -> dict[tuple[str, str], int | None]:
    """The live citations among `cites` → their page (None for a live citation without a page); a citation
    absent from the result is not live. Equal to `spanref.resolve`'s active/reanchored answer."""
    heads = await views.active_packs(conn, owner_id)
    wanted = sorted(set(cites))
    live: dict[tuple[str, str], int | None] = {}
    candidates: list[tuple[str, str]] = []
    for spn, sha in wanted:
        try:
            material = locator.parse(spn).material_sha256
        except locator.LocatorError:
            continue
        if material in heads:
            candidates.append((spn, sha))
    if not candidates:
        return live
    rows = await conn.execute(
        text(
            "SELECT locator, page, quote_sha256, text FROM material_spans WHERE owner_id = :o"
            " AND ingest_id = ANY(:i) AND locator = ANY(:l)"
        ),
        {"o": owner_id, "i": [p.ingest_id for p in heads.values()], "l": sorted({s for s, _ in candidates})},
    )
    direct: dict[tuple[str, str], int | None] = {}
    for loc, page, stored, body in rows:
        digest = str(stored) if stored is not None else locator.quote_sha256(str(body))
        parsed_page = locator.parse(str(loc)).page
        direct[(str(loc), digest)] = parsed_page
    rest = [c for c in candidates if c not in direct]
    live.update({c: direct[c] for c in candidates if c in direct})
    for c, got in zip(rest, await spanref.resolve(conn, owner_id, rest), strict=True):
        if got.state in ("active", "reanchored"):
            live[c] = got.page
    return live


async def _superseded(conn: AsyncConnection, owner_id: uuid.UUID) -> dict[uuid.UUID, list[uuid.UUID]]:
    rows = await conn.execute(
        text(
            "SELECT l.to_finding, l.from_finding FROM kb_links l JOIN kb_findings f ON f.id = l.from_finding"
            " WHERE l.owner_id = :o AND l.type = 'supersedes' AND f.status = 'reviewed' ORDER BY l.created_at, l.id"
        ),
        {"o": owner_id},
    )
    out: dict[uuid.UUID, list[uuid.UUID]] = {}
    for target, source in rows:
        out.setdefault(target, []).append(source)
    return out


@dataclass(frozen=True)
class ReadContext:
    superseded: Mapping[uuid.UUID, list[uuid.UUID]]
    live: Mapping[tuple[str, str], int | None]
    registry: Registry


async def _context(conn: AsyncConnection, owner_id: uuid.UUID, raws: Sequence[_Raw]) -> ReadContext:
    cites = [c for r in raws if r.status == "reviewed" for c in r.cites]
    return ReadContext(
        await _superseded(conn, owner_id), await liveness(conn, owner_id, cites), await load(conn, owner_id)
    )


def _state(r: _Raw, ctx: ReadContext) -> str:
    if r.status != "reviewed":
        return r.status
    if r.id in ctx.superseded:
        return "superseded"
    return "active" if any(c in ctx.live for c in r.cites) else "orphaned"


def _row(r: _Raw, ctx: ReadContext) -> FindingRow:
    concepts = tuple(dict.fromkeys(ctx.registry.canonical.get(c, c) for c in r.concepts))
    return FindingRow(
        r.id,
        r.kind,
        r.body,
        r.origin,
        model.AUTHOR[r.origin],
        r.status,
        _state(r, ctx),
        r.verified,
        r.credibility,
        r.lesson_id,
        r.cell_id,
        r.sectors,
        concepts,
        r.created_at,
        r.decided_at,
    )


async def _raws(
    conn: AsyncConnection, owner_id: uuid.UUID, where: str, params: Mapping[str, Any], order: str
) -> list[_Raw]:
    sql = f"SELECT {_FIELDS} FROM kb_findings WHERE owner_id = :o AND {where} ORDER BY {order}"  # noqa: S608
    return [_raw(r) for r in await conn.execute(text(sql), {"o": owner_id, **params})]


async def active_rows(
    conn: AsyncConnection,
    owner_id: uuid.UUID,
    where: str = "true",
    params: Mapping[str, Any] | None = None,
    order: str = "created_at, id",
) -> tuple[list[FindingRow], ReadContext]:
    """The owner's reviewed findings matching `where` (constant SQL, bound params) that are `active`."""
    raws = await _raws(conn, owner_id, "status = 'reviewed' AND " + where, params or {}, order)
    ctx = await _context(conn, owner_id, raws)
    return [row for r in raws if (row := _row(r, ctx)).state == "active"], ctx


# ---- FR-KB-15 / -18: reads ----


async def queue(conn: AsyncConnection, owner_id: uuid.UUID) -> Queue:
    proposed = await _raws(conn, owner_id, "status = 'proposed'", {}, "created_at, id")
    reviewed = await _raws(conn, owner_id, "status = 'reviewed'", {}, "created_at, id")
    ctx = await _context(conn, owner_id, reviewed)
    orphaned = [row for r in reviewed if (row := _row(r, ctx)).state == "orphaned"]
    rows = [_row(r, ctx) for r in proposed]
    return Queue(rows[: model.LIST_MAX], orphaned[: model.LIST_MAX], len(rows), len(orphaned))


_SUBTREE = "EXISTS (SELECT 1 FROM unnest(sectors) s WHERE s = :sid OR s LIKE :prefix)"


def _subtree(sid: str) -> dict[str, str]:
    return {"sid": sid, "prefix": sid.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "/%"}


async def _sector_rows(
    conn: AsyncConnection,
    owner_id: uuid.UUID,
    ids: Sequence[tuple[str, str, str]],
    active: Sequence[FindingRow],
) -> list[SectorRow]:
    out = []
    for sid, title, origin in ids:
        children = (
            await conn.execute(
                text("SELECT count(*) FROM kb_sectors WHERE owner_id = :o AND parent = :p"),
                {"o": owner_id, "p": sid},
            )
        ).scalar_one()
        count = sum(1 for f in active if any(s == sid or s.startswith(sid + "/") for s in f.sectors))
        out.append(SectorRow(sid, title, origin, int(children), count))
    return out


async def sectors(
    conn: AsyncConnection, owner_id: uuid.UUID, parent_id: str | None = None
) -> list[SectorRow]:
    if parent_id is not None and not await _stored(conn, owner_id, [parent_id]):
        raise KbError("sector_not_found")
    rows = await conn.execute(
        text(
            "SELECT id, title, origin FROM kb_sectors WHERE owner_id = :o AND parent IS NOT DISTINCT FROM :p"
            ' ORDER BY id COLLATE "C"'
        ),
        {"o": owner_id, "p": parent_id},
    )
    ids = [(str(a), str(b), str(c)) for a, b, c in rows]
    active, _ = await active_rows(conn, owner_id)
    return await _sector_rows(conn, owner_id, ids, active)


async def sector(conn: AsyncConnection, owner_id: uuid.UUID, sid: str) -> SectorView:
    if not isinstance(sid, str) or not is_sector_id(sid):
        raise KbError("sector_not_found")
    head = (
        await conn.execute(
            text("SELECT title, origin, parent FROM kb_sectors WHERE owner_id = :o AND id = :i"),
            {"o": owner_id, "i": sid},
        )
    ).first()
    if head is None:
        raise KbError("sector_not_found")
    related = await conn.execute(
        text(
            "SELECT other FROM (SELECT CASE WHEN from_sector = :i THEN to_sector ELSE from_sector END AS other"
            " FROM kb_links WHERE owner_id = :o AND type = 'depends_on' AND (from_sector = :i OR to_sector = :i)) x"
            ' ORDER BY other COLLATE "C"'
        ),
        {"o": owner_id, "i": sid},
    )
    found, _ = await active_rows(conn, owner_id, _SUBTREE, _subtree(sid), "created_at DESC, id")
    return SectorView(
        sid,
        str(head[0]),
        str(head[1]),
        None if head[2] is None else str(head[2]),
        await sectors(conn, owner_id, sid),
        tuple(dict.fromkeys(str(r[0]) for r in related)),
        found[: model.LIST_MAX],
        len(found),
    )


async def _links(conn: AsyncConnection, owner_id: uuid.UUID, fid: uuid.UUID) -> tuple[LinkView, ...]:
    rows = await conn.execute(
        text(
            "SELECT l.id, l.type, l.from_finding, l.to_finding FROM kb_links l"
            " JOIN kb_findings a ON a.id = l.from_finding JOIN kb_findings b ON b.id = l.to_finding"
            " WHERE l.owner_id = :o AND (l.from_finding = :f OR l.to_finding = :f)"
            " AND a.status = 'reviewed' AND b.status = 'reviewed' ORDER BY l.created_at, l.id"
        ),
        {"o": owner_id, "f": fid},
    )
    return tuple(
        LinkView(lid, str(t), "out" if a == fid else "in", {"finding": str(b if a == fid else a)})
        for lid, t, a, b in rows
    )


async def finding(conn: AsyncConnection, owner_id: uuid.UUID, fid: uuid.UUID) -> FindingView:
    raws = await _raws(conn, owner_id, "id = :i", {"i": fid}, "id")
    if not raws:
        raise KbError("finding_not_found")
    r = raws[0]
    ctx = ReadContext(
        await _superseded(conn, owner_id), await liveness(conn, owner_id, r.cites), await load(conn, owner_id)
    )
    row = _row(r, ctx)
    citations = tuple(Citation(s, h, (s, h) in ctx.live, ctx.live.get((s, h))) for s, h in r.cites)
    return FindingView(
        **row.__dict__,
        superseded_by=tuple(ctx.superseded.get(r.id, [])),
        citations=citations,
        links=await _links(conn, owner_id, r.id),
    )


async def lesson_findings(
    conn: AsyncConnection, owner_id: uuid.UUID, lesson_id: uuid.UUID
) -> list[FindingRow]:
    found, _ = await active_rows(conn, owner_id, "lesson_id = :l", {"l": lesson_id})
    return found[: model.LIST_MAX]


# ---- FR-KB-19: the book turned around ----


async def turned(conn: AsyncConnection, owner_id: uuid.UUID, material_sha256: str) -> dict[str, Any]:
    from reader.learner.store import learner_state

    pack = await views.active_pack(conn, owner_id, material_sha256)
    if pack is None:
        raise KbError("not_found")
    outline = await views.pack_outline(conn, pack)
    pages = (
        await conn.execute(
            text("SELECT page_count FROM materials WHERE owner_id = :o AND sha256 = :s"),
            {"o": owner_id, "s": material_sha256},
        )
    ).scalar()
    active, ctx = await active_rows(conn, owner_id)
    canon = ctx.registry.canonical
    cited: list[model.Cited] = []
    concept_sectors: dict[str, set[str]] = {}
    for f in active:
        for c in f.concepts:
            concept_sectors.setdefault(c, set()).update(f.sectors)
    raws = {r.id: r for r in await _raws(conn, owner_id, "status = 'reviewed'", {}, "id")}
    for f in active:
        mine = {
            ctx.live[c]
            for c in raws[f.id].cites
            if c in ctx.live and ctx.live[c] is not None and c[0].startswith(f"spn:{material_sha256}:")
        }
        cited.append(model.Cited(frozenset(p for p in mine if p is not None), f.sectors, f.concepts))
    state, _ = await learner_state(conn, owner_id, owner_id)
    states = {canon.get(c, c): s.state for c, s in state.concepts.items()}
    sections = [model.Section(o.seq, o.level, o.title, o.page) for o in outline]
    last = int(pages or max([1, *(o.page or 1 for o in outline)]))
    rows = model.turn(
        sections,
        last,
        cited,
        states,
        ctx.registry.requires,
        {c: sorted(s) for c, s in concept_sectors.items()},
    )
    return {"material": material_sha256, "registry_version": ctx.registry.version, "sections": rows}
