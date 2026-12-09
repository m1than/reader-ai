"""SRV-PIPELINE FR-PIPELINE-34: the G1 sector proposal's rules and its job (`pipeline.sectors`).

The job reads the proposal, the course's lessons in order and the material's outline, makes one `draft`-task
call on its own ledger run (run_id = the proposal id, lesson null, stage `sectors`), and stores the validated
output as `proposed`. Every write is conditional on the proposal still being `drafting` under its row lock
(FR-PIPELINE-39); a replaced or withdrawn row keeps its state and only its cost is reconciled from the ledger.
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from collections.abc import Collection, Sequence
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Final

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from reader.agent import ledger
from reader.agent.errors import AgentError, BudgetRefused, TransientAgentError
from reader.agent.provider import StageCall
from reader.ingest import views
from reader.jobs import JobContext
from reader.pipeline import runtime as runtime_mod
from reader.pipeline import signals
from reader.pipeline.prompts import PREAMBLE, PROMPTS_DIR

log = logging.getLogger("reader.pipeline")

SECTORS_MAX: Final = 12  # bounds.sectors_max
SECTOR_TITLE_CHARS: Final = 200  # bounds.sector_title_chars
OUTLINE_MAX_CHARS: Final = 60000  # bounds.outline_max_chars
LESSON_LIST_MAX_CHARS: Final = 20000  # bounds.sectors_lesson_list_max_chars
MAX_OUTPUT_TOKENS: Final = 4000  # bounds.sectors_max_output_tokens
CAP_USD: Final = Decimal("1.00")  # bounds.sectors_cap_usd: the run cap of the proposal's own ledger run
TASK: Final = "draft"
STAGE: Final = "sectors"
KEY: Final = ("proposal_id",)
PROMPT: Final = (PROMPTS_DIR / "sectors.v1.md").read_text(encoding="utf-8")
ID_RE: Final = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
# LF, CR, VT, FF, FS, GS, RS, NEL, LINE SEPARATOR, PARAGRAPH SEPARATOR
TITLE_BAD: Final = frozenset("\n\r\x0b\x0c\x1c\x1d\x1e\x85" + chr(0x2028) + chr(0x2029))
MICRO: Final = Decimal("0.000001")


class OutputInvalid(Exception):
    """The model's text is not a valid proposal (VEC-PIPELINE-9): `output_invalid`, a transient retry."""


class SectorArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    proposal_id: str


def _plain_title(value: str) -> bool:
    """1 to 200 characters, no U+0000, no line or paragraph separator, no lone UTF-16 surrogate."""
    if not 1 <= len(value) <= SECTOR_TITLE_CHARS:
        return False
    return not any(c == "\x00" or c in TITLE_BAD or "\ud800" <= c <= "\udfff" for c in value)


def parse_output(raw: str, lesson_ids: Collection[str]) -> list[dict[str, Any]]:
    """Validate the model's text (FR-PIPELINE-34's output rules); extra keys are dropped."""
    try:
        doc = json.loads(raw)
    except ValueError as e:
        raise OutputInvalid("json") from e
    items = doc.get("sectors") if isinstance(doc, dict) else None
    if not isinstance(items, list) or not 1 <= len(items) <= SECTORS_MAX:
        raise OutputInvalid("sectors")
    known = set(lesson_ids)
    seen: set[str] = set()
    covered: set[str] = set()
    out: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            raise OutputInvalid("sector")
        sid, title, lessons = item.get("id"), item.get("title"), item.get("lessons")
        if not isinstance(sid, str) or len(sid) > 64 or ID_RE.fullmatch(sid) is None or sid in seen:
            raise OutputInvalid("id")
        if not isinstance(title, str) or not _plain_title(title):
            raise OutputInvalid("title")
        if not isinstance(lessons, list) or not all(isinstance(x, str) and x in known for x in lessons):
            raise OutputInvalid("lessons")
        seen.add(sid)
        covered.update(lessons)
        out.append({"id": sid, "title": title, "lessons": list(lessons)})
    if covered != known:  # every lesson of the course in at least one sector
        raise OutputInvalid("coverage")
    return out


