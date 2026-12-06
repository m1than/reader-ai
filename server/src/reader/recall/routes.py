"""The recall routes as data for SRV-AUTH's ROUTERS (SRV-RECALL FR-RECALL-5, -6, -7). Every query filters on
the signed-in learner; ratings are posted through SRV-LEARNER, never here."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from starlette.responses import JSONResponse, Response

from reader import blobs
from reader.api.http import Ctx, Route, error
from reader.learner.ids import canonical_uuid
from reader.recall import cards as c
from reader.recall import store


def _blobs_root(ctx: Ctx) -> Path:
    root: Path = getattr(ctx.request.app.state, "blobs_root", blobs.DEFAULT_ROOT)
    return root


def _course(ctx: Ctx) -> uuid.UUID | None:
    return canonical_uuid(ctx.request.query_params.get("course_id"))


def card_json(card: c.CardState) -> dict[str, Any]:
    if card.due_day is None or card.last_rated_at is None:
        raise ValueError("a new card has no due day")
    return {
        "lesson_id": str(card.lesson_id),
        "revision_sha256": card.revision_sha256,
        "cell_id": card.cell_id,
        "concepts": list(card.concepts),
        "due": card.due_day.isoformat(),
        "last_rated_at": card.last_rated_at.isoformat(),
        "ratings": card.ratings,
        "lapses": card.lapses,
        "stability": card.stability,
        "difficulty": card.difficulty,
    }


async def _read(ctx: Ctx) -> tuple[store.CourseCards, int] | Response:
    course = _course(ctx)
    if course is None:
        return error(400, "course_invalid")
    async with ctx.engine.connect() as conn:
        found = await store.course_cards(conn, _blobs_root(ctx), ctx.signed_in.id, course)
        reviewed = 0
        if await store.own_course(conn, ctx.signed_in.id, course):
            reviewed = await store.reviewed_on(conn, ctx.signed_in.id, course, found.day)
    return found, reviewed


async def read_due(ctx: Ctx) -> Response:
    read = await _read(ctx)
    if isinstance(read, Response):
        return read
    found, reviewed = read
    due = c.due(found.cards, found.day)
    return JSONResponse(
        {
            "day": found.day.isoformat(),
            "retention_percent": found.retention_percent,
            "due_count": len(due),
            "reviewed_today": reviewed,
            "cards": [card_json(x) for x in due[: c.LIST_MAX]],
        }
    )


async def read_next(ctx: Ctx) -> Response:
    read = await _read(ctx)
    if isinstance(read, Response):
        return read
    found, reviewed = read
    due = c.due(found.cards, found.day)
    return JSONResponse(
        {
            "day": found.day.isoformat(),
            "due_count": len(due),
            "reviewed_today": reviewed,
            "card": card_json(due[0]) if due else None,
        }
    )


async def read_cards(ctx: Ctx) -> Response:
    read = await _read(ctx)
    if isinstance(read, Response):
        return read
    found, _ = read
    rated = c.rated(found.cards)
    return JSONResponse(
        {
            "day": found.day.isoformat(),
            "retention_percent": found.retention_percent,
            "rated_count": len(rated),
            "new_count": len(found.cards) - len(rated),
            "cards": [card_json(x) for x in rated[: c.LIST_MAX]],
        }
    )


def _settings(course: uuid.UUID, percent: int | None) -> dict[str, Any]:
    return {
        "course_id": str(course),
        "retention_percent": c.DEFAULT_RETENTION if percent is None else percent,
        "is_default": percent is None,
    }


async def read_settings(ctx: Ctx) -> Response:
    course = _course(ctx)
    if course is None:
        return error(400, "course_invalid")
    async with ctx.engine.connect() as conn:
        if not await store.own_course(conn, ctx.signed_in.id, course):
            return error(404, "course_unknown")
        percent = await store.retention(conn, ctx.signed_in.id, course)
    return JSONResponse(_settings(course, percent))


async def write_settings(ctx: Ctx) -> Response:
    body = await ctx.json()
    if not isinstance(body, dict) or set(body) != {"course_id", "retention_percent"}:
        return error(400, "body_invalid")
    course = canonical_uuid(body["course_id"])
    percent = body["retention_percent"]
    valid = type(percent) is int and c.RETENTION_MIN <= percent <= c.RETENTION_MAX
    if course is None or not valid:
        return error(400, "body_invalid")
    async with ctx.engine.begin() as conn:
        if not await store.own_course(conn, ctx.signed_in.id, course):
            return error(404, "course_unknown")
        await store.set_retention(conn, ctx.signed_in.id, course, percent)
    return JSONResponse(_settings(course, percent))


async def delete_settings(ctx: Ctx) -> Response:
    course = _course(ctx)
    if course is None:
        return error(400, "course_invalid")
    async with ctx.engine.begin() as conn:
        await store.delete_retention(conn, ctx.signed_in.id, course)
    return Response(status_code=204)


ROUTES = (
    Route("GET", "/api/recall/due", "session", read_due),
    Route("GET", "/api/recall/next", "session", read_next),
    Route("GET", "/api/recall/cards", "session", read_cards),
    Route("GET", "/api/recall/settings", "session", read_settings),
    Route("POST", "/api/recall/settings", "session", write_settings),
    Route("DELETE", "/api/recall/settings", "session", delete_settings),
)
