"""The context-prefix overlay (SRV-INGEST FR-INGEST-47; ADR-0039 B1, B7): one short model-written context per
span, built in batches by the `ingest.prefix` job and started or resumed only by the owner command
`python -m reader.ingest.prefixes {start,resume,status}`.

A prefix is model text derived from the material: it is read only through `prefix_of` on a sealed overlay and
is never logged, traced or recorded elsewhere (INV-OBS-1/2). Logs carry ids, counts, batch numbers and stop
reasons.
"""

from __future__ import annotations

import argparse
import asyncio
import bisect
import hashlib
import json
import logging
import math
import os
import sys
import unicodedata
import uuid
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Final, Protocol

from asyncpg.exceptions import CannotConnectNowError, ConnectionDoesNotExistError
from procrastinate.exceptions import ConnectorException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from reader.agent.errors import AgentError, BudgetRefused, TransientAgentError
from reader.config import ConfigError, ReaderConfig, load_config
from reader.ingest import manifest, overlays, packs, views
from reader.jobs.model import JobContext, JobKind, Result, idempotency_key

log = logging.getLogger("reader.ingest")

KIND: Final = "ingest.prefix"
TASK: Final = "ingest.context_prefix"
STAGE: Final = "context_prefix"
BUILDER: Final = "ingest.prefix/1"
PROMPT_FILE: Path = Path(__file__).parent / "prompts" / "context_prefix.md"
BATCH_SPANS: Final = 25  # bounds.prefix_batch_spans
MAX_OUTPUT_TOKENS: Final = 300  # bounds.prefix_max_output_tokens
CONTEXT_CHARS_MAX: Final = 180_000  # bounds.prefix_context_chars_max
SPAN_CHARS_MAX: Final = CONTEXT_CHARS_MAX // 2  # a longer span gets a null row without a call
FAILURES_MAX: Final = 10  # bounds.prefix_consecutive_failures_max (spans)
CACHE_FLOOR_TOKENS: Final = 4096  # bounds.prefix_cache_floor_tokens
CACHE_RULE_TOKENS: Final = CACHE_FLOOR_TOKENS + 1000  # the floor plus the uncached instruction and span
CACHE_SHARE: Final = 0.5  # of the call's own measured prompt (a hit reads nearly all of it, a miss 0)
CACHE_MISSES: Final = 3
DEADLINE_S: Final = 60  # bounds.prefix_call_deadline_s
FLOOR_USD: Final = Decimal("0.0005")
MAX_ATTEMPTS: Final = 3
TIMEOUT_S: Final = 1800.0
FAILURE_STOPS: Final = frozenset({"provider_missing", "tools_mismatch", "usage_unmapped"})
BUDGET_STOPS: Final = frozenset({"cap_missing", "unknown_model"})


# ---- the pure parts ---------------------------------------------------------------------------------------


class SpanLike(Protocol):
    @property
    def locator(self) -> str | None: ...
    @property
    def page(self) -> int: ...
    @property
    def text(self) -> str: ...


class EntryLike(Protocol):
    @property
    def level(self) -> int: ...
    @property
    def page(self) -> int | None: ...


@dataclass(frozen=True)
class Unit:
    unit_no: int
    locators: tuple[str, ...]
    text: str


def units(spans: Sequence[SpanLike], outline: Sequence[EntryLike]) -> tuple[list[Unit], list[str]]:
    """Context units (parts numbered in reading order) and the spans too long for a call (null rows)."""
    starts = sorted(e.page for e in outline if e.level == 1 and e.page is not None)
    groups: dict[int, list[SpanLike]] = {}
    too_long: list[str] = []
    for span in spans:
        if span.locator is None or not span.text.strip():
            continue
        if len(span.text) > SPAN_CHARS_MAX:
            too_long.append(span.locator)
            continue
        groups.setdefault(bisect.bisect_right(starts, span.page), []).append(span)
    out: list[Unit] = []
    for key in sorted(groups):
        part: list[SpanLike] = []
        size = longest = 0
        for span in groups[key]:
            grown = size + (1 if part else 0) + len(span.text)
            if part and grown + max(longest, len(span.text)) > CONTEXT_CHARS_MAX:
                out.append(_unit(len(out), part))
                part, size, longest = [], 0, 0
                grown = len(span.text)
            part.append(span)
            size, longest = grown, max(longest, len(span.text))
        if part:
            out.append(_unit(len(out), part))
    return out, too_long


def _unit(unit_no: int, part: Sequence[SpanLike]) -> Unit:
    return Unit(unit_no, tuple(str(s.locator) for s in part), "\n".join(s.text for s in part))


