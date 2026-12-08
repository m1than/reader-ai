"""SRV-EXPORT import refusals: archive reading, library, revision, event, goal, conflict and count checks;
each refusal writes nothing. [db]

@trace FR-EXPORT-7 FR-EXPORT-12 FR-EXPORT-14
"""

from __future__ import annotations

import json
import logging
import secrets
import struct
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from .conftest import (
    Databases,
    World,
    counts,
    course,
    events,
    execute,
    export,
    lesson,
    make_world,
    members,
    need,
    notebook,
    refused,
    relist,
    rezip,
    scalar,
    seed_full,
    write,
)

pytestmark = pytest.mark.anyio


async def _base(dbs: Databases, tmp_path: Path) -> tuple[World, World, dict[str, bytes]]:
    """(source world A with ivan seeded, scratch world B, the archive's members)."""
    a = await make_world(dbs.new(), tmp_path / "a")
    await seed_full(a, "ivan")
    files = members(await export(a, "ivan"))
    b = await make_world(dbs.new(), tmp_path / "b")
    return a, b, files


def _no_blob(w: World) -> None:
    root = w.blobs / "sha256"
    assert not root.exists() or not any(p.is_file() for p in root.rglob("*"))


def _library(files: dict[str, bytes], change: Callable[[dict[str, Any]], None]) -> dict[str, bytes]:
    library = json.loads(files["data/library.json"])
    change(library)
    out = dict(files)
    out["data/library.json"] = json.dumps(library, sort_keys=True, ensure_ascii=False).encode()
    return relist(out)


def _lines(
    files: dict[str, bytes], name: str, change: Callable[[list[dict[str, Any]]], None]
) -> dict[str, bytes]:
    lines = [json.loads(x) for x in files[name].decode().split("\n") if x]
    change(lines)
    out = dict(files)
    out[name] = "".join(json.dumps(x, sort_keys=True, ensure_ascii=False) + "\n" for x in lines).encode()
    return relist(out)


def _patch_size(data: bytes, name: str, size: int) -> bytes:
    """Rewrite `name`'s uncompressed size in its local and central headers."""
    raw = bytearray(data)
    encoded = name.encode()
    for signature, offset in ((b"PK\x03\x04", 22), (b"PK\x01\x02", 24)):
        start = 0
        while (at := raw.find(signature, start)) != -1:
            name_at = at + (30 if signature == b"PK\x03\x04" else 46)
            length = struct.unpack_from("<H", raw, at + (26 if signature == b"PK\x03\x04" else 28))[0]
            if bytes(raw[name_at : name_at + length]) == encoded:
                struct.pack_into("<I", raw, at + offset, size)
            start = at + 4
    return bytes(raw)


def _course(lib: dict[str, Any], title: str) -> dict[str, Any]:
    found: dict[str, Any] = next(c for c in lib["courses"] if c["title"] == title)
    return found


def _first_stage_lesson(lib: dict[str, Any]) -> dict[str, Any]:
    found: dict[str, Any] = next(le for c in lib["courses"] for le in c["lessons"] if le["stages"])
    return found


