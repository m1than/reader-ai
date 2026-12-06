"""One intake in the database (SRV-GOAL FR-GOAL-3..6, -10): load it with its draft, apply a slot-machine
event with every side effect FR-GOAL-5 and FR-GOAL-6 name (the step, `shown_at`, the asked turn, the prefill,
the draft statement, a requested call) and render the learner's view. Callers hold the learner lock."""

from __future__ import annotations

import datetime as dt
import json
import uuid
from dataclasses import dataclass
from typing import Any, Final

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from . import fill, machine
from .script import Script, load
from .store import PHRASING, jsonb

SHOWN: Final = frozenset({"ask", "form", "wait_course", "summary_pending", "summary"})


@dataclass
class Intake:
    id: uuid.UUID
    owner_id: uuid.UUID
    goal_id: uuid.UUID
    language: str
    course_title: str
    state: machine.State
    phase: str  # the stored phase: the machine's, or 'closed'
    step: int
    shown_at: dt.datetime
    last_body_sha256: str | None
    created_at: dt.datetime
    course_id: uuid.UUID | None
    material_id: str | None
    consent_intake: bool
    course_deleted: bool

    @property
    def script(self) -> Script:
        return self.state.script


_LOAD = (
    "SELECT i.id, i.owner_id, i.goal_id, i.language, i.course_title, i.machine, i.phase, i.step, i.shown_at,"
    " i.last_body_sha256, i.created_at, g.course_id, g.material_id, g.consent_intake,"
    " (c.deleted_at IS NOT NULL) AS course_deleted"
    " FROM goal_intakes i JOIN learner_goals g ON g.id = i.goal_id LEFT JOIN courses c ON c.id = g.course_id"
)


async def load_intake(conn: AsyncConnection, intake_id: uuid.UUID, owner_id: uuid.UUID) -> Intake | None:
    row = (
        await conn.execute(
            text(f"{_LOAD} WHERE i.id = :i AND i.owner_id = :o"), {"i": intake_id, "o": owner_id}
        )
    ).mappings().first()
    if row is None:
        return None
    state = machine.from_json(load(), jsonb(row["machine"]))
    return Intake(
        row["id"], row["owner_id"], row["goal_id"], row["language"], row["course_title"], state, row["phase"],
        row["step"], row["shown_at"], row["last_body_sha256"], row["created_at"], row["course_id"],
        row["material_id"], row["consent_intake"], bool(row["course_deleted"]),
    )


async def turns(conn: AsyncConnection, intake_id: uuid.UUID) -> list[dict[str, Any]]:
    """The intake's non-superseded turns, in order."""
    result = await conn.execute(
        text(
            "SELECT slot, probe, asked, asked_by, answer, answered_at FROM goal_turns"
            " WHERE intake_id = :i AND NOT superseded ORDER BY id"
        ),
        {"i": intake_id},
    )
    return [dict(r) for r in result.mappings().all()]


