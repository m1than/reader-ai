"""Spike tutor-sources, the worker part. Runs INSIDE the stack's `worker` container, started by run.sh
with `docker compose exec -T worker python -c "$(cat driver.py)"` (as spikes/prefix-find/tutor_driver.py);
the questions arrive as JSON on stdin (spikes/prefix-find/http_find.py --questions-json; set tutor40 only).

Per question it runs the tutor job's own retrieval once (reader.tutor.jobs._retrieve: `find` on channel
`tutor` over the material, judge None, the shipped never_judge gate; then `views.active_page_rows` on the L1
cards' pages), then fills the sources from the SAME cards and rows with each variant (RESULT.md "Variants"),
all within the shipped caps (`jobs._runs`, `answer.sources_bytes`, `params`), and builds each prompt with the
shipped `build_prompt`. In-process only: nothing on disk is patched, no model is called.

Output: lines starting with "TS " on stdout, one JSON object each: ids, pages, counts and byte sizes only. No
question, card, span or model text is ever written.
"""

from __future__ import annotations

import asyncio
import importlib
import json
import os
import sys
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from typing import Any

from sqlalchemy import text

from reader.agent.lane import _config
from reader.db import make_engine
from reader.ingest import views
from reader.search import find as find_mod
from reader.search.corpus import StoreCorpus
from reader.serve.main import Env, _target
from reader.tutor import jobs, params
from reader.tutor.answer import Span, build_prompt, sources_bytes

policy_mod = importlib.import_module("reader.search.policy")  # by name, as prefix-find's driver does

Ranked = tuple[int, views.PageRow]  # (rank among L1 cards, row)
Taken = dict[str, Ranked]
Pages = Mapping[int, list[views.PageRow]]
TOP_PAGES = 3  # variant w3 (pre-registered)
SHIPPED_BUDGET = params.SOURCES_BYTES_MAX  # 21,000: every variant runs here
BUDGET_VARIANTS = ("e", f"w{TOP_PAGES}")  # the variants that also run at the larger --budgets
BUDGETS_ENV = "TS_BUDGETS"  # run.sh --budgets, e.g. "27000,35000" (set by run.sh on `docker compose exec`)


@contextmanager
def budget(sources_max: int) -> Iterator[None]:
    """In-process only: the sources budget and the prompt cap raised by the same delta (question/cell stays
    question_cell_bytes_max, 8,000; 21,000 + 8,000 = the shipped 29,000). Nothing on disk changes; the shipped
    code reads both from `params` at call time (jobs.passages, answer.build_prompt)."""
    saved = params.SOURCES_BYTES_MAX, params.PROMPT_BYTES_MAX
    params.SOURCES_BYTES_MAX = sources_max  # type: ignore[misc]
    params.PROMPT_BYTES_MAX = sources_max + params.QUESTION_CELL_BYTES_MAX  # type: ignore[misc]
    try:
        yield
    finally:
        params.SOURCES_BYTES_MAX, params.PROMPT_BYTES_MAX = saved  # type: ignore[misc]


def emit(row: dict[str, Any]) -> None:
    sys.stdout.write("TS " + json.dumps(row, sort_keys=True, default=str) + "\n")
    sys.stdout.flush()


def fits(trial: Taken) -> bool:
    """Rule (e)'s fit, unchanged: the sources' JSON within sources_bytes_max, at most sources_max
    passages."""
    runs = jobs._runs(trial)
    return len(runs) <= params.SOURCES_MAX \
        and sources_bytes(jobs._spans(runs, {})) <= params.SOURCES_BYTES_MAX


def ranked(cards: Sequence[Mapping[str, Any]], rows: Sequence[views.PageRow]) -> list[Ranked]:
    """(rank among L1 cards, own row) for each L1 card whose id is a row's locator, first occurrence
    only."""
    by_id = {r.locator: r for r in rows}
    out: list[Ranked] = []
    seen: set[str] = set()
    for rank, card in enumerate(c for c in cards if c.get("layer") == "L1"):
        own = by_id.get(str(card["id"]))
        if own is not None and own.locator not in seen:
            seen.add(own.locator)
            out.append((rank, own))
    return out


