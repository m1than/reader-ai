"""Spike retrieval-search, the worker part. Runs INSIDE the stack's `worker` container, started by run.sh with
`docker compose exec -T worker python -c "$(cat driver.py)"` (as spikes/prefix-find/e_driver.py); stdin is
analyze.py --driver-input (questions, the split with the holdout's gold pages removed, the plan, and the
source of spikes/tutor-sources/driver.py). `python -c "..." --plan` (on the host too) prints the configs only.

One process, one search (RESULT.md "Method"): every config is an IN-MEMORY copy of the shipped policy with
some knobs changed (validated by policy.schema.json and the loader's checks); policy.json is never changed.
Every find is the shipped `find` with judge None under the shipped never_judge gate: no model call; the run
refuses under another gate. Caches, in this process only: query embeddings and span candidates per
(query, limit, fusion) (`store.embed_query`, `store.candidates`), the pack's Book (copied per config with the
config's policy; the knobs searched are read at call time), and finds per (config, question).

  rung 0: shipped + 20 one-knob variants + 79 random configs, owner channel, budget 2,000, 30 train questions;
  rung 1: the top 32 (and shipped) on the other 30 train questions; the top 3 on the 60 are the finalists;
  holdout: shipped and the finalists on the 30 holdout questions (no gold pages here: scored on the host);
  tutor: shipped, the finalists and the tutor-only rrf config on the 40, through spikes/tutor-sources'
  `one` (the tutor's own retrieval, fills e g w3 W at the shipped 21,000 / 29,000 caps).

Output: lines starting with "RS " on stdout, one JSON object each: config knobs, card ids (locators carry page
numbers), token estimates, counts and flags. No question, card, span, prefix or model text is written.
"""

from __future__ import annotations

import asyncio
import copy
import importlib
import json
import os
import random
import sys
import time
from dataclasses import replace
from typing import Any

import jsonschema
from sqlalchemy import text

from reader.agent.lane import _config
from reader.db import make_engine
from reader.search import cards as card_shape
from reader.search import find as find_mod
from reader.search import opening, store
from reader.search.corpus import StoreCorpus
from reader.serve.main import Env, _target
from reader.tutor import jobs

policy_mod = importlib.import_module("reader.search.policy")  # by name, as prefix-find's driver does
BUDGET = 2000
CHANNEL = "owner"
ROUTE_TYPES = policy_mod.QUESTION_TYPES
# RESULT.md "Search space": every value within policy.schema.json; the shipped value of each is in its list.
GRID: dict[str, tuple[Any, ...]] = {
    "owner_card_context": (True, False),
    "owner_rrf": (False, True),
    "rrf_k": (20, 60, 120),
    "w_dense": (1.0, 2.0, 5.0, 10.0),
    "candidates_max": (10, 20, 30, 40, 50),
    "l1_tokens": (300, 400, 500, 600, 800),
    "relevance_weight": (0.25, 0.5, 1.0, 2.0, 4.0),
    "lexeme_weight": (0.0, 0.5, 1.0, 2.0),
    "identifier_weight": (0.0, 1.0, 2.0, 4.0),
}
RRF_ONLY = ("rrf_k", "w_dense")  # read only when a route fuses; off: kept at shipped so duplicates collapse


def emit(row: dict[str, Any]) -> None:
    sys.stdout.write("RS " + json.dumps(row, sort_keys=True, default=str) + "\n")
    sys.stdout.flush()


def knobs_of(d: Any) -> dict[str, Any]:
    o = d["objective"]
    return {"owner_card_context": bool(d["channels"]["owner"]["card_context"]),
            "owner_rrf": bool(d["routes"]["owner.thematic"]["rrf"]), "rrf_k": int(d["rrf_k"]),
            "w_dense": float(d["w_dense"]), "candidates_max": int(d["candidates_max"]),
            "l1_tokens": int(d["card_budgets"]["L1"]), "relevance_weight": float(o["relevance_weight"]),
            "lexeme_weight": float(o["lexeme_weight"]), "identifier_weight": float(o["identifier_weight"]),
            "tutor_rrf": bool(d["routes"]["tutor.thematic"]["rrf"]), "rerank": None}


