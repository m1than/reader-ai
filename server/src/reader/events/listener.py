"""The process's LISTEN connection for the SSE streams (SRV-EVENTS FR-EVENTS-44).

One connection holds `LISTEN reader_events` while at least one stream is open. A notification carries the
owner id; it wakes that owner's streams. A lost notification or a dead listener costs at most one keepalive
interval, because each stream re-reads from its position after every wait and restarts a dead listener.
"""

from __future__ import annotations

import asyncio
import contextlib
import uuid
from collections import Counter
from typing import Any, Final

from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

CHANNEL: Final = "reader_events"


class Listener:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine
        self._conn: AsyncConnection | None = None
        self._raw: Any = None  # the asyncpg connection behind `_conn`; None until ensure() opens it
        self._flags: dict[str, set[asyncio.Event]] = {}
        self._lock = asyncio.Lock()

    def alive(self) -> bool:
        return self._raw is not None and not self._raw.is_closed()

    async def ensure(self) -> None:
        """Open the connection and LISTEN, or restart it when it has died."""
        async with self._lock:
            if self.alive():
                return
            await self._close_locked()
            conn = await self._engine.connect()
            try:
                await conn.execution_options(isolation_level="AUTOCOMMIT")
                raw: Any = (await conn.get_raw_connection()).driver_connection
                await raw.add_listener(CHANNEL, self._on_notify)
                # asyncpg quotes the channel in its own LISTEN; this plain statement also names it for an
                # operator reading pg_stat_activity. It runs outside a transaction: a notification is held
                # until the listener's transaction ends.
                await conn.exec_driver_sql(f"LISTEN {CHANNEL}")
            except BaseException:
                with contextlib.suppress(Exception):
                    await conn.invalidate()
                    await conn.close()
                raise
            self._conn, self._raw = conn, raw

    def _on_notify(self, _connection: Any, _pid: int, _channel: str, payload: str) -> None:
        for flag in self._flags.get(payload, ()):
            flag.set()

    def register(self, owner_id: uuid.UUID) -> asyncio.Event:
        flag = asyncio.Event()
        self._flags.setdefault(str(owner_id), set()).add(flag)
        return flag

    def unregister(self, owner_id: uuid.UUID, flag: asyncio.Event) -> None:
        flags = self._flags.get(str(owner_id))
        if flags is not None:
            flags.discard(flag)
            if not flags:
                del self._flags[str(owner_id)]

    async def close(self) -> None:
        async with self._lock:
            await self._close_locked()

    async def _close_locked(self) -> None:
        conn, self._conn, self._raw = self._conn, None, None
        if conn is not None:
            # Invalidate rather than return to the pool: the connection still LISTENs on our callback.
            with contextlib.suppress(Exception):
                await conn.invalidate()
                await conn.close()


class Hub:
    """Per api process (kept on `app.state`): the listener and the open streams per user."""

    def __init__(self, engine: AsyncEngine) -> None:
        self.listener = Listener(engine)
        self.streams: Counter[str] = Counter()