async def test_archive_level_refusals(
    dbs: Databases, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    params = need("reader.export.params")
    _, b, files = await _base(dbs, tmp_path)
    lib = next(n for n in files if n.startswith("revisions/"))
    cases: list[tuple[str, dict[str, bytes] | bytes]] = [
        ("archive_invalid", b"not a zip at all"),
        ("member_name", relist({**files, "foo/x": b"x"})),
        ("member_name", relist({**files, "../x": b"x"})),
        ("member_name", relist({**files, "/abs": b"x"})),
        ("member_name", relist({**files, "notes/a\\b.md": b"x"})),
        ("member_name", relist({**files, "notes/a\x01b.md": b"x"})),
        ("member_name", relist({**files, "notes/dir/": b""})),
        ("member_unlisted", {**files, "notes/extra.md": b"x"}),
        ("member_missing", {k: v for k, v in files.items() if k != lib}),
        ("sha256_mismatch", {**files, lib: files[lib][:-2] + b" }"}),
        (
            "format_version",
            {
                **files,
                "manifest.json": json.dumps({**json.loads(files["manifest.json"]), "version": 2}).encode(),
            },
        ),
        (
            "archive_invalid",
            {
                **files,
                "manifest.json": json.dumps(
                    {
                        **json.loads(files["manifest.json"]),
                        "parts": {"kb": "pending", "recall": "pending", "x": "pending"},
                    }
                ).encode(),
            },
        ),
        ("archive_invalid", {k: v for k, v in files.items() if k != "manifest.json"}),
    ]
    for n, (code, archive) in enumerate(cases):
        path = tmp_path / f"case{n}.zip"
        if isinstance(archive, bytes):
            path.write_bytes(archive)
        else:
            rezip(archive, path)
        assert await refused(b, "ivan", path) == code, (n, code)
    # A duplicate member (zipfile warns but writes it).
    path = tmp_path / "dup.zip"
    rezip(files, path)
    import zipfile

    with pytest.warns(UserWarning, match="Duplicate name"), zipfile.ZipFile(path, "a") as z:
        z.writestr("data/library.json", files["data/library.json"])
    assert await refused(b, "ivan", path) == "member_name"
    # Header sizes against the listed size: larger is member_too_large; a header smaller than the deflate
    # stream never reads past it (the CRC or the sha256 fails).
    listed = json.loads(files["manifest.json"])
    smaller = dict(files)
    smaller["manifest.json"] = json.dumps(
        {
            **listed,
            "files": {
                **listed["files"],
                lib: {**listed["files"][lib], "size": listed["files"][lib]["size"] - 1},
            },
        }
    ).encode()
    assert await refused(b, "ivan", rezip(smaller, tmp_path / "big.zip")) == "member_too_large"
    patched = _patch_size(
        rezip(smaller, tmp_path / "p.zip").read_bytes(), lib, listed["files"][lib]["size"] - 1
    )
    (tmp_path / "short.zip").write_bytes(patched)
    assert await refused(b, "ivan", tmp_path / "short.zip") in ("archive_invalid", "sha256_mismatch")
    # The bounds, made small: the end record's count and central-directory size, a material's listed size.
    whole = rezip(files, tmp_path / "whole.zip")
    monkeypatch.setattr(params, "MEMBERS_MAX", 3)
    assert await refused(b, "ivan", whole) == "archive_invalid"
    monkeypatch.undo()
    monkeypatch.setattr(params, "CENTRAL_DIRECTORY_MAX_BYTES", 10)
    assert await refused(b, "ivan", whole) == "archive_invalid"
    monkeypatch.undo()
    monkeypatch.setattr(params, "MATERIAL_MAX_BYTES", 10)
    assert await refused(b, "ivan", whole) == "member_too_large"
    monkeypatch.undo()
    data_size = sum(e["size"] for n, e in listed["files"].items() if not n.startswith("materials/"))
    monkeypatch.setattr(params, "DATA_TOTAL_MAX_BYTES", data_size - 1)
    assert await refused(b, "ivan", whole) == "member_too_large"
    monkeypatch.undo()
    # library.json above the parse bound, with the manifest under it.
    assert len(files["data/library.json"]) > len(files["manifest.json"])
    monkeypatch.setattr(params, "MEMBER_READ_MAX_BYTES", len(files["manifest.json"]))
    assert await refused(b, "ivan", whole) == "member_too_large"
    monkeypatch.undo()
    _no_blob(b)


def _end(data: bytes) -> int:
    at = data.rfind(b"PK\x05\x06")
    assert at != -1
    return at


async def test_the_end_record_is_checked_before_the_directory(
    dbs: Databases, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    params = need("reader.export.params")
    _, b, files = await _base(dbs, tmp_path)
    honest = rezip(files, tmp_path / "honest.zip").read_bytes()
    count = len(files)
    # The classic record's entry count above the bound; the members themselves are under it.
    raw = bytearray(honest)
    at = _end(honest)
    struct.pack_into("<HH", raw, at + 8, count + 5, count + 5)
    (tmp_path / "count.zip").write_bytes(bytes(raw))
    monkeypatch.setattr(params, "MEMBERS_MAX", count + 1)
    assert await refused(b, "ivan", tmp_path / "count.zip") == "archive_invalid"
    monkeypatch.undo()
    # A Zip64 record and locator (zipfile reads them whenever the locator is there) declaring more entries
    # than the bound, beside a classic record with small, non-sentinel fields.
    at = _end(honest)
    directory, offset = struct.unpack_from("<II", honest, at + 12)
    record_at = at
    record = struct.pack(
        "<4sQ2H2L4Q",
        b"PK\x06\x06",
        44,
        45,
        45,
        0,
        0,
        params.MEMBERS_MAX + 1,
        params.MEMBERS_MAX + 1,
        directory,
        offset,
    )
    locator = struct.pack("<4sLQL", b"PK\x06\x07", 0, record_at, 1)
    (tmp_path / "zip64.zip").write_bytes(honest[:at] + record + locator + honest[at:])
    assert await refused(b, "ivan", tmp_path / "zip64.zip") == "archive_invalid"
    # A member name holding NUL: zipfile cuts `filename` at it.
    named = rezip(relist({**files, "notes/aXb.md": b"x"}), tmp_path / "nul.zip").read_bytes()
    (tmp_path / "nul.zip").write_bytes(named.replace(b"notes/aXb.md", b"notes/a\x00b.md"))
    assert await refused(b, "ivan", tmp_path / "nul.zip") == "member_name"
    _no_blob(b)


async def test_library_revision_event_and_goal_refusals(dbs: Databases, tmp_path: Path) -> None:
    _, b, files = await _base(dbs, tmp_path)

    def dup_ordinal(lib: dict[str, Any]) -> None:
        lessons = _course(lib, "Main course: hashes")["lessons"]
        lessons[1]["ordinal"] = lessons[0]["ordinal"]

    def dup_note(lib: dict[str, Any]) -> None:
        notes = next(le for c in lib["courses"] for le in c["lessons"] if len(le["notes"]) >= 2)["notes"]
        notes[1]["id"] = notes[0]["id"]

    def dup_revision(lib: dict[str, Any]) -> None:
        le = _first_stage_lesson(lib)
        le["revisions"].append(dict(le["revisions"][0]))

    def same_title(lib: dict[str, Any]) -> None:
        _course(lib, "Archived course")["title"] = "Main course: hashes"

    library_cases: list[Callable[[dict[str, Any]], None]] = [
        lambda lib: _first_stage_lesson(lib)["stages"][0].update(stage=[]),
        lambda lib: lib["courses"][0].update(extra=1),
        lambda lib: lib["courses"][0].update(id="not-a-uuid"),
        lambda lib: lib["courses"][0].update(created_at="yesterday"),
        lambda lib: lib["courses"][0].update(title="x" * 201),
        dup_ordinal,
        lambda lib: _course(lib, "Archived course").update(position=9),
        lambda lib: _first_stage_lesson(lib)["stages"][0].update(sha256="0" * 64),
        lambda lib: _first_stage_lesson(lib)["stages"][0].update(provenance={"nope": 1}),
        dup_note,
        dup_revision,
        same_title,
    ]
    for n, change in enumerate(library_cases):
        path = rezip(_library(files, change), tmp_path / f"lib{n}.zip")
        assert await refused(b, "ivan", path) == "library_invalid", n
    deep = b'{"courses": ' + b"[" * 100000 + b"]" * 100000 + b"}"
    path = rezip(relist({**files, "data/library.json": deep}), tmp_path / "deep.zip")
    assert await refused(b, "ivan", path) == "library_invalid"
    # A revisions/ member that is a valid notebook of another sha.
    name = next(n for n in files if n.startswith("revisions/"))
    path = rezip(relist({**files, name: notebook("another")}), tmp_path / "rev.zip")
    assert await refused(b, "ivan", path) == "revision_invalid"

    def dup_start(lines: list[dict[str, Any]]) -> None:
        start = next(x for x in lines if x["kind"] == "session_start")
        lines.append({**start, "id": str(uuid.uuid4())})

    event_cases: list[Callable[[list[dict[str, Any]]], None]] = [
        lambda lines: lines[0].update(course_id=str(uuid.uuid4())),
        lambda lines: lines[0].update(recorded_at="noon"),
        lambda lines: lines.append(dict(lines[0])),
        dup_start,
        lambda lines: lines[0].update(revision_sha256=["x"]),
    ]
    for n, edit in enumerate(event_cases):
        path = rezip(_lines(files, "learner/events.jsonl", edit), tmp_path / f"ev{n}.zip")
        assert await refused(b, "ivan", path) == "events_invalid", n
    _no_blob(b)
    path = rezip(
        _lines(files, "learner/goals.jsonl", lambda lines: lines[0].update(state="draft")),
        tmp_path / "goal.zip",
    )
    assert await refused(b, "ivan", path) == "goals_invalid"
    # A goals line nested too deep for the JSON parser: RecursionError, refused as goals_invalid.
    deep_line = b'{"a": ' + b"[" * 100000 + b"]" * 100000 + b"}\n"
    path = rezip(relist({**files, "learner/goals.jsonl": deep_line}), tmp_path / "deep_goal.zip")
    assert await refused(b, "ivan", path) == "goals_invalid"


async def test_target_conflict_and_count_refusals(
    dbs: Databases, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    a, b, files = await _base(dbs, tmp_path)
    whole = rezip(files, tmp_path / "whole.zip")
    # The same ids on the source instance, into another account.
    assert await refused(a, "anna", whole) == "id_conflict"
    # Counts off by one.
    m = json.loads(files["manifest.json"])
    m["counts"]["courses"] += 1
    path = rezip({**files, "manifest.json": json.dumps(m).encode()}, tmp_path / "count.zip")
    caplog.set_level(logging.DEBUG)
    caplog.clear()
    assert await refused(b, "ivan", path) == "counts_mismatch"
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("import ")]
    assert lines == [f"import refused owner={b.users['ivan']} code=counts_mismatch"]
    for seeded in ("Main course", "Хеш-функции", "Note on a cell"):
        assert seeded not in caplog.text
    # Targets holding only a learner event (on another account's lesson), only a draft goal, or a course.
    restore = need("reader.export.restore")

    async def not_empty(handle: str) -> None:
        before = await counts(b, handle)
        with pytest.raises(restore.ImportRefused) as caught:
            async with b.engine.begin() as conn:
                await restore.restore(conn, b.blobs, b.users[handle], whole)
        assert caught.value.code == "not_empty"
        assert await counts(b, handle) == before

    for handle in ("evonly", "goalonly"):
        b.users[handle] = await scalar(
            b,
            "INSERT INTO users (handle, role, webauthn_user_id, display_name, consent_evaluation,"
            " handle_skeleton) VALUES (:h, 'learner', :webauthn, :h, false, :h) RETURNING id",
            h=handle,
            webauthn=secrets.token_bytes(64),
        )
    theirs = await course(b, "anna", "Anna's course")
    their_lesson = await lesson(b, "anna", theirs, 1, "Anna's lesson")
    sha = await write(b, "anna", their_lesson, notebook("anna"))
    await events(b, "evonly", theirs, their_lesson, sha)
    await not_empty("evonly")
    await execute(
        b,
        "INSERT INTO learner_goals (owner_id, material_id, state, source)"
        " VALUES (:o, 'mat-x', 'draft', 'intake')",
        o=b.users["goalonly"],
    )
    await not_empty("goalonly")
    await course(b, "ivan", "Existing")
    await not_empty("ivan")