def _marks(value: str) -> str:
    return value.replace("⟦", "[").replace("⟧", "]")  # FR-PIPELINE-2: the delimiters cannot be forged


def render_outline(entries: Sequence[tuple[int, int | None, str]], max_chars: int) -> tuple[str, int]:
    """One entry per line, `⟦outline⟧ <level> p.<page> ⟦/outline⟧ <title>`, cut at whole entries. Returns
    the text and the number of entries cut."""
    lines = [f"⟦outline⟧ {level} p.{page} ⟦/outline⟧ {_marks(title)}" for level, page, title in entries]
    kept: list[str] = []
    size = 0
    for line in lines:
        extra = len(line) + (1 if kept else 0)
        if size + extra > max_chars:
            break
        kept.append(line)
        size += extra
    return "\n".join(kept), len(lines) - len(kept)


def lesson_list_json(lessons: Sequence[dict[str, Any]]) -> str:
    return json.dumps({"lessons": list(lessons)}, separators=(",", ":"), ensure_ascii=False)


def check_input_size(user: str) -> bool:
    """False: the serialized lesson list is over the bound and the proposal is refused before any call."""
    return len(user) <= LESSON_LIST_MAX_CHARS


def money(value: Decimal) -> str:
    return str(value.quantize(MICRO, rounding=ROUND_HALF_UP))


async def _reconcile(engine: AsyncEngine, proposal_id: uuid.UUID) -> None:
    """FR-PIPELINE-34: the cost of the proposal is the ledger's, in every state."""
    cost = await ledger.spent(engine, run_id=proposal_id)
    async with engine.begin() as conn:
        await conn.execute(
            text("UPDATE sector_proposals SET cost_usd = :c WHERE id = :p"), {"c": cost, "p": proposal_id}
        )


async def membership_rows(conn: AsyncConnection, owner: uuid.UUID, course: uuid.UUID) -> Sequence[Any]:
    """The course's current membership (FR-PIPELINE-34, -40), in lessons.ordinal order: the one query that the
    gate, the proposal and the sectors read share. Each row: plan lesson id, lesson id, title, pdf_first,
    pdf_last, material_sha256."""
    return (
        await conn.execute(
            text(
                "SELECT p.plan_lesson_id, l.id, l.title, p.pdf_first, p.pdf_last, p.material_sha256"
                " FROM course_plans p JOIN lessons l ON l.id = p.lesson_id"
                " WHERE l.course_id = :c AND p.owner_id = :o AND l.deleted_at IS NULL ORDER BY l.ordinal"
            ),
            {"c": course, "o": owner},
        )
    ).all()


async def _lessons(conn: AsyncConnection, owner: uuid.UUID, course: uuid.UUID) -> list[dict[str, Any]]:
    rows = await membership_rows(conn, owner, course)
    return [{"id": r[0], "title": r[2], "pages": [r[3], r[4]], "material": r[5]} for r in rows]


async def refuse_drafting(conn: AsyncConnection, proposal_id: uuid.UUID, code: str, cut: int) -> int:
    """FR-PIPELINE-39: a refusal sets `refused`, and only from `drafting`. Returns the rows changed."""
    result = await conn.execute(
        text(
            "UPDATE sector_proposals SET status = 'refused', refused = :code, outline_cut = :cut"
            " WHERE id = :p AND status = 'drafting'"
        ),
        {"code": code, "cut": cut, "p": proposal_id},
    )
    return int(result.rowcount)


async def store_drafting(
    conn: AsyncConnection,
    proposal_id: uuid.UUID,
    sectors: list[dict[str, Any]],
    model: str,
    cost: Decimal,
    cut: int,
) -> int:
    """FR-PIPELINE-39: the output sets `proposed`, and only from `drafting`. Returns the rows changed."""
    result = await conn.execute(
        text(
            "UPDATE sector_proposals SET status = 'proposed', sectors = CAST(:s AS jsonb),"
            " model = :m, cost_usd = :c, outline_cut = :cut WHERE id = :p AND status = 'drafting'"
        ),
        {
            "s": json.dumps(sectors, ensure_ascii=False),
            "m": model,
            "c": cost,
            "cut": cut,
            "p": proposal_id,
        },
    )
    return int(result.rowcount)


