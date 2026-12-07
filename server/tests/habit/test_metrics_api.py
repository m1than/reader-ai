"""SRV-HABIT exposes its habit metrics route (FR-HABIT-7)."""

# @trace FR-HABIT-7

from .conftest import need


def test_metrics_route_is_declared() -> None:
    routes = need("reader.habit.routes").ROUTES
    assert ("GET", "/api/habit/metrics") in {(route.method, route.path) for route in routes}
