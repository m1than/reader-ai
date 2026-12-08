"""The `tutor.answer` job (SRV-TUTOR FR-TUTOR-3..9, -12): retrieve, one model call, check, store.

The handler never leaves a row `queued`: every permanent outcome, every budget refusal and a transient error
on the last attempt end the row and return; only a transient error before the last attempt is raised again (as
`TutorTransient`) for SRV-EVENTS to retry. Its one write to `tutor_questions` is its last statement
(SRV-EVENTS FR-EVENTS-4). Logs carry ids, lengths, codes, the model, spend and timings, never a text.
"""

from __future__ import annotations

import asyncio
import functools
import logging
import os
import time
import uuid
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Protocol

from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from reader import blobs
from reader.agent import ledger
from reader.agent.errors import AgentError
from reader.agent.pricing import resolve_model
from reader.agent.provider import Provider, StageCall
from reader.config import ReaderConfig, load_config
from reader.goal.reads import tutor_input
from reader.goal.store import lock as goal_lock
from reader.ingest import locator, views
from reader.jobs.model import JobContext, JobKind, idempotency_key
from reader.lessons.access import can_open
from reader.obs import feedback, prompts
from reader.obs.spans import annotate_job, child_span, session_marker
from reader.search import find as find_mod
from reader.search import policy as policy_mod
from reader.search.corpus import StoreCorpus
from reader.search.find import Caller, Judge
from reader.search.find import Deps as FindDeps
from reader.search.policy import Policy
from reader.tutor import goal, params, store
from reader.tutor.answer import (
    Span,
    build_prompt,
    check,
    citations,
    floor_usd,
    parse,
    sources_bytes,
    system_prompt,
)
from reader.tutor.errors import TRANSIENT, TutorError, TutorTransient, outcome

log = logging.getLogger("reader.tutor")
DEFAULT_CONFIG: Final = "/etc/reader/reader.yaml"


class AnswerArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_id: uuid.UUID


def _page_of(card_id: str, material_sha256: str) -> int | None:
    """The page a card's locator names (its `p<page>`), for a locator of the course material only."""
    try:
        parsed = locator.parse(card_id)
    except locator.LocatorError:
        return None
    return parsed.page if parsed.material_sha256 == material_sha256 else None


def _runs(taken: Mapping[str, tuple[int, views.PageRow]]) -> list[list[views.PageRow]]:
    """Maximal runs of taken rows with consecutive seq on one page, ordered by their lowest rank, then reading
    order."""
    runs: list[list[tuple[int, views.PageRow]]] = []
    for rank, row in sorted(taken.values(), key=lambda item: item[1].seq):
        last = runs[-1][-1][1] if runs else None
        if last is not None and last.seq + 1 == row.seq and last.page == row.page:
            runs[-1].append((rank, row))
        else:
            runs.append([(rank, row)])
    runs.sort(key=lambda run: (min(rank for rank, _ in run), run[0][1].seq))
    return [[row for _, row in run] for run in runs]


def _spans(runs: Sequence[Sequence[views.PageRow]], primary: Mapping[str, int]) -> list[list[Span]]:
    return [[Span(r.locator, r.page, r.text, r.quote_sha256, primary.get(r.locator)) for r in run]
            for run in runs]


def passages(cards: Sequence[Mapping[str, Any]], rows: Sequence[views.PageRow]) -> list[list[Span]]:
    """FR-TUTOR-5 rule (e), VEC-TUTOR-9: each L1 card's own span in rank order while the sources fit (the
    first that does not ends the step), then each kept card's whole page in rank order, added whole if it
    fits, else skipped. "Fit": the sources' JSON within sources_bytes_max and at most sources_max passages.
    A card whose id is not a row's locator (a legacy id, another pack) is skipped; its `next` is not used."""
    by_id = {r.locator: r for r in rows}
    by_page: dict[int, list[views.PageRow]] = {}
    for row in sorted(rows, key=lambda r: r.seq):
        by_page.setdefault(row.page, []).append(row)
    taken: dict[str, tuple[int, views.PageRow]] = {}
    primary: dict[str, int] = {}

    def fits(trial: Mapping[str, tuple[int, views.PageRow]]) -> bool:
        runs = _runs(trial)
        return len(runs) <= params.SOURCES_MAX and sources_bytes(_spans(runs, {})) <= params.SOURCES_BYTES_MAX

    l1 = [card for card in cards if card.get("layer") == "L1"]
    for rank, card in enumerate(l1):
        own = by_id.get(str(card["id"]))
        if own is None or own.locator in taken:
            continue
        trial = {**taken, own.locator: (rank, own)}
        if not fits(trial):
            break
        taken = trial
        primary[own.locator] = rank
    for loc, rank in list(primary.items()):
        new = {r.locator: (rank, r) for r in by_page[by_id[loc].page] if r.locator not in taken}
        if new and fits(trial := {**taken, **new}):
            taken = trial
    return _spans(_runs(taken), primary)


