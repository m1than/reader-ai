"""The export (SRV-EXPORT FR-EXPORT-2..6, FR-EXPORT-9): one read-only snapshot of the user's own rows, then a
zip streamed member by member in bounded chunks with a sha256 manifest written last."""

from __future__ import annotations

import contextlib
import functools
import hashlib
import json
import os
import stat
import uuid
import zipfile
from collections import defaultdict
from collections.abc import AsyncGenerator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any, BinaryIO, Final

import anyio.to_thread
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from reader import blobs
from reader.goal import export as goal_export
from reader.learner import export as learner_export

from . import counts, params, parts
from .paths import course_dirs, lesson_file, owns, valid_name


class ExportFailed(Exception):
    """An export that cannot be written; `code` is FR-EXPORT-1's or FR-EXPORT-3's."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _event_is_owned(line: bytes, owned: set[tuple[str, str]]) -> bool:
    row = json.loads(line)
    return isinstance(row, dict) and (row.get("course_id"), row.get("lesson_id")) in owned


@dataclass(frozen=True)
class Blob:
    """A notebook read from the blob store when its turn comes."""

    sha256: str


@dataclass(frozen=True)
class File:
    """A material read from its inbox file when its turn comes."""

    path: Path
    size: int
    sha256: str


Source = bytes | Blob | File


@dataclass(frozen=True)
class Snapshot:
    members: tuple[tuple[str, Source], ...]
    counts: Mapping[str, int]
    parts: Mapping[str, str]
    materials: tuple[Mapping[str, Any], ...]
    exported_at: datetime


# FR-EXPORT-4: the three line breaks of str.splitlines() that json.dumps(ensure_ascii=False) leaves raw.
_SEPARATORS: Final = (0x85, 0x2028, 0x2029)
_COURSE_COLUMNS: Final = (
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
)
_LESSON_COLUMNS: Final = (
    "id",
    "ordinal",
    "title",
    "published_sha256",
    "created_at",
    "updated_at",
    "skipped_at",
    "deleted_at",
    "version",
)
_COURSES_SQL: Final = (
    f"SELECT {', '.join(_COURSE_COLUMNS)} FROM courses WHERE owner_id = :o"  # noqa: S608 - fixed columns
    " ORDER BY created_at, id"
)
_LESSONS_SQL: Final = (
    f"SELECT course_id, {', '.join(_LESSON_COLUMNS)} FROM lessons"  # noqa: S608 - fixed columns
    " WHERE owner_id = :o ORDER BY ordinal"
)


def _plain(value: Any) -> Any:
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def _jsonb(value: Any) -> Any:
    return json.loads(value) if isinstance(value, str) else value


def escape_separators(data: bytes) -> bytes:
    """Each raw U+0085, U+2028 and U+2029 written as its JSON escape (they occur only inside JSON strings)."""
    decoded = data.decode("utf-8")
    for point in _SEPARATORS:
        decoded = decoded.replace(chr(point), "\\" + "u" + format(point, "04x"))
    return decoded.encode("utf-8")


def _dump(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8")


async def _rows(conn: AsyncConnection, sql: str, owner_id: uuid.UUID) -> list[Mapping[str, Any]]:
    return [dict(row) for row in (await conn.execute(text(sql), {"o": owner_id})).mappings().all()]


def _notes_md(title: str, notes: list[Mapping[str, Any]]) -> bytes:
    out = [f"# {title}\n\n"]
    for note in notes:
        heading = "Lesson" if note["cell_id"] is None else f"Cell {note['cell_id']}"
        out.append(f"## {heading}\n\n{note['body']}\n\n_{note['created_at'].isoformat()}_\n\n")
    return "".join(out).encode("utf-8")


def _transcript_md(title: str, day: str, questions: list[Mapping[str, Any]]) -> bytes:
    out = [f"# Tutor — {title} — {day}\n"]
    for q in questions:
        out.append(f"\n## {q['created_at'].astimezone(UTC):%H:%M:%S} · {q['state']}\n\n")
        out.append(f"**Question.** {q['question']}\n\n")
        answer = _jsonb(q["answer"]) if q["state"] == "answered" else None
        if not isinstance(answer, dict):
            out.append(f"No answer ({q['state']}).\n")
            continue
        for block in answer.get("blocks") or []:
            cited = "; ".join(
                f"{c.get('material_title')}, p. {c.get('page')}" for c in block.get("citations") or []
            )
            out.append(f"{block.get('text', '')}\n\nSources: {cited}\n\n")
    return "".join(out).encode("utf-8")


async def _blob_ok(root: Path, sha256: str) -> None:
    try:
        await anyio.to_thread.run_sync(blobs.get, root, sha256)  # hash-checked, then dropped
    except blobs.BlobMissing, blobs.BlobCorrupt, ValueError, OSError:
        raise ExportFailed("blob_unavailable") from None


def _inbox_size(path: Path) -> int | None:
    try:
        info = os.lstat(path)
    except OSError:
        return None
    return info.st_size if stat.S_ISREG(info.st_mode) else None


async def _part_files(
    conn: AsyncConnection, owner_id: uuid.UUID, available: Mapping[str, parts.Part]
) -> tuple[dict[str, bytes], dict[str, int]]:
    files: dict[str, bytes] = {}
    found: dict[str, int] = {}
    for name, part in available.items():
        prefixes = parts.DECLARED[name].prefixes
        try:
            produced = dict(await part.export(conn, owner_id))
            numbers = dict(await part.counts(conn, owner_id))
        except Exception:
            raise ExportFailed("part_invalid") from None
        if not all(
            isinstance(p, str) and isinstance(d, bytes) and valid_name(p) and owns(prefixes, p)
            for p, d in produced.items()
        ):
            raise ExportFailed("part_invalid")
        if not all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in numbers.values()):
            raise ExportFailed("part_invalid")
        try:
            problems = parts.CHECKS[name](produced)
        except Exception:
            raise ExportFailed("part_invalid") from None
        if problems:
            raise ExportFailed("part_invalid")
        files.update(produced)
        found.update({f"{name}.{k}": v for k, v in numbers.items()})
    return files, found


async def snapshot(
    engine: AsyncEngine, blobs_root: Path, owner_id: uuid.UUID, now: datetime | None = None
) -> Snapshot:
    """FR-EXPORT-2: one REPEATABLE READ, READ ONLY transaction; every query on the user's own rows."""
    available, _ = parts.load()
    async with engine.connect() as conn, conn.begin():
        await conn.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        o = owner_id
        courses = await _rows(conn, _COURSES_SQL, o)
        lessons = await _rows(conn, _LESSONS_SQL, o)
        revisions = await _rows(
            conn,
            "SELECT lesson_id, sha256, created_at FROM lesson_revisions WHERE owner_id = :o ORDER BY seq",
            o,
        )
        stages = await _rows(
            conn,
            "SELECT lesson_id, sha256, stage, provenance, created_at FROM lesson_revision_stages"
            " WHERE owner_id = :o ORDER BY id",
            o,
        )
        notes = await _rows(
            conn,
            "SELECT id, lesson_id, cell_id, body, created_at, updated_at FROM lesson_notes"
            " WHERE owner_id = :o AND user_id = :o ORDER BY created_at, id",
            o,
        )
        marks = await _rows(
            conn,
            "SELECT lesson_id, cell_id, created_at FROM lesson_bookmarks WHERE owner_id = :o AND user_id = :o"
            " ORDER BY cell_id",
            o,
        )
        done = await _rows(
            conn, "SELECT lesson_id, done_at FROM lesson_progress WHERE owner_id = :o AND user_id = :o", o
        )
        questions = await _rows(
            conn,
            "SELECT id, lesson_id, question, state, answer, created_at FROM tutor_questions"
            " WHERE owner_id = :o AND cleared_at IS NULL ORDER BY created_at, id",
            o,
        )
        uploads = await _rows(
            conn, "SELECT sha256, filename, size FROM uploads WHERE owner_id = :o ORDER BY sha256", o
        )
        events = escape_separators(await learner_export.events_jsonl(conn, o))
        # Defensive owner boundary: legacy/corrupt learner rows may point at rows owned by
        # another account. Such events cannot be included in a portable archive.
        owned = await conn.execute(
            text("SELECT c.id AS course_id, l.id AS lesson_id FROM courses c"
                 " JOIN lessons l ON l.course_id = c.id AND l.owner_id = c.owner_id"
                 " WHERE c.owner_id = :o"),
            {"o": o},
        )
        owned_pairs = {(str(r["course_id"]), str(r["lesson_id"])) for r in owned.mappings().all()}
        events = b"".join(
            line + b"\n"
            for line in events.splitlines()
            if line and _event_is_owned(line, owned_pairs)
        )
        diagnoses = await learner_export.diagnoses_md(conn, o)
        goals = escape_separators(await goal_export.goals_jsonl(conn, o))
        part_files, part_counts = await _part_files(conn, o, available)
        found = {**await counts.core(conn, o), **part_counts}

    by_lesson: dict[str, dict[uuid.UUID, list[Mapping[str, Any]]]] = {
        key: defaultdict(list) for key in ("revisions", "stages", "notes", "bookmarks")
    }
    for key, rows in (("revisions", revisions), ("stages", stages), ("notes", notes), ("bookmarks", marks)):
        for row in rows:
            by_lesson[key][row["lesson_id"]].append(row)
    done_at = {row["lesson_id"]: row["done_at"] for row in done}
    lessons_of: dict[uuid.UUID, list[Mapping[str, Any]]] = defaultdict(list)
    for lesson in lessons:
        lessons_of[lesson["course_id"]].append(lesson)

    library: dict[str, list[Any]] = {"courses": []}
    for course in courses:
        library["courses"].append(
            {
                **{k: _plain(course[k]) for k in _COURSE_COLUMNS},
                "lessons": [
                    {
                        **{k: _plain(le[k]) for k in _LESSON_COLUMNS},
                        "revisions": [
                            {"sha256": r["sha256"], "created_at": _plain(r["created_at"])}
                            for r in by_lesson["revisions"][le["id"]]
                        ],
                        "stages": [
                            {
                                "sha256": s["sha256"],
                                "stage": s["stage"],
                                "provenance": _jsonb(s["provenance"]),
                                "created_at": _plain(s["created_at"]),
                            }
                            for s in by_lesson["stages"][le["id"]]
                        ],
                        "notes": [
                            {k: _plain(n[k]) for k in ("id", "cell_id", "body", "created_at", "updated_at")}
                            for n in by_lesson["notes"][le["id"]]
                        ],
                        "bookmarks": [
                            {"cell_id": b["cell_id"], "created_at": _plain(b["created_at"])}
                            for b in by_lesson["bookmarks"][le["id"]]
                        ],
                        "done_at": _plain(done_at.get(le["id"])),
                    }
                    for le in lessons_of[course["id"]]
                ],
            }
        )

    for sha in sorted({r["sha256"] for r in revisions}):
        await _blob_ok(blobs_root, sha)

    members: dict[str, Source] = {
        "data/library.json": _dump(library),
        "learner/events.jsonl": events,
        "learner/diagnoses.md": diagnoses,
        "learner/goals.jsonl": goals,
        **{f"revisions/{sha}.ipynb": Blob(sha) for sha in {r["sha256"] for r in revisions}},
    }
    dirs = course_dirs((c["id"], c["title"]) for c in courses)
    titles = {le["id"]: le["title"] for le in lessons}
    for course in courses:
        if course["deleted_at"] is not None:
            continue
        for le in lessons_of[course["id"]]:
            if le["deleted_at"] is not None:
                continue
            name = f"{dirs[course['id']]}/{lesson_file(le['ordinal'], le['title'])}"
            history = by_lesson["stages"][le["id"]]
            shown = le["published_sha256"] or (history[-1]["sha256"] if history else None)
            if shown is not None:
                members[f"lessons/{name}.ipynb"] = Blob(shown)
            if by_lesson["notes"][le["id"]]:
                members[f"notes/{name}.md"] = _notes_md(le["title"], by_lesson["notes"][le["id"]])
    by_day: dict[tuple[uuid.UUID, str], list[Mapping[str, Any]]] = defaultdict(list)
    for q in questions:
        by_day[(q["lesson_id"], q["created_at"].astimezone(UTC).date().isoformat())].append(q)
    for (lesson_id, day), group in by_day.items():
        members[f"transcripts/{day}-{lesson_id}.md"] = _transcript_md(titles.get(lesson_id, ""), day, group)
    materials: list[Mapping[str, Any]] = []
    for upload in uploads:
        path = blobs_root / "inbox" / f"{upload['sha256']}.pdf"
        size = _inbox_size(path)
        materials.append(
            {
                "sha256": upload["sha256"],
                "filename": upload["filename"],
                "size": int(upload["size"]),
                "included": size is not None,
            }
        )
        if size is not None:
            members[f"materials/{upload['sha256']}.pdf"] = File(path, size, upload["sha256"])
    for name, data in part_files.items():
        if name in members:
            raise ExportFailed("part_invalid")
        members[name] = data
    found["materials"] = sum(1 for name in members if name.startswith("materials/"))
    return Snapshot(
        members=tuple(sorted(members.items())),
        counts=found,
        parts={name: "included" if name in available else "pending" for name in parts.DECLARED},
        materials=tuple(materials),
        exported_at=(now or datetime.now(UTC)).astimezone(UTC),
    )


