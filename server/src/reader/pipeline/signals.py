"""SRV-PIPELINE Q5: the gate events' seam. Each function is called inside the transaction of the change it
reports; phase B4 replaces the bodies with outbox emits in that same transaction, and nothing else changes.

`gate_waiting`: a G1 proposal became `proposed` (gate "g1", object = proposal id) or a run finished
publishable (gate "g2", object = run id). `published`: a publish set a lesson's `published_sha256`.
"""

from __future__ import annotations

import uuid
from typing import Any


def gate_waiting(conn: Any, owner_id: uuid.UUID, gate: str, object_id: uuid.UUID) -> None:
    return None


def published(conn: Any, owner_id: uuid.UUID, lesson_id: uuid.UUID, sha256: str) -> None:
    return None
