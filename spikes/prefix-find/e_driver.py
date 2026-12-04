"""Spike prefix-find, arm E: prefixed vectors without the context on the cards. Runs INSIDE the stack's
`worker` container, started by run_e.sh with `docker compose exec -T worker python -c "$(cat e_driver.py)"`;
the questions arrive as JSON on stdin (http_find.py --questions-json; only the brain90 set is used).

`/api/find` cannot take a policy, so this calls the shipped `find` on the owner channel at budget 2,000 (the
MCP stand-in of the main run and of spikes/judge-gate) over the material, with an IN-MEMORY copy of the
shipped policy in which `channels.owner.card_context` is false (the shipped policy.json is never changed). The
index keeps its prefixed vectors; the cards are served without `context`, so no context tokens enter the
budget. Judge None and the shipped never_judge gate: no model call; the run refuses under another gate.

Output: lines starting with "PF " on stdout, one JSON object each: card ids (locators carry page numbers),
per-card token estimates, counts and flags. No question, card, span, prefix or model text is written.
"""

from __future__ import annotations

import asyncio
import importlib
import json
import os
import sys
import time
from dataclasses import replace
from typing import Any

from sqlalchemy import text

from reader.agent.lane import _config
from reader.db import make_engine
from reader.search import cards as card_shape
from reader.search import find as find_mod
from reader.search.corpus import StoreCorpus
from reader.serve.main import Env, _target

# By name, as e2e/live/lib/kl_live.py does: outside server/src mypy resolves `reader.search.policy` to the
# data directory reader/search/policy/ instead of policy.py; Python itself loads policy.py.
policy_mod = importlib.import_module("reader.search.policy")
BUDGET = 2000
CHANNEL = "owner"


def emit(row: dict[str, Any]) -> None:
    sys.stdout.write("PF " + json.dumps(row, sort_keys=True, default=str) + "\n")
    sys.stdout.flush()


def arm_e(base: Any) -> Any:
    data = json.loads(json.dumps(base.data))
    data["channels"][CHANNEL] = {**data["channels"][CHANNEL], "card_context": False}
    return replace(base, data=data)


async def main() -> int:
    data = json.loads(sys.stdin.read())
    sha = data["material_sha256"]
    questions = data["sets"]["brain90"]
    config = _config()
    owner = next(u for u in config.users if u.role == "owner")
    shipped, shipped_version = policy_mod.current()
    policy = arm_e(shipped)
    version = policy_mod.policy_version(policy)
    gate = policy.data["gate"]["mode"]
    emit({"kind": "start", "arm": "E", "gate": gate, "questions": len(questions), "budget": BUDGET,
          "policy_version_shipped": shipped_version, "policy_version_arm": version,
          "card_context_owner": policy.card_context(CHANNEL)})
    if gate != "never_judge" or policy.card_context(CHANNEL):
        emit({"kind": "refused", "why": "the gate is not never_judge or card_context is still on"})
        return 3
    engine = make_engine(_target(Env.read(os.environ)))
    try:
        async with engine.connect() as conn:
            owner_id = (await conn.execute(text("SELECT id FROM users WHERE handle = :h"),
                                           {"h": owner.handle})).scalar_one()
        caller = find_mod.Caller(owner_id, ("owner",), True)  # as spikes/judge-gate's owner-channel finds
        failed = 0
        for q in questions:
            started = time.monotonic()
            try:
                async with engine.connect() as conn:
                    deps = find_mod.Deps(corpus=StoreCorpus(conn, policy, sha), judge=None, policy=policy,
                                         policy_version=lambda: version)
                    out = await find_mod.find(caller, CHANNEL, q["question"], budget=BUDGET, deps=deps)
            except Exception as error:  # one question fails, the run goes on; the type only, never text
                failed += 1
                emit({"kind": "find_error", "qid": q["id"], "error": type(error).__name__,
                      "code": getattr(error, "code", None)})
                continue
            cards = out["cards"]
            emit({"kind": "find", "set": "brain90", "qid": q["id"], "channel": "mcp_e", "budget": BUDGET,
                  "t_s": round(time.monotonic() - started, 4), "cards": [str(c["id"]) for c in cards],
                  "layers": [c.get("layer") for c in cards],
                  "card_tokens": [policy_mod.estimate(card_shape.text_of(c)) for c in cards],
                  "context_cards": sum(1 for c in cards if "context" in c),
                  "judge_ran": out["judge_ran"], "judge_skip": out.get("judge_skip"),
                  "degraded": out["degraded"], "brain_version": out.get("brain_version")})
        emit({"kind": "end", "failed": failed})
        return 0 if failed == 0 else 1
    finally:
        await engine.dispose()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
