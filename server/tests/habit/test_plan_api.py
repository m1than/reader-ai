"""SRV-HABIT plan and tracker route contract (FR-HABIT-4)."""

# @trace FR-HABIT-4

from .conftest import need


def test_plan_and_tracker_handlers_are_declared() -> None:
    routes = need("reader.habit.routes").ROUTES
    assert {route.path for route in routes} >= {"/api/habit/plan", "/api/habit/tracker"}
