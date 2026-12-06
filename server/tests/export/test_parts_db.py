"""SRV-EXPORT part hook: a part's files and counts in the archive, its restore, the export-side refusals,
and the import matrix (included or pending in the archive, by available or pending here). [db]

@trace FR-EXPORT-9 INV-EXPORT-3
"""

from __future__ import annotations

import csv
import io
import json
import sys
import types
import uuid
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from .conftest import (
    Databases,
    World,
    client,
    counts,
    execute,
    export,
    make_world,
    manifest,
    members,
    need,
    refused,
    relist,
    restore,
    rezip,
    rows,
    scalar,
    seed_full,
)

pytestmark = pytest.mark.anyio

MODULE = "export_fake_recall"
TABLE = "CREATE TABLE IF NOT EXISTS fake_cards (owner_id uuid NOT NULL, card_id text NOT NULL)"


def _csv(header: list[str], records: list[list[str]]) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(header)
    writer.writerows(records)
    return out.getvalue().encode()


def _fake(parts: Any, mode: str = "ok", received: list[Mapping[str, bytes]] | None = None) -> Any:
    from sqlalchemy import text

    async def export_(conn: Any, owner_id: uuid.UUID) -> Mapping[str, bytes]:
        if mode == "raise":
            raise RuntimeError("part failed")
        if mode == "write":
            await conn.execute(
                text("INSERT INTO fake_cards (owner_id, card_id) VALUES (:o, 'written')"), {"o": owner_id}
            )
        ids = [
            r[0]
            for r in await conn.execute(
                text("SELECT card_id FROM fake_cards WHERE owner_id = :o ORDER BY card_id"), {"o": owner_id}
            )
        ]
        files = {
            "recall/cards.csv": _csv(["card_id"], [[i] for i in ids]),
            "recall/reviews.csv": _csv(["card_id", "reviewed_at", "rating"], []),
        }
        if mode == "outside":
            files["knowledge/x.md"] = b"x"
        return files

    async def counts_(conn: Any, owner_id: uuid.UUID) -> Mapping[str, int]:
        n = (
            await conn.execute(text("SELECT count(*) FROM fake_cards WHERE owner_id = :o"), {"o": owner_id})
        ).scalar()
        return {"cards": -1 if mode == "negative" else int(n or 0)}

    async def empty_(conn: Any, owner_id: uuid.UUID) -> bool:
        n = (
            await conn.execute(text("SELECT count(*) FROM fake_cards WHERE owner_id = :o"), {"o": owner_id})
        ).scalar()
        return not n

    async def restore_(conn: Any, owner_id: uuid.UUID, files: Mapping[str, bytes]) -> None:
        if received is not None:
            received.append(dict(files))
        if mode == "refuse":
            raise parts.PartRefused("bad cards")
        reader = csv.reader(io.StringIO(files["recall/cards.csv"].decode()))
        next(reader)
        for (card,) in reader:
            await conn.execute(
                text("INSERT INTO fake_cards (owner_id, card_id) VALUES (:o, :c)"), {"o": owner_id, "c": card}
            )

    return parts.Part(export=export_, counts=counts_, empty=empty_, restore=restore_)


def _install(monkeypatch: pytest.MonkeyPatch, part: Any) -> None:
    parts = need("reader.export.parts")
    module = types.ModuleType(MODULE)
    module.PART = part  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, MODULE, module)
    declared = dict(parts.DECLARED)
    declared["recall"] = parts.Declared(MODULE, declared["recall"].prefixes)
    monkeypatch.setattr(parts, "DECLARED", declared)


async def _world(dbs: Databases, tmp_path: Path, name: str) -> World:
    w = await make_world(dbs.new(), tmp_path / name)
    await execute(w, TABLE)
    return w


async def test_real_parts_are_pending(dbs: Databases, tmp_path: Path) -> None:
    parts = need("reader.export.parts")
    assert {k: (v.module, v.prefixes) for k, v in parts.DECLARED.items()} == {
        "kb": ("reader.kb.archive", ("knowledge/", "sectors.json", "kb/")),
        "recall": ("reader.recall.archive", ("recall/",)),
    }
    available, pending = parts.load()
    assert (dict(available), tuple(sorted(pending))) == ({}, ("kb", "recall"))
    w = await make_world(dbs.new(), tmp_path / "a")
    await seed_full(w, "ivan")
    data = await export(w, "ivan")
    assert manifest(data)["parts"] == {"kb": "pending", "recall": "pending"}
    assert not [n for n in members(data) if n.startswith(("knowledge/", "sectors.json", "kb/", "recall/"))]


