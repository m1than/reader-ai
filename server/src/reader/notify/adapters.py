"""The declared adapter registry (SRV-NOTIFY FR-NOTIFY-2): one `Adapter` appended here per channel."""

from __future__ import annotations

from typing import Final

from reader.notify import telegram
from reader.notify.port import Adapter

ADAPTERS: Final[tuple[Adapter, ...]] = (telegram.ADAPTER,)
