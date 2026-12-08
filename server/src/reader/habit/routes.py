"""The habit routes as data for SRV-AUTH's ROUTERS (SRV-HABIT FR-HABIT-2 to -9). Every query filters on the
signed-in learner's rows (INV-HABIT-3); the response of an unknown or foreign course is the same 404 as a deleted
one. Logs carry counts and codes only (ADR-0032); no route adds a span attribute."""

from __future__ import annotations

import re
import statistics
import uuid
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Final

from sqlalchemy.exc import IntegrityError
from starlette.responses import JSONResponse, Response

from reader import blobs
from reader.api.http import Ctx, Route, error
from reader.goal import store as goal_store
from reader.habit import days, intention, store
from reader.habit.metrics import on_time_counts
from reader.learner.ids import canonical_uuid
from reader.learner.store import minutes_per_day
from reader.learner.store import today as learner_today
from reader.recall import cards as recall_cards
from reader.recall import store as recall_store
from reader.recall.routes import card_json

TRACKER_DAYS_MAX: Final = 366  # bounds.tracker_days_max
TRACKER_DAYS_DEFAULT: Final = 28  # bounds.tracker_days_default
TWO_MINUTES: Final = 2  # bounds.two_minute_minutes
NFR_INTERACTIONS: Final = 2  # bounds.nfr_interactions
NFR_ELAPSED_MS: Final = 10_000  # bounds.nfr_elapsed_ms
INTERACTIONS_MAX: Final = 1000  # bounds.interactions_max
ELAPSED_MS_MAX: Final = 3_600_000  # bounds.elapsed_ms_max
_ENTRY_KEYS: Final = frozenset({"id", "course_id", "session_id", "interactions", "elapsed_ms"})
_DIGITS: Final = re.compile(r"[0-9]+")
_RECALL_EPOCH: Final = date(1970, 1, 1)  # the whole recall log when there is no intention


def _blobs_root(ctx: Ctx) -> Path:
    root: Path = getattr(ctx.request.app.state, "blobs_root", blobs.DEFAULT_ROOT)
    return root


def _course_param(ctx: Ctx) -> uuid.UUID | None:
    return canonical_uuid(ctx.request.query_params.get("course_id"))


def _intention_json(row: Any) -> dict[str, Any]:
    return {
        "course_id": str(row.course_id),
        "cue_time": row.cue_time.strftime("%H:%M"),
        "place": row.place,
        "stack": row.stack,
        "obstacle": row.obstacle,
        "if_then": row.if_then,
        "started_on": row.started_on.isoformat(),
    }


async def read_intention(ctx: Ctx) -> Response:
    course = _course_param(ctx)
    if course is None:
        return error(400, "course_invalid")
    owner = ctx.signed_in.id
    async with ctx.engine.connect() as conn:
        if not await store.own_course(conn, owner, course):
            return error(404, "course_unknown")
        row = await store.intention(conn, owner, course)
        goal = await goal_store.current_goal(conn, owner, course)
    prefill = None if goal is None else {
        "obstacle": intention.prefilled(goal.obstacle),
        "if_then": intention.prefilled(goal.if_then),
    }
    return JSONResponse({"intention": None if row is None else _intention_json(row), "prefill": prefill})


async def write_intention(ctx: Ctx) -> Response:
    values = intention.parse(await ctx.json())
    if values is None:
        return error(400, "body_invalid")
    owner = ctx.signed_in.id
    course = values.pop("course_id")
    async with ctx.engine.begin() as conn:
        if not await store.own_course(conn, owner, course):
            return error(404, "course_unknown")
        row = await store.upsert_intention(conn, owner, course, values, await learner_today(conn))
    return JSONResponse({"intention": _intention_json(row)})


async def read_plan(ctx: Ctx) -> Response:
    course = _course_param(ctx)
    if course is None:
        return error(400, "course_invalid")
    owner = ctx.signed_in.id
    async with ctx.engine.connect() as conn:
        if not await store.own_course(conn, owner, course):
            return error(404, "course_unknown")
        today = await learner_today(conn)
        row = await store.intention(conn, owner, course)
        first = today if row is None else row.started_on
        summary = days.summarize(first, await store.studied_days(conn, owner, course, first, today), today)
        minutes = TWO_MINUTES if summary.plan == "two_minute" else await minutes_per_day(conn, course)
        found = await recall_store.course_cards(conn, _blobs_root(ctx), owner, course)
        due = recall_cards.due(found.cards, found.day)
    entry = {"kind": "recall", "card": card_json(due[0])} if due else {"kind": "resume"}
    return JSONResponse({
        "day": today.isoformat(),
        "intention": None if row is None else _intention_json(row),
        "studied_today": summary.studied_today,
        "missed_yesterday": summary.missed_yesterday,
        "plan": summary.plan,
        "minutes": minutes,
        "entry": entry,
    })


def _days_param(raw: str | None) -> int | None:
    if raw is None:
        return TRACKER_DAYS_DEFAULT
    if not _DIGITS.fullmatch(raw) or not 1 <= int(raw) <= TRACKER_DAYS_MAX:
        return None
    return int(raw)


async def read_tracker(ctx: Ctx) -> Response:
    course = _course_param(ctx)
    if course is None:
        return error(400, "course_invalid")
    count = _days_param(ctx.request.query_params.get("days"))
    if count is None:
        return error(400, "days_invalid")
    owner = ctx.signed_in.id
    async with ctx.engine.connect() as conn:
        if not await store.own_course(conn, owner, course):
            return error(404, "course_unknown")
        today = await learner_today(conn)
        row = await store.intention(conn, owner, course)
        shown = [today - timedelta(days=count - 1 - i) for i in range(count)]
        studied = await store.studied_days(conn, owner, course, shown[0], today)
    started = None if row is None else row.started_on

    def missed(d: date) -> bool:
        return started is not None and started < d < today and d not in studied

    return JSONResponse({
        "day": today.isoformat(),
        "started_on": None if started is None else started.isoformat(),
        "days": [{"date": d.isoformat(), "studied": d in studied, "missed": missed(d)} for d in shown],
    })


