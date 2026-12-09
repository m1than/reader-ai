"""The `dev.*` event kinds of the stage-2 live check (SRV-EVENTS FR-EVENTS-40, FR-EVENTS-45)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from reader.events.registry import EventKind


class PingPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nonce: str


class SleptPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nonce: str
    attempts: int


EVENT_KINDS = (
    EventKind(name="dev.ping", payload=PingPayload),
    EventKind(name="dev.slept", payload=SleptPayload),
)
