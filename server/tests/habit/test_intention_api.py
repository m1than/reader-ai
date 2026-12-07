"""SRV-HABIT intention route contract (FR-HABIT-2)."""

# @trace FR-HABIT-2

from .conftest import need


def test_intention_handlers_are_declared() -> None:
    routes = need("reader.habit.routes").ROUTES
    assert {route.path for route in routes} >= {"/api/habit/intention"}
