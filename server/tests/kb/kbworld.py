"""Helpers for the SRV-KB revision 2 [db] tests: a migrated world (users ivan, owner, and anna,
learner, with a lesson each, through test_routes_db.make_world), materials sealed as active packs
(tests/ingest/packseed.py), and the store and port modules through `need()` so a Red run fails per
test."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import text

from .conftest import need

SHA_A = "a" * 64
SHA_B = "b" * 64


def kb() -> Any:
    return need("reader.kb.findings")


def model() -> Any:
    return need("reader.kb.model")


async def add_material(
    engine: Any,
    owner: uuid.UUID,
    sha: str,
    spans: Sequence[tuple[int, str]],
    outline: Sequence[tuple[int, str, int | None]] = (),
    pages: int | None = None,
    license_: str | None = None,
) -> list[tuple[str, str]]:
    """A material whose ingest is sealed as its active pack; returns (locator, quote_sha256) per span."""
    from ingest.packseed import seal

    async with engine.begin() as conn:
        material = (
            await conn.execute(
                text(
                    "INSERT INTO materials (owner_id, sha256, config_id, page_count)"
                    " VALUES (:o, :s, :c, :n) RETURNING id"
                ),
                {"o": owner, "s": sha, "c": "m-" + sha[:12], "n": pages or max(p for p, _ in spans)},
            )
        ).scalar_one()
        ingest = (
            await conn.execute(
                text(
                    "INSERT INTO ingests (owner_id, material_id, converter_version, artifact_id,"
                    " span_count, outline_count, outline_source, pages_without_text)"
                    " VALUES (:o, :m, 'test-1', :a, :n, 0, 'headings', '{}')"
                    " RETURNING id"
                ),
                {"o": owner, "m": material, "a": "0" * 64, "n": len(spans)},
            )
        ).scalar_one()
        for seq, (page, body) in enumerate(spans):
            await conn.execute(
                text(
                    "INSERT INTO material_spans (ingest_id, owner_id, seq, page, kind, text, x0, y0, x1, y1)"
                    " VALUES (:i, :o, :q, :p, 'text', :t, 0, 0, 0, 0)"
                ),
                {"i": ingest, "o": owner, "q": seq, "p": page, "t": body},
            )
        for seq, (level, title, page) in enumerate(outline):
            await conn.execute(
                text(
                    "INSERT INTO material_outline (ingest_id, owner_id, seq, level, title, page)"
                    " VALUES (:i, :o, :q, :l, :t, :p)"
                ),
                {"i": ingest, "o": owner, "q": seq, "l": level, "t": title, "p": page},
            )
        pid = await seal(conn, owner, ingest, sha)
        if license_ is not None:
            from reader.ingest import manifest, overlays

            oid = await overlays.build_profile(conn, owner, pid, {"license": license_, "language": "en"})
            seq_, top = await manifest.head(conn, owner)
            elements = {e["pack_id"]: dict(e["overlays"]) for e in top["packs"]}
            elements[pid]["profile"] = oid
            await manifest.append(conn, owner, seq_, manifest.make_entry(elements), "test_fixture")
        rows = await conn.execute(
            text("SELECT locator, quote_sha256 FROM material_spans WHERE ingest_id = :i ORDER BY seq"),
            {"i": ingest},
        )
        return [(str(r[0]), str(r[1])) for r in rows]


async def deactivate(engine: Any, owner: uuid.UUID, sha: str) -> None:
    """A head entry without the material's pack (SRV-INGEST manifest)."""
    from reader.ingest import manifest, packs

    async with engine.begin() as conn:
        seq, top = await manifest.head(conn, owner)
        elements = {
            e["pack_id"]: dict(e["overlays"])
            for e in top["packs"]
            if await packs.material_of(conn, owner, e["pack_id"]) != sha
        }
        await manifest.append(conn, owner, seq, manifest.make_entry(elements), "test_fixture")


async def reactivate(engine: Any, owner: uuid.UUID, sha: str) -> None:
    from ingest.packseed import activate_pack

    async with engine.begin() as conn:
        pid = (
            await conn.execute(
                text(
                    "SELECT pack_id FROM base_packs WHERE owner_id = :o AND material_sha256 = :s"
                    " ORDER BY sealed_at DESC"
                    " LIMIT 1"
                ),
                {"o": owner, "s": sha},
            )
        ).scalar_one()
        await activate_pack(conn, owner, pid)


async def new(engine: Any, owner: uuid.UUID, **over: Any) -> uuid.UUID:
    args: dict[str, Any] = {
        "kind": "conclusion",
        "body": "My own claim.",
        "origin": "learner",
        "citations": [],
        "sectors": ["crypto"],
    }
    args.update(over)
    async with engine.begin() as conn:
        found: uuid.UUID = await kb().create_finding(conn, owner, model().NewFinding(**args))
    return found


async def sectors(engine: Any, owner: uuid.UUID, *items: tuple[str, str], origin: str = "user") -> None:
    async with engine.begin() as conn:
        await kb().add_sectors(conn, owner, list(items), origin=origin)


async def rows(engine: Any, sql: str, **params: Any) -> list[tuple[Any, ...]]:
    async with engine.connect() as conn:
        return [tuple(r) for r in await conn.execute(text(sql), params)]