def apply(base: Any, k: dict[str, Any]) -> dict[str, Any]:
    d: dict[str, Any] = json.loads(json.dumps(base))
    d["channels"]["owner"]["card_context"] = k["owner_card_context"]
    for t in ROUTE_TYPES:
        d["routes"][f"owner.{t}"]["rrf"] = k["owner_rrf"]
        d["routes"][f"tutor.{t}"]["rrf"] = k["tutor_rrf"]
    d["rrf_k"], d["w_dense"], d["candidates_max"] = k["rrf_k"], k["w_dense"], k["candidates_max"]
    d["card_budgets"]["L1"] = k["l1_tokens"]
    d["objective"] = {"relevance_weight": k["relevance_weight"], "lexeme_weight": k["lexeme_weight"],
                      "identifier_weight": k["identifier_weight"]}
    return d


def rerank(knobs: dict[str, Any], out: dict[str, Any]) -> dict[str, Any]:
    """The hook for a later rerank dimension (the reranker spike): None, the only value now, is off."""
    if knobs["rerank"] is not None:
        raise ValueError("rerank is not implemented in this spike")
    return out


def plan(shipped: Any, seed: int, n_random: int) -> list[dict[str, Any]]:
    """Shipped, every one-knob variant, n_random distinct uniform draws over GRID (seeded, not secret), the
    tutor-only rrf config."""
    ship = knobs_of(shipped)
    for name, values in GRID.items():
        if ship[name] not in values:
            raise SystemExit(f"refused: the shipped {name} is not in the grid")

    def changes(k: dict[str, Any]) -> int:
        return sum(k[n] != ship[n] for n in ship)

    def normal(k: dict[str, Any]) -> dict[str, Any]:
        return k if k["owner_rrf"] else {**k, **{n: ship[n] for n in RRF_ONLY}}

    found: list[tuple[str, dict[str, Any]]] = [("shipped", ship)]
    found += [("ofat", normal({**ship, n: v})) for n, vs in GRID.items() if n not in RRF_ONLY
              for v in vs if v != ship[n]]
    seen = {json.dumps(k, sort_keys=True) for _, k in found}
    rng = random.Random(seed)  # noqa: S311 - a recorded sampling seed, not a secret
    want, tries = len(found) + n_random, 0
    while len(found) < want and tries < 1000 * n_random:
        tries += 1
        k = normal({**ship, **{n: rng.choice(vs) for n, vs in GRID.items()}})
        if (key := json.dumps(k, sort_keys=True)) not in seen:
            seen.add(key)
            found.append(("random", k))
    found.append(("tutor_rrf", {**ship, "tutor_rrf": not ship["tutor_rrf"]}))
    return [{"id": f"c{i:03d}", "source": s, "knobs": k, "changes": changes(k)}
            for i, (s, k) in enumerate(found)]


def build(base: Any, schema: Any, cfg: dict[str, Any]) -> Any:
    data = apply(base.data, cfg["knobs"])
    jsonschema.Draft202012Validator(schema).validate(data)
    policy_mod._check(data, base.facets)  # the loader's checks beyond the schema
    return replace(base, data=data)


def rank(ids: list[str], hits: dict[str, int], changes: dict[str, int]) -> list[str]:
    return sorted(ids, key=lambda c: (-hits[c], changes[c], c))  # analyze.py re-derives this order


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
    if key not in _CANDIDATES:
        _CANDIDATES[key] = await _candidates(conn, owner_id, query, **kw)
    return _CANDIDATES[key]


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


