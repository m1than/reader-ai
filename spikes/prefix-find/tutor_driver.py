"""Spike prefix-find, the tutor-channel part. Runs INSIDE the stack's `worker` container, started by
run.sh with `docker compose exec -T worker python -c "$(cat tutor_driver.py)"` (the way
spikes/judge-gate/driver.py runs); the questions arrive as JSON on stdin (http_find.py --questions-json).

`POST /api/find` always runs on the owner channel (reader.search.routes CHANNEL; the client cannot name
one), so the tutor's own retrieval is reproduced here with the shipped code the tutor job runs
(reader.tutor.jobs._retrieve): `find` on channel `tutor` over the material (StoreCorpus scoped to it, judge
None, the shipped policy and its never_judge gate), then the active pack's rows on the L1 cards' pages and
the shipped rule (e) `passages`, then the shipped `build_prompt`. No model call: the run refuses to start
when the shipped gate is not never_judge, and no judge is wired.

Output: lines starting with "PF " on stdout, one JSON object each: ids (card locators carry page numbers),
pages, counts and byte sizes only. No question, card, span, prefix or model text is ever written.
"""

from __future__ import annotations

import asyncio
import importlib
import json
import os
import sys
import time
from typing import Any

from sqlalchemy import text

from reader.agent.lane import _config
from reader.db import make_engine
from reader.ingest import prefixes, views
from reader.search import find as find_mod
from reader.search.corpus import StoreCorpus
from reader.serve.main import Env, _target
from reader.tutor import jobs, params
from reader.tutor.answer import build_prompt, sources_bytes

# By name, as e2e/live/lib/kl_live.py does: outside server/src mypy resolves `reader.search.policy` to the
# data directory reader/search/policy/ instead of policy.py; Python itself loads policy.py.
policy_mod = importlib.import_module("reader.search.policy")


def emit(row: dict[str, Any]) -> None:
    sys.stdout.write("PF " + json.dumps(row, sort_keys=True, default=str) + "\n")
    sys.stdout.flush()


async def one(engine: Any, caller: find_mod.Caller, policy: Any, version: str, sha: str,
              q: dict[str, Any]) -> dict[str, Any]:
    started = time.monotonic()
    async with engine.connect() as conn:
        out = await find_mod.find(caller, params.TASK, q["question"], deps=find_mod.Deps(
            corpus=StoreCorpus(conn, policy, sha), judge=None, policy=policy, policy_version=lambda: version))
        cards = out["cards"]
        l1 = [c for c in cards if c.get("layer") == "L1"]
        pages = sorted({p for c in l1 if (p := jobs._page_of(str(c["id"]), sha)) is not None})
        rows = await views.active_page_rows(conn, caller.user_id, sha, pages) if pages else []
    chosen = jobs.passages(cards, rows)
    flat = [s for passage in chosen for s in passage]
    gold = set(q["gold_pages"])
    on_gold = [len(s.text.encode("utf-8")) for s in flat if s.page in gold]
    prompt_bytes = len(build_prompt(q["question"], None, chosen).text.encode("utf-8")) if chosen else 0
    return {
        "kind": "find", "set": q["set"], "qid": q["id"], "channel": params.TASK,
        "t_s": round(time.monotonic() - started, 4),
        "cards": [str(c["id"]) for c in cards], "layers": [c.get("layer") for c in cards],
        "context_cards": sum(1 for c in cards if "context" in c),
        "judge_ran": out["judge_ran"], "judge_skip": out.get("judge_skip"), "degraded": out["degraded"],
        "policy_version": out.get("policy_version"), "brain_version": out.get("brain_version"),
        "gold_in_find": any(jobs._page_of(str(c["id"]), sha) in gold for c in l1),
        "gold_in_sources": bool(on_gold), "gold_bytes": sum(on_gold),
        "gold_pages_sent": len({s.page for s in flat} & gold),
        "pages_sent": sorted({s.page for s in flat}), "sources": len(chosen),
        "source_bytes": sum(len(s.text.encode("utf-8")) for s in flat),
        "sources_json_bytes": sources_bytes(chosen) if chosen else 0, "prompt_bytes": prompt_bytes,
    }


async def main() -> int:
    data = json.loads(sys.stdin.read())
    sha = data["material_sha256"]
    questions = [{**q, "set": name} for name, qs in data["sets"].items() for q in qs]
    config = _config()
    owner = next(u for u in config.users if u.role == "owner")
    policy, version = policy_mod.current()
    gate = policy.data["gate"]["mode"]
    emit({"kind": "start", "policy_version": version, "gate": gate, "questions": len(questions),
          "sources_bytes_max": params.SOURCES_BYTES_MAX, "prompt_bytes_max": params.PROMPT_BYTES_MAX})
    if gate != "never_judge":
        emit({"kind": "refused", "why": "the shipped gate is not never_judge"})
        return 3
    engine = make_engine(_target(Env.read(os.environ)))
    try:
        async with engine.connect() as conn:
            owner_id = (await conn.execute(text("SELECT id FROM users WHERE handle = :h"),
                                           {"h": owner.handle})).scalar_one()
        for line in await prefixes.status(engine, owner_id, sha):  # ids and counts only
            emit({"kind": "overlay", **line})
        provider = any(u.handle == owner.handle and u.providers for u in config.users)
        caller = find_mod.Caller(owner_id, ("owner",), provider)
        failed = 0
        for q in questions:
            try:
                emit(await one(engine, caller, policy, version, sha, q))
            except Exception as error:  # one question fails, the run goes on; the type only, never text
                failed += 1
                emit({"kind": "find_error", "set": q["set"], "qid": q["id"], "error": type(error).__name__,
                      "code": getattr(error, "code", None)})
        emit({"kind": "end", "failed": failed})
        return 0 if failed == 0 else 1
    finally:
        await engine.dispose()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
