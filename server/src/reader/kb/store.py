"""SRV-KB store: propose a batch (FR-KB-5), the owner's G2 decision (FR-KB-6), load and review (FR-KB-7).

Every query filters on the owner. Functions run in the caller's transaction (READ COMMITTED).
"""

from __future__ import annotations

import hashlib
import uuid
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from reader.kb.registry import (
    ALIAS_CHARS,
    BATCH_ITEMS,
    LABEL_CHARS,
    SOURCE_CHARS,
    Batch,
    Drop,
    Pair,
    Registry,
    is_concept_id,
    normalize,
    view,
)

Edge = tuple[str, str, str | None]  # (concept id, requires id, source)


class KbError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Decision:
    version: int
    dropped: tuple[Drop, ...]
    restored: tuple[Drop, ...]


@dataclass(frozen=True)
class Review:
    concepts: tuple[Pair, ...]
    aliases: tuple[Pair, ...]
    edges: tuple[Edge, ...]
    dropped: tuple[Drop, ...]
    restored: tuple[Drop, ...]


def _minus(xs: Sequence[Drop], ys: Sequence[Drop]) -> tuple[Drop, ...]:
    """Multiset difference xs - ys, in the order of xs."""
    left = Counter(ys)
    out = []
    for x in xs:
        if left[x]:
            left[x] -= 1
        else:
            out.append(x)
    return tuple(out)


def _changes(before: Registry, after: Registry) -> tuple[tuple[Drop, ...], tuple[Drop, ...]]:
    return _minus(after.dropped, before.dropped), _minus(before.dropped, after.dropped)


async def _current(conn: AsyncConnection, owner_id: uuid.UUID) -> int:
    sql = "SELECT version FROM kb_registries WHERE owner_id = :o"
    return int((await conn.execute(text(sql), {"o": owner_id})).scalar() or 0)


# Constant SQL fragments only; every value is a bound parameter.
_APPROVED = " WHERE b.owner_id = :o AND b.status = 'approved' AND b.version <= :v"
_JOIN = " JOIN kb_batches b ON b.id = x.batch_id AND b.owner_id = x.owner_id"
_VERSIONS = "SELECT b.version FROM kb_batches b" + _APPROVED  # noqa: S608
_ITEMS = (
    "SELECT b.version, x.id, x.label FROM kb_concepts x" + _JOIN + _APPROVED,  # noqa: S608
    "SELECT b.version, x.alias, x.concept_id FROM kb_aliases x" + _JOIN + _APPROVED,  # noqa: S608
    "SELECT b.version, x.concept_id, x.requires_id FROM kb_edges x" + _JOIN + _APPROVED,  # noqa: S608
)


async def _batches(conn: AsyncConnection, owner_id: uuid.UUID, upto: int) -> list[Batch]:
    """The owner's approved batches with a version <= upto."""
    params = {"o": owner_id, "v": upto}
    versions = [int(v) for v in (await conn.execute(text(_VERSIONS), params)).scalars()]
    items: list[dict[int, list[Pair]]] = []
    for sql in _ITEMS:
        by_version: dict[int, list[Pair]] = {}
        for version, a, b in await conn.execute(text(sql), params):
            by_version.setdefault(int(version), []).append((a, b))
        items.append(by_version)
    return [Batch(v, *(tuple(group.get(v, ())) for group in items)) for v in versions]


async def load(conn: AsyncConnection, owner_id: uuid.UUID, version: int | None = None) -> Registry:
    current = await _current(conn, owner_id)
    if version is None:
        version = current
    elif not 0 <= version <= current:
        raise KbError("version_unknown")
    return view(await _batches(conn, owner_id, version))


def _storable(s: str) -> bool:
    """Postgres text holds no U+0000, and the driver sends UTF-8 (a lone surrogate is not encodable)."""
    try:
        s.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return "\x00" not in s


def _valid(
    current: Registry,
    lesson: bool,
    concepts: Sequence[Pair],
    aliases: Sequence[Pair],
    edges: Sequence[Edge],
) -> bool:
    ids = [c for c, _ in concepts]
    known = set(ids) | set(current.canonical)
    keys = [k for k, _ in aliases]
    pairs = [(a, b) for a, b, _ in edges]
    merges = [k for k in keys if is_concept_id(k)]
    texts = [*(label for _, label in concepts), *keys, *(s for _, _, s in edges if s is not None)]
    return (
        0 < len(concepts) + len(aliases) + len(edges) <= BATCH_ITEMS
        and all(_storable(t) for t in texts)
        and all(is_concept_id(c) and 0 < len(label) <= LABEL_CHARS for c, label in concepts)
        and all(0 < len(k) <= ALIAS_CHARS and t in known for k, t in aliases)
        and not (lesson and merges)  # a merge is the owner's own proposal
        and all(k in current.canonical for k in merges)
        and all(a in known and b in known for a, b in pairs)
        and all(s is None or len(s) <= SOURCE_CHARS for _, _, s in edges)
        and len(set(ids)) == len(ids)
        and len(set(keys)) == len(keys)
        and len(set(pairs)) == len(pairs)
    )


