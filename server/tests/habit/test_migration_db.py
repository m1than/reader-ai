"""SRV-HABIT migration contract (FR-HABIT-1)."""

# @trace FR-HABIT-1

from .conftest import need


def test_migration_is_declared() -> None:
    migration = need("reader.habit.migrations.habit_0001")
    assert migration.revision == "habit_0001"
    assert migration.depends_on == "lessons_0001"