def answers_of(script: Script, rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """FR-GOAL-10's `answers` from non-superseded turns: per text slot, the question's answer and the
    probes'."""
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        if r["answer"] is None or script.slot(r["slot"]).kind != "text":
            continue
        entry = out.setdefault(r["slot"], {"probes": []})
        if r["probe"] == 0:
            entry["question"] = r["answer"]
        else:
            entry["probes"].append(r["answer"])
    return out


def transcript_of(script: Script, rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    """FR-GOAL-6's transcript: answered turns of text slots, in order, each {slot, asked, answer}."""
    return [
        {"slot": r["slot"], "asked": r["asked"], "answer": r["answer"]}
        for r in rows
        if r["answer"] is not None and script.slot(r["slot"]).kind == "text"
    ]


def asked_text(it: Intake, state: machine.State, output: str | None) -> tuple[str, str]:
    """The text an `ask` shows and who phrased it: the slot's question, the model's probe or the script's."""
    slot = it.script.slot(state.slot)
    if state.probe == 0:
        return slot.question[it.language], "script"
    if state.by == "model" and output is not None:
        return output, "model"
    return slot.scripted_probes[it.language][state.probe - 1], "script"


async def apply(
    conn: AsyncConnection, it: Intake, event: dict[str, Any], now: dt.datetime, *, bump: bool = True,
    output: str | None = None, answer: str | None = None, quiet: bool = False,
) -> uuid.UUID | None:
    """Advance the machine by `event` (StepError leaves everything unchanged) and write its effects; returns
    the id of the call the step requested, inserted here, for the caller to enqueue after commit."""
    before = it.state
    after = machine.advance(before, event)
    params: dict[str, Any] = {"i": it.id, "n": now}
    # done_for_now and consent off leave the pending call behind: it is discarded. attach and a repeated
    # consent on keep the machine pending, and the call stays pending (FR-GOAL-6).
    left = after.phase != before.phase or after.calls != before.calls
    if "model" not in event and before.phase in machine.PENDING and left:
        await conn.execute(
            text("UPDATE goal_calls SET state = 'discarded', finished_at = :n WHERE intake_id = :i"
                 " AND state = 'pending'"),
            params,
        )
    if "answer" in event or "pick" in event:  # the current step's turn
        await conn.execute(
            text(
                "UPDATE goal_turns SET answer = :a, answered_at = :n WHERE id = (SELECT max(id)"
                " FROM goal_turns WHERE intake_id = :i AND NOT superseded)"
            ),
            {**params, "a": answer},
        )
    if "redo" in event:
        await conn.execute(
            text("UPDATE goal_turns SET superseded = true WHERE intake_id = :i AND slot = :s"
                 " AND NOT superseded"),
            {**params, "s": event["redo"]},
        )
    step = it.step + (1 if bump else 0)
    shown_at = it.shown_at
    moved = (after.phase, after.slot, after.probe) != (before.phase, before.slot, before.probe)
    # the consent route and attach (quiet) move `shown_at` only when they produce a new `ask` (FR-GOAL-5); a
    # resolution or a reconcile that shows a new step moves it (FR-GOAL-6)
    if moved and after.phase in SHOWN and (after.phase == "ask" or not quiet):
        shown_at = now
    if moved and after.phase == "ask":
        asked, by = asked_text(it, after, output)
        await conn.execute(
            text(
                "INSERT INTO goal_turns (owner_id, intake_id, slot, probe, asked, asked_by, asked_at)"
                " VALUES (:o, :i, :s, :p, :a, :b, :n)"
            ),
            {**params, "o": it.owner_id, "s": after.slot, "p": after.probe, "a": asked, "b": by},
        )
    entering_summary = after.phase in machine.SUMMARY and before.phase not in machine.SUMMARY
    if entering_summary or (after.phase == "summary" and before.phase != "summary"):
        rows = await turns(conn, it.id)
        answers = answers_of(it.script, rows)
        if entering_summary:
            values = fill.prefill(it.script, answers)
            sets = ", ".join(f"{k} = :{k}" for k in PHRASING)
            await conn.execute(
                text(
                    f"UPDATE learner_goals SET {sets}, use_contexts = CAST(:use_contexts AS jsonb)"  # noqa: S608
                    " WHERE id = :g"
                ),
                {**{k: values[k] for k in PHRASING}, "use_contexts": json.dumps(values["use_contexts"]),
                 "g": it.goal_id},
            )
        if after.phase == "summary":
            by_model = after.by == "model" and output is not None
            draft = output if by_model else fill.template_statement(it.script, it.language, answers)
            await conn.execute(
                text("UPDATE learner_goals SET statement_draft = :d, statement_draft_source = :s"
                     " WHERE id = :g"),
                {"d": draft, "s": "model" if by_model else "template", "g": it.goal_id},
            )
    requested: uuid.UUID | None = None
    if after.calls > before.calls:
        requested = (
            await conn.execute(
                text(
                    "INSERT INTO goal_calls (owner_id, intake_id, kind, slot, step, submitted_at,"
                    " deadline_at, state) VALUES (:o, :i, :k, :s, :st, :n, :d, 'pending') RETURNING id"
                ),
                {**params, "o": it.owner_id, "k": "summary" if after.phase == "summary_pending" else "probe",
                 "s": after.slot, "st": step, "d": now + dt.timedelta(seconds=it.script.caps.deadline_s)},
            )
        ).scalar_one()
    await conn.execute(
        text(
            "UPDATE goal_intakes SET machine = CAST(:m AS jsonb), phase = :ph, step = :st, shown_at = :sh"
            " WHERE id = :i"
        ),
        {"i": it.id, "m": json.dumps(after.to_json()), "ph": after.phase, "st": step, "sh": shown_at},
    )
    it.state, it.phase, it.step, it.shown_at = after, after.phase, step, shown_at
    return requested


# ---- the view (FR-GOAL-5) ----------------------------------------------------------------------------------


async def view(conn: AsyncConnection, it: Intake) -> dict[str, Any]:
    script, s = it.script, it.state
    slot = script.slot(s.slot)
    goal = (
        await conn.execute(
            text(
                f"SELECT {', '.join(PHRASING)}, use_contexts, goal_kind, self_level, focus_lessons,"  # noqa: S608
                " skip_lessons, statement_draft, consent_intake FROM learner_goals WHERE id = :g"
            ),
            {"g": it.goal_id},
        )
    ).mappings().one()
    current = None
    if s.phase == "ask":
        current = (
            await conn.execute(
                text("SELECT asked FROM goal_turns WHERE intake_id = :i AND NOT superseded"
                     " ORDER BY id DESC LIMIT 1"),
                {"i": it.id},
            )
        ).scalar()
    lessons = None
    if s.slot == "Q6" and s.phase == "ask" and it.course_id is not None:
        result = await conn.execute(
            text(
                "SELECT id, ordinal, title FROM lessons WHERE course_id = :c AND owner_id = :o"
                " AND deleted_at IS NULL ORDER BY ordinal, id"
            ),
            {"c": it.course_id, "o": it.owner_id},
        )
        lessons = [{"id": str(r[0]), "ordinal": r[1], "title": r[2]} for r in result]
    in_summary = s.phase in machine.SUMMARY
    fields = None
    if in_summary:
        fields = {
            **{k: goal[k] for k in PHRASING},
            "use_contexts": jsonb(goal["use_contexts"]),
            "goal_kind": goal["goal_kind"],
            "self_level": goal["self_level"],
            "focus_lessons": [str(x) for x in goal["focus_lessons"]],
            "skip_lessons": [str(x) for x in goal["skip_lessons"]],
        }
    skippable = slot.skippable or (slot.kind == "text" and s.probe > 0)
    return {
        "intake_id": str(it.id),
        "step": it.step,
        "phase": it.phase,
        "slot": s.slot,
        "kind": slot.kind,
        "probe": s.probe,
        "text": current,
        "by": None if s.by == "-" else s.by,
        "probes_left": max(slot.probe_cap - s.probe, 0) if slot.kind == "text" else 0,
        "skippable": skippable if s.phase in ("ask", "form") else False,
        "chips": {slot.chips: list(script.enum(slot.chips))} if slot.chips and s.phase == "ask" else {},
        "lessons": lessons,
        "turns": s.turns,
        "consent_intake": bool(goal["consent_intake"]),
        "cap": s.cap,
        "statement_draft": goal["statement_draft"] if s.phase == "summary" else None,
        "fields": fields,
    }


def start_extras(script: Script, language: str) -> dict[str, Any]:
    """The start response's additions: Q0's frame and the three consent texts, in the intake's language."""
    return {
        "frame": script.slot("Q0").text[language],
        "consent_texts": {k: v[language] for k, v in script.consent_texts.items()},
    }
