"""SRV-EXPORT round trip: export through the route, verify the zip and every sha256, import into a scratch
instance (a freshly migrated database), compare counts, the library, the current revisions, the learner
State and the goals; the import command. [db]

@trace FR-EXPORT-8 FR-EXPORT-12 FR-EXPORT-13 INV-EXPORT-4
"""

from __future__ import annotations

import hashlib
import io
import os
import shutil
import subprocess
import sys
import uuid
import zipfile
from pathlib import Path
from typing import Any

import anyio
import pytest

from .conftest import (
    LS,
    NEL,
    PS,
    Databases,
    Pg,
    World,
    client,
    counts,
    export,
    make_world,
    manifest,
    members,
    need,
    restore,
    rows,
    seed_full,
)

pytestmark = pytest.mark.anyio

SAME_BYTES = (
    "data/library.json",
    "revisions/",
    "lessons/",
    "notes/",
    "learner/events.jsonl",
    "learner/goals.jsonl",
)


async def _state(w: World, handle: str) -> Any:
    from reader.kb import registry
    from reader.learner import rules, state, store

    async with w.engine.connect() as conn:
        log = await store.load_rows(conn, w.users[handle])
    return state.replay(log, rules.load(), registry.view([])).concepts


async def _current(w: World, handle: str) -> dict[uuid.UUID, str | None]:
    from reader.lessons import store

    out: dict[uuid.UUID, str | None] = {}
    async with w.engine.connect() as conn:
        for r in await rows(w, "SELECT id FROM lessons WHERE owner_id = :o", o=w.users[handle]):
            out[r["id"]] = await store.current_sha256(conn, r["id"])
    return out


async def _goals(w: World, handle: str) -> list[Any]:
    return [
        tuple(r.values())
        for r in await rows(
            w,
            "SELECT course_id, version, state, statement, focus_lessons FROM learner_goals"
            " WHERE owner_id = :o AND state <> 'draft' ORDER BY course_id, version",
            o=w.users[handle],
        )
    ]


async def test_export_unzip_manifest_import_counts(dbs: Databases, tmp_path: Path) -> None:
    a = await make_world(dbs.new(), tmp_path / "a")
    s = await seed_full(a, "ivan")
    before = await counts(a, "ivan")
    data = await export(a, "ivan")
    archive = tmp_path / "kb.zip"
    archive.write_bytes(data)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert z.testzip() is None
    if shutil.which("unzip"):
        run = await anyio.run_process(["unzip", "-t", str(archive)], check=False)
        assert run.returncode == 0, run.stdout
    files = members(data)
    m = manifest(data)
    for name, body in files.items():
        if name != "manifest.json":
            assert m["files"][name] == {"sha256": hashlib.sha256(body).hexdigest(), "size": len(body)}
    assert m["counts"]["materials"] == sum(1 for n in files if n.startswith("materials/"))
    for raw in (LS, PS, NEL):
        assert raw.encode() not in files["learner/events.jsonl"] + files["learner/goals.jsonl"]

    b = await make_world(dbs.new(), tmp_path / "b")  # the scratch instance
    restored = await restore(b, "ivan", archive)
    after = await counts(b, "ivan")
    core = need("reader.export.counts").RESTORED
    for key in core:
        assert before[key] == m["counts"][key] == after[key] == restored[key], key
    assert (before["courses"], before["stages"], before["learner_events"]) == (4, 9, 7)

    current_a, current_b = await _current(a, "ivan"), await _current(b, "ivan")
    assert current_a == current_b
    assert current_b[s.lessons["l1"]] == s.shas["v1"]  # the revert's newest stage, not the newest revision
    assert await _state(a, "ivan") == await _state(b, "ivan")
    assert await _goals(a, "ivan") == await _goals(b, "ivan")
    statement = (await _goals(b, "ivan"))[0][3]
    assert LS in statement
    assert NEL in statement

    # Exporting the imported account gives the same bytes on the restored paths.
    again = members(await export(b, "ivan"))
    for name, body in files.items():
        if name.startswith(SAME_BYTES):
            assert again.get(name) == body, name
    assert {n for n in again if n.startswith(SAME_BYTES)} == {n for n in files if n.startswith(SAME_BYTES)}

    # A learner session opens on B for the restored current revision.
    async with client(b, "ivan") as c:
        r = await c.post(
            "/api/learner/sessions", json={"session_id": str(uuid.uuid4()), "lesson_id": str(s.lessons["l1"])}
        )
    assert r.status_code in (200, 201), r.text


def _cli(
    pg: Pg, secrets_root: Path, blobs: Path, archive: Path, handle: str
) -> subprocess.CompletedProcess[str]:
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(secrets_root.parent),
        "READER_SECRETS_ROOT": str(secrets_root),
        "READER_DB_HOST": pg.host,
        "READER_DB_PORT": str(pg.port),
        "READER_DB_USER": pg.user,
        "READER_DB_NAME": pg.database,
    }
    return subprocess.run(  # noqa: S603
        [
            sys.executable,
            "-m",
            "reader.export",
            "import",
            "--handle",
            handle,
            "--blobs",
            str(blobs),
            str(archive),
        ],
        capture_output=True,
        text=True,
        env=env,
        check=False,
        timeout=300,
    )


async def test_the_import_command(dbs: Databases, tmp_path: Path) -> None:
    need("reader.export.restore")
    a = await make_world(dbs.new(), tmp_path / "a")
    await seed_full(a, "ivan")
    before = await counts(a, "ivan")
    archive = tmp_path / "kb.zip"
    archive.write_bytes(await export(a, "ivan"))
    target = dbs.new()
    b = await make_world(target, tmp_path / "b")
    secrets_root = tmp_path / "secrets"
    secrets_root.mkdir()
    (secrets_root / "db-password").write_text(target.password, encoding="utf-8")
    run = _cli(target, secrets_root, b.blobs, archive, "ivan")
    assert run.returncode == 0, run.stderr
    core = need("reader.export.counts").RESTORED
    lines = run.stdout.splitlines()
    assert lines[-1] == "import ok"
    assert lines[:-1] == [f"{k} {before[k]} {before[k]}" for k in sorted(core)]
    again = _cli(target, secrets_root, b.blobs, archive, "ivan")
    assert again.returncode == 1
    assert again.stderr.splitlines()[-1] == "import refused not_empty"
    assert f"import refused owner={b.users['ivan']} code=not_empty" in again.stderr.splitlines()
    unknown = _cli(target, secrets_root, b.blobs, archive, "nobody")
    assert (unknown.returncode, unknown.stderr.splitlines()[-1]) == (1, "import refused user_unknown")
    bare = dbs.new()  # never migrated
    (secrets_root / "db-password").write_text(bare.password, encoding="utf-8")
    below = _cli(bare, secrets_root, b.blobs, archive, "ivan")
    assert (below.returncode, below.stderr.splitlines()[-1]) == (1, "import refused not_migrated")
    assert "Traceback" not in run.stderr + again.stderr + unknown.stderr + below.stderr
    for out in (run, again, unknown, below):
        assert target.password not in out.stdout + out.stderr
