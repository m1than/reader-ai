"""The lesson workflow as data (SRV-LEARNER FR-LEARNER-19; ADR-0041 Decision 9). No interpreter in v1."""

from __future__ import annotations

from typing import Final

WORKFLOW: Final[tuple[tuple[str, tuple[str, ...]], ...]] = (
    ("start", ("diagnostic",)),
    ("explain", ("route", "explain", "changed", "erratum", "tradeoff")),
    ("practice", ("lab",)),
    ("check", ("check",)),
    ("review", ("diagnosis", "recall")),
)