def instructions(raw: bytes) -> str:
    """The text of the prompt file's one delimited instructions section (the delimiter lines are not sent)."""
    from reader.agent.judges import INSTRUCTIONS_BEGIN, INSTRUCTIONS_END

    lines = raw.decode("utf-8").split("\n")
    return "\n".join(lines[lines.index(INSTRUCTIONS_BEGIN) + 1 : lines.index(INSTRUCTIONS_END)])


def render_system(prompt: str, unit_text: str) -> str:
    return prompt + "\n\n<document>\n" + unit_text + "\n</document>"


def render_user(span_text: str) -> str:
    return "<chunk>\n" + span_text + "\n</chunk>"


def success(reply: str) -> str | None:
    out = unicodedata.normalize("NFC", reply).strip()
    return out or None


def inputs(prompt_sha256: str, model: str) -> dict[str, str]:
    return {"prompt_sha256": prompt_sha256, "model": model}


def overlay_id_for(pack_id: str, prompt_sha256: str, model: str) -> str:
    return overlays.overlay_id("prefixes", pack_id, inputs(prompt_sha256, model), BUILDER)


def prompt_sha256() -> str:
    return hashlib.sha256(PROMPT_FILE.read_bytes()).hexdigest()


# ---- configuration, identity and `wanted` ------------------------------------------------------------


def _load_config() -> ReaderConfig:
    return load_config(Path(os.environ.get("READER_CONFIG", "reader.yaml")))


CONFIG: list[Callable[[], ReaderConfig]] = [_load_config]  # read per batch, as the tutor's job does


@dataclass(frozen=True)
class Setup:
    cap: Decimal
    model: str


def setup(config: ReaderConfig) -> Setup | None:
    """The configured cap and the resolved model; None when either is absent (nothing is spent)."""
    from reader.agent.judges import line_caps
    from reader.agent.pricing import resolve_model

    cap = line_caps(config)["index_usd_per_pack"]
    task = config.tasks.get(TASK)
    if cap is None or task is None:
        return None
    try:
        model = resolve_model(task.model)
    except AgentError:
        return None
    return Setup(cap, model)


def current_id(pack_id: str, configured: Setup) -> str:
    return overlay_id_for(pack_id, prompt_sha256(), configured.model)


async def _pack_of_overlay(conn: AsyncConnection, owner_id: uuid.UUID, oid: str) -> str | None:
    found = (await conn.execute(text(
        "SELECT pack_id FROM overlays WHERE owner_id = :o AND overlay_id = :i AND kind = 'prefixes'"),
        {"o": owner_id, "i": oid})).scalar()
    return None if found is None else str(found)


async def wanted(conn: AsyncConnection, owner_id: uuid.UUID, oid: str,
                 config: ReaderConfig | None = None) -> str | None:
    """None when the overlay is the one `start` would build now for a buildable pack; else the stop reason
    (`not_configured` without the cap or the slot, else `superseded`). A config that cannot be read raises."""
    from reader.search.jobs import buildable

    configured = setup(config if config is not None else CONFIG[0]())
    if configured is None:
        return "not_configured"
    pid = await _pack_of_overlay(conn, owner_id, oid)
    if pid is None or current_id(pid, configured) != oid:
        return "superseded"
    if await buildable(conn, owner_id, pid) is None:
        return "superseded"
    sha = await packs.material_of(conn, owner_id, pid)
    deleted = (await conn.execute(text(
        "SELECT deleted_at IS NOT NULL FROM materials WHERE owner_id = :o AND sha256 = :s"),
        {"o": owner_id, "s": sha})).scalar()
    return "superseded" if deleted else None


async def prefix_of(conn: AsyncConnection, owner_id: uuid.UUID, oid: str,
                    locators: Sequence[str]) -> dict[str, str]:
    """The non-null prefix rows of a sealed, uncollected prefixes overlay for these locators."""
    rows = await conn.execute(text(
        "SELECT p.locator, p.text FROM span_prefixes p JOIN overlays o"
        " ON o.owner_id = p.owner_id AND o.overlay_id = p.overlay_id"
        " WHERE p.owner_id = :o AND p.overlay_id = :i AND o.state = 'sealed' AND o.collected_at IS NULL"
        " AND p.text IS NOT NULL AND p.locator = ANY(:l)"),
        {"o": owner_id, "i": oid, "l": list(locators)})
    return {str(r[0]): str(r[1]) for r in rows}


# ---- the queue the command passes (amendment_3, B1) --------------------------------------------------


