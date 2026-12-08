"""Ids the server derives (SRV-LEARNER FR-LEARNER-4, FR-LEARNER-7): UUIDv5 in a fixed namespace (RFC 9562).

Client ids of version 5 are refused (event_contract), so no client event can take a derived id."""

from __future__ import annotations

import re
import uuid
from typing import Final

NAMESPACE: Final = uuid.UUID("5b0f4a1e-2c7d-4e83-9a61-0d6f3c2b8e47")
_CANONICAL: Final = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_HEX64: Final = re.compile(r"[0-9a-f]{64}")


def serve_id(owner: uuid.UUID, session: uuid.UUID, lesson: uuid.UUID, cell: str, item: str) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, f"serve:{owner}:{session}:{lesson}:{cell}:{item}")


def session_end_id(owner: uuid.UUID, session: uuid.UUID) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, f"session_end:{owner}:{session}")


def diagram_event_id(owner: uuid.UUID, session: uuid.UUID, kind: str, diagram: str) -> uuid.UUID:
    """FR-LEARNER-26: a diagram event's id, from its kind, learner, session and diagram id."""
    return uuid.uuid5(NAMESPACE, f"{kind}:{owner}:{session}:{diagram}")


def canonical_uuid(value: object) -> uuid.UUID | None:
    """A lowercase canonical uuid string as a UUID, else None."""
    if not isinstance(value, str) or not _CANONICAL.fullmatch(value):
        return None
    return uuid.UUID(value)


def client_id(value: object) -> uuid.UUID | None:
    """A client-made id: canonical and not version 5."""
    parsed = canonical_uuid(value)
    return None if parsed is None or parsed.version == 5 else parsed


def hex64(value: object) -> str | None:
    return value if isinstance(value, str) and _HEX64.fullmatch(value) else None
