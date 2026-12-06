"""The goal routes as data for SRV-AUTH's ROUTERS (SRV-GOAL FR-GOAL-3, -5, -11..-14, -17, -19). Every route
acts only on the signed-in learner's rows and every write runs under the learner lock (FR-GOAL-22). Logs carry
the route, its outcome code and counts, never goal text (FR-GOAL-21)."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import uuid
from collections.abc import Awaitable, Callable
from typing import Any, Final

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection
from starlette.responses import JSONResponse, Response

from reader.api.http import Ctx, Route, error

from . import calls, drift, machine, params, report
from .intake import apply, load_intake, start_extras, view
from .script import Script, load
from .store import (
    PHRASING,
    GoalError,
    body_values,
    check_lessons,
    chip,
    clean,
    course_state,
    current_goal,
    delete_goal_data,
    invalid,
    keep,
    lesson_ids,
    live_course,
    live_lessons,
    lock,
    plain_key,
    version_rows,
)

log = logging.getLogger("reader.goal")
LANGUAGES: Final = ("ru", "en")
APPROVE_KEYS: Final = frozenset(
    {"statement", *PHRASING, "use_contexts", "goal_kind", "self_level", "focus_lessons", "skip_lessons",
     "consent_tutor", "consent_compile"}
)
BODY_KEYS: Final = frozenset(
    {"statement", *PHRASING, "use_contexts", "goal_kind", "self_level", "focus_lessons", "skip_lessons",
     "consent"}
)


def _now(ctx: Ctx) -> dt.datetime:
    """The module clock: `app.state.goal_clock` when set (tests), else the system clock (FR-GOAL-9)."""
    clock = getattr(ctx.request.app.state, "goal_clock", None)
    return clock() if clock is not None else dt.datetime.now(dt.UTC)


def _uuid(value: Any) -> uuid.UUID | None:
    if not isinstance(value, str):
        return None
    try:
        return uuid.UUID(value)
    except ValueError:
        return None


def _sha(body: Any) -> str:
    return hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def _bool(value: Any) -> bool:
    if not isinstance(value, bool):
        raise invalid()
    return value


def guarded(name: str, handler: Callable[[Ctx], Awaitable[Response]]) -> Callable[[Ctx], Awaitable[Response]]:
    """The route's one log line (route, outcome code and, for an intake view, the counts of turns, calls and
    fallbacks; never goal text) and its refusals as JSON errors."""

    async def run(ctx: Ctx) -> Response:
        outcome: int | str
        try:
            response = await handler(ctx)
            outcome = response.status_code
        except GoalError as refused:
            response, outcome = error(refused.status, refused.code), refused.code
        except machine.StepError as refused:
            response, outcome = error(409, refused.code), refused.code
        turns, made, fallbacks = getattr(ctx.request.state, "goal_counts", (None, None, None))
        log.info("goal route=%s outcome=%s turns=%s calls=%s fallbacks=%s", name, outcome, turns, made,
                 fallbacks)
        return response

    return run


async def _enqueue(ctx: Ctx, requested: list[uuid.UUID], now: dt.datetime) -> None:
    """After commit: each requested call goes to `goal.turn`; an enqueue error resolves it `error`
    `enqueue_failed` (FR-GOAL-6)."""
    todo = list(requested)
    while todo:
        call_id = todo.pop(0)
        try:
            await ctx.request.app.state.jobs.enqueue(params.TURN_KIND, {"call_id": str(call_id)})
        except Exception as failure:  # any queue failure resolves the call
            log.warning("goal enqueue_failed call=%s error=%s", call_id, type(failure).__name__)
            async with ctx.engine.begin() as conn:
                follow = await calls.resolve(conn, call_id, "error", ["enqueue_failed"], None, now=now)
            if follow is not None:
                todo.append(follow)


async def _view_response(ctx: Ctx, intake_id: uuid.UUID, status: int = 200, extras: bool = False) -> Response:
    async with ctx.engine.connect() as conn:
        it = await load_intake(conn, intake_id, ctx.signed_in.id)
        if it is None:
            raise GoalError(404, "intake_unknown")
        body = await view(conn, it)
        fallbacks = (
            await conn.execute(
                text("SELECT count(*) FROM goal_calls WHERE intake_id = :i AND (state IN ('invalid', 'late')"
                     " OR (state = 'error' AND NOT 'enqueue_failed' = ANY(codes)))"),
                {"i": intake_id},
            )
        ).scalar_one()
    ctx.request.state.goal_counts = (it.state.turns, it.state.calls, fallbacks)  # FR-GOAL-21: counts only
    if extras:
        body |= start_extras(it.script, it.language)
    return JSONResponse(body, status_code=status)


def _intake_id(ctx: Ctx) -> uuid.UUID:
    found = _uuid(ctx.request.path_params.get("intake_id"))
    if found is None:
        raise GoalError(404, "intake_unknown")
    return found


async def _body(ctx: Ctx) -> dict[str, Any]:
    body = await ctx.json()
    if not isinstance(body, dict):
        raise invalid()
    return body


# ---- FR-GOAL-3: start --------------------------------------------------------------------------------------


def _key_text(value: Any, max_chars: int) -> str:
    cleaned = clean(value, max_chars, required=True)
    if cleaned is None or any(c in cleaned for c in "\n\t"):
        raise invalid()
    return cleaned


async def start(ctx: Ctx) -> Response:
    body = await _body(ctx)
    keys = set(body)
    if not keys <= {"material_id", "course_id", "course_title", "language", "consent_intake"} or not {
        "course_title", "language", "consent_intake"
    } <= keys or ("material_id" in keys) == ("course_id" in keys):
        raise invalid()
    if "course_id" in body:  # the course's own title is stored; the body's is ignored (FR-GOAL-3)
        if not isinstance(body["course_title"], str):
            raise invalid()
        title = ""
    else:
        title = _key_text(body["course_title"], params.TITLE_CHARS)
    language = body["language"]
    if language not in LANGUAGES:
        raise invalid()
    consent = _bool(body["consent_intake"])
    course_id = material_id = None
    if "course_id" in body:
        course_id = _uuid(body["course_id"])
        if course_id is None:
            raise invalid()
    else:
        material_id = body["material_id"]
        if not plain_key(material_id, params.MATERIAL_ID_CHARS):
            raise invalid()
    owner, now, script = ctx.signed_in.id, _now(ctx), load()
    async with ctx.engine.begin() as conn:
        await lock(conn, owner)
        if course_id is not None:
            await live_course(conn, owner, course_id)
            title = str(
                (
                    await conn.execute(text("SELECT title FROM courses WHERE id = :c"), {"c": course_id})
                ).scalar()
            )
            existing = (
                await conn.execute(
                    text(
                        "SELECT i.id, NULL FROM learner_goals g JOIN goal_intakes i ON i.goal_id = g.id"
                        " WHERE g.owner_id = :o AND g.course_id = :c AND g.state = 'draft'"
                    ),
                    {"o": owner, "c": course_id},
                )
            ).first()
        else:
            existing = (
                await conn.execute(
                    text(
                        "SELECT i.id, c.deleted_at IS NOT NULL FROM learner_goals g"
                        " JOIN goal_intakes i ON i.goal_id = g.id LEFT JOIN courses c ON c.id = g.course_id"
                        " WHERE g.owner_id = :o AND g.material_id = :m AND g.state = 'draft'"
                    ),
                    {"o": owner, "m": material_id},
                )
            ).first()
        if existing is not None:
            if existing[1]:
                raise GoalError(404, "course_unknown")
            intake_id, status = existing[0], 200
        else:
            if material_id is not None:
                drafts = (
                    await conn.execute(
                        text("SELECT count(*) FROM learner_goals WHERE owner_id = :o AND state = 'draft'"
                             " AND course_id IS NULL"),
                        {"o": owner},
                    )
                ).scalar_one()
                if drafts >= params.OPEN_MATERIAL_DRAFTS_MAX:
                    raise GoalError(429, "too_many_drafts")
            intake_id = await _insert_intake(
                conn, script, owner, course_id, material_id, title, language, consent, now
            )
            status = 201
    return await _view_response(ctx, intake_id, status, extras=True)


async def _insert_intake(
    conn: AsyncConnection, script: Script, owner: uuid.UUID, course_id: uuid.UUID | None,
    material_id: str | None, title: str, language: str, consent: bool, now: dt.datetime,
) -> uuid.UUID:
    goal_id = (
        await conn.execute(
            text(
                "INSERT INTO learner_goals (owner_id, course_id, material_id, state, source, consent_intake,"
                " created_at) VALUES (:o, :c, :m, 'draft', 'intake', :ci, :n) RETURNING id"
            ),
            {"o": owner, "c": course_id, "m": material_id, "ci": consent, "n": now},
        )
    ).scalar_one()
    state = machine.start(script, has_course=course_id is not None, consent=consent)
    intake_id: uuid.UUID = (
        await conn.execute(
            text(
                "INSERT INTO goal_intakes (owner_id, goal_id, language, course_title, machine, phase, step,"
                " shown_at, created_at) VALUES (:o, :g, :l, :t, CAST(:m AS jsonb), :p, 1, :n, :n)"
                " RETURNING id"
            ),
            {"o": owner, "g": goal_id, "l": language, "t": title, "m": json.dumps(state.to_json()),
             "p": state.phase, "n": now},
        )
    ).scalar_one()
    await conn.execute(
        text(
            "INSERT INTO goal_turns (owner_id, intake_id, slot, probe, asked, asked_by, asked_at)"
            " VALUES (:o, :i, :s, 0, :a, 'script', :n)"
        ),
        {"o": owner, "i": intake_id, "s": state.slot, "a": script.slot(state.slot).question[language],
         "n": now},
    )
    return intake_id


# ---- FR-GOAL-5: the intake routes --------------------------------------------------------------------------


def _parse_step(script: Script, body: dict[str, Any]) -> tuple[int, str, dict[str, Any]]:
    """The step body's shape: `step` and exactly one action, a chip key only with an answer or a skip."""
    step = body.get("step")
    if not isinstance(step, int) or isinstance(step, bool):
        raise invalid()
    keys = set(body) - {"step"}
    chips = keys & {"goal_kind", "self_level"}
    actions = keys - chips
    out: dict[str, Any] = {}
    if actions == {"answer"}:
        action = "answer"
        out["answer"] = clean(body["answer"], script.caps.answer_chars, required=True)
    elif actions == {"skip"} and body["skip"] is True:
        action = "skip"
    elif actions == {"form"} and body["form"] is True:
        action = "form"
    elif actions == {"focus_lessons", "skip_lessons"}:
        action = "pick"
        out["focus"] = lesson_ids(body["focus_lessons"], script.fields.focus_lessons_max)
        out["skip"] = lesson_ids(body["skip_lessons"], script.fields.skip_lessons_max)
    else:
        raise invalid()
    if chips and (len(chips) > 1 or action not in ("answer", "skip")):
        raise invalid()
    for key in chips:
        value = chip(script, key, body[key])
        if value is None:
            raise invalid()
        out["chip"] = (key, value)
    return step, action, out


