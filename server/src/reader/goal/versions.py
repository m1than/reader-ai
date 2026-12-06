"""Which goal version is current (SRV-GOAL FR-GOAL-13). Pure."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any


def current[Row: Mapping[str, Any]](rows: Iterable[Row]) -> Row | None:
    """Among the non-draft rows, the highest `version` is current iff its state is `approved`."""
    newest: Row | None = None
    for row in rows:
        if row["state"] == "draft":
            continue
        if newest is None or row["version"] > newest["version"]:
            newest = row
    return newest if newest is not None and newest["state"] == "approved" else None
