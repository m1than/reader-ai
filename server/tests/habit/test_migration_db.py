"""SRV-HABIT migration contract (FR-HABIT-1)."""

# @trace FR-HABIT-1

from datetime import time
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from .conftest import need, scalar


def test_migration_is_declared() -> None:
    migration = need("reader.habit.migrations.habit_0001")
    assert migration.revision == "habit_0001"
    assert migration.depends_on == "lessons_0001"


@pytest.mark.anyio
async def test_migration_creates_all_domain_tables_with_owner_restriction(habit_world: Any) -> None:
    async with habit_world.engine.connect() as conn:
        from sqlalchemy import inspect

        names = await conn.run_sync(lambda sync: inspect(sync).get_table_names())
        assert {"habit_intentions", "habit_cues", "habit_entries"} <= set(names)
        for table in ("habit_intentions", "habit_cues", "habit_entries"):
            restricted = await scalar(habit_world,
                                      "SELECT count(*) FROM information_schema.referential_constraints rc "
                                      "JOIN information_schema.key_column_usage k USING (constraint_catalog, "
                                      "constraint_schema, constraint_name) WHERE k.table_name = :table "
                                      "AND k.column_name = 'owner_id' AND rc.delete_rule = 'RESTRICT'",
                                      table=table)
            assert restricted >= 1


@pytest.mark.anyio
async def test_database_rejects_invalid_intentions_and_cross_owner_course(habit_world: Any) -> None:
    owner = habit_world.users["anna"]
    foreign_course = habit_world.courses["ivan"]
    async with habit_world.engine.begin() as conn:
        for cue_time, place, course in ((time(8, 0, 1), "Desk", habit_world.courses["anna"]),
                                        (time(8, 0), "x" * 121, habit_world.courses["anna"]),
                                        (time(8, 0), "Desk", foreign_course)):
            with pytest.raises(IntegrityError):
                async with conn.begin_nested():
                    await conn.execute(text("INSERT INTO habit_intentions "
                                            "(owner_id, course_id, cue_time, place, started_on) "
                                            "VALUES (:owner, :course, :cue_time, :place, current_date)"),
                                       {"owner": owner, "course": course, "cue_time": cue_time, "place": place})
