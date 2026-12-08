"""Shared fixtures for SRV-HABIT tests."""

from __future__ import annotations

import importlib
from datetime import UTC, date, datetime, time
from pathlib import Path
from types import ModuleType
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from ruamel.yaml import YAML

from learner.conftest import (  # noqa: F401 - shared Postgres/world fixtures
    client,
    make_world,
    pg,
    pg_container,
    scalar,
    seed_session,
)

REPO = Path(__file__).resolve().parents[3]
FIXTURES = REPO / "spec" / "fixtures" / "SRV-HABIT"
ZONE = ZoneInfo("Asia/Dubai")
BASE = date(2026, 1, 1)


def need(name: str) -> ModuleType:
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as missing:
        if missing.name and (name == missing.name or name.startswith(missing.name + ".")):
            pytest.fail(f"{name} is not implemented yet (SRV-HABIT Red)")
        raise


def fixture(name: str) -> Any:
    return YAML(typ="safe", pure=True).load((FIXTURES / name).read_text(encoding="utf-8"))


def day(offset: int) -> date:
    return date.fromordinal(BASE.toordinal() + offset)


def instant(offset: int, hhmm: str) -> datetime:
    hour, minute = (int(part) for part in hhmm.split(":"))
    return datetime.combine(day(offset), time(hour, minute), tzinfo=ZONE).astimezone(UTC)


@pytest.fixture
async def habit_world(pg: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:  # noqa: F811
    """Mount Habit locally while A6 owns production route/migration registries."""
    migration_registry = importlib.import_module("reader.db")
    app_registry = importlib.import_module("reader.api.app")
    habit_migrations = REPO / "server" / "src" / "reader" / "habit" / "migrations"
    monkeypatch.setattr(migration_registry, "VERSION_LOCATIONS",
                        [*migration_registry.VERSION_LOCATIONS, habit_migrations])
    habit_routes = need("reader.habit.routes").ROUTES
    monkeypatch.setattr(app_registry, "ROUTES", (*app_registry.ROUTES, *habit_routes))
    world = await make_world(pg, tmp_path)
    try:
        yield world
    finally:
        await world.engine.dispose()