def rule_e(own: Sequence[Ranked], by_page: Pages, taken: Taken, primary: dict[str, int]) -> list[list[Span]]:
    """Rule (e) from a seed: own spans in rank order until the first that does not fit, then each kept
    primary's whole page in rank order if it fits. With an empty seed it is jobs.passages (asserted per
    question)."""
    for rank, row in own:
        if row.locator in taken:
            continue
        trial = {**taken, row.locator: (rank, row)}
        if not fits(trial):
            break
        taken = trial
        primary[row.locator] = rank
    for loc, rank in list(primary.items()):
        page = taken[loc][1].page
        new = {r.locator: (rank, r) for r in by_page[page] if r.locator not in taken}
        if new and fits(trial := {**taken, **new}):
            taken = trial
    return jobs._spans(jobs._runs(taken), primary)


def whole_first(own: Sequence[Ranked], by_page: Pages, limit: int | None) -> list[list[Span]]:
    """Whole pages in order of their best card rank first, then rule (e) on the rest. limit None (W):
    pages while they fit, the first that does not ends the phase. limit N (wN): the top N pages, each whole
    if it fits, else skipped."""
    best: dict[int, int] = {}
    for rank, row in own:
        best.setdefault(row.page, rank)
    taken: Taken = {}
    primary: dict[str, int] = {}
    for i, (page, rank) in enumerate(sorted(best.items(), key=lambda item: item[1])):
        if limit is not None and i >= limit:
            break
        trial = {**taken, **{r.locator: (rank, r) for r in by_page[page]}}
        if not fits(trial):
            if limit is None:
                break
            continue
        taken = trial
        primary.update({row.locator: r for r, row in own if row.page == page})
    return rule_e(own, by_page, taken, primary)


def grouped(own: Sequence[Ranked]) -> list[Ranked]:
    """Variant g's order: own spans grouped by page, pages by best rank, rank order inside a page; the
    position in this order becomes the rank."""
    best: dict[int, int] = {}
    for rank, row in own:
        best.setdefault(row.page, rank)
    order = sorted(own, key=lambda item: (best[item[1].page], item[0]))
    return [(i, row) for i, (_, row) in enumerate(order)]


def variants(own: list[Ranked], by_page: Pages) -> dict[str, Callable[[], list[list[Span]]]]:
    return {  # RESULT.md "Variants", in the pre-registered order of fewest changes from shipped
        "e": lambda: rule_e(own, by_page, {}, {}),
        "g": lambda: rule_e(grouped(own), by_page, {}, {}),
        f"w{TOP_PAGES}": lambda: whole_first(own, by_page, TOP_PAGES),
        "W": lambda: whole_first(own, by_page, None),
    }


def measure(question: str, chosen: list[list[Span]], gold: set[int]) -> dict[str, Any]:
    flat = [s for passage in chosen for s in passage]
    on_gold = [len(s.text.encode("utf-8")) for s in flat if s.page in gold]  # as prefix-find's driver
    prompt = build_prompt(question, None, chosen) if chosen else None
    return {
        "gold_in_sources": bool(on_gold), "gold_bytes": sum(on_gold),
        "gold_pages_sent": len({s.page for s in flat} & gold), "pages_sent": sorted({s.page for s in flat}),
        "sources": len(chosen), "source_bytes": sum(len(s.text.encode("utf-8")) for s in flat),
        "sources_json_bytes": sources_bytes(chosen) if chosen else 0,
        "prompt_bytes": len(prompt.text.encode("utf-8")) if prompt else 0,
        "dropped_by_prompt": len(chosen) - len(prompt.sources) if prompt else 0,
        "sources_bytes_max": params.SOURCES_BYTES_MAX, "prompt_bytes_max": params.PROMPT_BYTES_MAX,
    }