async def test_an_included_part_round_trips_with_exactly_its_members(
    dbs: Databases, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    parts = need("reader.export.parts")
    received: list[Mapping[str, bytes]] = []
    _install(monkeypatch, _fake(parts, received=received))
    a = await _world(dbs, tmp_path, "a")
    await seed_full(a, "ivan")
    for card in ("c1", "c2"):
        await execute(
            a, "INSERT INTO fake_cards (owner_id, card_id) VALUES (:o, :c)", o=a.users["ivan"], c=card
        )
    await execute(a, "INSERT INTO fake_cards (owner_id, card_id) VALUES (:o, 'theirs')", o=a.users["anna"])
    data = await export(a, "ivan")
    files = members(data)
    m = manifest(data)
    assert m["parts"] == {"kb": "pending", "recall": "included"}
    assert m["counts"]["recall.cards"] == 2
    assert files["recall/cards.csv"] == b"card_id\r\nc1\r\nc2\r\n"
    b = await _world(dbs, tmp_path, "b")
    path = tmp_path / "kb.zip"
    path.write_bytes(data)
    restored = await restore(b, "ivan", path)
    assert restored["recall.cards"] == 2
    assert (await counts(b, "ivan"))["recall.cards"] == 2
    assert [set(r) for r in received] == [{"recall/cards.csv", "recall/reviews.csv"}]
    assert [r["card_id"] for r in await rows(b, "SELECT card_id FROM fake_cards ORDER BY card_id")] == [
        "c1",
        "c2",
    ]


@pytest.mark.parametrize("mode", ["outside", "negative", "raise", "write"])
async def test_a_bad_part_fails_the_export_before_any_byte(
    dbs: Databases, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    parts = need("reader.export.parts")
    need("reader.export.routes")
    _install(monkeypatch, _fake(parts, mode))
    w = await _world(dbs, tmp_path, "a")
    await seed_full(w, "ivan")
    async with client(w, "ivan") as c:
        r = await c.get("/api/export")
    assert r.status_code == 500
    assert r.json() == {"error": "part_invalid"}
    if mode == "write":  # the snapshot is READ ONLY (INV-EXPORT-3)
        assert await scalar(w, "SELECT count(*) FROM fake_cards WHERE card_id = 'written'") == 0


async def test_the_import_matrix(dbs: Databases, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    parts = need("reader.export.parts")
    real = parts.DECLARED
    _install(monkeypatch, _fake(parts))
    a = await _world(dbs, tmp_path, "a")
    await seed_full(a, "ivan")
    await execute(a, "INSERT INTO fake_cards (owner_id, card_id) VALUES (:o, 'c1')", o=a.users["ivan"])
    files = members(await export(a, "ivan"))
    b = await _world(dbs, tmp_path, "b")
    included = rezip(files, tmp_path / "included.zip")
    # Included in the archive, pending here.
    monkeypatch.setattr(parts, "DECLARED", real)
    assert await refused(b, "ivan", included) == "part_unavailable"
    # Pending in the archive, but a member under its prefixes.
    m = json.loads(files["manifest.json"])
    m["parts"]["recall"] = "pending"
    stray = rezip(relist({**files, "manifest.json": json.dumps(m).encode()}), tmp_path / "stray.zip")
    assert await refused(b, "ivan", stray) == "part_invalid"
    # Included, available, but the target already holds the part's data.
    _install(monkeypatch, _fake(parts))
    await execute(b, "INSERT INTO fake_cards (owner_id, card_id) VALUES (:o, 'mine')", o=b.users["ivan"])
    from reader.export import restore as restore_mod

    with pytest.raises(restore_mod.ImportRefused) as caught:
        async with b.engine.begin() as conn:
            await restore_mod.restore(conn, b.blobs, b.users["ivan"], included)
    assert caught.value.code == "not_empty"
    await execute(b, "DELETE FROM fake_cards")
    # A restore that refuses its input.
    _install(monkeypatch, _fake(parts, "refuse"))
    assert await refused(b, "ivan", included) == "part_invalid"
    assert await scalar(b, "SELECT count(*) FROM fake_cards") == 0
