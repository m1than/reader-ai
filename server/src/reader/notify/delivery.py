"""Fan-out in the emitting transaction and dispatch (SRV-NOTIFY FR-NOTIFY-10).

`fanout` writes the delivery rows on the caller's open transaction, so they commit with the event; `dispatch`
enqueues the rows that are due, after that commit. The pump (jobs.py) relays any row no one dispatched.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

import reader.events as events_package
from reader.notify.quiet import release_at

log = logging.getLogger("reader.notify.delivery")
DELIVER_KIND: Final = "notify.deliver"


class NotifyError(Exception):
    """A rejected call; `code` is fixed text."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Delivery:
    owner_id: uuid.UUID
    event_id: int
    channel: str
    not_before: datetime
    due: bool  # not_before <= the fan-out's clock: dispatch enqueues it now, else the pump does later


_PREFS_SQL: Final = text(
    "SELECT events, quiet_start, quiet_end, timezone FROM notify_prefs WHERE owner_id = :o"
)
_LINKS_SQL: Final = text("SELECT channel FROM notify_links WHERE owner_id = :o ORDER BY channel")
_INSERT_SQL: Final = text(
    "INSERT INTO notify_deliveries (owner_id, event_id, channel, state, not_before)"
    " VALUES (:o, :e, :c, 'pending', :n) ON CONFLICT DO NOTHING RETURNING channel"
)


async def fanout(conn: AsyncConnection, *, event_id: int, bypass: bool = False) -> list[Delivery]:
    """Write the pending rows of one event for its owner's links; return the rows it inserted (FR-NOTIFY-10).

    The owner and the kind come from the event itself, so a caller names no owner. `bypass` (the test
    notification, FR-NOTIFY-12) ignores the owner's event filter and quiet hours. Never commits.
    """
    # FR-EVENTS-42 (amended): the published read, this transaction's own row included
    event = await events_package.event_of(conn, event_id, committed=False)
    if event is None:
        raise NotifyError("event_unknown")
    now: datetime = (await conn.execute(text("SELECT clock_timestamp()"))).scalar_one()
    kind = events_package.registry().get(str(event.kind))
    if kind is None or not kind.notify:
        return []
    owner = uuid.UUID(str(event.owner_id))
    not_before = now
    prefs = (await conn.execute(_PREFS_SQL, {"o": owner})).first()
    if not bypass and prefs is not None:
        if prefs.events is not None and kind.name not in prefs.events:
            return []
        if prefs.quiet_start is not None:
            release = release_at(
                now,
                prefs.quiet_start.strftime("%H:%M"),
                prefs.quiet_end.strftime("%H:%M"),
                str(prefs.timezone),
            )
            not_before = release if release is not None else now
    if bypass:
        not_before = now
    out: list[Delivery] = []
    for link in (await conn.execute(_LINKS_SQL, {"o": owner})).all():
        inserted = (
            await conn.execute(_INSERT_SQL, {"o": owner, "e": event_id, "c": link.channel, "n": not_before})
        ).first()
        if inserted is not None:
            out.append(
                Delivery(
                    owner_id=owner,
                    event_id=event_id,
                    channel=str(link.channel),
                    not_before=not_before,
                    due=not_before <= now,
                )
            )
    return out


async def dispatch(jobs: Any, deliveries: list[Delivery] | tuple[Delivery, ...]) -> None:
    """Enqueue `notify.deliver` for each due row (after the caller's commit). An enqueue failure is
    logged by code; the pump relays the row later."""
    for delivery in deliveries:
        if not delivery.due:
            continue
        args = {
            "owner_id": str(delivery.owner_id),
            "event_id": delivery.event_id,
            "channel": delivery.channel,
        }
        try:
            await jobs.enqueue(DELIVER_KIND, args)
        except Exception as failure:  # the row stays pending; the pump relays it
            log.warning("notify dispatch failed event=%s code=%s", delivery.event_id, type(failure).__name__)
