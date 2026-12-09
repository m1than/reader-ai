"""The import (SRV-EXPORT FR-EXPORT-7, FR-EXPORT-9, FR-EXPORT-12): read and verify an archive without
extracting it, validate everything it restores, then insert the user's library, learner log, goals and
included parts into an account with no data, and compare the counts with the manifest's."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import struct
import uuid
import zipfile
import zlib
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Final

import anyio.to_thread
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection

from reader import blobs
from reader.goal.export import import_goals
from reader.learner import export as learner_export
from reader.learner.export import _EXPORTED as EVENT_COLUMNS
from reader.learner.store import LearnerError
from reader.lessons import schema
from reader.lessons import store as lesson_store

from . import counts, params, parts
from .paths import CORE, owns, valid_name

log = logging.getLogger(__name__)

RESTORED = counts.RESTORED


class ImportRefused(Exception):
    """A refused import; the message is the code alone (FR-EXPORT-12)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


_MANIFEST_KEYS: Final = frozenset(
    {"format", "version", "exported_at", "counts", "parts", "materials", "files"}
)
_MATERIAL_KEYS: Final = frozenset({"sha256", "filename", "size", "included"})
_COURSE_KEYS: Final = frozenset(
    {
        "id",
        "title",
        "description",
        "material_sha256",
        "created_at",
        "position",
        "archived_at",
        "deleted_at",
        "deleted_by_material",
        "version",
        "order_source",
        "last_position",
        "lessons",
    }
)
_LESSON_KEYS: Final = frozenset(
    {
        "id",
        "ordinal",
        "title",
        "published_sha256",
        "created_at",
        "updated_at",
        "skipped_at",
        "deleted_at",
        "version",
        "revisions",
        "stages",
        "notes",
        "bookmarks",
        "done_at",
    }
)
_NOTE_KEYS: Final = frozenset({"id", "cell_id", "body", "created_at", "updated_at"})
_EVENT_UUIDS: Final = ("id", "session_id", "course_id", "lesson_id", "serve_id")
_SEPARATORS: Final = (chr(0x85), chr(0x2028), chr(0x2029))
_ZIP_ERRORS: Final = (
    zipfile.BadZipFile,
    zlib.error,
    EOFError,
    NotImplementedError,
    RuntimeError,
    ValueError,
    OSError,
)
_EOCD: Final = b"PK\x05\x06"
_EOCD64: Final = b"PK\x06\x06"
_LOCATOR: Final = b"PK\x06\x07"
_TAIL: Final = 65557  # the end record (22 bytes) and the longest comment (65,535)


@dataclass(frozen=True)
class Archive:
    path: Path
    manifest: dict[str, Any]
    names: tuple[str, ...]


# ---- reading (FR-EXPORT-7) ---------------------------------------------------------------------------------


def _end_record(path: Path) -> None:
    """The end-of-central-directory record must declare at most MEMBERS_MAX entries and a central directory of
    at most CENTRAL_DIRECTORY_MAX_BYTES, read before zipfile parses the directory. As zipfile does, a Zip64
    locator right before the end record makes the Zip64 record (right before the locator) authoritative,
    whatever the classic fields say."""
    try:
        with path.open("rb") as f:
            size = f.seek(0, 2)
            start = max(0, size - _TAIL)
            f.seek(start)
            tail = f.read()
            at = tail.rfind(_EOCD)
            if at == -1 or len(tail) < at + 22:
                raise ImportRefused("archive_invalid")
            entries, directory = struct.unpack_from("<HI", tail, at + 10)
            located = start + at - 20
            if located >= 0:
                f.seek(located)
                locator = f.read(20)
            else:
                locator = b""
            if locator[:4] == _LOCATOR:
                if located < 56:
                    raise ImportRefused("archive_invalid")
                f.seek(located - 56)
                record = f.read(56)
                if record[:4] != _EOCD64:
                    raise ImportRefused("archive_invalid")
                entries, directory = struct.unpack_from("<QQ", record, 32)
            elif entries == 0xFFFF or directory == 0xFFFFFFFF:
                raise ImportRefused("archive_invalid")
    except OSError:
        raise ImportRefused("archive_invalid") from None
    if entries > params.MEMBERS_MAX or directory > params.CENTRAL_DIRECTORY_MAX_BYTES:
        raise ImportRefused("archive_invalid")


