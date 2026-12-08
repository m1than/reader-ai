"""Payload checks shared by `append` and the process's secret set (SRV-EVENTS FR-EVENTS-40, -42).

Every `Jobs` the process builds adds its resolved secret values here (FR-EVENTS-42): the set only grows
during a process's life, so the api and each worker lane check exactly what their own `enqueue` checks. Tests
clear it through `reset_secret_values`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Final

from pydantic import BaseModel

from reader.config import Secret

MAX_SAFE_INT: Final = 2**53 - 1  # TypeScript's `number` holds every int up to here exactly (FR-EVENTS-40)
PAYLOAD_LIMIT_BYTES: Final = 4096  # structural: payloads carry ids, counts and codes (FR-EVENTS-42)

_SECRETS: set[str] = set()


def add_secret_values(values: Iterable[str]) -> None:
    _SECRETS.update(v for v in values if v)


def reset_secret_values() -> None:
    _SECRETS.clear()


def secret_values() -> frozenset[str]:
    return frozenset(_SECRETS)


def contains_secret_instance(value: Any) -> bool:
    if isinstance(value, Secret):
        return True
    if isinstance(value, Mapping):
        return any(contains_secret_instance(k) or contains_secret_instance(v) for k, v in value.items())
    if isinstance(value, list | tuple | set | frozenset):
        return any(contains_secret_instance(v) for v in value)
    if isinstance(value, BaseModel):
        return any(contains_secret_instance(getattr(value, name)) for name in type(value).model_fields)
    return False


def strings_of(value: Any) -> list[str]:
    """Every string of a JSON value, keys included."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for k, v in value.items() for s in (k, *strings_of(v))]
    if isinstance(value, list):
        return [s for v in value for s in strings_of(v)]
    return []


def ints_of(value: Any) -> list[int]:
    if type(value) is int:
        return [value]
    if isinstance(value, dict):
        return [i for v in value.values() for i in ints_of(v)]
    if isinstance(value, list):
        return [i for v in value for i in ints_of(v)]
    return []