class DeferringQueue:
    """Reads go through to the `Jobs`; `enqueue` and `requeue_dead` only record until `flush`, which the
    command calls after the pack's transaction commits (a rolled-back transaction's records are dropped)."""

    def __init__(self, jobs: Any) -> None:
        self.jobs = jobs
        self.records: list[tuple[str, str, Any]] = []
        self.flushed: list[tuple[str, Result]] = []

    @property
    def catalog(self) -> Any:
        return self.jobs.catalog

    @property
    def engine(self) -> Any:
        return self.jobs.engine

    async def job_status(self, kind: str, key: str) -> str:
        return str(await self.jobs.job_status(kind, key))

    async def enqueue(self, kind: str, args: Any, schedule_in: int = 0) -> Result:
        self.records.append(("enqueue", kind, (args, schedule_in)))
        return Result("queued")

    async def requeue_dead(self, kind: str, key: str) -> Result:
        self.records.append(("requeue", kind, key))
        return Result("queued")

    def drop(self) -> None:
        self.records.clear()

    async def flush(self) -> list[Result]:
        """The recorded calls, in order; each result's kind name is kept in `self.flushed`."""
        records, self.records = self.records, []
        out: list[Result] = []
        self.flushed = []
        for op, kind, value in records:
            if op == "enqueue":
                args, schedule_in = value
                got = await self.jobs.enqueue(kind, args, schedule_in) if schedule_in else \
                    await self.jobs.enqueue(kind, args)
            else:
                got = await self.jobs.requeue_dead(kind, value)
            out.append(got)
            self.flushed.append((kind, got))
        return out


def _args(owner_id: uuid.UUID, oid: str, batch_no: int, resume_no: int) -> dict[str, Any]:
    return {"owner_id": str(owner_id), "overlay_id": oid, "batch_no": batch_no, "resume": resume_no}


# ---- start, resume and activation --------------------------------------------------------------------------


async def _overlay_state(conn: AsyncConnection, owner_id: uuid.UUID, oid: str) -> str:
    row = (await conn.execute(text(
        "SELECT state, collected_at IS NOT NULL FROM overlays WHERE owner_id = :o AND overlay_id = :i"),
        {"o": owner_id, "i": oid})).first()
    return "none" if row is None else ("collected" if row[1] else str(row[0]))


async def _head_names(conn: AsyncConnection, owner_id: uuid.UUID, pid: str) -> dict[str, str]:
    view = await manifest.active_view(conn, owner_id)
    return next((dict(e["overlays"]) for e in view.entry["packs"] if e["pack_id"] == pid), {})


async def would_begin(conn: AsyncConnection, owner_id: uuid.UUID, pid: str, configured: Setup) -> bool:
    """The command's spend count: `start` would begin a new overlay for this buildable pack."""
    oid = current_id(pid, configured)
    return (await _head_names(conn, owner_id, pid)).get("prefixes") != oid and (
        await _overlay_state(conn, owner_id, oid) == "none")


async def start(conn: AsyncConnection, owner_id: uuid.UUID, pid: str, queue: Any,
                config: ReaderConfig | None = None) -> str:
    """FR-INGEST-47 Start, in the caller's transaction; enqueues only through `queue`."""
    from reader.search.jobs import buildable

    configured = setup(config if config is not None else CONFIG[0]())
    if configured is None:
        log.info("ingest.prefix not_configured")
        return "not_configured"
    if await buildable(conn, owner_id, pid) is None:
        return "not_buildable"
    oid = current_id(pid, configured)
    if (await _head_names(conn, owner_id, pid)).get("prefixes") == oid:
        return "active"
    state = await _overlay_state(conn, owner_id, oid)
    if state == "collected":
        log.info("ingest.prefix collected")
        return "collected"
    if state == "sealed":
        await activate_sealed(conn, owner_id, pid, oid, queue)
        return "sealed"
    if state == "building":
        return "building"
    await overlays.begin(conn, owner_id, oid, kind="prefixes", pack_id=pid,
                         inputs=inputs(prompt_sha256(), configured.model), builder_version=BUILDER)
    await conn.execute(text(
        "INSERT INTO prefix_builds (owner_id, overlay_id, next_batch, resume) VALUES (:o, :i, 0, 0)"),
        {"o": owner_id, "i": oid})
    await queue.enqueue(KIND, _args(owner_id, oid, 0, 0))
    log.info("ingest.prefix begun")
    return "begun"