async def main() -> int:
    data = json.loads(sys.stdin.read())
    p = data["plan"]
    shipped = policy_mod.policy()  # the shipped policy.json, loaded and checked by the loader
    schema = json.loads(policy_mod.SCHEMA_FILE.read_text(encoding="utf-8"))
    cfgs = plan(shipped.data, p["seed"], p["n_random"])
    policies = {c["id"]: build(shipped, schema, c) for c in cfgs}
    if "--plan" in sys.argv:
        r0 = sum(c["source"] in ("shipped", "ofat", "random") for c in cfgs) * len(data["split"]["rung0"])
        r1 = (p["keep_rung1"] + 1) * len(data["split"]["rung1"])
        hold = (p["finalists"] + 1) * len(data["split"]["holdout"])
        emit({"kind": "plan", "configs": len(cfgs), "finds_max": r0 + r1 + hold + (p["finalists"] + 2) * 40,
              "by_source": {s: sum(c["source"] == s for c in cfgs) for s in ("shipped", "ofat", "random",
                                                                              "tutor_rrf")}})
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
    by_id = {c["id"]: c for c in cfgs}
    changes = {c["id"]: c["changes"] for c in cfgs}
    ship_id = cfgs[0]["id"]
    started = time.monotonic()
    deadline = started + float(p["max_seconds"])
    config = _config()
    owner = next(u for u in config.users if u.role == "owner")
    engine = make_engine(_target(Env.read(os.environ)))
    gold: dict[tuple[str, str], bool] = {}
    try:
        async with engine.connect() as conn:
            owner_id = (await conn.execute(text("SELECT id FROM users WHERE handle = :h"),
                                           {"h": owner.handle})).scalar_one()
        caller = find_mod.Caller(owner_id, ("owner",), True)  # as spikes/prefix-find's owner-channel finds

        async def stage(name: str, ids: list[str], qids: list[str]) -> bool:
            async with engine.connect() as conn:
                for cid in ids:
                    pol, knobs = policies[cid], by_id[cid]["knobs"]
                    for qid in qids:
                        if time.monotonic() > deadline:
                            emit({"kind": "timeout", "stage": name})
                            return False
                        q, t0 = brain[qid], time.monotonic()
                        try:
                            deps = find_mod.Deps(corpus=SearchCorpus(conn, pol, sha), judge=None, policy=pol,
                                                 policy_version=lambda v=versions[cid]: v)
                            out = rerank(knobs, await find_mod.find(caller, CHANNEL, q["question"],
                                                                    budget=BUDGET, deps=deps))
                        except Exception as error:  # the type only, never text; the run is then invalid
                            emit({"kind": "find_error", "cfg": cid, "qid": qid, "error": type(error).__name__,
                                  "code": getattr(error, "code", None)})
                            continue
                        cards = out["cards"]
                        if q["gold_pages"] is not None:
                            gold[(cid, qid)] = any(jobs._page_of(str(c["id"]), sha) in set(q["gold_pages"])
                                                   for c in cards)
                        emit({"kind": "find", "stage": name, "cfg": cid, "qid": qid,
                              "t_s": round(time.monotonic() - t0, 4), "cards": [str(c["id"]) for c in cards],
                              "card_tokens": [policy_mod.estimate(card_shape.text_of(c)) for c in cards],
                              "context_cards": sum(1 for c in cards if "context" in c),
                              "judge_ran": out["judge_ran"], "judge_skip": out.get("judge_skip"),
                              "degraded": out["degraded"], "brain_version": out.get("brain_version")})
            return True

        def hits(cid: str, qids: list[str]) -> int:
            return sum(gold.get((cid, q), False) for q in qids)

        split = data["split"]
        train = split["rung0"] + split["rung1"]
        searched = [c["id"] for c in cfgs if c["source"] in ("shipped", "ofat", "random")]
        if not await stage("rung0", searched, split["rung0"]):
            return 1
        g0 = {c: hits(c, split["rung0"]) for c in searched}
        kept = rank([c for c in searched if c != ship_id], g0, changes)[: p["keep_rung1"]]
        emit({"kind": "rung", "rung": 0, "kept": kept, "gold": g0})
        if not await stage("rung1", [ship_id, *kept], split["rung1"]):
            return 1
        g1 = {c: hits(c, train) for c in [ship_id, *kept]}
        finalists = rank(kept, g1, changes)[: p["finalists"]]
        emit({"kind": "rung", "rung": 1, "kept": finalists, "gold": g1})
        emit({"kind": "finalists", "ids": finalists})
        if not await stage("holdout", [ship_id, *finalists], split["holdout"]):
            return 1
        ts: dict[str, Any] = {"__name__": "tutor_sources_driver"}
        exec(compile(data["tutor_sources_driver"], "tutor-sources/driver.py", "exec"), ts)  # noqa: S102
        ts["StoreCorpus"] = SearchCorpus  # the same caches; `one` is otherwise the shipped tutor retrieval
        provider = any(u.handle == owner.handle and u.providers for u in config.users)
        tutor_caller = find_mod.Caller(owner_id, ("owner",), provider)
        tutor_ids = [ship_id, *finalists, next(c["id"] for c in cfgs if c["source"] == "tutor_rrf")]
        for cid in tutor_ids:
            for q in data["tutor40"]:
                if time.monotonic() > deadline:
                    emit({"kind": "timeout", "stage": "tutor"})
                    return 1
                try:
                    row = await ts["one"](engine, tutor_caller, policies[cid], versions[cid], sha, q, ())
                except Exception as error:  # the type only, never text
                    emit({"kind": "find_error", "cfg": cid, "qid": q["id"], "error": type(error).__name__,
                          "code": getattr(error, "code", None)})
                    continue
                emit({**row, "kind": "tutor", "cfg": cid})
        emit({"kind": "end", "t_s": round(time.monotonic() - started, 1), "embeddings": len(_EMBED),
              "candidate_sets": len(_CANDIDATES)})
        return 0
    finally:
        await engine.dispose()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