class _Sink:
    """An unseekable file object: zipfile writes local headers with data descriptors (no `tell`)."""

    def __init__(self) -> None:
        self.buffer = bytearray()

    def write(self, data: bytes) -> int:
        self.buffer += data
        return len(data)

    def flush(self) -> None:
        return None

    def take(self) -> bytes:
        out = bytes(self.buffer)
        self.buffer.clear()
        return out


def _info(name: str, when: datetime) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, date_time=when.timetuple()[:6])
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    return info


def _open_material(path: Path) -> BinaryIO:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        raise ExportFailed("material_missing") from None
    return os.fdopen(fd, "rb")


async def _pieces(source: Source, root: Path) -> AsyncGenerator[bytes]:
    step = params.CHUNK_BYTES
    if isinstance(source, File):
        handle = await anyio.to_thread.run_sync(_open_material, source.path)
        try:
            while piece := await anyio.to_thread.run_sync(handle.read, step):
                yield piece
        finally:
            handle.close()
        return
    if isinstance(source, Blob):
        try:
            data = await anyio.to_thread.run_sync(blobs.get, root, source.sha256)
        except blobs.BlobMissing, blobs.BlobCorrupt, OSError:
            raise ExportFailed("blob_unavailable") from None
    else:
        data = source
    for start in range(0, len(data), step):
        yield data[start : start + step]