async def activate_sealed(conn: AsyncConnection, owner_id: uuid.UUID, pid: str, oid: str, queue: Any) -> None:
    """Prefixes and the vectors over them activate together: both now when those vectors are sealed, else the
    prefixes are requested and the embed over them is ensured (through `queue`, or after the batch's commit by
    the kind's `after_end` when `queue` is None)."""
    from reader.search import jobs as search_jobs

    vid = await search_jobs.overlay_for(conn, owner_id, pid, prefix_overlay_id=oid)
    if await search_jobs.overlay_state(conn, owner_id, vid) == "sealed":
        await manifest.request_activation(conn, owner_id, pid, {"prefixes": oid, "vectors": vid})
        await manifest.try_activate(conn, owner_id, pid, queue=queue)
        return
    await manifest.request_activation(conn, owner_id, pid, {"prefixes": oid})
    if queue is not None:
        sha = await packs.material_of(conn, owner_id, pid)
        await packs.SEARCH_ENSURE[0](conn, owner_id, str(sha), queue=queue)


def job_key(owner_id: uuid.UUID, oid: str, batch_no: int, resume_no: int) -> str:
    payload = PrefixArgs(owner_id=owner_id, overlay_id=oid, batch_no=batch_no, resume=resume_no)
    return idempotency_key(JOB_KIND, payload.model_dump(mode="json"))


_RESUMABLE: Final = (
    "SELECT b.overlay_id, b.next_batch, b.resume FROM prefix_builds b"
    " JOIN overlays o ON o.owner_id = b.owner_id AND o.overlay_id = b.overlay_id"
    " JOIN base_packs p ON p.owner_id = o.owner_id AND p.pack_id = o.pack_id"
    " WHERE b.owner_id = :o AND p.material_sha256 = :s AND o.state = 'building'"
    " AND o.collected_at IS NULL ORDER BY b.overlay_id"
)
_RESUMABLE_LOCKED: Final = _RESUMABLE + " FOR UPDATE OF b"  # two commands never both re-enqueue a row


async def _resumable(conn: AsyncConnection, owner_id: uuid.UUID, material_sha256: str, queue: Any,
                     config: ReaderConfig | None, *, lock: bool) -> list[tuple[str, int, int]]:
    rows = (await conn.execute(text(_RESUMABLE_LOCKED if lock else _RESUMABLE),
                               {"o": owner_id, "s": material_sha256})).all()
    out: list[tuple[str, int, int]] = []
    for oid, next_batch, resume_no in rows:
        if await wanted(conn, owner_id, str(oid), config) is not None:
            continue
        status = await queue.job_status(KIND, job_key(owner_id, str(oid), int(next_batch), int(resume_no)))
        if status not in ("queued", "running"):
            out.append((str(oid), int(next_batch), int(resume_no)))
    return out


async def resume(conn: AsyncConnection, owner_id: uuid.UUID, material_sha256: str, queue: Any,
                 config: ReaderConfig | None = None) -> int:
    """FR-INGEST-47 Resume: every wanted building chain of the material whose due job is neither queued nor
    running continues at its next batch under resume + 1; returns how many."""
    due = await _resumable(conn, owner_id, material_sha256, queue, config, lock=True)
    for oid, next_batch, resume_no in due:
        await conn.execute(text(
            "UPDATE prefix_builds SET resume = :r, stopped = NULL, updated_at = now()"
            " WHERE owner_id = :o AND overlay_id = :i"), {"r": resume_no + 1, "o": owner_id, "i": oid})
        await queue.enqueue(KIND, _args(owner_id, oid, next_batch, resume_no + 1))
    if due:
        log.info("ingest.prefix resumed count=%d", len(due))
    return len(due)


async def after_flush(engine: AsyncEngine, jobs: Any, owner_id: uuid.UUID, material_sha256: str,
                      results: Sequence[Result | tuple[str, Result]],
                      config: ReaderConfig | None = None) -> int:
    """An `ingest.prefix` key left `already_done` or `dead` by an earlier crash: one more resume for the
    material. `results` are flush results, or (kind, result) pairs (`DeferringQueue.flushed`), whose other
    kinds (search.embed, try_activate's follow-ups) are ignored."""
    own = [r[1] if isinstance(r, tuple) else r for r in results if not isinstance(r, tuple) or r[0] == KIND]
    if not any(r.kind in ("already_done", "dead") for r in own):
        return 0
    queue = DeferringQueue(jobs)
    async with engine.begin() as conn:
        count = await resume(conn, owner_id, material_sha256, queue, config)
    await queue.flush()
    return count


# ---- the batch job -----------------------------------------------------------------------------------


class PrefixArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    owner_id: uuid.UUID
    overlay_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    batch_no: int = Field(ge=0)
    resume: int = Field(ge=0)


ProviderFactory = Callable[[AsyncEngine, ReaderConfig], AbstractAsyncContextManager[Any]]


