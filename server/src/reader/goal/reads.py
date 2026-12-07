"""Consent-gated reads (SRV-GOAL FR-GOAL-15, -16): the only goal text other modules receive, each only under
its consent flag, and the derived goal-relevant concept set."""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from .relevance import relevance
from .store import current_goal


@dataclass(frozen=True)
class TutorGoal:
    statement: str
    use_where: str
    use_how: str
    version: int
    goal_id: uuid.UUID | None = None  # the version's row id: an id, no text (SRV-TUTOR FR-TUTOR-23 g)


@dataclass(frozen=True)
class CompileGoal:
    outcome: str | None
    use_contexts: tuple[Mapping[str, str], ...]
    version: int
    content_sha256: str


async def tutor_input(conn: AsyncConnection, owner_id: uuid.UUID, course_id: uuid.UUID) -> TutorGoal | None:
    """The statement and the first use context, only when the current goal's consent_tutor is on."""
    goal = await current_goal(conn, owner_id, course_id)
    if goal is None or not goal.consent_tutor:
        return None
    first = goal.use_contexts[0] if goal.use_contexts else {"where": "", "how": ""}
    return TutorGoal(goal.statement, first["where"], first["how"], goal.version, goal.goal_id)


async def compile_input(
    conn: AsyncConnection, owner_id: uuid.UUID, course_id: uuid.UUID
) -> CompileGoal | None:
    """The outcome and use contexts with their content hash, only when consent_compile is on."""
    goal = await current_goal(conn, owner_id, course_id)
    if goal is None or not goal.consent_compile:
        return None
    contexts = [dict(u) for u in goal.use_contexts]
    canonical = json.dumps(
        [goal.outcome, contexts], ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return CompileGoal(
        goal.outcome, tuple(contexts), goal.version, hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    )


async def goal_relevant_set(
    conn: AsyncConnection, owner_id: uuid.UUID, course_id: uuid.UUID, teaches: Callable[[Any], set[str]],
    requires: Callable[[], Mapping[str, set[str]]],
) -> frozenset[str]:
    """FR-GOAL-16 over the current goal's validated focus lessons; no current goal gives the empty set."""
    goal = await current_goal(conn, owner_id, course_id)
    if goal is None or not goal.focus_lessons:
        return frozenset()
    return relevance(goal.focus_lessons, teaches, requires()).relevant