class Find(Protocol):
    """SRV-SEARCH FR-SEARCH-22's `find` as the tutor calls it: no budget, no k, no judge context."""

    async def __call__(
        self, caller: Caller, channel: str, query: str, *, deps: FindDeps
    ) -> Mapping[str, Any]: ...


@dataclass(frozen=True)
class Deps:
    """What the handler reaches outside its connection; tests pass fakes."""

    provider: Callable[[AsyncEngine], AbstractAsyncContextManager[Provider]]  # closed after the one call
    blobs_root: Path
    config: Callable[[], ReaderConfig]
    find: Find = find_mod.find
    policy: Callable[[], tuple[Policy, str]] = policy_mod.current  # one (policy, version) pair per question
    judge: Judge | None = None  # kl_open_points 2: not wired while the shipped gate is never_judge
    deadline_s: float = params.CALL_DEADLINE_S


def _config() -> ReaderConfig:
    return load_config(Path(os.environ.get("READER_CONFIG", DEFAULT_CONFIG)))


@asynccontextmanager
async def _agent_provider(engine: AsyncEngine) -> AsyncIterator[Provider]:
    from reader.agent.provider import AgentProvider, HttpProxyClient

    proxy = HttpProxyClient()
    try:
        yield AgentProvider(engine, _config(), proxy)
    finally:
        await proxy.aclose()


def _framed(q: store.Question) -> bool:
    """FR-TUTOR-23 (b): the switch and the arm allow a goal and the question's lesson has a course."""
    return q.course_id is not None and goal.framed(q.id)


def default_deps() -> Deps:
    return Deps(provider=_agent_provider, blobs_root=blobs.DEFAULT_ROOT, config=_config)


def job_key(question_id: uuid.UUID) -> str:
    return idempotency_key(JOB_KINDS[0], {"question_id": str(question_id)})


async def _retrieve(deps: Deps, conn: AsyncConnection, q: store.Question) -> tuple[list[list[Span]], bool]:
    """FR-TUTOR-5: find on channel `tutor` over the course's material, then passages of the active pack's
    rows on the cards' pages (rule (e))."""
    if q.material_sha256 is None:
        raise TutorError("sources_unavailable")
    with child_span("tutor.retrieve") as retrieved:  # SRV-OBS FR-OBS-13: counts only
        try:
            policy, version = deps.policy()
            provider = any(u.handle == q.handle and u.providers for u in deps.config().users)
            caller = Caller(q.owner_id, (q.role,), provider)
            found = await deps.find(caller, params.TASK, q.question, deps=FindDeps(
                corpus=StoreCorpus(conn, policy, q.material_sha256), judge=deps.judge, policy=policy,
                policy_version=lambda: version))
        except (policy_mod.PolicyError, find_mod.FindError) as error:
            log.warning("tutor_find_error question=%s code=%s", q.id, error.code)
            raise TutorError("tutor_failed") from None
        cards = found["cards"]
        l1 = [card for card in cards if card.get("layer") == "L1"]
        pages = {p for card in l1 if (p := _page_of(str(card["id"]), q.material_sha256)) is not None}
        rows = (await views.active_page_rows(conn, q.owner_id, q.material_sha256, sorted(pages))
                if pages else [])
        chosen = passages(cards, rows)
        retrieved.set({"reader.retrieval.hits": sum(len(p) for p in chosen),
                       "reader.retrieval.candidates": len(l1)})
    if not chosen:
        raise TutorError("sources_unavailable")
    return chosen, bool(found["degraded"])


