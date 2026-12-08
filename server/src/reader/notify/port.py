"""The notifier port (SRV-NOTIFY FR-NOTIFY-2): the protocol every outbound channel implements, its error,
and the adapter record that declares a channel kind as data.

`build` takes `(config, resolve)`; a channel that needs an HTTP transport (a test seam) also takes an
optional third `transport` argument, which the jobs pass only when a transport is set.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from pydantic import BaseModel

from reader.config import Secret, SecretRef


class DeliveryError(Exception):
    """A failed send. `code` is fixed text (never a value); `transient` says whether a retry may help."""

    def __init__(self, code: str, transient: bool) -> None:
        super().__init__(code)
        self.code = code
        self.transient = transient


class Notifier(Protocol):
    async def send(self, address: str, text: str) -> None: ...


Resolve = Callable[[SecretRef], Secret]


@dataclass(frozen=True)
class Adapter:
    kind: str
    config: type[BaseModel]
    build: Callable[..., Notifier]
    link_url: Callable[[Any, str], str] | None


# The path level of /api/notifications/{channel}: never an adapter kind.
RESERVED_KINDS: frozenset[str] = frozenset({"test", "prefs"})