async def propose(
    conn: AsyncConnection,
    owner_id: uuid.UUID,
    *,
    lesson_id: uuid.UUID | None,
    concepts: Sequence[Pair],
    aliases: Sequence[Pair],
    edges: Sequence[Edge],
) -> uuid.UUID:
    """FR-KB-5: one proposed batch; `batch_invalid` writes nothing."""
    normalized = [(normalize(k), t) for k, t in aliases]
    if not _valid(await load(conn, owner_id), lesson_id is not None, concepts, normalized, edges):
        raise KbError("batch_invalid")
    if lesson_id is not None:
        mine = await conn.execute(
            text("SELECT 1 FROM lessons WHERE id = :l AND owner_id = :o"), {"l": lesson_id, "o": owner_id}
        )
        if mine.first() is None:
            raise KbError("batch_invalid")
        await withdraw(conn, owner_id, lesson_id)
    batch: uuid.UUID = (
        await conn.execute(
            text("INSERT INTO kb_batches (owner_id, lesson_id) VALUES (:o, :l) RETURNING id"),
            {"o": owner_id, "l": lesson_id},
        )
    ).scalar_one()
    base = {"b": batch, "o": owner_id}
    inserts = (
        ("INSERT INTO kb_concepts (batch_id, owner_id, id, label) VALUES (:b, :o, :x, :y)", concepts),
        (
            "INSERT INTO kb_aliases (batch_id, owner_id, alias, concept_id) VALUES (:b, :o, :x, :y)",
            normalized,
        ),
    )
    for sql, items in inserts:
        if items:
            await conn.execute(text(sql), [{**base, "x": x, "y": y} for x, y in items])
    if edges:
        await conn.execute(
            text(
                "INSERT INTO kb_edges (batch_id, owner_id, concept_id, requires_id, source)"
                " VALUES (:b, :o, :x, :y, :s)"
            ),
            [{**base, "x": x, "y": y, "s": s} for x, y, s in edges],
        )
    return batch


def _lesson_lock(lesson_id: uuid.UUID) -> int:
    """FR-EVENTS-13's form in this module's namespace: sha256's first 8 bytes, signed big-endian."""
    digest = hashlib.sha256(b"reader.kb\0" + str(lesson_id).encode("ascii")).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


_LOCK_PROPOSED = (
    "SELECT id FROM kb_batches WHERE owner_id = :o AND lesson_id = :l AND status = 'proposed'"
    " FOR UPDATE"
)
_WITHDRAW = (
    "UPDATE kb_batches SET status = 'withdrawn', decided_at = now()"
    " WHERE owner_id = :o AND lesson_id = :l AND status = 'proposed'"
)


async def withdraw(conn: AsyncConnection, owner_id: uuid.UUID, lesson_id: uuid.UUID) -> int:
    """FR-KB-10: the lesson's advisory lock, then its proposed batches FOR UPDATE, then one UPDATE."""
    await conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _lesson_lock(lesson_id)})
    params = {"o": owner_id, "l": lesson_id}
    await conn.execute(text(_LOCK_PROPOSED), params)
    return (await conn.execute(text(_WITHDRAW), params)).rowcount


@dataclass(frozen=True)
class Pending:
    id: uuid.UUID
    lesson_id: uuid.UUID | None
    lesson_title: str | None
    created_at: datetime
    concepts: int
    aliases: int
    edges: int


_PENDING = (
    "SELECT b.id, b.lesson_id, l.title, b.created_at,"
    " (SELECT count(*) FROM kb_concepts x WHERE x.batch_id = b.id AND x.owner_id = b.owner_id),"
    " (SELECT count(*) FROM kb_aliases x WHERE x.batch_id = b.id AND x.owner_id = b.owner_id),"
    " (SELECT count(*) FROM kb_edges x WHERE x.batch_id = b.id AND x.owner_id = b.owner_id)"
    " FROM kb_batches b LEFT JOIN lessons l ON l.id = b.lesson_id AND l.owner_id = b.owner_id"
    " WHERE b.owner_id = :o AND b.status = 'proposed' ORDER BY b.created_at, b.id"
)


