"""Append on the caller's transaction and the published reads of `events` (SRV-EVENTS FR-EVENTS-42).

`append` never commits, rolls back, opens a connection or takes a lock: the event commits or rolls back with
the caller's state change (INV-EVENTS-10). Every refusal happens before the one statement, so the caller's
transaction stays usable after it.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final

from pydantic import BaseModel, ValidationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from reader.events import payload as checks
from reader.events.registry import EventError, EventKind
from reader.obs.propagation import current_traceparent


@dataclass(frozen=True)
class EventRow:
    id: int
    pos: int
    owner_id: uuid.UUID
    kind: str
    payload: dict[str, Any]
    created_at: datetime


def _json_text(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _strict_model(spec: EventKind, payload: Mapping[str, Any] | BaseModel) -> dict[str, Any]:
    """The validated stored form: strict JSON mode of the JSON-encoded input, then the full model dump."""
    if isinstance(payload, BaseModel):
        raw_text = _json_text(payload.model_dump(mode="json"))
    elif isinstance(payload, Mapping):
        try:
            raw_text = _json_text(dict(payload))
        except (TypeError, ValueError):
            raise EventError("event_payload_invalid") from None
    else:
        raise EventError("event_payload_invalid")
    try:
        model = spec.payload.model_validate_json(raw_text, strict=True)
    except ValidationError:
        raise EventError("event_payload_invalid") from None
    return model.model_dump(mode="json")


def _check_stored(stored: dict[str, Any]) -> None:
    """Ints within TypeScript's exact range; strings that jsonb or UTF-8 would refuse; no resolved secret."""
    if any(abs(i) > checks.MAX_SAFE_INT for i in checks.ints_of(stored)):
        raise EventError("event_payload_invalid")
    for text_value in checks.strings_of(stored):
        if "\x00" in text_value:
            raise EventError("event_payload_invalid")
        try:
            text_value.encode("utf-8")
        except UnicodeEncodeError:
            raise EventError("event_payload_invalid") from None
    secrets = checks.secret_values()
    if any(secret in s for s in checks.strings_of(stored) for secret in secrets):
        raise EventError("secret_in_payload")
    if len(_json_text(stored).encode("utf-8")) > checks.PAYLOAD_LIMIT_BYTES:
        raise EventError("event_payload_too_large")


async def append(
    conn: AsyncConnection,
    kind: str,
    payload: Mapping[str, Any] | BaseModel,
    *,
    owner_id: uuid.UUID,
) -> int:
    """Append one event on the caller's open transaction and return its id (FR-EVENTS-42)."""
    import reader.events as events_package  # the package's `registry`, so a test can swap it

    spec = events_package.registry().get(kind)
    if spec is None:
        raise EventError("event_kind_unknown")
    if checks.contains_secret_instance(payload):
        raise EventError("secret_in_payload")
    stored = _strict_model(spec, payload)
    _check_stored(stored)
    result = await conn.execute(
        text(
            "INSERT INTO events (owner_id, kind, payload, trace) VALUES (CAST(:o AS uuid), :k,"
            " CAST(:p AS jsonb), :t) RETURNING id"
        ),
        {"o": str(owner_id), "k": kind, "p": _json_text(stored), "t": current_traceparent()},
    )
    return int(result.scalar_one())


def _row(row: Any) -> EventRow:
    return EventRow(
        id=int(row.id),
        pos=int(row.pos),
        owner_id=uuid.UUID(str(row.owner_id)),
        kind=str(row.kind),
        payload=dict(row.payload),
        created_at=row.created_at,
    )


_EVENT_OF_SQL: Final = text(
    "SELECT id, pos, owner_id, kind, payload, created_at FROM events WHERE id = :i AND pos IS NOT NULL"
)
_NEWEST_OF_SQL: Final = text(
    "SELECT id, pos, owner_id, kind, payload, created_at FROM events"
    " WHERE owner_id = CAST(:o AS uuid) AND kind = :k AND pos IS NOT NULL ORDER BY pos DESC LIMIT 1"
)


async def event_of(conn: AsyncConnection, event_id: int) -> EventRow | None:
    """A committed event by id (published read, FR-EVENTS-42)."""
    result = await conn.execute(_EVENT_OF_SQL, {"i": event_id})
    row = result.first()
    return None if row is None else _row(row)


async def newest_of(conn: AsyncConnection, owner_id: uuid.UUID, kind: str) -> EventRow | None:
    """The owner's newest committed event of `kind` (published read, FR-EVENTS-42)."""
    result = await conn.execute(_NEWEST_OF_SQL, {"o": str(owner_id), "k": kind})
    row = result.first()
    return None if row is None else _row(row)