@asynccontextmanager
async def _agent_provider(engine: AsyncEngine, config: ReaderConfig) -> AsyncIterator[Any]:
    from reader.agent.provider import AgentProvider, HttpProxyClient

    proxy = HttpProxyClient()
    try:
        yield AgentProvider(engine, config, proxy)
    finally:
        await proxy.aclose()


PROVIDER: list[ProviderFactory] = [_agent_provider]


async def write_row(engine: AsyncEngine, owner_id: uuid.UUID, oid: str, pid: str, locator: str,
                    body: str | None, unit_no: int) -> bool:
    """One row in its own transaction under the pack lock; False when the overlay or the pack is gone."""
    async with engine.begin() as conn:
        await packs.lock_packs(conn, [pid])
        if not await _live(conn, owner_id, oid):
            return False
        await conn.execute(text(
            "INSERT INTO span_prefixes (owner_id, overlay_id, pack_id, locator, text, unit_no)"
            " VALUES (:o, :i, :p, :l, :t, :u) ON CONFLICT DO NOTHING"),
            {"o": owner_id, "i": oid, "p": pid, "l": locator, "t": body, "u": unit_no})
    return True


async def _live(conn: AsyncConnection, owner_id: uuid.UUID, oid: str) -> bool:
    """The overlay is building and not collected, its pack neither collected nor purged."""
    return (await conn.execute(text(
        "SELECT 1 FROM overlays o JOIN base_packs b ON b.owner_id = o.owner_id AND b.pack_id = o.pack_id"
        " WHERE o.owner_id = :o AND o.overlay_id = :i AND o.state = 'building' AND o.collected_at IS NULL"
        " AND b.collected_at IS NULL AND b.purged_at IS NULL"),
        {"o": owner_id, "i": oid})).first() is not None


