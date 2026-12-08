"""The event kinds of SRV-NOTIFY (SRV-EVENTS EVENT_MODULES, FR-NOTIFY-16)."""

from __future__ import annotations

from typing import Final

from pydantic import BaseModel, ConfigDict

from reader.events.registry import EventKind

NOTIFY_TEST: Final = "notify.test"
NOTIFY_LINKED: Final = "notify.linked"


class NotifyTestPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NotifyLinkedPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel: str


EVENT_KINDS = (
    EventKind(name=NOTIFY_TEST, payload=NotifyTestPayload, notify=True),
    EventKind(name=NOTIFY_LINKED, payload=NotifyLinkedPayload, notify=False),  # a UI event: the settings page
)
