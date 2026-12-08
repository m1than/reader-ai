"""The learner routes as data for SRV-AUTH's ROUTERS (SRV-LEARNER FR-LEARNER-24): sessions, events, reads and
deletion. Every query filters on the signed-in learner; no response carries an answer key."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any, Final

from sqlalchemy import text
from starlette.responses import JSONResponse, Response

from reader import blobs
from reader.api.http import Ctx, Route, error
from reader.kb.registry import Registry
from reader.learner import contract, ids, store
from reader.learner.state import State, canonical, concept_state, due_date

EVENTS_PER_POST: Final = 100


def _blobs_root(ctx: Ctx) -> Path:
    root: Path = getattr(ctx.request.app.state, "blobs_root", blobs.DEFAULT_ROOT)
    return root


async def open_session(ctx: Ctx) -> Response:
    body = await ctx.json()
    if not isinstance(body, dict) or not set(body) <= {"session_id", "lesson_id", "route_id"}:
        return error(400, "body_invalid")
    if ("lesson_id" in body) == ("route_id" in body):  # exactly one of the two keys
        return error(400, "body_invalid")
    session_id = ids.client_id(body.get("session_id"))
    lesson_id = ids.canonical_uuid(body["lesson_id"]) if "lesson_id" in body else None
    route_id = ids.hex64(body["route_id"]) if "route_id" in body else None
    if session_id is None or (lesson_id is None and route_id is None):
        return error(400, "body_invalid")
    try:
        async with ctx.engine.begin() as conn:
            status, payload = await store.open_session(
                conn, _blobs_root(ctx), ctx.signed_in.id, session_id, lesson_id, route_id
            )
    except store.LearnerError as refused:
        return error(refused.status, refused.code)
    return JSONResponse(payload, status_code=status)


async def end_session(ctx: Ctx) -> Response:
    session_id = ids.canonical_uuid(str(ctx.request.path_params["session_id"]))
    if session_id is None:
        return error(404, "session_unknown")
    try:
        async with ctx.engine.begin() as conn:
            await store.end_session(conn, ctx.request.app.state.jobs, ctx.signed_in.id, session_id)
    except store.LearnerError as refused:
        return error(refused.status, refused.code)
    return JSONResponse({"session_id": str(session_id), "ended": True})


async def post_events(ctx: Ctx) -> Response:
    body = await ctx.json()
    if not isinstance(body, dict) or set(body) != {"events"} or not isinstance(body["events"], list):
        return error(400, "body_invalid")
    events = body["events"]
    if not 1 <= len(events) <= EVENTS_PER_POST:
        return error(400, "too_many_events")
    if not all(isinstance(e, dict) for e in events):
        return error(400, "body_invalid")
    results = []
    for raw in events:
        given = raw.get("id")
        fits = isinstance(given, str) and len(given) <= contract.ID_CHARS and contract.storable(given)
        echo = given if fits else None
        try:
            event = contract.parse(raw)
        except contract.Refused as refused:
            # a diagram event has no client id: a shape failure reports null, even when the client sent one
            diagram = isinstance(raw.get("kind"), str) and raw["kind"] in contract.DIAGRAM_KINDS
            results.append({"id": None if diagram else echo, "status": "refused", "code": refused.code})
            continue
        try:
            async with ctx.engine.begin() as conn:
                results.append(await store.post_event(conn, _blobs_root(ctx), ctx.signed_in.id, event))
        except contract.Refused as refused:
            derived = None  # FR-LEARNER-26: a refused diagram event still reports its derived id
            if event.kind in contract.DIAGRAM_KINDS:
                derived = str(
                    ids.diagram_event_id(
                        ctx.signed_in.id, event.session_id, event.kind, str(event.get("diagram_id"))
                    )
                )
            results.append({"id": derived or echo, "status": "refused", "code": refused.code})
    return JSONResponse({"results": results})


def _course(ctx: Ctx) -> uuid.UUID | None:
    return ids.canonical_uuid(ctx.request.query_params.get("course_id"))


async def _owned_state(ctx: Ctx, conn: Any, course: uuid.UUID) -> tuple[State, Registry] | None:
    """The learner's state in the course owner's registry; None for a course the learner cannot read."""
    owner = (
        await conn.execute(
            text("SELECT owner_id FROM courses WHERE id = :c AND deleted_at IS NULL"), {"c": course}
        )
    ).scalar()
    if owner != ctx.signed_in.id:
        return None
    return await store.learner_state(conn, ctx.signed_in.id, owner)


async def read_state(ctx: Ctx) -> Response:
    course = _course(ctx)
    if course is None:
        return error(400, "course_invalid")
    rules = store.RULES
    async with ctx.engine.connect() as conn:
        found = await _owned_state(ctx, conn, course)
        concepts: list[dict[str, Any]] = []
        version = 0
        if found is not None:
            state, registry = found
            version = registry.version
            from reader.lessons.store import graded_items

            items = await graded_items(conn, _blobs_root(ctx), ctx.signed_in.id, course)
            names = sorted({canonical(registry, c) for g in items for c in g.item.concepts})
            for name in names:
                cs = concept_state(state, name)
                due = due_date(name, cs, rules)
                concepts.append(
                    {
                        "concept": name,
                        "label": registry.concepts.get(name, name),
                        "state": cs.state,
                        "streak": cs.streak,
                        "error_run": cs.error_run,
                        "disputed": cs.disputed is not None,
                        "recheck_due": None if due is None else due.isoformat(),
                    }
                )
    return JSONResponse(
        {"rules_version": rules.rules_version, "registry_version": version, "concepts": concepts}
    )


async def read_diagnoses(ctx: Ctx) -> Response:
    course = _course(ctx)
    if course is None:
        return error(400, "course_invalid")
    async with ctx.engine.connect() as conn:
        rows = (
            (
                await conn.execute(
                    text(
                        "SELECT d.id, d.rule, d.concept, d.text, d.events, d.created_at, EXISTS (SELECT 1"
                        " FROM learner_events e WHERE e.owner_id = d.owner_id AND e.kind = 'dispute'"
                        " AND e.statement_id = d.id) AS disputed FROM diagnoses d WHERE d.owner_id = :o"
                        " AND d.course_id = :c ORDER BY d.created_at DESC, d.id"
                    ),
                    {"o": ctx.signed_in.id, "c": course},
                )
            )
            .mappings()
            .all()
        )
    return JSONResponse(
        {
            "diagnoses": [
                {
                    "id": r["id"],
                    "rule": r["rule"],
                    "concept": r["concept"],
                    "text": r["text"],
                    "events": [str(e) for e in r["events"]],
                    "created_at": r["created_at"].isoformat(),
                    "disputed": bool(r["disputed"]),
                }
                for r in rows
            ]
        }
    )


async def read_routes(ctx: Ctx) -> Response:
    course = _course(ctx)
    if course is None:
        return error(400, "course_invalid")
    async with ctx.engine.connect() as conn:
        routes = await store.offered_routes(conn, ctx.signed_in.id, course=course)
    return JSONResponse(
        {
            "routes": [
                {
                    "id": r["id"],
                    "action": "review",
                    "concepts": r["concepts"],
                    "items": r["items"],
                    "minutes": r["minutes"],
                    "optional": r["optional"],
                    "statement_id": r["statement_id"],
                    "offered_from": r["offered_from"].isoformat(),
                }
                for r in routes
            ]
        }
    )


async def delete_data(ctx: Ctx) -> Response:
    body = await ctx.json()
    confirm = body.get("confirm") if isinstance(body, dict) else None
    if not isinstance(confirm, str) or confirm != ctx.signed_in.handle:
        return error(400, "confirm_mismatch")
    async with ctx.engine.begin() as conn:
        await store.delete_learner_data(conn, ctx.signed_in.id)
    return Response(status_code=204)


ROUTES: Final[tuple[Route, ...]] = (
    Route("POST", "/api/learner/sessions", "session", open_session),
    Route("POST", "/api/learner/sessions/{session_id}/end", "session", end_session),
    Route("POST", "/api/learner/events", "session", post_events),
    Route("GET", "/api/learner/state", "session", read_state),
    Route("GET", "/api/learner/diagnoses", "session", read_diagnoses),
    Route("GET", "/api/learner/routes", "session", read_routes),
    Route("DELETE", "/api/learner/data", "recent_session", delete_data),
)
