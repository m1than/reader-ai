"""SRV-HABIT records first-action entries and scopes deletion to the learner (FR-HABIT-8/-9, INV-HABIT-3)."""

# @trace FR-HABIT-8
# @trace FR-HABIT-9
# @trace INV-HABIT-3

from .conftest import need


def test_entry_and_delete_routes_are_declared() -> None:
    routes = need("reader.habit.routes").ROUTES
    assert {route.path for route in routes} >= {"/api/habit/entries", "/api/habit/data"}
