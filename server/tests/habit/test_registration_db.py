"""SRV-HABIT's routes and migrations reach the application through the declared registries (FR-HABIT-12, FR-AUTH-51)."""

# @trace FR-HABIT-12
# @trace FR-AUTH-51

import re
from typing import Any

import pytest

from .conftest import REPO, client, need, scalar

TESTS = REPO / "server" / "tests" / "habit"


def test_habit_routers_and_migrations_are_declared_after_their_neighbours() -> None:
    app = need("reader.api.app")
    db = need("reader.db")
    routers = list(app.ROUTERS)
    assert routers.index("reader.habit.routes") == routers.index("reader.recall.routes") + 1
    assert routers[routers.index("reader.habit.routes") + 1] == "reader.export.routes"
    locations = [str(path) for path in db.VERSION_LOCATIONS]
    habit = next(i for i, path in enumerate(locations) if path.endswith("/habit/migrations"))
    assert locations[habit - 1].endswith("/recall/migrations")
    assert locations[habit + 1].endswith("/mcp/migrations")


@pytest.mark.anyio
async def test_the_declared_app_serves_habit_routes_behind_the_session_guard(habit_world: Any) -> None:
    course = habit_world.courses["anna"]
    async with client(habit_world, None) as anonymous:
        response = await anonymous.get("/api/habit/plan", params={"course_id": str(course)})
    assert response.status_code == 401, response.text
    async with client(habit_world, "anna") as signed_in:
        response = await signed_in.get("/api/habit/plan", params={"course_id": str(course)})
    assert response.status_code == 200, response.text


@pytest.mark.anyio
async def test_the_migrated_database_holds_the_habit_tables(habit_world: Any) -> None:
    assert await scalar(habit_world, "SELECT count(*) FROM habit_intentions") == 0
    assert await scalar(habit_world, "SELECT count(*) FROM habit_cues") == 0
    assert await scalar(habit_world, "SELECT count(*) FROM habit_entries") == 0


def test_habit_tests_patch_neither_registry() -> None:
    for path in TESTS.rglob("*.py"):
        if path.name == "test_registration_db.py":
            continue
        source = path.read_text(encoding="utf-8")
        assert not re.search(r"monkeypatch\.setattr\([^)]*\b(VERSION_LOCATIONS|ROUTES)\b", source), path
        assert not re.search(r"['\"](VERSION_LOCATIONS|ROUTES)['\"]", source), path