async def get_intake(ctx: Ctx) -> Response:
    intake_id, now = _intake_id(ctx), _now(ctx)
    async with ctx.engine.begin() as conn:
        _it, requested = await calls.prepare(conn, intake_id, ctx.signed_in.id, now, allow_closed=True)
    await _enqueue(ctx, requested, now)
    return await _view_response(ctx, intake_id)


async def post_step(ctx: Ctx) -> Response:
    intake_id, now, script = _intake_id(ctx), _now(ctx), load()
    body = await _body(ctx)
    step, action, parsed = _parse_step(script, body)
    sha = _sha(body)
    async with ctx.engine.begin() as conn:
        it, requested = await calls.prepare(conn, intake_id, ctx.signed_in.id, now)
        if step != it.step:
            if not (step < it.step and sha == it.last_body_sha256):
                raise GoalError(409, "step_stale")
        else:  # an idempotent retry writes nothing of its own; what `prepare` requested is enqueued below
            requested += await _accept(conn, script, it, action, parsed, sha, now)
    await _enqueue(ctx, requested, now)
    return await _view_response(ctx, intake_id)


async def _accept(
    conn: AsyncConnection, script: Script, it: Any, action: str, parsed: dict[str, Any], sha: str,
    now: dt.datetime,
) -> list[uuid.UUID]:
    """The accepted step: phase-dependent checks, the lesson lookup, the event and its writes."""
    s = it.state
    if s.phase == "form" and action != "form":
        raise invalid()
    if "chip" in parsed and script.slot(s.slot).chips != parsed["chip"][0]:
        raise invalid()
    seconds = max((now - it.shown_at).total_seconds(), 0.0)
    if action == "pick" and s.phase == "ask" and s.slot == "Q6" and it.course_id is not None:
        await check_lessons(conn, it.owner_id, it.course_id, parsed["focus"], parsed["skip"])
    events: dict[str, dict[str, Any]] = {
        "answer": {"answer": s.slot, "seconds": seconds},
        "skip": {"skip": s.slot},
        "form": {"form": s.slot},
        "pick": {"pick": s.slot, "seconds": seconds},
    }
    goal_id = it.goal_id
    new = await apply(conn, it, events[action], now, answer=parsed.get("answer"))
    if "chip" in parsed:
        key, value = parsed["chip"]
        await conn.execute(
            text(f"UPDATE learner_goals SET {key} = :v WHERE id = :g"),  # noqa: S608 - a closed key set
            {"v": value, "g": goal_id},
        )
    if action == "pick":
        await conn.execute(
            text("UPDATE learner_goals SET focus_lessons = CAST(:f AS uuid[]),"
                 " skip_lessons = CAST(:s AS uuid[]) WHERE id = :g"),
            {"f": parsed["focus"], "s": parsed["skip"], "g": goal_id},
        )
    await conn.execute(
        text("UPDATE goal_intakes SET last_body_sha256 = :h WHERE id = :i"), {"h": sha, "i": it.id}
    )
    return [] if new is None else [new]


