"""SRV-EVENTS event half (stage 2): the typed event registry, the `events` table, append on the caller's
transaction, the SSE stream and the dev routes.

The public `registry` is the function `reader.events.registry.registry` (the module keeps `load_registry`).
Importing this package imports no kind module (EVENT_MODULES are loaded inside `load_registry`).
"""

from __future__ import annotations

from reader.events.registry import EventError, EventKind, load_registry
from reader.events.registry import registry as registry
from reader.events.store import EventRow, append, event_of, newest_of

__all__ = [
    "EventError",
    "EventKind",
    "EventRow",
    "append",
    "event_of",
    "load_registry",
    "newest_of",
    "registry",
]