class Stop(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass
class Batch:
    """One batch's calls; the counters live in memory (a resumed chain starts them at 0)."""

    engine: AsyncEngine
    provider: Any
    owner_id: uuid.UUID
    handle: str
    oid: str
    pid: str
    configured: Setup
    ctx: JobContext
    prompt: str
    by_locator: Mapping[str, Any]
    unit_of: Mapping[str, Unit]

    def _call(self, span: Any) -> Any:
        from reader.agent.judges import scope_run_id
        from reader.agent.provider import StageCall

        unit = self.unit_of[span.locator]
        return StageCall(
            owner_id=self.owner_id, handle=self.handle,
            run_id=scope_run_id(self.owner_id, "overlay", self.oid), lesson_id=None, stage=STAGE, task=TASK,
            attempt=self.ctx.attempts,
            system=render_system(self.prompt, unit.text), prompt=render_user(span.text),
            max_output_tokens=MAX_OUTPUT_TOKENS, floor_usd=FLOOR_USD, run_cap_usd=self.configured.cap,
            thinking_off=True, deadline_s=DEADLINE_S,
        )

    async def once(self, span: Any) -> tuple[str | None, tuple[int, int]]:
        """One call: (the success text or None for a failed call, (cache read, measured prompt) tokens);
        raises Stop."""
        try:
            result = await self.provider.run(self._call(span))
        except TransientAgentError:
            if self.ctx.attempts >= MAX_ATTEMPTS - 1:
                raise Stop("transient") from None
            raise
        except BudgetRefused:
            raise Stop("budget") from None
        except AgentError as error:
            if error.code in BUDGET_STOPS:
                raise Stop("budget") from None
            if error.code == "sdk_error":
                return None, (0, 0)
            raise Stop("failures") from None
        usage = result.usage
        return success(result.text), (int(usage.cache_read), int(usage.prompt_tokens))

    async def twice(self, span: Any) -> tuple[str | None, tuple[int, int]]:
        got, seen = await self.once(span)
        if got is None:
            got, seen = await self.once(span)
        return got, seen

    async def write(self, locator: str, body: str | None, unit_no: int) -> None:
        if not await write_row(self.engine, self.owner_id, self.oid, self.pid, locator, body, unit_no):
            raise Stop("gone")

    async def probe(self, unit_no: int) -> bool:
        """A call on a span that already has a text row, its result discarded; a row of the pending span's
        unit first, whose context is already cached (else a cold unit's cache write)."""
        async with self.engine.connect() as conn:
            found = (await conn.execute(text(
                "SELECT locator FROM span_prefixes WHERE owner_id = :o AND overlay_id = :i"
                " AND text IS NOT NULL ORDER BY (unit_no = :u) DESC, locator LIMIT 1"),
                {"o": self.owner_id, "i": self.oid, "u": unit_no})).scalar()
        if found is None or str(found) not in self.unit_of:
            return False
        got, _ = await self.once(self.by_locator[str(found)])
        return got is not None

    async def run(self, todo: Sequence[Any], too_long: set[str], *, last: bool) -> None:
        pending: list[str] = []
        misses: dict[int, int] = {}
        size: dict[int, int] = {}  # the unit's smallest measured prompt among this batch's successful calls
        for span in todo:
            if span.locator in too_long:
                await self.write(span.locator, None, 0)
                continue
            unit = self.unit_of[span.locator]
            got, (read, prompt) = await self.twice(span)
            if got is None:
                pending.append(span.locator)
                if len(pending) >= FAILURES_MAX:
                    await self._settle(pending)
                continue
            await self.write(span.locator, got, unit.unit_no)
            await self._nulls(pending)
            size[unit.unit_no] = min(size.get(unit.unit_no, prompt), prompt)
            if unit.unit_no not in misses:
                misses[unit.unit_no] = 0  # the batch's first call of this unit writes its cache
            elif size[unit.unit_no] >= CACHE_RULE_TOKENS:
                misses[unit.unit_no] = misses[unit.unit_no] + 1 if read < CACHE_SHARE * prompt else 0
                if misses[unit.unit_no] >= CACHE_MISSES:
                    raise Stop("cache_miss")
        if last and pending:
            await self._settle(pending)

    async def _settle(self, pending: list[str]) -> None:
        if not await self.probe(self.unit_of[pending[-1]].unit_no):
            raise Stop("failures")
        await self._nulls(pending)

    async def _nulls(self, pending: list[str]) -> None:
        for locator in pending:
            await self.write(locator, None, self.unit_of[locator].unit_no)
        pending.clear()


async def _stop(conn: AsyncConnection, owner_id: uuid.UUID, oid: str, batch_no: int, reason: str) -> None:
    await conn.execute(text(
        "UPDATE prefix_builds SET stopped = :r, next_batch = :b, updated_at = now()"
        " WHERE owner_id = :o AND overlay_id = :i"), {"r": reason, "b": batch_no, "o": owner_id, "i": oid})
    log.info("ingest.prefix stopped %s batch=%d", reason, batch_no)


async def _pack(conn: AsyncConnection, owner_id: uuid.UUID, pid: str) -> views.Pack | None:
    return next((p for p in await views.live_packs(conn, owner_id) if p.pack_id == pid), None)


async def handle(args: PrefixArgs, conn: AsyncConnection, ctx: JobContext) -> None:
    """One batch (FR-INGEST-47 Job); every stop ends the job succeeded."""
    owner, oid, b = args.owner_id, args.overlay_id, args.batch_no
    pid = await _pack_of_overlay(conn, owner, oid)
    if pid is None or not await _live(conn, owner, oid):
        state = None if pid is None else await _overlay_state(conn, owner, oid)
        if state != "sealed":
            log.info("ingest.prefix gone batch=%d", b)
        return
    build = (await conn.execute(text(
        "SELECT resume, stopped FROM prefix_builds WHERE owner_id = :o AND overlay_id = :i"),
        {"o": owner, "i": oid})).first()
    if build is None or int(build[0]) != args.resume or build[1] is not None:
        return  # a stopped or an older chain
    config = CONFIG[0]()
    reason = await wanted(conn, owner, oid, config)
    configured = setup(config)
    if reason is not None or configured is None:
        await _stop(conn, owner, oid, b, reason or "not_configured")
        return
    pack = await _pack(conn, owner, pid)
    assert pack is not None  # noqa: S101 (_live checked it)
    spans = [s for s in await views.pack_spans(conn, pack) if s.locator is not None and s.text.strip()]
    unit_list, too_long = units(spans, await views.pack_outline(conn, pack))
    unit_of = {loc: u for u in unit_list for loc in u.locators}
    done = {str(r[0]) for r in await conn.execute(text(
        "SELECT locator FROM span_prefixes WHERE owner_id = :o AND overlay_id = :i"), {"o": owner, "i": oid})}
    last = max(0, math.ceil(len(spans) / BATCH_SPANS) - 1)
    todo = [s for s in spans[BATCH_SPANS * b : BATCH_SPANS * (b + 1)] if s.locator not in done]
    if b >= last:
        todo = [s for s in spans[: BATCH_SPANS * b] if s.locator not in done] + todo
    handle_of = str((await conn.execute(text("SELECT handle FROM users WHERE id = :o"),
                                        {"o": owner})).scalar())
    prompt = instructions(await asyncio.to_thread(PROMPT_FILE.read_bytes))
    try:
        async with PROVIDER[0](conn.engine, config) as provider:
            batch = Batch(conn.engine, provider, owner, handle_of, oid, pid, configured, ctx, prompt,
                          {str(s.locator): s for s in spans}, unit_of)
            await batch.run(todo, set(too_long), last=b >= last)
    except Stop as stop:
        if stop.reason == "gone":
            log.info("ingest.prefix gone batch=%d", b)
            return
        await _stop(conn, owner, oid, b, stop.reason)
        return
    if b < last:
        from reader.jobs import running

        await conn.execute(text(
            "UPDATE prefix_builds SET next_batch = GREATEST(next_batch, :n), updated_at = now()"  # never back
            " WHERE owner_id = :o AND overlay_id = :i"),
            {"n": b + 1, "o": owner, "i": oid})
        await running().enqueue(KIND, _args(owner, oid, b + 1, args.resume))
        return
    await _seal(conn, owner, oid, pid, b, {str(s.locator) for s in spans}, config)


async def _seal(conn: AsyncConnection, owner: uuid.UUID, oid: str, pid: str, b: int, expected: set[str],
                config: ReaderConfig) -> None:
    await packs.lock_packs(conn, [pid])
    if not await _live(conn, owner, oid):
        log.info("ingest.prefix gone batch=%d", b)
        return
    reason = await wanted(conn, owner, oid, config)
    if reason is not None:
        await _stop(conn, owner, oid, b, reason)
        return
    have = {str(r[0]) for r in await conn.execute(text(
        "SELECT locator FROM span_prefixes WHERE owner_id = :o AND overlay_id = :i"), {"o": owner, "i": oid})}
    if have != expected:
        await _stop(conn, owner, oid, b, "failures")
        return
    await overlays.seal(conn, owner, oid)
    await activate_sealed(conn, owner, pid, oid, None)
    log.info("ingest.prefix sealed rows=%d", len(have))


async def _handle(args: Any, conn: AsyncConnection, ctx: JobContext) -> None:
    await handle(args, conn, ctx)


async def after_end(engine: Any, payload: Mapping[str, Any], outcome: str) -> None:
    """After a seal committed: the embed over the new prefixes is ensured (its key computed from the committed
    pending row, so the embed job never sees an uncommitted desire)."""
    if outcome != "succeeded":
        return
    owner, oid = uuid.UUID(str(payload["owner_id"])), str(payload["overlay_id"])
    async with engine.connect() as conn:
        pid = await _pack_of_overlay(conn, owner, oid)
        if pid is None or await _overlay_state(conn, owner, oid) != "sealed":
            return
        desired = (await conn.execute(text(
            "SELECT overlays ->> 'prefixes' FROM pending_activations WHERE owner_id = :o AND pack_id = :p"),
            {"o": owner, "p": pid})).scalar()
        if desired != oid:
            return
        sha = await packs.material_of(conn, owner, pid)
        await packs.SEARCH_ENSURE[0](conn, owner, str(sha))


JOB_KIND: Final = JobKind(
    name=KIND, queue="ingest", args=PrefixArgs, key=("owner_id", "overlay_id", "batch_no", "resume"),
    handler=_handle, max_attempts=MAX_ATTEMPTS,
    # the transient classes of `ingest.seqmap` (reader.ingest.jobs._TRANSIENT) plus TransientAgentError
    # (plus ConfigError: a reader.yaml the owner is editing is read again on the retry)
    transient=(ConnectionDoesNotExistError, CannotConnectNowError, ConnectionRefusedError, ConnectorException,
               TransientAgentError, ConfigError),
    timeout_s=TIMEOUT_S, after_end=after_end,
)


# ---- the owner command -------------------------------------------------------------------------------


class Runtime(Protocol):
    @property
    def config(self) -> ReaderConfig: ...
    @property
    def engine(self) -> AsyncEngine: ...
    @property
    def jobs(self) -> Any: ...


def _emit(payload: Mapping[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m reader.ingest.prefixes", exit_on_error=False)
    parser.add_argument("command", choices=("start", "resume", "status"))
    parser.add_argument("--material", required=True)
    parser.add_argument("--spend-up-to", dest="spend")
    return parser


def _spend(value: str | None) -> Decimal | None:
    if value is None:
        return None
    try:
        amount = Decimal(value)
    except InvalidOperation:
        return None
    return amount if amount.is_finite() and amount > 0 else None


async def command(argv: Sequence[str] | None, rt: Runtime) -> int:
    """Exit 0 done, 1 unavailable, 2 bad arguments or a missing --spend-up-to, 3 not configured, 4 above the
    flag; every refusal before anything is written or enqueued."""
    from reader.ingest import store
    from reader.search.jobs import buildable_packs

    try:
        args = _parser().parse_args(list(argv) if argv is not None else None)
    except (argparse.ArgumentError, SystemExit):
        _emit({"error": "bad_arguments"})
        return 2
    material = next((m for m in rt.config.materials if m.id == args.material), None)
    spend = _spend(args.spend)
    if material is None or (args.command != "status" and spend is None):
        _emit({"error": "bad_arguments"})
        return 2
    sha = str(material.sha256)
    async with rt.engine.connect() as conn:
        owner = await store.owner_id(conn)
    if owner is None:
        _emit({"error": "no_owner"})
        return 1
    if args.command == "status":
        for line in await status(rt.engine, owner, sha, rt.jobs):
            _emit(line)
        return 0
    configured = setup(rt.config)
    if configured is None:
        _emit({"error": "not_configured"})
        return 3
    async with rt.engine.connect() as conn:
        pids = [p.pack_id for p in await buildable_packs(conn, owner, sha) if p is not None]
        if args.command == "start":
            count = sum([1 for pid in pids if await would_begin(conn, owner, pid, configured)])
        else:
            count = len(await _resumable(conn, owner, sha, rt.jobs, rt.config, lock=False))
    total = configured.cap * count
    _emit({"command": args.command, "cap_usd": str(configured.cap), "count": count, "total_usd": str(total),
           "model": configured.model, "spend_up_to_usd": str(spend)})
    if spend is None or total > spend:
        _emit({"error": "above_spend_up_to"})
        return 4
    results: list[tuple[str, Result]] = []
    if args.command == "start":
        for pid in pids:
            queue = DeferringQueue(rt.jobs)
            async with rt.engine.begin() as conn:
                outcome = await start(conn, owner, pid, queue, rt.config)
            await queue.flush()
            results += queue.flushed
            _emit({"pack": pid[:12], "outcome": outcome})
    else:
        queue = DeferringQueue(rt.jobs)
        async with rt.engine.begin() as conn:
            resumed = await resume(conn, owner, sha, queue, rt.config)
        await queue.flush()
        results += queue.flushed
        _emit({"resumed": resumed})
    again = await after_flush(rt.engine, rt.jobs, owner, sha, results, rt.config)
    if again:
        _emit({"resumed_after_flush": again})
    return 0


async def status(engine: AsyncEngine, owner_id: uuid.UUID, material_sha256: str,
                 jobs: Any = None) -> list[dict[str, Any]]:
    """Per prefixes overlay of the material: ids and counts only, with the due batch job's status (`dead` or
    `none` on a building overlay: the chain ended without a stop; the command's resume continues it)."""
    async with engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT o.pack_id, o.overlay_id,"
            " CASE WHEN o.collected_at IS NOT NULL THEN 'collected' ELSE o.state END,"
            " b.next_batch, b.stopped, b.resume,"
            " (SELECT count(*) FROM span_prefixes s WHERE s.owner_id = o.owner_id"
            " AND s.overlay_id = o.overlay_id) FROM overlays o"
            " JOIN base_packs p ON p.owner_id = o.owner_id AND p.pack_id = o.pack_id"
            " LEFT JOIN prefix_builds b ON b.owner_id = o.owner_id AND b.overlay_id = o.overlay_id"
            " WHERE o.owner_id = :o AND o.kind = 'prefixes' AND p.material_sha256 = :s"
            " ORDER BY o.created_at"),
            {"o": owner_id, "s": material_sha256})).all()
        heads = {p: (await _head_names(conn, owner_id, p)).get("prefixes") for p in {str(r[0]) for r in rows}}
    out = []
    for r in rows:
        job = None
        if jobs is not None and r[2] == "building" and r[3] is not None:
            job = str(await jobs.job_status(KIND, job_key(owner_id, str(r[1]), int(r[3]), int(r[5]))))
        out.append({"pack": str(r[0])[:12], "overlay": str(r[1])[:12], "state": str(r[2]), "next_batch": r[3],
                    "stopped": r[4], "rows": int(r[6]), "active": heads.get(str(r[0])) == str(r[1]),
                    "job": job})
    return out


def main(argv: Sequence[str] | None = None) -> int:
    from reader.ingest.errors import IngestError
    from reader.ingest.runtime import runtime

    async def run() -> int:
        async with runtime() as rt:
            return await command(argv, rt)

    try:
        return asyncio.run(run())
    except IngestError as error:
        _emit({"error": error.code})
        return 1
    except Exception:  # driver or IO detail is never printed
        _emit({"error": "unavailable"})
        return 1


if __name__ == "__main__":
    sys.exit(main())
