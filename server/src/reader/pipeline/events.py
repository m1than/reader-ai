"""The event kinds of SRV-PIPELINE (SRV-EVENTS EVENT_MODULES, FR-PIPELINE-43..45, FR-EVENTS-50).

`pipeline.stage_done` feeds the SSE stream only (`notify` false). The two gate kinds are notifiable: SRV-NOTIFY
delivers them to the owner's linked channels (FR-NOTIFY-18). Their payloads differ, so a learner can mute one.
"""

from __future__ import annotations

from typing import Final
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from reader.events.registry import EventKind

STAGE_DONE: Final = "pipeline.stage_done"
G1_WAITING: Final = "pipeline.g1_waiting"
G2_WAITING: Final = "pipeline.g2_waiting"


class PipelineStageDonePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: UUID
    lesson_id: UUID
    step: int
    stage: str


class PipelineG1WaitingPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_id: UUID
    proposal_id: UUID


class PipelineG2WaitingPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_id: UUID
    lesson_id: UUID
    run_id: UUID


EVENT_KINDS = (
    EventKind(name=STAGE_DONE, payload=PipelineStageDonePayload, notify=False),
    EventKind(name=G1_WAITING, payload=PipelineG1WaitingPayload, notify=True),
    EventKind(name=G2_WAITING, payload=PipelineG2WaitingPayload, notify=True),
)
