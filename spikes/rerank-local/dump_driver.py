"""Spike rerank-local, the candidate dump. Runs INSIDE the stack's `worker` container, started by run.sh with
`docker compose exec -T worker python -c "$(cat dump_driver.py)"`; the questions arrive as JSON on stdin
(spikes/prefix-find/http_find.py --questions-json). Its stdout goes ONLY to run.sh's private file outside the
repository (mode 0600, deleted when run.sh exits), because it carries book text: the active pack's rows and
their context prefixes, which the host reranker reads. Nothing here is committed or logged.

Per question, with the shipped code and in-memory policy copies (policy.json is never changed):
- `cands`: the shipped `StoreCorpus` candidates (dense, material-scoped) widened to DEPTH spans, as find's
  step 2 would see them with a larger `candidates_max`: id, page, dense score and each card's shipped cost
  (`cards.cost` of the served card) on the run's channel: owner without context (prefix-find arm E), tutor;
- `shipped`: the shipped `find` itself: arm E (owner, budget 2,000, card_context off) for the 90, channel
  tutor (default budget 21,000) for the 40; the reference rows the reranked variants are paired against.
Judge None and the shipped never_judge gate: no model call; the run refuses under another gate.
"""

from __future__ import annotations

import asyncio
import importlib
import json
import os
import sys
from dataclasses import replace
from typing import Any

from sqlalchemy import text

from reader.agent.lane import _config
from reader.db import make_engine
from reader.ingest import views
from reader.search import cards as card_shape
from reader.search import find as find_mod
from reader.search.corpus import StoreCorpus
from reader.search.jobs import embed_prefix
from reader.serve.main import Env, _target
from reader.tutor import params

policy_mod = importlib.import_module("reader.search.policy")  # by name, as spikes/prefix-find does
DEPTH = 200
WINDOWS = 400  # store.candidates limits windows, not spans: ask for more windows to get DEPTH spans
RUNS = {"brain90": ("owner", 2000), "tutor40": (params.TASK, None)}  # tutor: its default budget, 21,000


def emit(row: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(row, sort_keys=True, ensure_ascii=False, default=str) + "\n")
    sys.stdout.flush()


def variant(base: Any, candidates_max: int) -> Any:
    data = json.loads(json.dumps(base.data))
    data["channels"]["owner"] = {**data["channels"]["owner"], "card_context": False}  # arm E
    data["candidates_max"] = candidates_max
    return replace(base, data=data)


async def candidates(conn: Any, caller: Any, wide: Any, sha: str, channel: str,
                     query: str) -> tuple[dict[str, Any], StoreCorpus]:
    q = find_mod.normalise_query(query)
    kind, identifiers = find_mod.classify(wide, q, None, channel)
    route = find_mod.route_for(wide, channel, kind, findings=False)
    corpus = StoreCorpus(conn, wide, sha)
    found = await corpus.candidates(caller, channel, route, q, {}, identifiers)
    pool = find_mod._by_score([c for c in found.cards if card_shape.eligible(c, channel)])[:DEPTH]
    env = find_mod._envelope(found.brain_version, "0" * 64, wide.channel(channel)["budget_max"])
    return {"ids": [c.id for c in pool], "scores": [c.score for c in pool],
            "costs": [card_shape.cost(find_mod._served(c, wide, channel)) for c in pool],
            "envelope_tokens": policy_mod.estimate(card_shape.text_of(env)), "degraded": found.degraded,
            "brain_version": found.brain_version}, corpus


async def main() -> int:
    data = json.loads(sys.stdin.read())
    sha = data["material_sha256"]
    config = _config()
    owner = next(u for u in config.users if u.role == "owner")
    shipped, shipped_version = policy_mod.current()
    arm_e, wide = variant(shipped, shipped.data["candidates_max"]), variant(shipped, WINDOWS)
    gate = shipped.data["gate"]["mode"]
    emit({"kind": "start", "gate": gate, "policy_version_shipped": shipped_version, "depth": DEPTH,
          "card_context_owner_arm": arm_e.card_context("owner"),
          "candidates_max": shipped.data["candidates_max"]})
    if gate != "never_judge" or arm_e.card_context("owner"):
        emit({"kind": "refused", "why": "the gate is not never_judge or owner card_context is on"})
        return 3
    engine = make_engine(_target(Env.read(os.environ)))
    failed = 0
    try:
        async with engine.connect() as conn:
            owner_id = (await conn.execute(text("SELECT id FROM users WHERE handle = :h"),
                                           {"h": owner.handle})).scalar_one()
        caller = find_mod.Caller(owner_id, ("owner",), True)
        book_done = False
        for name, (channel, budget) in RUNS.items():
            ref_policy = arm_e if channel == "owner" else shipped
            for q in data["sets"][name]:
                try:
                    async with engine.connect() as conn:
                        cands, corpus = await candidates(conn, caller, wide, sha, channel, q["question"])
                        if not book_done:  # the book once: rows (rule (e)) and prefixes (reranker input)
                            book = next(iter(corpus._books.values()))
                            pages = sorted({s.page for s in book.spans})
                            for r in await views.active_page_rows(conn, owner_id, sha, pages):
                                emit({"kind": "row", "locator": r.locator, "seq": r.seq, "page": r.page,
                                      "text": r.text, "quote_sha256": r.quote_sha256,
                                      "prefix": embed_prefix(book.contexts[r.locator])
                                      if r.locator in book.contexts else None})
                            book_done = True
                        deps = find_mod.Deps(corpus=StoreCorpus(conn, ref_policy, sha), judge=None,
                                             policy=ref_policy, policy_version=lambda: shipped_version)
                        out = await find_mod.find(caller, channel, q["question"], budget=budget, deps=deps)
                except Exception as error:  # the type only, never text
                    failed += 1
                    emit({"kind": "error", "set": name, "qid": q["id"], "error": type(error).__name__})
                    continue
                emit({"kind": "cands", "set": name, "qid": q["id"], "channel": channel,
                      "budget": find_mod.effective_budget(wide, channel, budget), **cands})
                emit({"kind": "shipped", "set": name, "qid": q["id"], "channel": channel,
                      "cards": [str(c["id"]) for c in out["cards"]],
                      "layers": [c.get("layer") for c in out["cards"]],
                      "context_cards": sum(1 for c in out["cards"] if "context" in c),
                      "judge_ran": out["judge_ran"], "degraded": out["degraded"]})
        emit({"kind": "end", "failed": failed})
        return 0 if failed == 0 else 1
    finally:
        await engine.dispose()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