async def _event_route(
    ctx: Ctx, make: Callable[[dict[str, Any]], dict[str, Any]], *, consent: bool = False
) -> Response:
    intake_id, now = _intake_id(ctx), _now(ctx)
    body = await ctx.json()
    if body is None:
        body = {}
    if not isinstance(body, dict):
        raise invalid()
    event = make(body)
    async with ctx.engine.begin() as conn:
        it, requested = await calls.prepare(conn, intake_id, ctx.signed_in.id, now)
        if consent:
            await conn.execute(
                text("UPDATE learner_goals SET consent_intake = :b WHERE id = :g"),
                {"b": event["consent"], "g": it.goal_id},
            )
            it.consent_intake = event["consent"]
        new = await apply(conn, it, event, now)
        if new is not None:
            requested.append(new)
    await _enqueue(ctx, requested, now)
    return await _view_response(ctx, intake_id)


def _consent_event(body: dict[str, Any]) -> dict[str, Any]:
    if set(body) != {"intake"}:
        raise invalid()
    return {"consent": _bool(body["intake"])}


def _done_event(body: dict[str, Any]) -> dict[str, Any]:
    if body:
        raise invalid()
    return {"done_for_now": True}


def _redo_event(body: dict[str, Any]) -> dict[str, Any]:
    if set(body) != {"slot"} or body["slot"] not in {s.id for s in load().slots}:
        raise invalid()
    return {"redo": body["slot"]}