async def one(engine: Any, caller: find_mod.Caller, policy: Any, version: str, sha: str,
              q: dict[str, Any], budgets: Sequence[int]) -> dict[str, Any]:
    started = time.monotonic()
    async with engine.connect() as conn:
        out = await find_mod.find(caller, params.TASK, q["question"], deps=find_mod.Deps(
            corpus=StoreCorpus(conn, policy, sha), judge=None, policy=policy, policy_version=lambda: version))
        cards = out["cards"]
        l1 = [c for c in cards if c.get("layer") == "L1"]
        pages = sorted({p for c in l1 if (p := jobs._page_of(str(c["id"]), sha)) is not None})
        rows = await views.active_page_rows(conn, caller.user_id, sha, pages) if pages else []
    by_page: dict[int, list[views.PageRow]] = {}
    for row in sorted(rows, key=lambda r: r.seq):
        by_page.setdefault(row.page, []).append(row)
    own = ranked(cards, rows)
    gold = set(q["gold_pages"])
    measured: dict[str, Any] = {}
    shipped = True
    for b in (SHIPPED_BUDGET, *budgets):
        with budget(b):
            fills = variants(own, by_page)
            names = list(fills) if b == SHIPPED_BUDGET else list(BUDGET_VARIANTS)
            chosen = {n: fills[n]() for n in names}
            shipped = shipped and chosen["e"] == jobs.passages(cards, rows)
            measured |= {n if b == SHIPPED_BUDGET else f"{n}@{b}": measure(q["question"], c, gold)
                         for n, c in chosen.items()}
    return {
        "kind": "find", "qid": q["id"], "channel": params.TASK, "t_s": round(time.monotonic() - started, 4),
        "l1_cards": len(l1), "card_pages": len(pages),
        "gold_in_find": any(jobs._page_of(str(c["id"]), sha) in gold for c in l1),
        "judge_ran": out["judge_ran"], "degraded": out["degraded"],
        "policy_version": out.get("policy_version"),
        "e_is_shipped": shipped, "variants": measured,
    }


async def main() -> int:
    data = json.loads(sys.stdin.read())
    sha = data["material_sha256"]
    questions = data["sets"]["tutor40"]
    config = _config()
    owner = next(u for u in config.users if u.role == "owner")
    policy, version = policy_mod.current()
    gate = policy.data["gate"]["mode"]
    asked = {int(b) for b in os.environ.get(BUDGETS_ENV, "").split(",") if b.strip()}
    budgets = sorted(asked - {SHIPPED_BUDGET})
    emit({"kind": "start", "policy_version": version, "gate": gate, "questions": len(questions),
          "sources_bytes_max": params.SOURCES_BYTES_MAX, "prompt_bytes_max": params.PROMPT_BYTES_MAX,
          "budgets": budgets})
    if gate != "never_judge":
        emit({"kind": "refused", "why": "the shipped gate is not never_judge"})
        return 3
    engine = make_engine(_target(Env.read(os.environ)))
    try:
        async with engine.connect() as conn:
            owner_id = (await conn.execute(text("SELECT id FROM users WHERE handle = :h"),
                                           {"h": owner.handle})).scalar_one()
        provider = any(u.handle == owner.handle and u.providers for u in config.users)
        caller = find_mod.Caller(owner_id, ("owner",), provider)
        failed = 0
        for q in questions:
            try:
                emit(await one(engine, caller, policy, version, sha, q, budgets))
            except Exception as error:  # one question fails, the run goes on; the type only, never text
                failed += 1
                emit({"kind": "find_error", "qid": q["id"], "error": type(error).__name__,
                      "code": getattr(error, "code", None)})
        emit({"kind": "end", "failed": failed})
        return 0 if failed == 0 else 1
    finally:
        await engine.dispose()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
