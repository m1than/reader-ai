"""SRV-GOAL's bounds as code constants, equal to spec/modules/SRV-GOAL.yaml `bounds` (the intake's caps live in
intake.yaml; test_cost checks the cost bounds against VEC-GOAL-8)."""

from __future__ import annotations

from decimal import Decimal
from typing import Final

MAX_OUTPUT_TOKENS: Final = 1500  # VEC-GOAL-8: 600 + a 900-token thinking allowance
SYSTEM_BYTES_MAX: Final = 2000
PROMPT_CHARS_MAX: Final = 19500
INTAKE_CAP_USD: Final = Decimal("0.15")
INTAKE_DAILY_USD: Final = Decimal("0.45")
QUEUE_WAIT_MAX_S: Final = 3
CALL_TIMEOUT_S: Final = 30
DRAFT_EXPIRY_DAYS: Final = 7
REASK_MIN_DAYS: Final = 7
SWEEP_MINUTES: Final = 60
OPEN_MATERIAL_DRAFTS_MAX: Final = 10
TITLE_CHARS: Final = 200
MATERIAL_ID_CHARS: Final = 200

TURN_KIND: Final = "goal.turn"
SWEEP_KIND: Final = "goal.sweep"
QUEUE: Final = "goal"
TURN_PRIORITY: Final = 100  # as tutor.answer: a turn runs before queued compile stages (FR-GOAL-9)
SWEEP_TIMEOUT_S: Final = 60
STAGE: Final = "intake"
TASK: Final = "intake"