async def post_consent(ctx: Ctx) -> Response:
    return await _event_route(ctx, _consent_event, consent=True)


async def post_done(ctx: Ctx) -> Response:
    return await _event_route(ctx, _done_event)


async def post_redo(ctx: Ctx) -> Response:
    return await _event_route(ctx, _redo_event)


async def discard(ctx: Ctx) -> Response:
    intake_id, owner = _intake_id(ctx), ctx.signed_in.id
    async with ctx.engine.begin() as conn:
        await lock(conn, owner)
        it = await load_intake(conn, intake_id, owner)
        if it is None:
            raise GoalError(404, "intake_unknown")
        if it.phase == "closed":
            raise GoalError(409, "intake_closed")
        await conn.execute(
            text("DELETE FROM learner_goals WHERE id = :g AND state = 'draft'"), {"g": it.goal_id}
        )
    return Response(status_code=204)


# ---- FR-GOAL-11: approve -----------------------------------------------------------------------------------


async def approve(ctx: Ctx) -> Response:
    intake_id, now, script = _intake_id(ctx), _now(ctx), load()
    body = await _body(ctx)
    if not set(body) <= APPROVE_KEYS or "statement" not in body:
        raise invalid()
    values = body_values(script, body, partial=True)
    for key in ("consent_tutor", "consent_compile"):
        if key in body:
            values[key] = _bool(body[key])
    owner = ctx.signed_in.id
    async with ctx.engine.begin() as conn:
        it, _requested = await calls.prepare(conn, intake_id, owner, now)
        if it.state.phase != "summary":
            raise GoalError(409, "not_in_summary")
        if it.course_id is None:
            raise GoalError(409, "not_attached")
        course = it.course_id
        draft = (
            await conn.execute(
                text("SELECT focus_lessons, skip_lessons, statement_draft, statement_draft_source"
                     " FROM learner_goals WHERE id = :g"),
                {"g": it.goal_id},
            )
        ).mappings().one()
        live = set(await live_lessons(conn, owner, course))
        if "focus_lessons" in values or "skip_lessons" in values:
            await check_lessons(
                conn, owner, course, values.get("focus_lessons", []), values.get("skip_lessons", [])
            )
        focus = values.get("focus_lessons", list(keep(draft["focus_lessons"], live)))
        skip = values.get("skip_lessons", list(keep(draft["skip_lessons"], live)))
        if set(focus) & set(skip):
            raise GoalError(400, "lesson_unknown")
        values["focus_lessons"], values["skip_lessons"] = focus, skip
        rows = await version_rows(conn, owner, course)
        top = rows[0]["version"] if rows else None
        version = (top or 0) + 1
        sets = {k: v for k, v in values.items() if k != "use_contexts"}
        assignments = ", ".join(
            f"{k} = CAST(:{k} AS uuid[])" if k in ("focus_lessons", "skip_lessons") else f"{k} = :{k}"
            for k in sets
        )
        if "use_contexts" in values:
            assignments += ", use_contexts = CAST(:use_contexts AS jsonb)"
            sets["use_contexts"] = json.dumps(values["use_contexts"])
        await conn.execute(
            text(
                f"UPDATE learner_goals SET {assignments}, state = 'approved', version = :version,"  # noqa: S608
                " supersedes = :supersedes, approved_at = :now WHERE id = :g"
            ),
            {**sets, "version": version, "supersedes": top, "now": now, "g": it.goal_id},
        )
        counters = await report.counters(conn, it, values["statement"], draft["statement_draft"],
                                         draft["statement_draft_source"])
        assigns = ", ".join(f"{k} = :{k}" for k in counters if k != "slots")
        await conn.execute(
            text(
                f"UPDATE goal_intakes SET {assigns}, slots = CAST(:slots AS jsonb), phase = 'closed',"  # noqa: S608
                " closed_at = :now, step = step + 1 WHERE id = :i"
            ),
            {**counters, "slots": json.dumps(counters["slots"]), "now": now, "i": intake_id},
        )
        await conn.execute(text("DELETE FROM goal_turns WHERE intake_id = :i"), {"i": intake_id})
        await conn.execute(text("DELETE FROM goal_calls WHERE intake_id = :i"), {"i": intake_id})
    return JSONResponse({"version": version}, status_code=201)


