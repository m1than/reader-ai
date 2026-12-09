"""SRV-EXPORT streaming: an unseekable zip written member by member in bounded chunks, with a sha256 manifest.
[unit]

@trace FR-EXPORT-3 FR-EXPORT-5 FR-EXPORT-14
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import shutil
import uuid
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import anyio
import pytest

from .conftest import need

pytestmark = pytest.mark.anyio

MATERIAL = os.urandom(3 * 1024 * 1024)
NOTEBOOK = os.urandom(2 * 1024 * 1024)


def _snapshot(archive: Any, blobs: Path, material: Path, sha: str) -> Any:
    from reader import blobs as store

    blob = store.put(blobs, NOTEBOOK)
    return archive.Snapshot(
        members=(
            ("data/library.json", b'{"courses": []}'),
            ("learner/events.jsonl", b""),
            (f"revisions/{blob}.ipynb", archive.Blob(blob)),
            (f"materials/{sha}.pdf", archive.File(material, len(MATERIAL), sha)),
        ),
        counts={"courses": 0, "materials": 1},
        parts={"kb": "pending", "recall": "pending"},
        materials=({"sha256": sha, "filename": "x.pdf", "size": len(MATERIAL), "included": True},),
        exported_at=datetime(2026, 12, 7, 10, 0, tzinfo=UTC),
    )


async def _collect(it: Any) -> list[bytes]:
    return [chunk async for chunk in it]


async def test_chunks_are_bounded_and_the_zip_verifies(tmp_path: Path) -> None:
    archive = need("reader.export.archive")
    bounds = need("reader.export.params")
    material = tmp_path / "m.pdf"
    material.write_bytes(MATERIAL)
    sha = hashlib.sha256(MATERIAL).hexdigest()
    chunks = await _collect(
        archive.stream(_snapshot(archive, tmp_path / "blobs", material, sha), tmp_path / "blobs")
    )
    assert len(chunks) >= 4
    limit = bounds.CHUNK_BYTES + bounds.CHUNK_SLACK_BYTES
    assert all(len(c) <= limit for c in chunks[:-1]), [len(c) for c in chunks]
    data = b"".join(chunks)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert z.testzip() is None
        names = z.namelist()
        assert names[-1] == "manifest.json"
        assert names[:-1] == sorted(names[:-1])
        manifest = json.loads(z.read("manifest.json"))
        assert set(manifest) == {"format", "version", "exported_at", "counts", "parts", "materials", "files"}
        assert manifest["format"] == "reader-ai-export"
        assert manifest["version"] == 1
        assert manifest["exported_at"] == "2026-12-07T10:00:00Z"
        assert set(manifest["files"]) == set(names[:-1])
        for name in names[:-1]:
            body = z.read(name)
            assert manifest["files"][name] == {"sha256": hashlib.sha256(body).hexdigest(), "size": len(body)}
        assert z.read(f"materials/{sha}.pdf") == MATERIAL
    if shutil.which("unzip"):
        path = tmp_path / "a.zip"
        path.write_bytes(data)
        run = await anyio.run_process(["unzip", "-t", str(path)], check=False)
        assert run.returncode == 0, run.stdout


async def test_the_material_is_opened_only_when_its_turn_comes(tmp_path: Path) -> None:
    archive = need("reader.export.archive")
    material = tmp_path / "late.pdf"  # does not exist when the stream starts
    sha = hashlib.sha256(MATERIAL).hexdigest()
    it = archive.stream(_snapshot(archive, tmp_path / "blobs", material, sha), tmp_path / "blobs")
    first = await it.__anext__()
    assert first
    material.write_bytes(MATERIAL)
    rest = await _collect(it)
    with zipfile.ZipFile(io.BytesIO(first + b"".join(rest))) as z:
        assert z.read(f"materials/{sha}.pdf") == MATERIAL


async def test_a_closed_body_logs_aborted(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    archive = need("reader.export.archive")
    routes = need("reader.export.routes")
    material = tmp_path / "m.pdf"
    material.write_bytes(MATERIAL)
    sha = hashlib.sha256(MATERIAL).hexdigest()
    owner = uuid.uuid4()
    caplog.set_level(logging.DEBUG)
    body = routes.body(_snapshot(archive, tmp_path / "blobs", material, sha), tmp_path / "blobs", owner)
    assert await body.__anext__()
    await body.aclose()
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("export ")]
    assert lines == [f"export failed owner={owner} code=aborted"]


@pytest.mark.parametrize("case", ["removed", "changed", "symlink"])
async def test_a_damaged_material_stops_the_stream(tmp_path: Path, case: str) -> None:
    archive = need("reader.export.archive")
    material = tmp_path / "m.pdf"
    sha = hashlib.sha256(MATERIAL).hexdigest()
    if case == "changed":
        material.write_bytes(MATERIAL[:-1] + bytes([MATERIAL[-1] ^ 1]))
    elif case == "symlink":
        target = tmp_path / "real.pdf"
        target.write_bytes(MATERIAL)
        material.symlink_to(target)
    with pytest.raises(archive.ExportFailed) as caught:
        await _collect(
            archive.stream(_snapshot(archive, tmp_path / "blobs", material, sha), tmp_path / "blobs")
        )
    assert caught.value.code == ("material_corrupt" if case == "changed" else "material_missing")
