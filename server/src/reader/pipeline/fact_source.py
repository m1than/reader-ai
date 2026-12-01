"""The fact-check route (SRV-PIPELINE FR-PIPELINE-26, kl_route_revision): per fact-checkable item one
SRV-SEARCH `find` on the pipeline channel, the lesson spans the items cite rendered first as `s<k>`, the
route's other L1 cards after them as `r1`…`rN`, and one rule for items judged without their full evidence.

The pure parts (items, queries, budgets, the guard cut, rendering, the incomplete rule, the reuse key) are
separate from `route_source`, which runs the find phase. Only ids, counts and stage names are logged
(INV-PIPELINE-4). A route card's context prefix (SRV-SEARCH FR-SEARCH-35) is rendered on its own escaped line
between the header and the span text, as the measured V1 arm's judge read it (kl_route_revision amendment_1);
it is never an alias's span text, a quote or part of the report.
"""

from __future__ import annotations

import dataclasses
import hashlib
import logging
import math
import time
import unicodedata
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from sqlalchemy.ext.asyncio import AsyncConnection

from reader.pipeline.prompts import Prompts, canonical_sha256
from reader.pipeline.reports import Key, Verdict, claim_keys
from reader.pipeline.source import (
    CLOSE,
    OPEN,
    SOURCE_MAX_CHARS,
    Source,
    Span,
    _escape,  # FR-PIPELINE-2's escape, one definition
)

log = logging.getLogger("reader.pipeline")

CHARS_PER_TOKEN: Final = 2.0  # SRV-AGENT chars_per_token_floor
QUERY_MAX: Final = 1000  # FR-SEARCH-22: 1 to 1000 characters
# bounds.fact_find_phase_s = stage_job_timeout_s 1,200 - proxy_upstream_timeout_s 900 - a 50 s parse margin
FIND_PHASE_S: Final = 250
SEPARATOR: Final = "\n\n"
# 300,000 characters hold fewer than 100,000 card blocks, so no alias is longer than this one
LONGEST_ALIAS: Final = "r99999"
CLOCK: list[Callable[[], float]] = [time.monotonic]  # a seam for the deadline tests


@dataclass(frozen=True)
class Item:
    cell: str
    claim: str | None
    text: str
    cited: tuple[str, ...]


@dataclass(frozen=True)
class Card:
    span_id: str  # the card id: the span's locator
    page: int
    text: str
    context: str | None = None  # the find card's context prefix (amendment_1)


def _spans_of(refs: Any) -> list[str]:
    return [str(r["span"]) for r in refs or [] if isinstance(r, dict) and isinstance(r.get("span"), str)]


def items(notebook: Mapping[str, Any]) -> list[Item]:
    """The fact-checkable items in `claim_keys` order, with their text and the span ids they cite."""
    by_cell = {str(c["id"]): c for c in notebook.get("cells", [])}
    out: list[Item] = []
    for cell_id, claim_id in claim_keys(notebook):
        cell = by_cell[cell_id]
        reader = cell.get("metadata", {}).get("reader", {})
        if claim_id is not None:
            claim = next(c for c in reader.get("claims", []) if str(c["id"]) == claim_id)
            cited_by_claim = tuple(_spans_of(claim.get("citations")))
            out.append(Item(cell_id, claim_id, str(claim.get("text", "")), cited_by_claim))
            continue
        source = cell.get("source", "")
        text = "".join(source) if isinstance(source, list) else str(source)
        cited = _spans_of(reader.get("citations")) + _spans_of([reader.get("source_ref")])
        cited += _spans_of(reader.get("source_refs"))
        out.append(Item(cell_id, None, text, tuple(dict.fromkeys(cited))))
    return out


def query_of(text: str) -> str:
    return unicodedata.normalize("NFC", text).strip()[:QUERY_MAX]


def find_budget(rendered_chars: int, n: int) -> int:
    """floor((source_max_chars - characters rendered so far) / (2.0 * items still to be asked))."""
    return math.floor((SOURCE_MAX_CHARS - rendered_chars) / (CHARS_PER_TOKEN * n))


def budget_min(policy: Any) -> int:
    return int(policy.data["budget_min"])


def span_block(alias: str, span: Span) -> str:
    return f"{OPEN} {alias} p.{span.page} {_escape(span.kind)} {CLOSE}\n{_escape(span.text)}"


def card_block(alias: str, card: Card) -> str:
    context = "" if card.context is None else _escape(card.context) + "\n"
    return f"{OPEN} {alias} p.{card.page} L1 {CLOSE}\n{context}{_escape(card.text)}"


def card_cost(card: Card) -> int:
    """A card's rendered characters under the longest alias, plus its separator (an upper bound)."""
    return len(card_block(LONGEST_ALIAS, card)) + len(SEPARATOR)


