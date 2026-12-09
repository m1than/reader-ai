"""The event registry, declared as data (SRV-EVENTS FR-EVENTS-40).

`EVENT_MODULES` lists the modules that export `EVENT_KINDS: tuple[EventKind, ...]`. They are imported inside
`load_registry`, never at import time of `reader.events`, so a kind module may import `EventKind` without a
cycle.
"""

from __future__ import annotations

import importlib
import re
import types
import typing
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import ModuleType
from typing import Any, Final, Literal
from uuid import UUID

from pydantic import BaseModel

from reader.config import Secret

EVENT_MODULES: Final[tuple[str, ...]] = (
    "reader.events.dev",
    "reader.notify.events",  # SRV-NOTIFY FR-NOTIFY-16 (paired, SRV-EVENTS FR-EVENTS-40)
    "reader.ingest.events",  # SRV-INGEST FR-INGEST-52 (B4 wiring, FR-EVENTS-50)
    "reader.pipeline.events",  # SRV-PIPELINE FR-PIPELINE-43..45 (B4 wiring, FR-EVENTS-50)
    "reader.habit.events",  # SRV-HABIT FR-HABIT-10 (B4 wiring, FR-EVENTS-50)
)
NAME_PATTERN: Final = re.compile(r"[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+")
NAME_MAX: Final = 64
SCALARS: Final = (str, int, bool, UUID)


class EventError(Exception):
    """A rejected event; `code` is fixed text, never a value from the payload."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class EventKind:
    name: str
    payload: type[BaseModel]
    notify: bool = False  # whether SRV-NOTIFY may deliver it


Registry = Mapping[str, EventKind]


def pascal(name: str) -> str:
    """The generated type name's stem: `dev.ping` -> `DevPing`; splits on `.` and `_` (FR-EVENTS-47)."""
    return "".join(part.capitalize() for part in re.split(r"[._]", name))


def _is_scalar(annotation: Any) -> bool:
    if annotation in SCALARS:
        return True
    if typing.get_origin(annotation) is Literal:
        return all(isinstance(arg, str) for arg in typing.get_args(annotation))
    return False


def _is_value(annotation: Any) -> bool:
    """A scalar, or `list[S]` of a scalar S."""
    if _is_scalar(annotation):
        return True
    return typing.get_origin(annotation) is list and len(typing.get_args(annotation)) == 1 and _is_scalar(
        typing.get_args(annotation)[0]
    )


def _is_union(annotation: Any) -> bool:
    return isinstance(annotation, types.UnionType) or typing.get_origin(annotation) is typing.Union


def _field_is_allowed(annotation: Any) -> bool:
    if _is_union(annotation):
        args = typing.get_args(annotation)
        others = [arg for arg in args if arg is not type(None)]
        return len(others) == 1 and len(args) == 2 and _is_value(others[0])
    return _is_value(annotation)


def _mentions_secret(annotation: Any, seen: set[int]) -> bool:
    if isinstance(annotation, type) and issubclass(annotation, Secret):
        return True
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        if id(annotation) in seen:
            return False
        seen.add(id(annotation))
        return any(_mentions_secret(f.annotation, seen) for f in annotation.model_fields.values())
    return any(_mentions_secret(arg, seen) for arg in typing.get_args(annotation))


def _check_payload(model: type[BaseModel]) -> None:
    if model.model_config.get("extra") != "forbid":
        raise EventError("event_payload_not_forbid")
    for field in model.model_fields.values():
        if _mentions_secret(field.annotation, set()):
            raise EventError("secret_in_payload")
        if not _field_is_allowed(field.annotation):
            raise EventError("event_payload_type")


def _module_kinds(module: str | ModuleType) -> tuple[EventKind, ...]:
    loaded = importlib.import_module(module) if isinstance(module, str) else module
    return tuple(loaded.EVENT_KINDS)


def load_registry(modules: Iterable[str | ModuleType] = EVENT_MODULES) -> Registry:
    """Build the registry from the declared modules; each refusal raises `EventError` with its code."""
    by_name: dict[str, EventKind] = {}
    stems: dict[str, str] = {}
    for module in modules:
        for kind in _module_kinds(module):
            if len(kind.name) > NAME_MAX or not NAME_PATTERN.fullmatch(kind.name):
                raise EventError("event_kind_name")
            if kind.name in by_name:
                raise EventError("event_kind_duplicate")
            stem = pascal(kind.name)
            if stems.get(stem, kind.name) != kind.name:
                raise EventError("event_kind_collision")
            stems[stem] = kind.name
            _check_payload(kind.payload)
            by_name[kind.name] = kind
    return by_name


_INTEGRATED: Registry | None = None


def registry() -> Registry:
    """The integrated registry of `EVENT_MODULES`, built once per process."""
    global _INTEGRATED
    if _INTEGRATED is None:
        _INTEGRATED = load_registry()
    return _INTEGRATED
