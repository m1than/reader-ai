"""SRV-LESSON graded-item reads against Postgres (FR-LESSON-34, graded_cells_revision).

@trace FR-LESSON-34 VEC-LESSON-4
"""

from __future__ import annotations

import hashlib
import uuid
from pathlib import Path
from typing import Any

import pytest

from .conftest import F01, Pg, course_and_lesson, need, world, write
from .test_graded_items import as_dict, graded, graded_bytes

pytestmark = pytest.mark.anyio
F01_SHA = hashlib.sha256(F01).hexdigest()


async def _sql(w: Any, sql: str, **params: Any) -> None:
    from sqlalchemy import text

    async with w.engine.begin() as conn:
        await conn.execute(text(sql), params)


async def _items(w: Any, handle: str, course: uuid.UUID) -> list[Any]:
    store = need("reader.lessons.store")
    async with w.engine.connect() as conn:
        result: list[Any] = await store.graded_items(conn, w.blobs, w.users[handle], course)
        return result


async def _of(w: Any, handle: str, lesson: uuid.UUID | str, sha: str) -> Any:
    store = need("reader.lessons.store")
    async with w.engine.connect() as conn:
        return await store.graded_items_of(conn, w.blobs, w.users[handle], lesson, sha)


async def test_course_items_in_order_with_tombstones(pg: Pg, tmp_path: Path) -> None:
    store = need("reader.lessons.store")
    w = await world(pg, tmp_path)
    course, first = await course_and_lesson(w, "ivan", 1)
    async with w.engine.begin() as conn:
        second = await store.ensure_lesson(conn, w.users["ivan"], course, 2, "Second")
        third = await store.ensure_lesson(conn, w.users["ivan"], course, 3, "Third")
        await store.ensure_lesson(conn, w.users["ivan"], course, 4, "No revision yet")
    sha, _ = await write(w, "ivan", second, graded_bytes())
    await write(w, "ivan", first, graded_bytes())
    await write(w, "ivan", third, graded_bytes())
    expected = graded()["expected"]["items"]

    items = await _items(w, "ivan", course)
    lessons = [(first, 1)] * 6 + [(second, 2)] * 6 + [(third, 3)] * 6
    assert [(i.lesson_id, i.ordinal) for i in items] == lessons
    assert {i.sha256 for i in items} == {sha}
    assert [as_dict(i.item) for i in items] == expected * 3

    await _sql(w, "UPDATE lessons SET skipped_at = now() WHERE id = :id", id=second)
    await _sql(w, "UPDATE lessons SET deleted_at = now() WHERE id = :id", id=third)
    assert [i.lesson_id for i in await _items(w, "ivan", course)] == [first] * 6

    # The current revision decides (FR-LESSON-4): F01 written after the graded notebook has no item.
    await write(w, "ivan", first, F01)
    assert await _items(w, "ivan", course) == []
    await w.engine.dispose()


async def test_course_of_another_owner_or_deleted_is_empty(pg: Pg, tmp_path: Path) -> None:
    w = await world(pg, tmp_path)
    course, lesson = await course_and_lesson(w, "ivan")
    await write(w, "ivan", lesson, graded_bytes())
    assert len(await _items(w, "ivan", course)) == 6
    assert await _items(w, "anna", course) == []
    assert await _items(w, "ivan", uuid.uuid4()) == []
    await _sql(w, "UPDATE courses SET deleted_at = now(), position = NULL WHERE id = :id", id=course)
    assert await _items(w, "ivan", course) == []
    await w.engine.dispose()


async def test_revision_items_any_revision(pg: Pg, tmp_path: Path) -> None:
    w = await world(pg, tmp_path)
    course, lesson = await course_and_lesson(w, "ivan", 3)
    sha, _ = await write(w, "ivan", lesson, graded_bytes())
    await write(w, "ivan", lesson, F01)
    expected = graded()["expected"]

    old = await _of(w, "ivan", lesson, sha)
    assert old is not None
    assert (old.lesson_id, old.ordinal, old.sha256) == (lesson, 3, sha)
    assert old.teaches == tuple(expected["teaches"])
    assert old.language == expected["language"]
    assert [as_dict(i) for i in old.items] == expected["items"]

    current = await _of(w, "ivan", lesson, F01_SHA)
    assert current is not None
    assert (current.teaches, current.language, list(current.items)) == ((), None, [])

    assert await _of(w, "ivan", lesson, "0" * 64) is None
    assert await _of(w, "ivan", lesson, "not-a-sha") is None
    assert await _of(w, "ivan", "not-a-uuid", sha) is None
    assert await _of(w, "ivan", uuid.uuid4(), sha) is None
    assert await _of(w, "anna", lesson, sha) is None

    # Tombstones keep their rows and blobs: a replayed log may cite them (FR-LESSON-34).
    await _sql(w, "UPDATE lessons SET skipped_at = now() WHERE id = :id", id=lesson)
    await _sql(w, "UPDATE lessons SET deleted_at = now() WHERE id = :id", id=lesson)
    await _sql(w, "UPDATE courses SET deleted_at = now(), position = NULL WHERE id = :id", id=course)
    tomb = await _of(w, "ivan", lesson, sha)
    assert tomb is not None
    assert [as_dict(i) for i in tomb.items] == expected["items"]
    assert await _of(w, "anna", lesson, sha) is None
    await w.engine.dispose()


async def test_missing_blob_fails_closed(pg: Pg, tmp_path: Path) -> None:
    blobs = need("reader.blobs")
    w = await world(pg, tmp_path)
    course, lesson = await course_and_lesson(w, "ivan")
    sha, _ = await write(w, "ivan", lesson, graded_bytes())
    for path in w.blobs.rglob(sha):
        path.unlink()
    with pytest.raises(blobs.BlobMissing):
        await _items(w, "ivan", course)
    with pytest.raises(blobs.BlobMissing):
        await _of(w, "ivan", lesson, sha)
    await w.engine.dispose()
