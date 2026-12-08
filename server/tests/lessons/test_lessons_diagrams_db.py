"""SRV-LESSON diagrams over Postgres (diagram_revision FR-LESSON-2, FR-LESSON-4 step 2b and the revert
exception, FR-LESSON-34): VEC-LESSON-5's base and cases written through the store, the stored sha256 and
the graded reads. [db]

@trace FR-LESSON-2 FR-LESSON-4 FR-LESSON-34
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml import YAML
from sqlalchemy import text

from .conftest import F01, FIXTURES, Pg, apply_ops, course_and_lesson, need, refusal, scalar, world, write

pytestmark = pytest.mark.anyio
VEC: dict[str, Any] = YAML(typ="safe", pure=True).load(
    (FIXTURES / "diagrams.yaml").read_text(encoding="utf-8")
)
CASES: dict[str, dict[str, Any]] = {c["id"]: c for c in VEC["cases"]}
EXPLAIN = "f01-explain"
LAB = "f01-lab"
BLOCK = VEC["expected"]["block"]
MARKER = "```mermaid reader-diagram\nflowchart LR\n```"


def base_data(ops: list[dict[str, Any]] | None = None) -> bytes:
    """F01 with VEC-LESSON-5's base diagrams, then `ops` (RFC 6902; the case's own ops)."""
    doc = apply_ops(json.loads(F01), VEC["base_ops"] + list(ops or []))
    return json.dumps(doc, ensure_ascii=False).encode("utf-8")


def joined(source: Any) -> str:
    return "".join(source) if isinstance(source, list) else str(source)


def cell(doc: dict[str, Any], cell_id: str) -> dict[str, Any]:
    return next(c for c in doc["cells"] if c["id"] == cell_id)


def stored(w: Any, sha: str) -> bytes:
    blobs = need("reader.blobs")
    data: bytes = blobs.get(w.blobs, sha)
    return data


async def _revisions(w: Any, lesson: Any) -> int:
    return int(await scalar(w.engine, "SELECT count(*) FROM lesson_revisions WHERE lesson_id = :l", l=lesson))


async def test_write_stores_the_block_of_the_cell_that_shows_the_diagram(pg: Pg, tmp_path: Path) -> None:
    w = await world(pg, tmp_path)
    try:
        _, lesson = await course_and_lesson(w, "ivan")
        sha, created = await write(w, "ivan", lesson, base_data())
        assert created
        blob = stored(w, sha)
        assert hashlib.sha256(blob).hexdigest() == sha  # FR-LESSON-2: the sha256 of the bytes read back
        original = joined(cell(json.loads(F01), EXPLAIN)["source"])
        assert joined(cell(json.loads(blob), EXPLAIN)["source"]) == original + "\n\n" + BLOCK
    finally:
        await w.engine.dispose()


async def test_the_stored_bytes_written_again_are_the_same_revision(pg: Pg, tmp_path: Path) -> None:
    w = await world(pg, tmp_path)
    try:
        _, lesson = await course_and_lesson(w, "ivan")
        sha, _ = await write(w, "ivan", lesson, base_data())
        assert await write(w, "ivan", lesson, stored(w, sha)) == (sha, False)
    finally:
        await w.engine.dispose()


@pytest.mark.parametrize("case", ["stale-block-rewritten", "block-in-a-cell-without-diagram-removed"])
async def test_a_stale_block_is_rewritten_and_a_stray_block_removed(
    pg: Pg, tmp_path: Path, case: str
) -> None:
    w = await world(pg, tmp_path)
    try:
        _, lesson = await course_and_lesson(w, "ivan")
        base_sha, _ = await write(w, "ivan", lesson, base_data())
        sha, created = await write(w, "ivan", lesson, base_data(CASES[case]["ops"]))
        assert (sha, created) == (base_sha, False)  # stored_like: base
    finally:
        await w.engine.dispose()


async def test_a_code_cell_holding_the_fence_is_untouched(pg: Pg, tmp_path: Path) -> None:
    w = await world(pg, tmp_path)
    try:
        _, lesson = await course_and_lesson(w, "ivan")
        ops = CASES["fence-in-a-code-cell-untouched"]["ops"]
        sha, _ = await write(w, "ivan", lesson, base_data(ops))
        before = joined(cell(json.loads(base_data(ops)), LAB)["source"])
        assert "```mermaid reader-diagram" in before
        assert joined(cell(json.loads(stored(w, sha)), LAB)["source"]) == before
    finally:
        await w.engine.dispose()


async def test_a_dangling_or_doubly_shown_diagram_is_refused_and_nothing_is_written(
    pg: Pg, tmp_path: Path
) -> None:
    w = await world(pg, tmp_path)
    try:
        _, lesson = await course_and_lesson(w, "ivan")
        await write(w, "ivan", lesson, base_data())
        before = await _revisions(w, lesson)
        for name in ("cell-names-no-diagram", "two-cells-show-one-diagram"):
            assert await refusal(write(w, "ivan", lesson, base_data(CASES[name]["ops"]))) == "cell_schema"
        assert await _revisions(w, lesson) == before
    finally:
        await w.engine.dispose()


async def test_a_legacy_revision_reverts_to_its_exact_bytes(pg: Pg, tmp_path: Path) -> None:
    """FR-LESSON-4: a revert writes the requested saved bytes without normalization; the returned sha256, the
    revert step's sha256, the requested revision's sha256 and the bytes read back all agree."""
    from reader.lessons import store

    manage = need("reader.lessons.manage")
    schema = need("reader.lessons.schema")
    w = await world(pg, tmp_path)
    try:
        _, lesson = await course_and_lesson(w, "ivan")
        legacy = json.loads(F01)
        explain = cell(legacy, EXPLAIN)
        explain["source"] = (
            joined(explain["source"]) + "\n\n" + MARKER
        )  # a stale block in a historical revision
        validated = schema.validate(json.dumps(legacy, ensure_ascii=False).encode("utf-8"))
        need("reader.blobs").put(w.blobs, validated.canonical)  # the pre-revision write path: no step 2b
        async with w.engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO lesson_revisions (owner_id, lesson_id, sha256, byte_size, cell_count)"
                    " VALUES (:o, :l, :s, :b, :c)"
                ),
                {
                    "o": w.users["ivan"],
                    "l": lesson,
                    "s": validated.sha256,
                    "b": len(validated.canonical),
                    "c": validated.cell_count,
                },
            )
            await conn.execute(
                text(
                    "INSERT INTO lesson_revision_stages (owner_id, lesson_id, sha256, stage, provenance)"
                    " VALUES (:o, :l, :s, 'draft', CAST('{}' AS jsonb))"
                ),
                {"o": w.users["ivan"], "l": lesson, "s": validated.sha256},
            )
        old = validated.sha256
        assert MARKER in joined(cell(json.loads(validated.canonical), EXPLAIN)["source"])
        new, _ = await write(w, "ivan", lesson, json.dumps(legacy, ensure_ascii=False).encode("utf-8"))
        assert new != old
        assert MARKER not in joined(cell(json.loads(stored(w, new)), EXPLAIN)["source"])  # step 2b strips it
        async with w.engine.begin() as conn:
            result = await manage.revert_lesson(conn, w.blobs, w.users["ivan"], lesson, {"sha256": old})
        assert result == {"applied": True, "latest_sha256": old}
        async with w.engine.connect() as conn:
            assert await store.current_sha256(conn, lesson) == old  # the revert step's sha256
        assert stored(w, old) == validated.canonical  # the exact saved bytes, no normalization
        assert MARKER in joined(cell(json.loads(stored(w, old)), EXPLAIN)["source"])
    finally:
        await w.engine.dispose()


async def test_graded_items_of_returns_the_diagrams_and_the_graph_keys(pg: Pg, tmp_path: Path) -> None:
    store = need("reader.lessons.store")
    w = await world(pg, tmp_path)
    try:
        _, lesson = await course_and_lesson(w, "ivan")
        sha, _ = await write(w, "ivan", lesson, base_data())
        async with w.engine.connect() as conn:
            revision = await store.graded_items_of(conn, w.blobs, w.users["ivan"], lesson, sha)
        assert revision is not None
        want = VEC["expected"]["cell_diagrams"][0]
        (got,) = revision.diagrams
        assert (got.diagram_id, got.cell_id, got.concept) == (
            want["diagram_id"],
            want["cell_id"],
            want["concept"],
        )
        assert (list(got.nodes), [list(e) for e in got.edges], list(got.blank)) == (
            want["nodes"],
            want["edges"],
            want["blank"],
        )
        items = {(i.cell_id, i.item_id): i for i in revision.items}
        for expected in VEC["expected"]["graph_items"]:
            item = items[(expected["cell_id"], expected["item_id"])]
            if expected["graph"] is None:
                assert item.graph is None
            else:
                nodes, key = item.graph
                assert (list(nodes), [list(p) for p in key]) == (
                    expected["graph"]["nodes"],
                    expected["graph"]["key"],
                )
    finally:
        await w.engine.dispose()
