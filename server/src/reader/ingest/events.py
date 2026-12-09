"""The event kinds of SRV-INGEST (SRV-EVENTS EVENT_MODULES, FR-INGEST-52, FR-EVENTS-50).

`ingest.upload_state` is appended in the transaction of each `uploads` write that changes its state or page
counts. It is a progress kind: `notify` is false, so SRV-NOTIFY never delivers it.
"""

from __future__ import annotations

from typing import Final, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from reader.events.registry import EventKind

UPLOAD_STATE: Final = "ingest.upload_state"


class IngestUploadStatePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    upload_id: UUID
    state: Literal["queued", "claimed", "converting", "sending", "received", "failed"]
    pages_done: int | None
    pages_total: int | None


EVENT_KINDS = (EventKind(name=UPLOAD_STATE, payload=IngestUploadStatePayload, notify=False),)
