"""The notification texts, as data (SRV-NOTIFY FR-NOTIFY-14): one Russian template per notifiable kind."""

from __future__ import annotations

from typing import Final

from reader.notify.events import NOTIFY_TEST

# Telegram's sendMessage limit in UTF-16 code units (REF-NOTIFY-2); the cut leaves room for the ellipsis.
MAX_UNITS: Final = 4096
CUT_UNITS: Final = 4095
ELLIPSIS: Final = "…"

MESSAGES: Final[dict[str, str]] = {
    NOTIFY_TEST: "reader-ai: тестовое уведомление. Канал работает.",
}


def _units(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def fit_length(text: str) -> str:
    """The text unchanged when it fits `MAX_UNITS`; else cut to at most `CUT_UNITS` code units (never inside a
    surrogate pair) plus an ellipsis."""
    if _units(text) <= MAX_UNITS:
        return text
    kept: list[str] = []
    units = 0
    for char in text:
        width = _units(char)
        if units + width > CUT_UNITS:
            break
        kept.append(char)
        units += width
    return "".join(kept) + ELLIPSIS