# ---- FR-GOAL-12: attach ------------------------------------------------------------------------------------


async def attach(ctx: Ctx) -> Response:
    body = await _body(ctx)
    if set(body) != {"material_id", "course_id"} or not isinstance(body["material_id"], str):
        raise invalid()
    course = _uuid(body["course_id"])
    if course is None:
        raise invalid()
    owner, now = ctx.signed_in.id, _now(ctx)
    async with ctx.engine.begin() as conn:
        await lock(conn, owner)
        await live_course(conn, owner, course)
        found = (
            await conn.execute(
                text(
                    "SELECT g.id, i.id FROM learner_goals g JOIN goal_intakes i ON i.goal_id = g.id"
                    " WHERE g.owner_id = :o AND g.material_id = :m AND g.state = 'draft'"
                    " AND g.course_id IS NULL"
                ),
                {"o": owner, "m": body["material_id"]},
            )
        ).first()
        if found is None:
            return JSONResponse({"attached": False})
        taken = (
            await conn.execute(
                text("SELECT 1 FROM learner_goals WHERE owner_id = :o AND course_id = :c"
                     " AND state = 'draft'"),
                {"o": owner, "c": course},
            )
        ).first()
        if taken is not None:
            raise GoalError(409, "draft_exists")
        await conn.execute(
            text("UPDATE learner_goals SET course_id = :c WHERE id = :g"), {"c": course, "g": found[0]}
        )
        it, requested = await calls.prepare(conn, found[1], owner, now)
        new = await apply(conn, it, {"attach": True}, now)
        if new is not None:
            requested.append(new)
    await _enqueue(ctx, requested, now)
    return JSONResponse({"attached": True, "intake_id": str(found[1])})


# ---- FR-GOAL-13: the goal page -----------------------------------------------------------------------------


def _course_param(ctx: Ctx) -> uuid.UUID:
    course = _uuid(ctx.request.query_params.get("course_id"))
    if course is None:
        raise GoalError(404, "course_unknown")
    return course


