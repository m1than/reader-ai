"""The part hook (SRV-EXPORT FR-EXPORT-9): parts of the archive that other modules build — SRV-KB's findings,
sectors, links and registry (`kb`), SRV-RECALL's cards and reviews (`recall`). Each part is declared here with
its module and the archive paths it owns; a part whose module does not exist yet is pending."""

from __future__ import annotations

import importlib
import uuid
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Final

from sqlalchemy.ext.asyncio import AsyncConnection

from . import formats


class PartRefused(Exception):
    """A part's restore found its input invalid; the import is refused `part_invalid`."""


@dataclass(frozen=True)
class Part:
    """What a part module exports as `PART`. Every callable filters on `owner_id`."""

    export: Callable[[AsyncConnection, uuid.UUID], Awaitable[Mapping[str, bytes]]]
    counts: Callable[[AsyncConnection, uuid.UUID], Awaitable[Mapping[str, int]]]
    empty: Callable[[AsyncConnection, uuid.UUID], Awaitable[bool]]
    restore: Callable[[AsyncConnection, uuid.UUID, Mapping[str, bytes]], Awaitable[None]]


@dataclass(frozen=True)
class Declared:
    module: str
    prefixes: tuple[str, ...]


DECLARED: Mapping[str, Declared] = {
    "kb": Declared("reader.kb.archive", ("knowledge/", "sectors.json", "kb/")),
    "recall": Declared("reader.recall.archive", ("recall/",)),
}
CHECKS: Final[Mapping[str, Callable[[Mapping[str, bytes]], list[formats.Problem]]]] = {
    "kb": formats.check_kb,
    "recall": formats.check_recall,
}


def load() -> tuple[dict[str, Part], tuple[str, ...]]:
    """(available parts by name, pending names). A missing module (or its missing package) is pending; any
    other import error propagates."""
    available: dict[str, Part] = {}
    pending: list[str] = []
    for name, declared in DECLARED.items():
        try:
            module = importlib.import_module(declared.module)
        except ModuleNotFoundError as missing:
            gone = missing.name or ""
            if gone and (declared.module == gone or declared.module.startswith(gone + ".")):
                pending.append(name)
                continue
            raise
        part = getattr(module, "PART", None)
        if not isinstance(part, Part):
            raise TypeError(f"{declared.module}.PART is not a reader.export.parts.Part")
        available[name] = part
    return available, tuple(pending)
