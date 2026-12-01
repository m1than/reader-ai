"""Spike retrieval-search, the worker part. Runs INSIDE the stack's `worker` container, started by run.sh with
`docker compose exec -T worker python -c "$(cat driver.py)"` (as spikes/prefix-find/e_driver.py); stdin is
analyze.py --driver-input: the questions WITHOUT the gold pages of the brain holdout and of the 40 tutor
questions, the split, the plan, and the source of spikes/tutor-sources/driver.py. `python -c "..." --plan`
(on the host too) prints the configs only.

One process, one search (RESULT.md "Method"): every config is an IN-MEMORY copy of the shipped policy with
some knobs changed (validated by policy.schema.json and the loader's checks); policy.json is never changed.
Every find is the shipped `find` with judge None under the shipped never_judge gate: no model call; the run
refuses under another gate. Caches, in this process only: query embeddings and non-degraded span candidates
per (query, limit) (`store.embed_query`, `store.candidates`), the pack's Book (copied per config with the
config's policy; the knobs searched are read at call time), and finds per (config, question).

  rung 0: shipped + 14 one-knob variants + 85 random configs, owner channel, budget 2,000, 30 train questions;
          configs whose cards equal shipped's or an earlier config's on all 30 are dropped (dedupe);
  rung 1: the top 32 on the other 30 train questions (and shipped), deduped again on the 60; the top 3 are
          the finalists;
  holdout: shipped and the finalists on the 30 holdout questions;
  tutor: shipped and the finalists on the 40, the tutor's own retrieval, fills e g w3 W at the shipped caps.
The holdout and the tutor finds are scored on the host: this process never sees their gold pages.

Output: lines starting with "RS " on stdout, one JSON object each: config knobs, card ids (locators carry page
numbers), token and character counts, per-page byte sizes, flags. No question, card, span or model text.
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import importlib
import json
import os
import sys
import time
from dataclasses import replace
from typing import Any

import jsonschema
from sqlalchemy import text

# isort: split
from reader.agent.lane import _config
from reader.db import make_engine
from reader.ingest import views
from reader.search import cards as card_shape
from reader.search import find as find_mod
from reader.search import opening, store
from reader.search.corpus import StoreCorpus
from reader.serve.main import Env, _target
from reader.tutor import jobs, params

policy_mod = importlib.import_module("reader.search.policy")  # by name, as prefix-find's driver does
BUDGET = 2000
CHANNEL = "owner"
SEARCHED = ("shipped", "ofat", "random")
# RESULT.md "Search space": every value within policy.schema.json; the shipped value of each is in its list.
GRID: dict[str, tuple[Any, ...]] = {
    "owner_card_context": (True, False),
    "candidates_max": (10, 20, 30, 40, 50),
    "l1_tokens": (600, 800),  # never below shipped: page recall rewards truncated cards
    "relevance_weight": (0.25, 0.5, 1.0, 2.0, 4.0),
    "lexeme": (True, False),
    "identifier_ratio": (0.0, 1.0, 2.0, 4.0),  # identifier / lexeme weight: greedy.elements normalises
}


def emit(row: dict[str, Any]) -> None:
    sys.stdout.write("RS " + json.dumps(row, sort_keys=True, default=str) + "\n")
    sys.stdout.flush()


def failed(kind: type[BaseException], _error: BaseException, _tb: Any) -> None:
    """Any failure: its type only (never a message, which could hold text); no `end` row, so invalid."""
    emit({"kind": "failed", "error": kind.__name__})


def knobs_of(d: Any) -> dict[str, Any]:
    o = d["objective"]
    lexeme = float(o["lexeme_weight"]) > 0
    return {"owner_card_context": bool(d["channels"]["owner"]["card_context"]),
            "candidates_max": int(d["candidates_max"]), "l1_tokens": int(d["card_budgets"]["L1"]),
            "relevance_weight": float(o["relevance_weight"]), "lexeme": lexeme,
            "identifier_ratio": float(o["identifier_weight"]) / float(o["lexeme_weight"]) if lexeme
            else float(o["identifier_weight"] > 0)}


def apply(base: Any, k: dict[str, Any]) -> dict[str, Any]:
    d: dict[str, Any] = json.loads(json.dumps(base))
    d["channels"]["owner"]["card_context"] = k["owner_card_context"]
    d["candidates_max"], d["card_budgets"]["L1"] = k["candidates_max"], k["l1_tokens"]
    ratio = float(k["identifier_ratio"])
    d["objective"] = {"relevance_weight": k["relevance_weight"], "lexeme_weight": 1.0 if k["lexeme"] else 0.0,
                      "identifier_weight": ratio if k["lexeme"] else float(ratio > 0)}
    return d


def plan(shipped: Any, seed: int, n_random: int) -> list[dict[str, Any]]:
    """Shipped, every one-knob variant, n_random distinct draws over GRID (sha256 of the seed, not secret)."""
    ship = knobs_of(shipped)
    for name, values in GRID.items():
        if ship[name] not in values:
            raise SystemExit(f"refused: the shipped {name} is not in the grid")

    def normal(k: dict[str, Any]) -> dict[str, Any]:
        # lexeme off: identifiers alone normalise to 1, so only ratio 0 (none) or > 0 (shipped) differ
        if not k["lexeme"]:
            return {**k, "identifier_ratio": 0.0 if k["identifier_ratio"] == 0 else ship["identifier_ratio"]}
        return k

    found: list[tuple[str, dict[str, Any]]] = [("shipped", ship)]
    found += [("ofat", normal({**ship, n: v})) for n, vs in GRID.items() for v in vs if v != ship[n]]
    seen = {json.dumps(k, sort_keys=True) for _, k in found}
    want, draw = len(found) + n_random, 0
    while len(found) < want and draw < 1000 * n_random:
        draw += 1
        k = normal({n: vs[int(hashlib.sha256(f"{seed}:{draw}:{n}".encode()).hexdigest(), 16) % len(vs)]
                    for n, vs in GRID.items()})
        if (key := json.dumps(k, sort_keys=True)) not in seen:
            seen.add(key)
            found.append(("random", k))
    return [{"id": f"c{i:03d}", "source": s, "knobs": k, "changes": sum(k[n] != ship[n] for n in ship)}
            for i, (s, k) in enumerate(found)]


def build(base: Any, schema: Any, cfg: dict[str, Any]) -> Any:
    data = apply(base.data, cfg["knobs"])
    jsonschema.Draft202012Validator(schema).validate(data)
    policy_mod._check(data, base.facets)  # the loader's checks beyond the schema
    return replace(base, data=data)


def select(ids: list[str], hits: dict[str, int], changes: dict[str, int], sig: dict[str, Any],
           shipped: str) -> list[str]:
    """Dedupe, then rank (analyze.py re-derives both). Configs with the same cards on every question count
    once: the one with the fewest changes (then the lowest id) stands; one equal to shipped is dropped. Rank:
    more gold hits, then fewer changes, then the id."""
    taken = {sig[shipped]}
    unique: list[str] = []
    for c in sorted(ids, key=lambda c: (changes[c], c)):
        if sig[c] not in taken:
            taken.add(sig[c])
            unique.append(c)
    return sorted(unique, key=lambda c: (-hits[c], changes[c], c))


BOOKS: dict[str, Any] = {}
_EMBED: dict[str, Any] = {}
_CANDIDATES: dict[str, Any] = {}
_embed, _candidates = store.embed_query, store.candidates


async def embed_cached(query: str) -> Any:
    if query not in _EMBED:
        _EMBED[query] = await _embed(query)  # a failure raises and is not cached
    return _EMBED[query]


async def candidates_cached(conn: Any, owner_id: Any, query: str, **kw: Any) -> Any:
    key = json.dumps([str(owner_id), query, {**kw, "exclude_packs": sorted(kw.get("exclude_packs", ()))}],
                     sort_keys=True, default=str)
    if key in _CANDIDATES:
        return _CANDIDATES[key]
    found = await _candidates(conn, owner_id, query, **kw)
    if not found.degraded:  # a degraded result is never reused by another config
        _CANDIDATES[key] = found
    return found


class SearchCorpus(StoreCorpus):
    """StoreCorpus with the pack's Book loaded once and copied per config (its policy swapped)."""

    async def _book(self, pack: Any) -> Any:
        if pack.pack_id not in self._books:
            if pack.pack_id not in BOOKS:
                BOOKS[pack.pack_id] = await opening.load_book(self.conn, pack, policy_mod.policy())
            book = copy.copy(BOOKS[pack.pack_id])
            book.policy = self.policy
            self._books[pack.pack_id] = book
        return self._books[pack.pack_id]