def _hex64(value: Any) -> bool:
    return blobs.is_sha256(value)


def _count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _manifest(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict) or set(raw) != _MANIFEST_KEYS:
        raise ImportRefused("archive_invalid")
    if (
        not isinstance(raw["format"], str)
        or not isinstance(raw["version"], int)
        or isinstance(raw["version"], bool)
    ):
        raise ImportRefused("archive_invalid")
    if _time(raw["exported_at"]) is None:
        raise ImportRefused("archive_invalid")
    numbers, declared, materials, files = raw["counts"], raw["parts"], raw["materials"], raw["files"]
    if not isinstance(numbers, dict) or not all(isinstance(k, str) and _count(v) for k, v in numbers.items()):
        raise ImportRefused("archive_invalid")
    if not set(RESTORED) <= set(numbers):
        raise ImportRefused("archive_invalid")
    if not isinstance(declared, dict) or set(declared) != set(parts.DECLARED):
        raise ImportRefused("archive_invalid")
    if not all(v in ("included", "pending") for v in declared.values()):
        raise ImportRefused("archive_invalid")
    if not isinstance(materials, list) or not all(
        isinstance(m, dict)
        and set(m) == _MATERIAL_KEYS
        and _hex64(m["sha256"])
        and isinstance(m["filename"], str)
        and _count(m["size"])
        and isinstance(m["included"], bool)
        for m in materials
    ):
        raise ImportRefused("archive_invalid")
    if not isinstance(files, dict) or not all(
        isinstance(v, dict) and set(v) == {"sha256", "size"} and _hex64(v["sha256"]) and _count(v["size"])
        for v in files.values()
    ):
        raise ImportRefused("archive_invalid")
    if raw["format"] != params.FORMAT or raw["version"] != params.VERSION:
        raise ImportRefused("format_version")
    return raw


def _known(name: str) -> bool:
    return owns(CORE, name) or any(owns(d.prefixes, name) for d in parts.DECLARED.values())


def _read_member(z: zipfile.ZipFile, info: zipfile.ZipInfo, listed: Mapping[str, Any], keep: bool) -> bytes:
    """The member's bytes (when `keep`, up to MEMBER_READ_MAX_BYTES), read in pieces and hash-checked."""
    if keep and info.file_size > params.MEMBER_READ_MAX_BYTES:
        raise ImportRefused("member_too_large")
    digest, size, kept = hashlib.sha256(), 0, bytearray()
    with z.open(info) as member:
        while piece := member.read(params.CHUNK_BYTES):
            size += len(piece)
            if size > info.file_size:
                raise ImportRefused("member_too_large")
            digest.update(piece)
            if keep:
                kept += piece
    if size != listed["size"] or digest.hexdigest() != listed["sha256"]:
        raise ImportRefused("sha256_mismatch")
    return bytes(kept)