def goal_body(goal: Any) -> dict[str, Any]:
    return {
        "version": goal.version,
        "source": goal.source,
        "statement": goal.statement,
        **{k: getattr(goal, k) for k in PHRASING},
        "use_contexts": [dict(u) for u in goal.use_contexts],
        "goal_kind": goal.goal_kind,
        "self_level": goal.self_level,
        "focus_lessons": [str(x) for x in goal.focus_lessons],
        "skip_lessons": [str(x) for x in goal.skip_lessons],
        "consent": {"tutor": goal.consent_tutor, "compile": goal.consent_compile},
        "approved_at": goal.approved_at.isoformat(),
        "dropped": goal.dropped,
    }


async def page(ctx: Ctx) -> Response:
    course, owner = _course_param(ctx), ctx.signed_in.id
    language = ctx.request.query_params.get("language", "ru")
    if language not in LANGUAGES:
        raise invalid()
    script = load()
    async with ctx.engine.connect() as conn:
        await live_course(conn, owner, course)
        goal = await current_goal(conn, owner, course)
        draft = (
            await conn.execute(
                text("SELECT i.id, i.phase FROM learner_goals g JOIN goal_intakes i ON i.goal_id = g.id"
                     " WHERE g.owner_id = :o AND g.course_id = :c AND g.state = 'draft'"),
                {"o": owner, "c": course},
            )
        ).first()
        reask = await _open_reask(conn, owner, course)
        rows = await version_rows(conn, owner, course)
        live = await live_lessons(conn, owner, course)
    flags = {
        "no_focus": goal is not None and not goal.focus_lessons,
        "most_not_needed": goal is not None and len(goal.skip_lessons) > len(live) / 2,
        "refocus": goal is not None and goal.refocus,
    }
    return JSONResponse({
        "course_id": str(course),
        "current": goal_body(goal) if goal is not None else None,
        "draft": {"intake_id": str(draft[0]), "phase": draft[1]} if draft is not None else None,
        "reask": {"id": str(reask[0]), "trigger": reask[1]} if reask is not None else None,
        "versions": [
            {"version": r["version"], "state": r["state"], "source": r["source"],
             "created_at": r["created_at"].isoformat(),
             "approved_at": r["approved_at"].isoformat() if r["approved_at"] is not None else None}
            for r in rows
        ],
        "flags": flags,
        "texts": {
            "consent": {k: v[language] for k, v in script.consent_texts.items()},
            "notices": {k: v[language] for k, v in script.notices.items()},
        },
    })


# ---- FR-GOAL-14: edit and withdraw -------------------------------------------------------------------------


async def post_version(ctx: Ctx) -> Response:
    body, script = await _body(ctx), load()
    if not set(body) <= {"course_id", "base_version", "action", "fields"} or not {
        "course_id", "base_version", "action"
    } <= set(body):
        raise invalid()
    course = _uuid(body["course_id"])
    base = body["base_version"]
    action = body["action"]
    if course is None or action not in ("edit", "withdraw") or not (
        base is None or (isinstance(base, int) and not isinstance(base, bool))
    ):
        raise invalid()
    values: dict[str, Any] = {}
    if action == "edit":
        fields = body.get("fields")
        if not isinstance(fields, dict) or set(fields) != BODY_KEYS:  # the whole version body (FR-GOAL-14)
            raise invalid()
        values = body_values(script, fields, partial=False)
        consent = fields["consent"]
        if not isinstance(consent, dict) or set(consent) != {"tutor", "compile"}:
            raise invalid()
        values["consent_tutor"] = _bool(consent["tutor"])
        values["consent_compile"] = _bool(consent["compile"])
    elif "fields" in body:
        raise invalid()
    owner, now = ctx.signed_in.id, _now(ctx)
    async with ctx.engine.begin() as conn:
        await lock(conn, owner)
        await live_course(conn, owner, course)
        rows = await version_rows(conn, owner, course)
        top = rows[0] if rows else None
        if (top["version"] if top else None) != base:
            raise GoalError(409, "version_stale")
        if action == "edit":
            await check_lessons(conn, owner, course, values["focus_lessons"], values["skip_lessons"])
            values["consent_intake"] = bool(top["consent_intake"]) if top else False
            state, approved_at = "approved", now
        else:
            if top is None or top["state"] != "approved":
                raise GoalError(409, "version_stale")
            empty: dict[str, Any] = {"statement": None, "use_contexts": [], "goal_kind": None,
                                     "self_level": None, "focus_lessons": [], "skip_lessons": [],
                                     "consent_intake": False, "consent_tutor": False,
                                     "consent_compile": False}
            empty.update(dict.fromkeys(PHRASING))
            values = empty
            state, approved_at = "withdrawn", None
        version = (base or 0) + 1
        await insert_version(conn, owner, course, version, base, state, "edit", values, now, approved_at)
    return JSONResponse({"version": version}, status_code=201)


