"""SRV-EXPORT route: headers, the member list and contents, owner isolation, no secret, always available,
logs. [db]

@trace FR-EXPORT-1 FR-EXPORT-2 FR-EXPORT-4 FR-EXPORT-5 FR-EXPORT-6 FR-EXPORT-14
@trace INV-EXPORT-1 INV-EXPORT-2 INV-EXPORT-3
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import re
import secrets
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from .conftest import (
    CANARY,
    Databases,
    World,
    client,
    execute,
    export,
    make_world,
    manifest,
    members,
    need,
    rows,
    seed_canary,
    seed_full,
)

pytestmark = pytest.mark.anyio


def _iso(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    return value


async def _world(dbs: Databases, tmp_path: Path) -> World:
    return await make_world(dbs.new(), tmp_path / "a")


async def test_headers_auth_and_every_account(dbs: Databases, tmp_path: Path) -> None:
    need("reader.export.routes")
    w = await _world(dbs, tmp_path)
    await seed_full(w, "ivan")
    today = datetime.now(UTC).date().isoformat()
    async with client(w, "ivan") as c:
        r = await c.get("/api/export")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/zip"
    assert r.headers["content-disposition"] == f'attachment; filename="reader-export-ivan-{today}.zip"'
    assert r.headers["cache-control"] == "no-store"
    async with client(w, None) as c:
        r = await c.get("/api/export")
    assert r.status_code == 401
    assert r.json() == {"error": "unauthenticated"}
    # A learner with every consent flag false (INV-EXPORT-3), and an unsafe handle → `user`.
    await execute(w, "UPDATE users SET consent_evaluation = false, consent_tuning = false")
    async with client(w, "anna") as c:
        r = await c.get("/api/export")
    assert r.status_code == 200
    await execute(w, "UPDATE users SET handle = 'Anna.X' WHERE handle = 'anna'")
    w.users["Anna.X"] = w.users["anna"]
    async with client(w, "Anna.X") as c:
        r = await c.get("/api/export")
    assert r.status_code == 200
    assert r.headers["content-disposition"] == f'attachment; filename="reader-export-user-{today}.zip"'


async def test_member_list_and_contents(dbs: Databases, tmp_path: Path) -> None:
    paths = need("reader.export.paths")
    w = await _world(dbs, tmp_path)
    s = await seed_full(w, "ivan")
    data = await export(w, "ivan")
    files = members(data)
    courses = await rows(w, "SELECT id, title FROM courses WHERE owner_id = :o", o=w.users["ivan"])
    dirs = paths.course_dirs([(r["id"], r["title"]) for r in courses])
    main, archived = dirs[s.courses["main"]], dirs[s.courses["archived"]]
    today = datetime.now(UTC).date().isoformat()
    expected = {
        "data/library.json",
        "learner/events.jsonl",
        "learner/diagnoses.md",
        "learner/goals.jsonl",
        "manifest.json",
        f"lessons/{main}/01 Хеш-функции.ipynb",
        f"lessons/{main}/02 Published lesson.ipynb",
        f"lessons/{main}/03 Skipped lesson.ipynb",
        f"lessons/{archived}/01 In archived course.ipynb",
        f"notes/{main}/01 Хеш-функции.md",
        f"notes/{main}/02 Published lesson.md",
        f"transcripts/{today}-{s.lessons['l1']}.md",
        f"materials/{s.upload_with_file}.pdf",
        *(
            f"revisions/{s.shas[k]}.ipynb"
            for k in ("v1", "v2", "l2", "l2b", "skipped", "tomb", "arch", "gone1")
        ),
    }
    assert set(files) == expected
    # The revert: v1's stage is the newest, so v1 is the current revision.
    assert files[f"lessons/{main}/01 Хеш-функции.ipynb"] == files[f"revisions/{s.shas['v1']}.ipynb"]
    assert files[f"lessons/{main}/02 Published lesson.ipynb"] == files[f"revisions/{s.shas['l2']}.ipynb"]
    notes = files[f"notes/{main}/01 Хеш-функции.md"].decode()
    assert notes.startswith("# Хеш-функции\n")
    assert "## Cell f01-explain\n\nNote on a cell\n\n_" in notes
    assert "## Lesson\n\nLesson note\n\n_" in notes
    for name, body in files.items():
        if name.startswith("notes/"):
            assert b"Note on a tombstoned lesson" not in body, name
    transcript = files[f"transcripts/{today}-{s.lessons['l1']}.md"].decode()
    assert transcript.startswith(f"# Tutor — Хеш-функции — {today}\n")
    assert "**Question.** Why is SHA-256 one-way?" in transcript
    assert "Because inversion is hard." in transcript
    assert "Sources: Book, p. 12" in transcript
    for absent in ("QUOTE-", "loc:SPANID", "MODEL-NAME", "ab" * 32, "cleared"):
        assert absent not in transcript
    assert re.search(r"^## \d\d:\d\d:\d\d · answered$", transcript, re.M)
    # The manifest: every member's sha256, materials by row, no user id or handle.
    m = manifest(data)
    raw = files["manifest.json"].decode()
    assert str(w.users["ivan"]) not in raw
    assert '"ivan"' not in raw
    assert m["parts"] == {"kb": "pending", "recall": "pending"}
    assert {(x["sha256"], x["filename"], x["included"]) for x in m["materials"]} == {
        (s.upload_with_file, "own.pdf", True),
        (s.upload_without_file, "gone.pdf", False),
    }
    assert m["counts"]["materials"] == 1
    assert m["counts"]["uploads"] == 2
    assert m["counts"]["transcripts"] == 1


async def test_library_json_equals_the_rows(dbs: Databases, tmp_path: Path) -> None:
    w = await _world(dbs, tmp_path)
    await seed_full(w, "ivan")
    u = w.users["ivan"]
    library = json.loads(members(await export(w, "ivan"))["data/library.json"])
    expected_courses = []
    for c in await rows(w, "SELECT * FROM courses WHERE owner_id = :o ORDER BY created_at, id", o=u):
        lessons = []
        for le in await rows(w, "SELECT * FROM lessons WHERE course_id = :c ORDER BY ordinal", c=c["id"]):
            lid = le["id"]
            revisions = await rows(
                w, "SELECT sha256, created_at FROM lesson_revisions WHERE lesson_id = :l ORDER BY seq", l=lid
            )
            stages = await rows(
                w,
                "SELECT sha256, stage, provenance, created_at FROM lesson_revision_stages"
                " WHERE lesson_id = :l ORDER BY id",
                l=lid,
            )
            notes = await rows(
                w,
                "SELECT id, cell_id, body, created_at, updated_at FROM lesson_notes WHERE lesson_id = :l"
                " ORDER BY created_at, id",
                l=lid,
            )
            marks = await rows(
                w,
                "SELECT cell_id, created_at FROM lesson_bookmarks WHERE lesson_id = :l ORDER BY cell_id",
                l=lid,
            )
            done = await rows(w, "SELECT done_at FROM lesson_progress WHERE lesson_id = :l", l=lid)
            lessons.append(
                {
                    **{
                        k: _iso(le[k])
                        for k in (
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
                    },
                    "revisions": [{k: _iso(r[k]) for k in ("sha256", "created_at")} for r in revisions],
                    "stages": [
                        {
                            k: _iso(r[k])
                            if k != "provenance"
                            else (json.loads(r[k]) if isinstance(r[k], str) else r[k])
                            for k in ("sha256", "stage", "provenance", "created_at")
                        }
                        for r in stages
                    ],
                    "notes": [
                        {k: _iso(r[k]) for k in ("id", "cell_id", "body", "created_at", "updated_at")}
                        for r in notes
                    ],
                    "bookmarks": [{k: _iso(r[k]) for k in ("cell_id", "created_at")} for r in marks],
                    "done_at": _iso(done[0]["done_at"]) if done else None,
                }
            )
        expected_courses.append(
            {
                **{
                    k: _iso(c[k])
                    for k in (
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
                },
                "lessons": lessons,
            }
        )
    assert library == {"courses": expected_courses}
    assert len(library["courses"]) == 4


async def test_owner_isolation_and_no_secret(dbs: Databases, tmp_path: Path) -> None:
    w = await _world(dbs, tmp_path)
    await seed_full(w, "ivan")
    await seed_canary(w, "anna")
    credential = secrets.token_bytes(32)
    await execute(
        w,
        "INSERT INTO webauthn_credentials (credential_id, owner_id, public_key, sign_count, aaguid,"
        " backed_up) VALUES (:c, :o, :p, 0, :a, false)",
        c=credential,
        o=w.users["ivan"],
        p=b"PUBLIC-KEY-" + secrets.token_bytes(16),
        a=uuid.uuid4(),
    )
    need("reader.export.routes")
    from reader.auth.policy import SESSION_COOKIE

    async with client(w, "ivan") as c:
        token = c.cookies[SESSION_COOKIE]
        r = await c.get("/api/export")
    assert r.status_code == 200
    raw = bytes(r.content)
    files = members(raw)
    for name, body in files.items():
        assert CANARY.encode() not in body, name
        for secret in (
            token.encode(),
            credential,
            base64.urlsafe_b64encode(credential).rstrip(b"="),
            w.pg.password.encode(),
            b"PUBLIC-KEY-",
        ):
            assert secret not in body, name
    for secret in (token.encode(), w.pg.password.encode()):
        assert secret not in raw
    # Every id the archive carries is one of ivan's rows.
    own = {
        str(r["id"])
        for r in await rows(
            w,
            "SELECT id FROM courses WHERE owner_id = :o UNION SELECT id FROM lessons WHERE owner_id = :o"
            " UNION SELECT id FROM lesson_notes WHERE owner_id = :o"
            " UNION SELECT id FROM learner_events WHERE owner_id = :o"
            " UNION SELECT session_id FROM learner_events WHERE owner_id = :o AND session_id IS NOT NULL",
            o=w.users["ivan"],
        )
    }
    carried = set(
        re.findall(
            r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
            (files["data/library.json"] + files["learner/events.jsonl"]).decode(),
        )
    )
    assert carried
    assert carried <= own
    # Positive control: anna's archive does carry her canary, in each kind of member.
    theirs = members(await export(w, "anna"))
    found = {name.split("/")[0] for name, body in theirs.items() if CANARY.encode() in body}
    assert {"data", "revisions", "lessons", "notes", "transcripts", "learner", "materials"} <= found


async def test_a_missing_blob_answers_500_before_any_byte(dbs: Databases, tmp_path: Path) -> None:
    need("reader.export.routes")
    w = await _world(dbs, tmp_path)
    s = await seed_full(w, "ivan")
    sha = s.shas["v2"]
    (w.blobs / "sha256" / sha[:2] / sha).unlink()
    async with client(w, "ivan") as c:
        r = await c.get("/api/export")
    assert r.status_code == 500
    assert r.json() == {"error": "blob_unavailable"}


async def test_concurrent_and_aborted_exports(dbs: Databases, tmp_path: Path) -> None:
    need("reader.export.routes")
    w = await _world(dbs, tmp_path)
    await seed_full(w, "ivan")
    async with client(w, "ivan") as c:
        first, second = await asyncio.gather(c.get("/api/export"), c.get("/api/export"))
        assert (first.status_code, second.status_code) == (200, 200)
        async with c.stream("GET", "/api/export") as r:
            async for _ in r.aiter_raw():
                break
        r = await c.get("/api/export")
    assert r.status_code == 200


async def test_log_lines_carry_no_title_or_text(
    dbs: Databases, tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    need("reader.export.routes")
    w = await _world(dbs, tmp_path)
    s = await seed_full(w, "ivan")
    owner = str(w.users["ivan"])
    seeded = ("Хеш-функции", "Main course", "Note on a cell", "Why is SHA-256", "own.pdf")
    caplog.set_level(logging.DEBUG)
    await export(w, "ivan")
    done = [r.getMessage() for r in caplog.records if r.getMessage().startswith("export ")]
    assert len(done) == 1
    assert re.fullmatch(rf"export done owner={owner} files=\d+ bytes=\d+", done[0])
    # A stream stopped by a material that disappears after the snapshot (the stream opens it with os.open).
    caplog.clear()
    real_open = os.open

    def failing_open(path: Any, *args: Any, **kwargs: Any) -> int:
        if str(path).endswith(f"{s.upload_with_file}.pdf"):
            raise FileNotFoundError(2, "gone")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(os, "open", failing_open)
    with pytest.raises(Exception):  # noqa: B017, PT011 - the stream ends early; the client sees the transport fail
        await export(w, "ivan")
    monkeypatch.undo()
    failed = [r.getMessage() for r in caplog.records if r.getMessage().startswith("export ")]
    assert failed == [f"export failed owner={owner} code=material_missing"]
    # A 500 before the first byte.
    caplog.clear()
    sha = s.shas["v2"]
    (w.blobs / "sha256" / sha[:2] / sha).unlink()
    async with client(w, "ivan") as c:
        assert (await c.get("/api/export")).status_code == 500
    failed = [r.getMessage() for r in caplog.records if r.getMessage().startswith("export ")]
    assert failed == [f"export failed owner={owner} code=blob_unavailable"]
    text = caplog.text
    for value in seeded:
        assert value not in text
