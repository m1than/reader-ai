# @trace FR-PLAN-5, FR-PLAN-9, INV-PLAN-4
"""Course and lesson titles (amendment V.titles-data): a created plan course takes the material's display title,
read in confirm's FOR SHARE statement; lessons without an outline entry take their first heading. [db]

Synthetic rows only (no book text); heading texts carry the canary word of INV-PLAN-4.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

import pytest

from .conftest import (
    CANARY,
    MATERIAL_ID,
    PAGE_CHARS,
    PLAN_SHA,
    Pg,
    body,
    client,
    import_plan_material,
    plan_env,
)

pytestmark = pytest.mark.anyio
PLAN_COURSE = f"plan-{PLAN_SHA[:12]}"
# The outline starts on page 11: pages 1..10 have no entry before or inside them.
LATE_OUTLINE = ((1, 11, f"Chapter one {CANARY}"), (1, 21, f"Chapter two {CANARY}"))


async def _sql(env: Any, sql: str, **params: Any) -> None:
    from sqlalchemy import text

    async with env.engine.begin() as conn:
        await conn.execute(text(sql), params)


async def _confirm(c: Any, **kw: Any) -> Any:
    sha = (await c.post("/api/plans/preview", json=body(**kw))).json()["plan_sha256"]
    return await c.post("/api/plans/confirm", json=body(plan_sha256=sha, compile_first=False, **kw))


async def _course_title(env: Any) -> str:
    return str(
        await env.scalar(
            "SELECT c.title FROM courses c JOIN study_plans s ON s.course_id = c.id WHERE s.plan_course_id = :p",
            p=PLAN_COURSE,
        )
    )


async def test_lessons_without_an_entry_take_their_first_heading(
    pg: Pg, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    from pipeline.conftest import pipeline_env

    caplog.set_level(logging.INFO)
    async with pipeline_env(pg, tmp_path) as env:
        # page 1: two headings, the first in seq order wins, white space joined; page 3: a blank heading is skipped;
        # page 12 lies in a lesson with an entry, which ignores it
        await import_plan_material(
            env.engine,
            env.users["ivan"],
            outline=LATE_OUTLINE,
            headings=(
                (101, 1, "Second heading"),
                (100, 1, f"  Front\n\tmatter {CANARY} "),
                (99, 3, " \n "),
                (102, 3, f"Third {CANARY}"),
                (103, 12, f"Inside a chapter {CANARY}"),
            ),
        )
        headings = {1: f"Front matter {CANARY}", 3: f"Third {CANARY}"}
        async with client(env) as c:
            r = await c.post("/api/plans/preview", json=body())
            assert r.status_code == 200, r.text
            lessons = r.json()["lessons"]
            confirmed = await _confirm(c)
            assert confirmed.status_code == 200, confirmed.text
        early = [x for x in lessons if x["pages"][1] < 11]
        assert early and len(early) >= 2
        for x in early:
            first, last = x["pages"]
            pages = [p for p in range(first, last + 1) if p in headings]
            expected = headings[pages[0]] if pages else f"pp. {first}–{last}"
            assert x["title"] == expected, x
        assert any(x["title"].startswith("pp. ") for x in early)  # one lesson without a heading keeps its range
        assert set(headings.values()) <= {x["title"] for x in early}  # both pages' rules are exercised
        assert all(not x["title"].startswith("Inside") for x in lessons)
        stored = {
            str(r[0])
            for r in await env.rows(
                "SELECT l.title FROM lessons l JOIN course_plans p ON p.lesson_id = l.id WHERE p.plan_course_id = :p",
                p=PLAN_COURSE,
            )
        }
        assert {x["title"] for x in lessons} == stored
    assert not [r for r in caplog.records if CANARY in r.getMessage()]


async def test_a_created_course_without_an_override_takes_the_id(pg: Pg, tmp_path: Path) -> None:
    async with plan_env(pg, tmp_path) as env:
        async with client(env) as c:
            assert (await _confirm(c)).status_code == 200
        assert await _course_title(env) == MATERIAL_ID


async def test_a_created_course_takes_the_override_and_a_replan_keeps_the_owners_title(
    pg: Pg, tmp_path: Path
) -> None:
    async with plan_env(pg, tmp_path) as env:
        await _sql(env, "UPDATE materials SET title = 'Human title' WHERE sha256 = :s", s=PLAN_SHA)
        async with client(env) as c:
            assert (await _confirm(c)).status_code == 200
            assert await _course_title(env) == "Human title"
            await _sql(env, "UPDATE courses SET title = 'Owner named' WHERE title = 'Human title'")
            await _sql(env, "UPDATE materials SET title = 'Another title' WHERE sha256 = :s", s=PLAN_SHA)
            replanned = await _confirm(c, weeks=3)
            assert replanned.status_code == 200, replanned.text
            assert replanned.json()["replayed"] is False
        assert await _course_title(env) == "Owner named"


async def test_confirm_waits_for_a_rename_holding_the_material_row_then_takes_its_title(
    pg: Pg, tmp_path: Path
) -> None:
    from sqlalchemy import text

    assert len(PAGE_CHARS) == 30
    async with plan_env(pg, tmp_path) as env:
        async with client(env) as c:
            sha = (await c.post("/api/plans/preview", json=body())).json()["plan_sha256"]
            async with env.engine.connect() as renaming:
                await renaming.execute(
                    text("SELECT 1 FROM materials WHERE sha256 = :s FOR UPDATE"), {"s": PLAN_SHA}
                )
                await renaming.execute(
                    text("UPDATE materials SET title = 'Renamed meanwhile', version = version + 1 WHERE sha256 = :s"),
                    {"s": PLAN_SHA},
                )
                task = asyncio.create_task(
                    c.post("/api/plans/confirm", json=body(plan_sha256=sha, compile_first=False))
                )
                waiting = 0
                for _ in range(200):
                    waiting = await env.scalar(
                        "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock'"
                        " AND query ILIKE '%FROM materials%'"
                    )
                    if waiting or task.done():
                        break
                    await asyncio.sleep(0.02)
                assert waiting == 1, "the confirm did not wait on the material row"
                assert not task.done()
                await renaming.commit()
            r = await asyncio.wait_for(task, 10)
        assert r.status_code == 200, r.text
        assert await _course_title(env) == "Renamed meanwhile"