async def insert_version(
    conn: AsyncConnection, owner: uuid.UUID, course: uuid.UUID, version: int, supersedes: int | None,
    state: str, source: str, values: dict[str, Any], created_at: dt.datetime, approved_at: dt.datetime | None,
) -> None:
    """One non-draft row (edit, withdraw, recheck); every value from the learner's request or the current
    version (FR-GOAL-11)."""
    cols = (
        "statement", *PHRASING, "goal_kind", "self_level", "consent_intake", "consent_tutor",
        "consent_compile",
    )
    await conn.execute(
        text(
            "INSERT INTO learner_goals (owner_id, course_id, version, supersedes, state, source,"  # noqa: S608
            f" {', '.join(cols)}, use_contexts, focus_lessons, skip_lessons, created_at,"
            " approved_at) VALUES (:o, :c, :v, :sup, :st, :src,"
            f" {', '.join(':' + c for c in cols)}, CAST(:uc AS jsonb), CAST(:fl AS uuid[]),"
            " CAST(:sl AS uuid[]), :ca, :aa)"
        ),
        {"o": owner, "c": course, "v": version, "sup": supersedes, "st": state, "src": source,
         **{c: values[c] for c in cols}, "uc": json.dumps(values["use_contexts"]),
         "fl": list(values["focus_lessons"]), "sl": list(values["skip_lessons"]), "ca": created_at,
         "aa": approved_at},
    )


# ---- FR-GOAL-17: re-asks -----------------------------------------------------------------------------------


async def _open_reask(conn: AsyncConnection, owner: uuid.UUID, course: uuid.UUID) -> Any:
    return (
        await conn.execute(
            text("SELECT id, trigger FROM goal_reasks WHERE owner_id = :o AND course_id = :c"
                 " AND answer IS NULL ORDER BY offered_at DESC LIMIT 1"),
            {"o": owner, "c": course},
        )
    ).first()


async def post_reask(ctx: Ctx) -> Response:
    body = await _body(ctx)
    course = _uuid(body.get("course_id")) if set(body) == {"course_id"} else None
    if course is None:
        raise invalid()
    owner, now = ctx.signed_in.id, _now(ctx)
    async with ctx.engine.begin() as conn:
        await lock(conn, owner)
        await live_course(conn, owner, course)
        goal = await current_goal(conn, owner, course)
        found = await _open_reask(conn, owner, course)
        if found is None:
            trigger = drift.due(now, await _goal_info(conn, goal), await _plan(conn, course),
                                await _lessons(conn, owner, course), await _reasks(conn, owner, course))
            if trigger is not None:
                rid = (
                    await conn.execute(
                        text("INSERT INTO goal_reasks (owner_id, course_id, trigger, offered_at)"
                             " VALUES (:o, :c, :t, :n) RETURNING id"),
                        {"o": owner, "c": course, "t": trigger, "n": now},
                    )
                ).scalar_one()
                found = (rid, trigger)
    if found is None:
        return JSONResponse({"reask": None})
    return JSONResponse({"reask": {
        "id": str(found[0]), "trigger": found[1], "statement": goal.statement if goal else None,
        "refocus": goal.refocus if goal else False,
    }})


async def _goal_info(conn: AsyncConnection, goal: Any) -> drift.GoalInfo | None:
    return None if goal is None else drift.GoalInfo(goal.approved_at)


async def _plan(conn: AsyncConnection, course: uuid.UUID) -> drift.PlanInfo | None:
    row = (
        await conn.execute(
            text("SELECT start_date, total_weeks, confirmed_at FROM study_plans WHERE course_id = :c"),
            {"c": course},
        )
    ).first()
    return None if row is None else drift.PlanInfo(row[0], row[1], row[2])


async def _lessons(conn: AsyncConnection, owner: uuid.UUID, course: uuid.UUID) -> drift.Lessons:
    row = (
        await conn.execute(
            text(
                "SELECT count(*), count(p.lesson_id) FROM lessons l LEFT JOIN lesson_progress p"
                " ON p.lesson_id = l.id AND p.user_id = :o WHERE l.course_id = :c AND l.owner_id = :o"
                " AND l.deleted_at IS NULL AND l.skipped_at IS NULL"
            ),
            {"o": owner, "c": course},
        )
    ).one()
    return drift.Lessons(int(row[0]), int(row[1]))