async def tutor_one(ts: dict[str, Any], engine: Any, caller: Any, pol: Any, version: str, sha: str,
                    q: dict[str, Any]) -> dict[str, Any]:
    """The tutor's retrieval as spikes/tutor-sources' `one`, without gold pages: per fill, bytes per sent page
    (scored on the host) and the caps."""
    async with engine.connect() as conn:
        out = await find_mod.find(caller, params.TASK, q["question"], deps=find_mod.Deps(
            corpus=SearchCorpus(conn, pol, sha), judge=None, policy=pol, policy_version=lambda: version))
        cards = out["cards"]
        pages = sorted({p for c in cards if c.get("layer") == "L1"
                        and (p := jobs._page_of(str(c["id"]), sha)) is not None})
        rows = await views.active_page_rows(conn, caller.user_id, sha, pages) if pages else []
    by_page: dict[int, list[Any]] = {}
    for row in sorted(rows, key=lambda r: r.seq):
        by_page.setdefault(row.page, []).append(row)
    chosen = {n: f() for n, f in ts["variants"](ts["ranked"](cards, rows), by_page).items()}
    fills: dict[str, Any] = {}
    for name, passages in chosen.items():
        page_bytes: dict[str, int] = {}
        for s in (s for passage in passages for s in passage):
            page_bytes[str(s.page)] = page_bytes.get(str(s.page), 0) + len(s.text.encode("utf-8"))
        fills[name] = {**ts["measure"](q["question"], passages, set()), "page_bytes": page_bytes}
    return {"qid": q["id"], "card_pages": pages, "judge_ran": out["judge_ran"], "degraded": out["degraded"],
            "policy_version": out.get("policy_version"),
            "e_is_shipped": chosen["e"] == jobs.passages(cards, rows), "variants": fills}