def _median(values: list[float]) -> float | None:
    return statistics.median(values) if values else None


async def read_metrics(ctx: Ctx) -> Response:
    course = _course_param(ctx)
    if course is None:
        return error(400, "course_invalid")
    owner = ctx.signed_in.id
    async with ctx.engine.connect() as conn:
        if not await store.own_course(conn, owner, course):
            return error(404, "course_unknown")
        today = await learner_today(conn)
        row = await store.intention(conn, owner, course)
        first = today if row is None else row.started_on
        summary = days.summarize(first, await store.studied_days(conn, owner, course, first, today), today)
        if row is None:
            sessions = on_time = cues_sent = 0
        else:
            starts = await store.session_starts(conn, owner, course, row.started_on, today)
            counts = on_time_counts(row.started_on, today, row.cue_time, starts, store.ZONE)
            sessions, on_time = counts.sessions, counts.on_time
            cues_sent = await store.cue_count(conn, owner, course, row.started_on, today)
        measures = await store.entry_measures(conn, owner, course)
        ratings = await recall_store.rating_counts(
            conn, owner, course, _RECALL_EPOCH if row is None else row.started_on, today
        )
    total = ratings.total
    return JSONResponse({
        "day": today.isoformat(),
        "started_on": None if row is None else row.started_on.isoformat(),
        "days_studied": summary.days_studied if row is not None else 0,
        "misses": summary.misses if row is not None else 0,
        "double_misses": summary.double_misses if row is not None else 0,
        "longest_run_days": summary.longest_run_days if row is not None else 0,
        "current_run_days": summary.current_run_days if row is not None else 0,
        "cue": {"sessions": sessions, "on_time": on_time, "cues_sent": cues_sent},
        "first_action": {
            "count": len(measures),
            "median_interactions": _median([float(i) for i, _ in measures]),
            "median_seconds": _median([e / 1000 for _, e in measures]),
            "within_nfr": sum(1 for i, e in measures if i <= NFR_INTERACTIONS and e <= NFR_ELAPSED_MS),
        },
        "recall": {
            "ratings": total,
            "accuracy": None if total == 0 else (total - ratings.again) / total,
        },
    })


def _count(value: object, high: int) -> bool:
    return type(value) is int and 0 <= value <= high


def _entry(body: object) -> dict[str, Any] | None:
    if not isinstance(body, dict) or set(body) != _ENTRY_KEYS:
        return None
    entry_id = canonical_uuid(body["id"])
    course = canonical_uuid(body["course_id"])
    session = canonical_uuid(body["session_id"])
    if entry_id is None or course is None or session is None:
        return None
    if not _count(body["interactions"], INTERACTIONS_MAX) or not _count(body["elapsed_ms"], ELAPSED_MS_MAX):
        return None
    return {
        "id": entry_id,
        "course_id": course,
        "session_id": session,
        "interactions": body["interactions"],
        "elapsed_ms": body["elapsed_ms"],
    }


def _same_entry(row: Any, values: dict[str, Any]) -> bool:
    return (
        row.course_id == values["course_id"]
        and row.session_id == values["session_id"]
        and row.interactions == values["interactions"]
        and row.elapsed_ms == values["elapsed_ms"]
    )


async def write_entry(ctx: Ctx) -> Response:
    values = _entry(await ctx.json())
    if values is None:
        return error(400, "body_invalid")
    owner = ctx.signed_in.id
    entry_id = values["id"]
    async with ctx.engine.begin() as conn:
        if not await store.own_course(conn, owner, values["course_id"]):
            return error(404, "course_unknown")
        if not await store.session_started(conn, owner, values["course_id"], values["session_id"]):
            return error(404, "session_unknown")
        stored = await store.entry(conn, owner, entry_id)
        if stored is not None:
            return _replayed(stored, values)
        try:
            async with conn.begin_nested():
                await store.insert_entry(conn, owner, values)
        except IntegrityError:
            # A concurrent post of this id (same body: a replay) or another id holds the session (conflict).
            stored = await store.entry(conn, owner, entry_id)
            return _replayed(stored, values)
    return JSONResponse({"id": str(entry_id)}, status_code=201)


def _replayed(stored: Any, values: dict[str, Any]) -> Response:
    if stored is not None and _same_entry(stored, values):
        return JSONResponse({"id": str(values["id"])}, status_code=200)
    return error(409, "entry_conflict")


async def delete_data(ctx: Ctx) -> Response:
    course = _course_param(ctx)
    if course is None:
        return error(400, "course_invalid")
    async with ctx.engine.begin() as conn:
        await store.delete_course_habit(conn, ctx.signed_in.id, course)
    return Response(status_code=204)


ROUTES = (
    Route("GET", "/api/habit/intention", "session", read_intention),
    Route("POST", "/api/habit/intention", "session", write_intention),
    Route("GET", "/api/habit/plan", "session", read_plan),
    Route("GET", "/api/habit/tracker", "session", read_tracker),
    Route("GET", "/api/habit/metrics", "session", read_metrics),
    Route("POST", "/api/habit/entries", "session", write_entry),
    Route("DELETE", "/api/habit/data", "session", delete_data),
)