async def _refused(engine: AsyncEngine, proposal_id: uuid.UUID, code: str, cut: int) -> None:
    async with engine.begin() as conn:
        await refuse_drafting(conn, proposal_id, code, cut)  # a no-op unless the row is drafting
    log.info("sectors_refused proposal=%s code=%s", proposal_id, code)
    await _reconcile(engine, proposal_id)


async def _store(
    engine: AsyncEngine,
    proposal_id: uuid.UUID,
    owner: uuid.UUID,
    sectors: list[dict[str, Any]],
    model: str,
    cut: int,
) -> None:
    # The spend is read before the lock: a ledger read takes its own pool connection, which must not wait
    # behind this transaction's row lock. The job is the only writer of its run, so the figure is stable.
    cost = await ledger.spent(engine, run_id=proposal_id)
    async with engine.begin() as conn:
        lock = text("SELECT 1 FROM sector_proposals WHERE id = :p FOR UPDATE")
        await conn.execute(lock, {"p": proposal_id})
        if await store_drafting(conn, proposal_id, sectors, model, cost, cut) == 1:
            await signals.gate_waiting(conn, owner, "g1", proposal_id)
            log.info("sectors_proposed proposal=%s sectors=%d", proposal_id, len(sectors))
            return
    log.info("sectors_superseded proposal=%s", proposal_id)  # replaced during the call: no output stored
    await _reconcile(engine, proposal_id)


async def handle(args: SectorArgs, conn: AsyncConnection, ctx: JobContext) -> None:
    engine = conn.engine
    rt = runtime_mod.get(engine)
    pid = uuid.UUID(args.proposal_id)
    head = (
        await conn.execute(
            text("SELECT owner_id, course_id, status FROM sector_proposals WHERE id = :p"), {"p": pid}
        )
    ).first()
    if head is None or head[2] != "drafting":  # FR-PIPELINE-34: absent or not drafting: no effect
        return
    owner, course = head[0], head[1]
    lessons = await _lessons(conn, owner, course)
    material = lessons[0]["material"] if lessons else None
    pack = None if material is None else await views.active_pack(conn, owner, material)
    entries = [] if pack is None else await views.pack_outline(conn, pack)
    outline, cut = render_outline([(e.level, e.page, e.title) for e in entries], OUTLINE_MAX_CHARS)
    user = lesson_list_json([{k: v for k, v in x.items() if k != "material"} for x in lessons])
    if not check_input_size(user):
        await _refused(engine, pid, "proposal_input_too_large", cut)
        return
    system = "\n\n".join(part for part in (outline, PREAMBLE, PROMPT) if part)
    handle_name = str(await conn.scalar(text("SELECT handle FROM users WHERE id = :o"), {"o": owner}))
    await _reconcile(engine, pid)
    try:
        result = await rt.provider.run(
            StageCall(
                owner_id=owner,
                handle=handle_name,
                run_id=pid,
                lesson_id=None,
                stage=STAGE,
                task=TASK,
                attempt=ctx.attempts,
                system=system,
                prompt=user,
                max_output_tokens=MAX_OUTPUT_TOKENS,
                floor_usd=Decimal(0),  # FR-PIPELINE-34: the reserve is the worst case, not a stage floor
                run_cap_usd=CAP_USD,
                course_id=course,
                step=None,
            )
        )
    except BudgetRefused as refused:
        await _refused(engine, pid, refused.code, cut)
        return
    except AgentError:
        await _reconcile(engine, pid)
        raise
    try:
        sectors = parse_output(result.text, [x["id"] for x in lessons])
    except OutputInvalid as bad:
        await _reconcile(engine, pid)
        raise TransientAgentError("output_invalid") from bad
    await _store(engine, pid, owner, sectors, result.model, cut)
