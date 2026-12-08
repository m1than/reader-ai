"""The `dev.sleep` job kind of the stage-2 live check (SRV-EVENTS FR-EVENTS-46): it sleeps, then appends
`dev.slept` on the run's connection, so the event commits with the outcome and a killed run leaves none."""

from __future__ import annotations

import asyncio
from typing import Final
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncConnection

from reader.events import append
from reader.jobs.model import JobContext, JobKind

SLEEP_MAX_S: Final = 120  # structural: the live kill test needs tens of seconds (SRV-EVENTS bounds)
SLEEP_TIMEOUT_S: Final = 180  # structural: above the 120 s maximum sleep (SRV-EVENTS bounds)


class SleepArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    owner_id: UUID
    nonce: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    seconds: int = Field(ge=1, le=SLEEP_MAX_S)


async def _sleep(args: SleepArgs, conn: AsyncConnection, ctx: JobContext) -> None:
    await asyncio.sleep(args.seconds)
    await append(conn, "dev.slept", {"nonce": args.nonce, "attempts": ctx.attempts}, owner_id=args.owner_id)


JOB_KINDS = (
    JobKind(
        name="dev.sleep",
        queue="dev",
        args=SleepArgs,
        key=("owner_id", "nonce"),
        handler=_sleep,
        max_attempts=3,
        timeout_s=SLEEP_TIMEOUT_S,
    ),
)