def guard_cut(per_item: Sequence[Sequence[Card]], room: int) -> tuple[list[Card], set[int]]:
    """Whole cards within `room` characters: each item's top card first, then the next cards round robin in
    item order. Returns the kept cards in first-seen order and the indices of the items that lost a card."""
    kept: list[tuple[int, int]] = []
    used = 0
    cut: set[int] = set()
    depth = max((len(cards) for cards in per_item), default=0)
    stopped = False
    for rank in range(depth):
        for i, cards in enumerate(per_item):
            if rank >= len(cards):
                continue
            cost = card_cost(cards[rank])
            if stopped or used + cost > room:
                stopped = True
                cut.add(i)
                continue
            used += cost
            kept.append((i, rank))
    order = sorted(kept)
    return [per_item[i][r] for i, r in order], cut


def render(cited: Sequence[tuple[str, Span]], cards: Sequence[Card]) -> Source:
    """The cited lesson spans (ascending k) as `s<k>` lines, then the cards as `r1`…`rN`."""
    ordered = sorted(cited, key=lambda pair: int(pair[0][1:]))
    aliases: dict[str, Span] = {}
    blocks: list[str] = []
    for alias, span in ordered:
        aliases[alias] = span
        blocks.append(span_block(alias, span))
    for k, card in enumerate(cards, start=1):
        alias = f"r{k}"
        aliases[alias] = Span(card.span_id, card.page, "L1", card.text, None, card.span_id)
        blocks.append(card_block(alias, card))
    text = SEPARATOR.join(blocks)
    return Source(text, hashlib.sha256(text.encode("utf-8")).hexdigest(), aliases)


def apply_incomplete(verdicts: Sequence[Verdict], incomplete: set[Key] | frozenset[Key]) -> list[Verdict]:
    """FR-PIPELINE-26's one rule, after FR-PIPELINE-4's forcing: an incomplete item whose model verdict is
    `unsupported` becomes `source_too_large` (credibility 6); a forced `unsupported` stays."""
    out: list[Verdict] = []
    for v in verdicts:
        if (v.cell, v.claim) in incomplete and v.verdict == "unsupported" and v.forced is None:
            out.append(dataclasses.replace(v, verdict="source_too_large", credibility=6))
        else:
            out.append(v)
    return out


def route_key(
    notebook_sha256: str, brain_version: str, policy_version: str, prompts: Prompts, model: str | None
) -> str:
    """The route-mode fact_check reuse key (FR-PIPELINE-26)."""
    return str(canonical_sha256({
        "stage": "fact_check",
        "notebook": notebook_sha256,
        "brain_version": brain_version,
        "policy_version": policy_version,
        "prompt_version": prompts.version,
        "prompt_sha256": prompts.sha256("fact_check"),
        "model": model,
    }))


# --- the find phase ---


@dataclass(frozen=True)
class Prep:
    """Resolved once at step start (kl_route_revision choice 2)."""

    policy: Any
    policy_version: str
    brain_version: str


@dataclass(frozen=True)
class Routed:
    source: Source
    record: dict[str, Any]
    incomplete: frozenset[Key]


def _current_policy() -> tuple[Any, str]:
    from reader.search import policy as policy_mod

    return policy_mod.current()


POLICY: list[Callable[[], tuple[Any, str]]] = [_current_policy]  # the process's bound pair; tests replace it


async def prepare(conn: AsyncConnection, owner_id: uuid.UUID) -> Prep:
    from reader.ingest import manifest

    policy, version = POLICY[0]()
    view = await manifest.active_view(conn, owner_id)
    return Prep(policy, version, view.brain_version)


FindFn = Callable[..., Any]  # (conn, caller, query, *, budget, judge_ctx, prep) -> response, or FindError


def production_phase(jobs: Callable[[], Any]) -> Callable[[AsyncConnection, Prep], FindFn]:
    """The Runtime's default find port (kl_route_revision choice 2): called once per find phase, it returns
    that phase's find, SRV-SEARCH `find` on the pipeline channel with question type fact_check, over one
    StoreCorpus bound to the phase's connection (its book cache lives and dies with the phase)."""

    def phase(conn: AsyncConnection, prep: Prep) -> FindFn:
        from reader.search.corpus import StoreCorpus
        from reader.search.find import Deps, find
        from reader.search.judge_wait import Waiter

        judge = Waiter(engine=conn.engine, enqueue=jobs().enqueue, policy=prep.policy)
        deps = Deps(corpus=StoreCorpus(conn, prep.policy), judge=judge, policy=prep.policy,
                    policy_version=lambda: prep.policy_version)

        async def one(conn: AsyncConnection, caller: Any, query: str, *, budget: int,
                      judge_ctx: Mapping[str, Any], prep: Prep) -> Any:
            del conn, prep  # bound above, for the whole phase
            return await find(caller, "pipeline", query, deps=deps, budget=budget, judge_ctx=judge_ctx,
                              question_type="fact_check")

        return one

    return phase