def read(path: Path) -> Archive:
    """FR-EXPORT-7, in order; nothing is extracted to disk."""
    _end_record(path)
    try:
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
            if len(infos) > params.MEMBERS_MAX:
                raise ImportRefused("archive_invalid")
            names = [i.filename for i in infos]
            # orig_filename: zipfile cuts `filename` at a NUL, which FR-EXPORT-7 refuses.
            if len(set(names)) != len(names) or not all(
                i.orig_filename == i.filename and valid_name(i.filename) and _known(i.filename) for i in infos
            ):
                raise ImportRefused("member_name")
            by_name = {i.filename: i for i in infos}
            if "manifest.json" not in by_name:
                raise ImportRefused("archive_invalid")
            if by_name["manifest.json"].file_size > params.MEMBER_READ_MAX_BYTES:
                raise ImportRefused("member_too_large")
            try:
                manifest = _manifest(json.loads(z.read("manifest.json")))
            except ValueError, RecursionError:
                raise ImportRefused("archive_invalid") from None
            listed: dict[str, Any] = manifest["files"]
            if any(n not in listed for n in names if n != "manifest.json"):
                raise ImportRefused("member_unlisted")
            if any(n not in by_name for n in listed):
                raise ImportRefused("member_missing")
            data_total = 0
            for name, entry in listed.items():
                if name.startswith("materials/"):
                    if entry["size"] > params.MATERIAL_MAX_BYTES:
                        raise ImportRefused("member_too_large")
                else:
                    data_total += entry["size"]
                if by_name[name].file_size != entry["size"]:
                    raise ImportRefused("member_too_large")
            if data_total > params.DATA_TOTAL_MAX_BYTES:
                raise ImportRefused("member_too_large")
            for name, entry in listed.items():
                _read_member(z, by_name[name], entry, keep=False)
    except ImportRefused:
        raise
    except _ZIP_ERRORS:
        raise ImportRefused("archive_invalid") from None
    return Archive(path, manifest, tuple(names))


def load(archive: Archive, name: str) -> bytes:
    """One member parsed by the import, up to MEMBER_READ_MAX_BYTES, hash-checked again."""
    try:
        with zipfile.ZipFile(archive.path) as z:
            return _read_member(z, z.getinfo(name), archive.manifest["files"][name], keep=True)
    except ImportRefused:
        raise
    except (KeyError, *_ZIP_ERRORS):
        raise ImportRefused("archive_invalid") from None


# ---- validation (FR-EXPORT-12 steps 3-5) -------------------------------------------------------------------


def _uuid(value: Any) -> uuid.UUID | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = uuid.UUID(value)
    except ValueError:
        return None
    return parsed if str(parsed) == value else None