async def _answer(deps: Deps, conn: AsyncConnection, q: store.Question, ctx: JobContext) -> dict[str, Any]:
    """Retrieval, prompt, one call, check: the fields of the `answered` row. Raises on every other outcome."""
    engine = conn.engine
    cell = None
    if q.cell_id is not None:
        cells = await asyncio.to_thread(store.revision_cells, deps.blobs_root, q.revision_sha256)
        cell = cells.get(q.cell_id)
    # FR-TUTOR-23 (b): the goal only under the switch and the arm, outside graded and principle cells, and
    # only when SRV-GOAL's consent-gated read gives one (consent read now, at call time).
    read = None
    if _framed(q) and goal.cell_allows_goal(None if cell is None else cell.kind) and q.course_id is not None:
        read = await tutor_input(conn, q.owner_id, q.course_id)
    spans, degraded = await _retrieve(deps, conn, q)
    key = None if read is None else goal.GoalKey(read.statement, read.use_where, read.use_how)
    prompt = build_prompt(q.question, cell, spans, key)
    if prompt.goal_sent:
        system, prompt_sha256 = goal.system_prompt()
    else:
        system, prompt_sha256 = system_prompt()
        if _framed(q):  # FR-TUTOR-3 (revised): a no-goal answer links answer-v2 by its registered version
            annotate_job({"reader.prompt.version": await prompts.version_of("reader.tutor")})
    task = deps.config().tasks.get(params.TASK)
    if task is None:
        raise TutorError("tutor_failed")
    model = resolve_model(task.model)
    floor = floor_usd(model, len(system.encode("utf-8")), len(prompt.text.encode("utf-8")))
    call = StageCall(
        owner_id=q.owner_id,
        handle=q.handle,
        run_id=q.id,
        lesson_id=q.lesson_id,
        stage=params.TASK,
        task=params.TASK,
        attempt=ctx.attempts + 1,
        system=system,
        prompt=prompt.text,
        max_output_tokens=params.MAX_OUTPUT_TOKENS,
        floor_usd=floor,
        run_cap_usd=params.QUESTION_CAP_USD,
        daily_budget_usd=params.DAILY_CAP_USD,
        thinking_off=True,
        abort_on_retry=True,
        deadline_s=deps.deadline_s,
        course_id=q.course_id,
    )
    async with deps.provider(engine) as provider:
        result = await provider.run(call)
    if result.sdk_usd > floor:
        log.warning("reserve_exceeded question=%s floor=%s sdk_usd=%s", q.id, floor, result.sdk_usd)
    if result.stop_reason == "max_tokens":
        raise TutorError("output_truncated")
    with child_span("tutor.citations") as cited:  # FR-OBS-13: blocks checked, blocks supported
        parsed = parse(result.text, allow_closing=prompt.goal_sent)
        checked = check(parsed, prompt.sources)
        total, valid = len(checked.blocks), sum(1 for b in checked.blocks if b.supported)
        cited.set({"reader.citations.total": total, "reader.citations.valid": valid})
    closing = None  # FR-TUTOR-24
    if prompt.goal_sent:
        closing = goal.closing_question(parsed.get("closing_question"), checked, prompt.sources)
    # SRV-OBS FR-OBS-14: deterministic outcomes as code assessments; `record` never raises.
    counts = {"total": min(total, 1000), "valid": min(valid, 1000)}
    await feedback.record(ctx, "tutor.citations_valid", total > 0 and valid == total, counts)
    if total:
        await feedback.record(ctx, "tutor.citation_share", valid / total)
    return {
        "answer": {
            "blocks": [
                {
                    "text": b.text,
                    "supported": b.supported,
                    "quote": b.quote,
                    "citations": citations(b.kept, prompt.sources, q.course_title, b.cited),
                }
                for b in checked.blocks
            ],
            "gaps": list(checked.gaps),  # tutor_partial_v2: what the sources do not cover, topics only
            "gaps_in_sources": checked.gaps_in_sources,
            "outcome": checked.outcome,
            "insufficient": checked.insufficient,
            "retrieval": "degraded" if degraded else "ok",
            "prompt_sha256": prompt_sha256,
            "model": result.model,
            # FR-TUTOR-9 (revised): the goal version read (an id-like integer), or null when none was sent
            "goal_version": read.version if prompt.goal_sent and read is not None else None,
            **({"closing_question": closing} if closing is not None else {}),
        },
        "grounded": checked.grounded,
        "model": result.model,
        "sources": len(prompt.sources),
        "goal": (read.version, read.goal_id) if prompt.goal_sent and read is not None else None,
    }