def _cards(response: Mapping[str, Any]) -> list[tuple[str, str, str | None]]:
    cards = response.get("cards", [])
    return [(str(c["id"]), str(c.get("text", "")), None if c.get("context") is None else str(c["context"]))
            for c in cards if c.get("layer") == "L1"]


async def route_source(
    conn: AsyncConnection,
    find: Callable[..., Any],
    *,
    owner_id: uuid.UUID,
    caller: Any,
    judge_ctx: Mapping[str, Any],
    notebook: Mapping[str, Any],
    lesson_aliases: Mapping[str, Span],
    prep: Prep,
) -> Routed:
    """Run the finds (one per item with text, in order, under the per-find budget and the phase deadline) and
    render the fact-check source. `find(conn, caller, query, budget=, judge_ctx=, prep=)` returns a response
    or raises SRV-SEARCH's FindError."""
    from reader.ingest import views
    from reader.search.find import FindError

    by_locator = {s.locator: alias for alias, s in lesson_aliases.items() if s.locator}
    by_id = {s.span_id: alias for alias, s in lesson_aliases.items()}
    entries = items(notebook)
    cited: dict[str, Span] = {}
    for item in entries:
        for sid in item.cited:
            alias = by_id.get(sid) or by_locator.get(sid)
            if alias is not None:
                cited[alias] = lesson_aliases[alias]
    cited_locators = {s.locator or s.span_id for s in cited.values()} | {s.span_id for s in cited.values()}
    rendered = len(render(list(cited.items()), []).text)
    floor = budget_min(prep.policy)
    start = CLOCK[0]()
    remaining = sum(1 for i in entries if query_of(i.text))
    finds: list[dict[str, Any]] = []
    per_item: list[list[tuple[str, str, str | None]]] = []
    incomplete: set[Key] = set()
    seen: set[str] = set()
    degraded = False
    reusable = True
    for item in entries:
        key: Key = (item.cell, item.claim)
        entry: dict[str, Any] = {
            "cell": item.cell, "claim": item.claim, "cards": 0, "degraded": False, "judge_ran": False,
            "judge_skip": None, "skipped": None, "brain_version": None,
        }
        query = query_of(item.text)
        got: list[tuple[str, str, str | None]] = []
        if not query:
            entry["skipped"] = "empty"
        elif CLOCK[0]() - start >= FIND_PHASE_S:
            entry["skipped"] = "deadline"
            incomplete.add(key)
            reusable = False
            remaining -= 1
        else:
            budget = find_budget(rendered, remaining)
            remaining -= 1
            if budget < floor:
                entry["skipped"] = "budget"
                incomplete.add(key)
            else:
                try:
                    response = await find(conn, caller, query, budget=budget, judge_ctx=judge_ctx, prep=prep)
                except FindError:
                    entry["skipped"] = "error"
                    incomplete.add(key)
                    reusable = False
                else:
                    entry["degraded"] = bool(response.get("degraded"))
                    entry["judge_ran"] = bool(response.get("judge_ran"))
                    entry["judge_skip"] = response.get("judge_skip")
                    entry["brain_version"] = response.get("brain_version")
                    if entry["degraded"]:
                        degraded = True
                    if response.get("brain_version") not in (None, prep.brain_version):
                        reusable = False
                    for card_id, text, context in _cards(response):
                        if card_id in cited_locators or card_id in seen:
                            continue
                        seen.add(card_id)
                        got.append((card_id, text, context))
                    entry["cards"] = len(got)
                    rendered += sum(card_cost(Card(c, 0, t, x)) for c, t, x in got)
        finds.append(entry)
        per_item.append(got)
    ids = sorted({c for group in per_item for c, _, _ in group})
    rows = await views.active_span_rows(conn, owner_id, ids)
    resolved = [[Card(c, rows[c][0], t, x) for c, t, x in group if c in rows] for group in per_item]
    room = SOURCE_MAX_CHARS - len(render(list(cited.items()), []).text)
    kept, cut = guard_cut(resolved, room)
    for i in cut:
        incomplete.add((finds[i]["cell"], finds[i]["claim"]))
    source = render(list(cited.items()), kept)
    record = {
        "brain_version": prep.brain_version,
        "policy_version": prep.policy_version,
        "degraded": degraded,
        "reusable": reusable and not degraded,
        "finds": finds,
        "incomplete": sorted([c, k] for c, k in incomplete),
        "rendered_chars": len(source.text),
    }
    log.info("fact_route finds=%d cards=%d incomplete=%d", sum(1 for f in finds if f["skipped"] is None),
             len(kept), len(incomplete))
    return Routed(source, record, frozenset(incomplete))