def _time(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _text_ok(value: Any, low: int, high: int) -> bool:
    return isinstance(value, str) and low <= len(value) <= high and "\x00" not in value


def _int_at_least(value: Any, low: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= low


def _no_nul(value: Any) -> bool:
    if isinstance(value, str):
        return "\x00" not in value
    if isinstance(value, list):
        return all(_no_nul(v) for v in value)
    if isinstance(value, dict):
        return all(_no_nul(k) and _no_nul(v) for k, v in value.items())
    return True


def _scalar(value: Any) -> bool:
    if isinstance(value, float):
        return math.isfinite(value)
    return value is None or isinstance(value, (bool, int, str))


def _provenance(value: Any) -> bool:
    """FR-LESSON-5's rule restated from SRV-LESSON's public constants."""
    if not isinstance(value, dict) or not set(value) <= lesson_store.PROVENANCE_KEYS:
        return False
    if not all(_scalar(v) for v in value.values()):
        return False
    try:
        compact = json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    except ValueError:
        return False
    return len(compact.encode("utf-8")) <= lesson_store.PROVENANCE_MAX_BYTES


def _check(ok: bool) -> None:
    if not ok:
        raise ImportRefused("library_invalid")


def _new_id(value: Any, ids: set[uuid.UUID]) -> None:
    """A canonical uuid not seen before among the library's courses, lessons and notes."""
    parsed = _uuid(value)
    if parsed is None or parsed in ids:
        raise ImportRefused("library_invalid")
    ids.add(parsed)


def _lesson(le: Any, ids: set[uuid.UUID]) -> None:
    _check(isinstance(le, dict) and set(le) == _LESSON_KEYS)
    _new_id(le["id"], ids)
    _check(
        _int_at_least(le["ordinal"], 1) and _text_ok(le["title"], 1, 200) and _int_at_least(le["version"], 1)
    )
    _check(_time(le["created_at"]) is not None and _time(le["updated_at"]) is not None)
    _check(
        all(v is None or _time(v) is not None for v in (le["skipped_at"], le["deleted_at"], le["done_at"]))
    )
    revisions, stages, notes, marks = le["revisions"], le["stages"], le["notes"], le["bookmarks"]
    _check(all(isinstance(x, list) for x in (revisions, stages, notes, marks)))
    _check(all(isinstance(r, dict) and set(r) == {"sha256", "created_at"} for r in revisions))
    shas = [r["sha256"] for r in revisions]
    _check(all(_hex64(s) for s in shas) and len(set(shas)) == len(shas))
    _check(all(_time(r["created_at"]) is not None for r in revisions))
    _check(
        le["published_sha256"] is None
        or (isinstance(le["published_sha256"], str) and le["published_sha256"] in shas)
    )
    for s in stages:
        _check(isinstance(s, dict) and set(s) == {"sha256", "stage", "provenance", "created_at"})
        _check(isinstance(s["sha256"], str) and s["sha256"] in shas)
        _check(isinstance(s["stage"], str) and s["stage"] in schema.STAGES and _provenance(s["provenance"]))
        _check(_time(s["created_at"]) is not None)
    for n in notes:
        _check(isinstance(n, dict) and set(n) == _NOTE_KEYS)
        _new_id(n["id"], ids)
        _check(n["cell_id"] is None or _text_ok(n["cell_id"], 1, 1 << 30))
        _check(_text_ok(n["body"], 1, 10000))
        _check(_time(n["created_at"]) is not None and _time(n["updated_at"]) is not None)
    _check(all(isinstance(b, dict) and set(b) == {"cell_id", "created_at"} for b in marks))
    cells = [b["cell_id"] for b in marks]
    _check(all(_text_ok(c, 1, 1 << 30) for c in cells) and len(set(cells)) == len(cells))
    _check(all(_time(b["created_at"]) is not None for b in marks))


def library(raw: bytes) -> list[dict[str, Any]]:
    """FR-EXPORT-12 step 3: data/library.json against FR-EXPORT-6's shape and the tables' rules. Any other
    error on this untrusted document (a value of an unexpected type, deep nesting) is `library_invalid`
    too."""
    try:
        return _library(raw)
    except ValueError, TypeError, KeyError, AttributeError, RecursionError:
        raise ImportRefused("library_invalid") from None


def _library(raw: bytes) -> list[dict[str, Any]]:
    doc = json.loads(raw.decode("utf-8"))
    _check(isinstance(doc, dict) and set(doc) == {"courses"} and isinstance(doc["courses"], list))
    _check(_no_nul(doc))
    ids: set[uuid.UUID] = set()
    positions: list[int] = []
    unsourced: list[str] = []
    for c in doc["courses"]:
        _check(isinstance(c, dict) and set(c) == _COURSE_KEYS)
        _new_id(c["id"], ids)
        _check(_text_ok(c["title"], 1, 200))
        _check(c["description"] is None or _text_ok(c["description"], 0, 2000))
        _check(c["material_sha256"] is None or _hex64(c["material_sha256"]))
        _check(_time(c["created_at"]) is not None)
        _check(all(v is None or _time(v) is not None for v in (c["archived_at"], c["deleted_at"])))
        _check(c["deleted_by_material"] is None or isinstance(c["deleted_by_material"], str))
        _check(_int_at_least(c["version"], 1) and c["order_source"] in ("plan", "manual"))
        _check(c["last_position"] is None or _int_at_least(c["last_position"], -(1 << 31)))
        hidden = c["archived_at"] is not None or c["deleted_at"] is not None
        _check((c["position"] is None) == hidden)
        if c["position"] is not None:
            _check(_int_at_least(c["position"], 1))
            positions.append(c["position"])
        if c["material_sha256"] is None and c["deleted_at"] is None:
            unsourced.append(c["title"])
        _check(isinstance(c["lessons"], list))
        ordinals = []
        for le in c["lessons"]:
            _lesson(le, ids)
            ordinals.append(le["ordinal"])
        _check(len(set(ordinals)) == len(ordinals))
    _check(len(set(positions)) == len(positions) and len(set(unsourced)) == len(unsourced))
    courses: list[dict[str, Any]] = doc["courses"]
    return courses


def _events(raw: bytes, courses: list[dict[str, Any]]) -> None:
    """FR-EXPORT-12 step 5: every line references only the archive's own courses, lessons and revisions. Any
    other error on these untrusted lines is `events_invalid` too."""
    try:
        _event_lines(raw, courses)
    except ValueError, TypeError, KeyError, AttributeError, RecursionError:
        raise ImportRefused("events_invalid") from None


def _event_lines(raw: bytes, courses: list[dict[str, Any]]) -> None:
    def refuse() -> ImportRefused:
        return ImportRefused("events_invalid")

    decoded = raw.decode("utf-8")
    if any(ch in decoded for ch in _SEPARATORS):
        raise refuse()
    lesson_of = {
        le["id"]: (c["id"], {r["sha256"] for r in le["revisions"]}) for c in courses for le in c["lessons"]
    }
    seen: set[str] = set()
    starts: Counter[tuple[str, str]] = Counter()
    for line in decoded.split("\n"):
        if not line:
            continue
        row = json.loads(line)
        if not isinstance(row, dict) or set(row) != set(EVENT_COLUMNS):
            raise refuse()
        if any(row[k] is not None and _uuid(row[k]) is None for k in _EVENT_UUIDS):
            raise refuse()
        if (
            row["id"] is None
            or row["session_id"] is None
            or row["id"] in seen
            or _time(row["recorded_at"]) is None
        ):
            raise refuse()
        seen.add(row["id"])
        found = lesson_of.get(row["lesson_id"])
        if found is None or found[0] != row["course_id"]:
            raise refuse()
        if not isinstance(row["revision_sha256"], str) or row["revision_sha256"] not in found[1]:
            raise refuse()
        if not isinstance(row["kind"], str):
            raise refuse()
        if row["kind"] in ("session_start", "session_end"):
            starts[(row["kind"], row["session_id"])] += 1
    if any(n > 1 for n in starts.values()):
        raise refuse()


# ---- the import (FR-EXPORT-12) -----------------------------------------------------------------------------


async def _rows_present(conn: AsyncConnection, owner_id: uuid.UUID) -> bool:
    row = await conn.execute(
        text(
            "SELECT EXISTS (SELECT 1 FROM courses WHERE owner_id = :o)"
            " OR EXISTS (SELECT 1 FROM lessons WHERE owner_id = :o)"
            " OR EXISTS (SELECT 1 FROM learner_events WHERE owner_id = :o)"
            " OR EXISTS (SELECT 1 FROM learner_goals WHERE owner_id = :o)"
        ),
        {"o": owner_id},
    )
    return bool(row.scalar())


def _at(value: str | None) -> datetime | None:
    return None if value is None else datetime.fromisoformat(value)


async def _insert_library(
    conn: AsyncConnection,
    blobs_root: Path,
    owner_id: uuid.UUID,
    archive: Archive,
    courses: list[dict[str, Any]],
) -> None:
    o = owner_id  # the caller holds the position lock (FR-LESSON-20)
    for c in courses:
        await conn.execute(
            text(
                "INSERT INTO courses (id, owner_id, title, description, material_sha256, created_at,"
                " position, archived_at, deleted_at, deleted_by_material, version, order_source,"
                " last_position) VALUES (:id, :o, :title, :description, :material_sha256, :created_at,"
                " :position, :archived_at, :deleted_at, :deleted_by_material, :version, :order_source,"
                " :last_position)"
            ),
            {
                **{k: c[k] for k in _COURSE_KEYS - {"lessons"}},
                "o": o,
                "id": uuid.UUID(c["id"]),
                "created_at": _at(c["created_at"]),
                "archived_at": _at(c["archived_at"]),
                "deleted_at": _at(c["deleted_at"]),
            },
        )
    lessons = [(c, le) for c in courses for le in c["lessons"]]
    for c, le in lessons:
        await conn.execute(
            text(
                "INSERT INTO lessons (id, owner_id, course_id, ordinal, title, created_at, updated_at,"
                " skipped_at, deleted_at, version) VALUES (:id, :o, :c, :ordinal, :title, :created_at,"
                " :updated_at, :skipped_at, :deleted_at, :version)"
            ),
            {
                "id": uuid.UUID(le["id"]),
                "o": o,
                "c": uuid.UUID(c["id"]),
                "ordinal": le["ordinal"],
                "title": le["title"],
                "created_at": _at(le["created_at"]),
                "updated_at": _at(le["updated_at"]),
                "skipped_at": _at(le["skipped_at"]),
                "deleted_at": _at(le["deleted_at"]),
                "version": le["version"],
            },
        )
    for _, le in lessons:
        lid = uuid.UUID(le["id"])
        for r in le["revisions"]:
            data = await anyio.to_thread.run_sync(load, archive, f"revisions/{r['sha256']}.ipynb")
            valid = schema.validate(data)
            await anyio.to_thread.run_sync(blobs.put, blobs_root, valid.canonical)
            await conn.execute(
                text(
                    "INSERT INTO lesson_revisions (owner_id, lesson_id, sha256, byte_size, cell_count,"
                    " created_at) VALUES (:o, :l, :s, :b, :n, :t)"
                ),
                {
                    "o": o,
                    "l": lid,
                    "s": r["sha256"],
                    "b": len(valid.canonical),
                    "n": valid.cell_count,
                    "t": _at(r["created_at"]),
                },
            )
        for s in le["stages"]:
            await conn.execute(
                text(
                    "INSERT INTO lesson_revision_stages (owner_id, lesson_id, sha256, stage, provenance,"
                    " created_at) VALUES (:o, :l, :s, :stage, CAST(:p AS jsonb), :t)"
                ),
                {
                    "o": o,
                    "l": lid,
                    "s": s["sha256"],
                    "stage": s["stage"],
                    "p": json.dumps(s["provenance"], separators=(",", ":"), ensure_ascii=False),
                    "t": _at(s["created_at"]),
                },
            )
        if le["published_sha256"] is not None:
            await conn.execute(
                text("UPDATE lessons SET published_sha256 = :s WHERE id = :l AND owner_id = :o"),
                {"s": le["published_sha256"], "l": lid, "o": o},
            )
        for n in le["notes"]:
            await conn.execute(
                text(
                    "INSERT INTO lesson_notes (id, owner_id, user_id, lesson_id, cell_id, body, created_at,"
                    " updated_at) VALUES (:id, :o, :o, :l, :cell, :body, :c, :u)"
                ),
                {
                    "id": uuid.UUID(n["id"]),
                    "o": o,
                    "l": lid,
                    "cell": n["cell_id"],
                    "body": n["body"],
                    "c": _at(n["created_at"]),
                    "u": _at(n["updated_at"]),
                },
            )
        for b in le["bookmarks"]:
            await conn.execute(
                text(
                    "INSERT INTO lesson_bookmarks (owner_id, user_id, lesson_id, cell_id, created_at)"
                    " VALUES (:o, :o, :l, :cell, :t)"
                ),
                {"o": o, "l": lid, "cell": b["cell_id"], "t": _at(b["created_at"])},
            )
        if le["done_at"] is not None:
            await conn.execute(
                text(
                    "INSERT INTO lesson_progress (owner_id, user_id, lesson_id, done_at)"
                    " VALUES (:o, :o, :l, :t)"
                ),
                {"o": o, "l": lid, "t": _at(le["done_at"])},
            )


async def _restore(
    conn: AsyncConnection, blobs_root: Path, owner_id: uuid.UUID, archive_path: Path
) -> dict[str, int]:
    archive = await anyio.to_thread.run_sync(read, archive_path)
    manifest = archive.manifest
    # The part matrix (FR-EXPORT-9).
    available, pending = parts.load()
    included: dict[str, tuple[parts.Part, dict[str, bytes]]] = {}
    for name, declared in parts.DECLARED.items():
        own = [n for n in archive.names if owns(declared.prefixes, n)]
        if manifest["parts"][name] == "pending":
            if own:
                raise ImportRefused("part_invalid")
            continue
        if name in pending:
            raise ImportRefused("part_unavailable")
        files = {n: await anyio.to_thread.run_sync(load, archive, n) for n in own}
        try:
            problems = parts.CHECKS[name](files)
        except Exception:
            raise ImportRefused("part_invalid") from None
        if problems:
            raise ImportRefused("part_invalid")
        included[name] = (available[name], files)
    # Step 2: an account with no data, checked under the position lock the inserts need (FR-LESSON-20), so no
    # course of the target can appear in between.
    await lesson_store.lock_positions(conn, owner_id)
    if await _rows_present(conn, owner_id):
        raise ImportRefused("not_empty")
    for part, _ in included.values():
        if not await part.empty(conn, owner_id):
            raise ImportRefused("not_empty")
    # Steps 3-5: validate everything before any write.
    courses = library(await anyio.to_thread.run_sync(load, archive, "data/library.json"))
    present = set(archive.names)
    for c in courses:
        for le in c["lessons"]:
            for r in le["revisions"]:
                name = f"revisions/{r['sha256']}.ipynb"
                if name not in present:
                    raise ImportRefused("revision_invalid")
                data = await anyio.to_thread.run_sync(load, archive, name)
                try:
                    valid = schema.validate(data)
                except Exception:
                    raise ImportRefused("revision_invalid") from None
                if valid.sha256 != r["sha256"]:
                    raise ImportRefused("revision_invalid")
    events = await anyio.to_thread.run_sync(load, archive, "learner/events.jsonl")
    _events(events, courses)
    goals = await anyio.to_thread.run_sync(load, archive, "learner/goals.jsonl")
    try:
        if any(ch in goals.decode("utf-8") for ch in _SEPARATORS):
            raise ImportRefused("goals_invalid")
    except UnicodeDecodeError:
        raise ImportRefused("goals_invalid") from None
    # Step 6: the inserts.
    try:
        await _insert_library(conn, blobs_root, owner_id, archive, courses)
        try:
            await learner_export.import_events(conn, owner_id, events)
        except LearnerError, ValueError, KeyError, TypeError:
            raise ImportRefused("events_invalid") from None
        course_map = {uuid.UUID(c["id"]): uuid.UUID(c["id"]) for c in courses}
        lesson_map = {uuid.UUID(le["id"]): uuid.UUID(le["id"]) for c in courses for le in c["lessons"]}
        try:
            await import_goals(conn, owner_id, goals, course_map, lesson_map)
        # goal's ImportRefused is a ValueError; JSON nested too deep raises RecursionError
        except (ValueError, RecursionError):
            raise ImportRefused("goals_invalid") from None
        for part, files in included.values():
            try:
                await part.restore(conn, owner_id, files)
            except parts.PartRefused:
                raise ImportRefused("part_invalid") from None
    except DBAPIError as failed:
        state = getattr(failed.orig, "sqlstate", None) or getattr(failed.orig, "pgcode", None)
        raise ImportRefused("id_conflict" if state == "23505" else "rows_invalid") from None
    # Step 7: the counts.
    found = await counts.of(conn, owner_id, {name: part for name, (part, _) in included.items()})
    part_keys = {k for k in [*manifest["counts"], *found] if k.split(".", 1)[0] in included}
    keys = [*RESTORED, *sorted(part_keys)]
    if any(found.get(k) != manifest["counts"].get(k) for k in keys):
        raise ImportRefused("counts_mismatch")
    return {k: found[k] for k in keys}


async def restore(
    conn: AsyncConnection, blobs_root: Path, owner_id: uuid.UUID, archive_path: Path
) -> dict[str, int]:
    """FR-EXPORT-12 in the caller's transaction; a refusal raises ImportRefused and writes nothing once the
    caller rolls back."""
    try:
        restored = await _restore(conn, blobs_root, owner_id, archive_path)
    except ImportRefused as refused:
        log.warning("import refused owner=%s code=%s", owner_id, refused.code)
        raise
    log.info("import done owner=%s", owner_id)
    return restored