async def main() -> int:
    data = json.loads(sys.stdin.read())
    p = data["plan"]
    shipped = policy_mod.policy()  # the shipped policy.json, loaded and checked by the loader
    schema = json.loads(policy_mod.SCHEMA_FILE.read_text(encoding="utf-8"))
    cfgs = plan(shipped.data, p["seed"], p["n_random"])
    policies = {c["id"]: build(shipped, schema, c) for c in cfgs}
    split = data["split"]
    if "--plan" in sys.argv:
        finds = (len(cfgs) * len(split["rung0"]) + (p["keep_rung1"] + 1) * len(split["rung1"])
                 + (p["finalists"] + 1) * (len(split["holdout"]) + len(data["tutor40"])))
        emit({"kind": "plan", "configs": len(cfgs), "finds_max": finds,
              "by_source": {s: sum(c["source"] == s for c in cfgs) for s in SEARCHED}})
        return 0
    gate = shipped.data["gate"]["mode"]
    emit({"kind": "start", "gate": gate, "policy_version_shipped": policy_mod.policy_version(shipped),
          "plan": p, "configs": len(cfgs)})
    if gate != "never_judge":
        emit({"kind": "refused", "why": "the shipped gate is not never_judge"})
        return 3
    store.embed_query, store.candidates = embed_cached, candidates_cached  # type: ignore[assignment]
    versions = {c["id"]: policy_mod.policy_version(policies[c["id"]]) for c in cfgs}
    for c in cfgs:
        emit({"kind": "config", **c, "policy_version": versions[c["id"]],
              "gate": policies[c["id"]].data["gate"]["mode"]})
    sha = data["material_sha256"]
    brain = {q["id"]: q for q in data["brain90"]}
    changes = {c["id"]: c["changes"] for c in cfgs}
    ship_id = cfgs[0]["id"]
    started = time.monotonic()
    deadline = started + float(p["max_seconds"])
    config = _config()
    owner = next(u for u in config.users if u.role == "owner")
    engine = make_engine(_target(Env.read(os.environ)))
    gold: dict[tuple[str, str], bool] = {}
    cards_of: dict[tuple[str, str], list[str]] = {}
    try:
        async with engine.connect() as conn:
            owner_id = (await conn.execute(text("SELECT id FROM users WHERE handle = :h"),
                                           {"h": owner.handle})).scalar_one()
        caller = find_mod.Caller(owner_id, ("owner",), True)  # as spikes/prefix-find's owner-channel finds

        async def stage(name: str, ids: list[str], qids: list[str]) -> bool:
            async with engine.connect() as conn:
                for cid in ids:
                    pol = policies[cid]
                    for qid in qids:
                        if time.monotonic() > deadline:
                            emit({"kind": "timeout", "stage": name})
                            return False
                        q, t0 = brain[qid], time.monotonic()
                        deps = find_mod.Deps(corpus=SearchCorpus(conn, pol, sha), judge=None, policy=pol,
                                             policy_version=lambda v=versions[cid]: v)
                        out = await find_mod.find(caller, CHANNEL, q["question"], budget=BUDGET, deps=deps)
                        cards = out["cards"]
                        cards_of[(cid, qid)] = [str(c["id"]) for c in cards]
                        if q["gold_pages"] is not None:
                            gold[(cid, qid)] = any(jobs._page_of(str(c["id"]), sha) in set(q["gold_pages"])
                                                   for c in cards)
                        emit({"kind": "find", "stage": name, "cfg": cid, "qid": qid,
                              "t_s": round(time.monotonic() - t0, 4), "cards": cards_of[(cid, qid)],
                              "card_tokens": [policy_mod.estimate(card_shape.text_of(c)) for c in cards],
                              "card_chars": [len(str(c.get("text", ""))) for c in cards],
                              "context_cards": sum(1 for c in cards if "context" in c),
                              "judge_ran": out["judge_ran"], "judge_skip": out.get("judge_skip"),
                              "degraded": out["degraded"], "brain_version": out.get("brain_version"),
                              "policy_version": out.get("policy_version")})
            return True

        def hits(cid: str, qids: list[str]) -> int:
            return sum(gold.get((cid, q), False) for q in qids)

        def sig(ids: list[str], qids: list[str]) -> dict[str, Any]:
            return {c: json.dumps([cards_of.get((c, q)) for q in qids]) for c in ids}

        train = split["rung0"] + split["rung1"]
        searched = [c["id"] for c in cfgs if c["source"] in SEARCHED]
        if not await stage("rung0", searched, split["rung0"]):
            return 1
        g0 = {c: hits(c, split["rung0"]) for c in searched}
        kept = select([c for c in searched if c != ship_id], g0, changes, sig(searched, split["rung0"]),
                      ship_id)[: p["keep_rung1"]]
        emit({"kind": "rung", "rung": 0, "kept": kept, "gold": g0})
        if not await stage("rung1", [ship_id, *kept], split["rung1"]):
            return 1
        g1 = {c: hits(c, train) for c in [ship_id, *kept]}
        finalists = select(kept, g1, changes, sig([ship_id, *kept], train), ship_id)[: p["finalists"]]
        emit({"kind": "rung", "rung": 1, "kept": finalists, "gold": g1})
        emit({"kind": "finalists", "ids": finalists})
        if not await stage("holdout", [ship_id, *finalists], split["holdout"]):
            return 1
        ts: dict[str, Any] = {"__name__": "tutor_sources_driver"}
        exec(compile(data["tutor_sources_driver"], "tutor-sources/driver.py", "exec"), ts)  # noqa: S102
        provider = any(u.handle == owner.handle and u.providers for u in config.users)
        tutor_caller = find_mod.Caller(owner_id, ("owner",), provider)  # as tutor-sources' driver
        for cid in [ship_id, *finalists]:
            for q in data["tutor40"]:
                if time.monotonic() > deadline:
                    emit({"kind": "timeout", "stage": "tutor"})
                    return 1
                row = await tutor_one(ts, engine, tutor_caller, policies[cid], versions[cid], sha, q)
                emit({**row, "kind": "tutor", "cfg": cid})
        emit({"kind": "end", "t_s": round(time.monotonic() - started, 1), "embeddings": len(_EMBED),
              "candidate_sets": len(_CANDIDATES)})
        return 0
    finally:
        await engine.dispose()


if __name__ == "__main__":
    sys.excepthook = failed
    raise SystemExit(asyncio.run(main()))