async def _reasks(conn: AsyncConnection, owner: uuid.UUID, course: uuid.UUID) -> list[drift.Reask]:
    result = await conn.execute(
        text("SELECT trigger, offered_at FROM goal_reasks WHERE owner_id = :o AND course_id = :c"),
        {"o": owner, "c": course},
    )
    return [drift.Reask(r[0], r[1]) for r in result]


async def answer_reask(ctx: Ctx) -> Response:
    rid = _uuid(ctx.request.path_params.get("reask_id"))
    body = await _body(ctx)
    if set(body) != {"answer"} or body["answer"] not in ("yes", "adjust", "drop_part"):
        raise invalid()
    if rid is None:
        raise GoalError(404, "reask_unknown")
    owner, now, answer = ctx.signed_in.id, _now(ctx), body["answer"]
    async with ctx.engine.begin() as conn:
        await lock(conn, owner)
        row = (
            await conn.execute(
                text("SELECT course_id FROM goal_reasks WHERE id = :r AND owner_id = :o AND answer IS NULL"),
                {"r": rid, "o": owner},
            )
        ).first()
        if row is None:
            raise GoalError(404, "reask_unknown")
        course = row[0]
        recheck = None
        goal = await current_goal(conn, owner, course) if answer == "yes" else None
        if goal is not None:
            recheck = goal.version + 1
            values = {
                "statement": goal.statement, **{k: getattr(goal, k) for k in PHRASING},
                "use_contexts": [dict(u) for u in goal.use_contexts], "goal_kind": goal.goal_kind,
                "self_level": goal.self_level, "focus_lessons": list(goal.focus_lessons),
                "skip_lessons": list(goal.skip_lessons), "consent_intake": goal.consent_intake,
                "consent_tutor": goal.consent_tutor, "consent_compile": goal.consent_compile,
            }
            await insert_version(
                conn, owner, course, recheck, goal.version, "approved", "recheck", values, now, now
            )
        await conn.execute(
            text("UPDATE goal_reasks SET answer = :a, answered_at = :n, recheck_version = :v WHERE id = :r"),
            {"a": answer, "n": now, "v": recheck, "r": rid},
        )
    return JSONResponse({"id": str(rid), "answer": answer, "version": recheck})


# ---- FR-GOAL-19: the goal-page delete ----------------------------------------------------------------------


async def delete_goal(ctx: Ctx) -> Response:
    course, owner = _course_param(ctx), ctx.signed_in.id
    body = await ctx.json()
    confirm = body.get("confirm") if isinstance(body, dict) else None
    if not isinstance(confirm, str) or confirm != ctx.signed_in.handle:
        raise GoalError(400, "confirm_mismatch")
    async with ctx.engine.begin() as conn:
        await lock(conn, owner)
        if await course_state(conn, owner, course) is None:
            raise GoalError(404, "course_unknown")
        await delete_goal_data(conn, owner, course)
    return Response(status_code=204)


ROUTES: Final[tuple[Route, ...]] = (
    Route("POST", "/api/goal/intakes", "session", guarded("start", start)),
    Route("GET", "/api/goal/intakes/{intake_id}", "session", guarded("intake", get_intake)),
    Route("POST", "/api/goal/intakes/{intake_id}/steps", "session", guarded("steps", post_step)),
    Route("POST", "/api/goal/intakes/{intake_id}/consent", "session", guarded("consent", post_consent)),
    Route("POST", "/api/goal/intakes/{intake_id}/done", "session", guarded("done", post_done)),
    Route("POST", "/api/goal/intakes/{intake_id}/redo", "session", guarded("redo", post_redo)),
    Route("POST", "/api/goal/intakes/{intake_id}/approve", "session", guarded("approve", approve)),
    Route("DELETE", "/api/goal/intakes/{intake_id}", "session", guarded("discard", discard)),
    Route("POST", "/api/goal/attach", "session", guarded("attach", attach)),
    Route("GET", "/api/goal", "session", guarded("page", page)),
    Route("DELETE", "/api/goal", "recent_session", guarded("delete", delete_goal)),
    Route("POST", "/api/goal/versions", "session", guarded("versions", post_version)),
    Route("POST", "/api/goal/reasks", "session", guarded("reask", post_reask)),
    Route("POST", "/api/goal/reasks/{reask_id}", "session", guarded("reask_answer", answer_reask)),
)