async def pending(conn: AsyncConnection, owner_id: uuid.UUID) -> tuple[int, tuple[Pending, ...]]:
    """FR-KB-11: the current version and the owner's proposed batches, oldest first; writes nothing."""
    rows = await conn.execute(text(_PENDING), {"o": owner_id})
    batches = tuple(Pending(r[0], r[1], r[2], r[3], int(r[4]), int(r[5]), int(r[6])) for r in rows)
    return await _current(conn, owner_id), batches


async def _proposed(conn: AsyncConnection, owner_id: uuid.UUID, batch_id: uuid.UUID, lock: bool) -> None:
    """Raises `batch_not_found` or `batch_decided` unless the owner's batch is proposed; locks it if asked."""
    sql = "SELECT 1 FROM kb_batches WHERE id = :b AND owner_id = :o AND status = 'proposed'"
    params = {"b": batch_id, "o": owner_id}
    if (await conn.execute(text(sql + (" FOR UPDATE" if lock else "")), params)).first() is not None:
        return
    exists = await conn.execute(text("SELECT 1 FROM kb_batches WHERE id = :b AND owner_id = :o"), params)
    raise KbError("batch_not_found" if exists.first() is None else "batch_decided")


_REJECT = "UPDATE kb_batches SET status = 'rejected', decided_at = now() WHERE id = :b AND owner_id = :o"
_APPROVE = (
    "UPDATE kb_batches SET status = 'approved', version = :v, decided_at = now()"
    " WHERE id = :b AND owner_id = :o"
)


async def decide(
    conn: AsyncConnection, owner_id: uuid.UUID, batch_id: uuid.UUID, *, approve: bool
) -> Decision:
    """FR-KB-6: lock the batch, then the counter (approval), then one UPDATE, then read the drops."""
    await _proposed(conn, owner_id, batch_id, lock=True)
    params = {"b": batch_id, "o": owner_id}
    if not approve:
        await conn.execute(text(_REJECT), params)
        return Decision(await _current(conn, owner_id), (), ())
    version = int(
        (
            await conn.execute(
                text(
                    "INSERT INTO kb_registries (owner_id, version) VALUES (:o, 1) ON CONFLICT (owner_id)"
                    " DO UPDATE SET version = kb_registries.version + 1 RETURNING version"
                ),
                params,
            )
        ).scalar_one()
    )
    await conn.execute(
        text(_APPROVE),
        {**params, "v": version},
    )
    batches = await _batches(conn, owner_id, version)
    before = view(b for b in batches if b.version < version)
    return Decision(version, *_changes(before, view(batches)))


async def review(conn: AsyncConnection, owner_id: uuid.UUID, batch_id: uuid.UUID) -> Review:
    """FR-KB-7: a proposed batch's rows and what approving it now would drop and restore; writes nothing."""
    await _proposed(conn, owner_id, batch_id, lock=False)
    params = {"b": batch_id, "o": owner_id}

    async def rows(sql: str) -> list[tuple[str, ...]]:
        return [tuple(r) for r in await conn.execute(text(sql), params)]

    # Code-point order (COLLATE "C"), the view's order.
    mine = " WHERE batch_id = :b AND owner_id = :o"
    concepts = await rows("SELECT id, label FROM kb_concepts" + mine + ' ORDER BY id COLLATE "C"')  # noqa: S608
    aliases = await rows(
        "SELECT alias, concept_id FROM kb_aliases" + mine + ' ORDER BY alias COLLATE "C"'  # noqa: S608
    )
    edges = [
        (r.concept_id, r.requires_id, r.source)
        for r in await conn.execute(
            text(
                "SELECT concept_id, requires_id, source FROM kb_edges"  # noqa: S608
                + mine
                + ' ORDER BY concept_id COLLATE "C", requires_id COLLATE "C"'
            ),
            params,
        )
    ]
    current = await _current(conn, owner_id)
    batches = await _batches(conn, owner_id, current)
    pending = Batch(
        current + 1,
        tuple((a, b) for a, b in concepts),
        tuple((a, b) for a, b in aliases),
        tuple((a, b) for a, b, _ in edges),
    )
    dropped, restored = _changes(view(batches), view([*batches, pending]))
    return Review(pending.concepts, pending.aliases, tuple(edges), dropped, restored)