async def answer_question(deps: Deps, args: AnswerArgs, conn: AsyncConnection, ctx: JobContext) -> None:
    started = time.monotonic()
    q = await store.load(conn, args.question_id)
    if q is None or q.state != "queued":
        log.info("tutor_skip question=%s state=%s", args.question_id, q.state if q else None)
        return
    # SRV-OBS FR-OBS-5 (e), FR-OBS-12 (e), FR-OBS-18: ids on the root, the lesson as the trace's session.
    root: dict[str, Any] = {"reader.lesson.id": str(q.lesson_id),
                            "reader.course.id": str(q.course_id) if q.course_id else None}
    if not _framed(q):  # FR-TUTOR-3 (revised): set up front whenever no goal can be sent
        root["reader.prompt.version"] = await prompts.version_of("reader.tutor")
    annotate_job(root)
    session_marker("reader.lesson.id", str(q.lesson_id))
    # FR-TUTOR-4: before any reservation. FR-TUTOR-21: a lesson deleted meanwhile (SRV-LESSON's `can_open`
    # hides tombstones) ends the question `expired` without a model call.
    if q.age_s > params.QUESTION_TTL_S or not await can_open(conn, q.owner_id, str(q.lesson_id)):
        written = await store.finish(conn, q.id, "expired", error_code="expired")
        annotate_job({"reader.tutor.state": "expired"})
        log.info("tutor_answer question=%s state=expired written=%s", q.id, written)
        return
    last = ctx.attempts + 1 >= params.ATTEMPTS_MAX
    code: str | None = None
    fields: dict[str, Any] = {}
    try:
        fields = await _answer(deps, conn, q, ctx)
    except TutorTransient as error:
        code = error.code
    except TutorError as error:
        code = error.code
    except AgentError as error:
        code = error.code
    except (blobs.BlobMissing, blobs.BlobCorrupt, ValueError) as error:  # the revision blob, or a bad span id
        log.warning("tutor_input_error question=%s error=%s", q.id, type(error).__name__)
        code = "tutor_failed"
    spent = await ledger.spent(conn.engine, run_id=q.id)
    seconds = time.monotonic() - started
    if code is not None and code in TRANSIENT and not last:
        stored = outcome(code)[1]
        log.info(
            "tutor_retry question=%s attempt=%s code=%s spent=%s seconds=%.1f",
            q.id, ctx.attempts + 1, stored, spent, seconds,
        )
        raise TutorTransient(stored)
    if code is not None:
        state, stored = outcome(code)
        written = await store.finish(conn, q.id, state, error_code=stored)
        annotate_job({"reader.tutor.state": state})
        log.info(
            "tutor_answer question=%s attempt=%s state=%s code=%s written=%s spent=%s seconds=%.1f",
            q.id, ctx.attempts + 1, state, stored, written, spent, seconds,
        )
        return
    answer = fields["answer"]
    if fields["goal"] is not None:
        # FR-TUTOR-23 (g): under SRV-GOAL's lock (never held during the call; this transaction holds no lock
        # on the learner's users row), the goal is read again; a closing question stays only for that goal.
        await goal_lock(conn, q.owner_id)
        again = await tutor_input(conn, q.owner_id, q.course_id) if q.course_id is not None else None
        if again is None or (again.version, again.goal_id) != fields["goal"]:
            answer = {k: v for k, v in answer.items() if k != "closing_question"}
    # False when the row left `queued` during the call (expired or finalised by a read): not overwritten.
    written = await store.finish(
        conn, q.id, "answered", answer=answer, grounded=fields["grounded"], model=fields["model"]
    )
    annotate_job({"reader.tutor.state": "answered"})
    log.info(
        "tutor_answer question=%s attempt=%s state=answered written=%s model=%s sources=%s blocks=%s"
        " grounded=%s outcome=%s gaps=%s retrieval=%s goal=%d spent=%s seconds=%.1f",
        q.id, ctx.attempts + 1, written, fields["model"], fields["sources"], len(answer["blocks"]),
        fields["grounded"], answer["outcome"], len(answer["gaps"]),
        answer["retrieval"], fields["goal"] is not None, spent, seconds,
    )


def make_kind(deps: Deps) -> JobKind:
    return JobKind(
        name=params.KIND,
        queue="tutor",
        args=AnswerArgs,
        key=("question_id",),
        handler=functools.partial(answer_question, deps),
        max_attempts=params.ATTEMPTS_MAX,
        transient=(TutorTransient,),
        timeout_s=params.JOB_TIMEOUT_S,
        priority=params.PRIORITY,
    )


JOB_KINDS: Final = (make_kind(default_deps()),)