def manifest_bytes(snap: Snapshot, files: Mapping[str, Mapping[str, Any]]) -> bytes:
    doc = {
        "format": params.FORMAT,
        "version": params.VERSION,
        "exported_at": snap.exported_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "counts": dict(snap.counts),
        "parts": dict(snap.parts),
        "materials": [dict(m) for m in snap.materials],
        "files": dict(files),
    }
    return json.dumps(doc, sort_keys=True, ensure_ascii=False, indent=2).encode("utf-8")


async def stream(snap: Snapshot, blobs_root: Path) -> AsyncGenerator[bytes]:
    """FR-EXPORT-3: members sorted by path, manifest last; a chunk is yielded after every piece."""
    sink = _Sink()
    archive = zipfile.ZipFile(sink, "w", zipfile.ZIP_DEFLATED)  # type: ignore[call-overload]
    files: dict[str, Mapping[str, Any]] = {}
    writer: IO[bytes] | None = None
    try:
        for name, source in [*sorted(snap.members, key=lambda m: m[0]), ("manifest.json", None)]:
            data: Source = manifest_bytes(snap, files) if source is None else source
            large = isinstance(data, File) and data.size > zipfile.ZIP64_LIMIT
            opener = functools.partial(archive.open, _info(name, snap.exported_at), "w", force_zip64=large)
            opened = await anyio.to_thread.run_sync(opener)
            writer = opened
            digest, size = hashlib.sha256(), 0
            # aclosing: a cancelled stream closes the material's file at once, not at finalization.
            async with contextlib.aclosing(_pieces(data, blobs_root)) as pieces:
                async for piece in pieces:
                    digest.update(piece)
                    size += len(piece)
                    await anyio.to_thread.run_sync(opened.write, piece)
                    if chunk := sink.take():
                        yield chunk
            if isinstance(data, File) and (digest.hexdigest() != data.sha256 or size != data.size):
                raise ExportFailed("material_corrupt")
            await anyio.to_thread.run_sync(opened.close)
            if source is not None:
                files[name] = {"sha256": digest.hexdigest(), "size": size}
            if source is not None and (chunk := sink.take()):
                yield chunk
        await anyio.to_thread.run_sync(archive.close)
    except BaseException:
        # A stopped stream: finish the zip into the sink, which is dropped, so nothing is left to garbage
        # collection (no await here: the generator may be closing).
        if writer is not None:
            with contextlib.suppress(Exception):
                writer.close()
        with contextlib.suppress(Exception):
            archive.close()
        raise
    yield sink.take()
