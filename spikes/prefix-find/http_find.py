"""Spike prefix-find, the HTTP part (owner-run, through run.sh; zero credit).

    uv run --project server python -I spikes/prefix-find/http_find.py --out DIR [--url URL] [--project P]
    uv run --project server python -I spikes/prefix-find/http_find.py --questions-json   # stdout: the driver
    uv run --project server python -I spikes/prefix-find/http_find.py --ledger FILE [--project P]

The owner session, the Caddy root and psql come from the live library exactly as e2e/live/lib/kl_live.py
uses them (plan_live.session_sql: one sessions row for this run, deleted by its id hash afterwards;
web_live.fetch_root; passkey_check.psql). `POST /api/find` runs on the owner channel (reader.search.routes),
so its two budgets stand in for the judged channels exactly as in spikes/judge-gate (the pre-prefix
baseline): 2,000 tokens (MCP's budget) and 21,000 (the tutor's), plus 21,000 for the 40 tutor-bench
questions (VEC-TUTOR-7's gold_in_find predictor, the way the P2 bench asked it).

Writes DIR/http.jsonl: per find, ids (card locators carry page numbers), layers, per-card token estimates,
counts, judge flags and versions. Never a cookie, a token, a question, a card, a context prefix or any other
text.
"""

from __future__ import annotations

import argparse
import base64
import json
import math
import secrets
import sys
import time
from pathlib import Path
from typing import Any

import httpx
from ruamel.yaml import YAML

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "e2e" / "live" / "lib"))
from kl_live import COOKIE, POLICY, Stop, expired  # noqa: E402
from passkey_check import psql  # noqa: E402
from plan_live import session_sql  # noqa: E402
from web_live import fetch_root  # noqa: E402

TUTOR_SET = REPO / "spec" / "fixtures" / "SRV-OBS" / "bench-tutor-v2.yaml"  # VEC-TUTOR-7's 40, gold pages
BRAIN_SET = REPO / "spec" / "fixtures" / "SRV-OBS" / "brain-eval-v1.yaml"  # FR-OBS-44's 90, gold pages, types
BUDGETS = {"mcp": 2000, "tutor": 21000}  # the judge-gate spike's stand-ins (owner channel)
CHARS_PER_TOKEN = 2.0 # reader.agent.ledger CHARS_PER_TOKEN_FLOOR, checked against the import below
LEDGER_SQL = "SELECT count(*), coalesce(sum(usd), 0)::text FROM agent_spend;"


def questions() -> dict[str, Any]:
    yaml = YAML(typ="safe")
    brain = yaml.load(BRAIN_SET.read_text(encoding="utf-8"))
    tutor = yaml.load(TUTOR_SET.read_text(encoding="utf-8"))
    return {
        "material_sha256": brain["source_sha256"],
        "sets": {
            "tutor40": [{"id": q["id"], "question": q["question"], "gold_pages": q["gold_pages"],
                         "type": None} for q in tutor["questions"]],
            "brain90": [{"id": q["id"], "question": q["question"], "gold_pages": q["gold_pages"],
                         "type": q["question_type"]} for q in brain["questions"]],
        },
    }


def estimate(value: Any) -> int:
    """reader.search.policy.estimate of a value's canonical JSON (reader.search.cards.text_of)."""
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return math.ceil(len(raw) / CHARS_PER_TOKEN)


def ledger(project: str) -> dict[str, Any]:
    code, out = psql(project, LEDGER_SQL)
    if code != 0 or "|" not in out:
        return {"ok": False}
    rows, usd = out.split("|", 1)
    return {"ok": True, "rows": int(rows), "usd": usd.strip()}


def one(c: httpx.Client, set_name: str, label: str, budget: int, q: dict[str, Any]) -> dict[str, Any]:
    t0 = time.monotonic()
    r = c.post("/api/find", json={"q": q["question"], "budget": budget})
    ms = round((time.monotonic() - t0) * 1000, 1)
    expired(r)
    row: dict[str, Any] = {"kind": "find", "set": set_name, "qid": q["id"], "channel": label,
                           "budget": budget, "status": r.status_code, "ms": ms}
    if r.status_code != 200:
        is_json = "json" in r.headers.get("content-type", "")
        return row | {"error": str(r.json().get("error", "")) if is_json else ""}  # an error code only
    body = r.json()
    cards = body.get("cards", [])
    return row | {
        "cards": [str(card.get("id")) for card in cards], "layers": [card.get("layer") for card in cards],
        "card_tokens": [estimate(card) for card in cards],
        "context_cards": sum(1 for card in cards if "context" in card),
        "context_tokens": sum(math.ceil(len(str(card["context"])) / CHARS_PER_TOKEN)
                              for card in cards if "context" in card),
        "judge_ran": body.get("judge_ran"), "judge_skip": body.get("judge_skip"),
        "degraded": body.get("degraded"),
        "policy_version": body.get("policy_version"), "brain_version": body.get("brain_version"),
    }


def run(c: httpx.Client, out: Path) -> int:
    data = questions()
    sha = data["material_sha256"]
    r = c.get("/api/materials")
    expired(r)
    listed = r.json().get("materials", [])
    mine = next((m for m in listed if m.get("sha256") == sha), None)
    packs = c.get(f"/api/materials/{mine['id']}/packs").json().get("packs", []) if mine else []
    meta = {"kind": "materials", "listed": len(listed), "material_listed": mine is not None,
            "active_packs": [str(p.get("pack_id", ""))[:12] for p in packs if p.get("active")]}
    rows = [meta]
    plan = [("brain90", label, budget) for label, budget in BUDGETS.items()]
    plan.append(("tutor40", "p2_predictor", 21000))
    for set_name, label, budget in plan:
        for q in data["sets"][set_name]:
            rows.append(one(c, set_name, label, budget, q))
        print(f"prefix-find: {set_name}/{label}: {sum(1 for x in rows if x.get('channel') == label)} finds",
              file=sys.stderr, flush=True)
    lines = "".join(json.dumps(x, sort_keys=True) + "\n" for x in rows)
    (out / "http.jsonl").write_text(lines, encoding="utf-8")
    finds = [x for x in rows if x["kind"] == "find"]
    bad = [x["qid"] for x in finds if x["status"] != 200]
    judged = [x["qid"] for x in finds if x.get("judge_ran") is not False]
    print(json.dumps({"http_finds": len(finds), "non_200": len(bad), "judge_ran_not_false": len(judged),
                      "materials_listed": meta["listed"], "active_packs": meta["active_packs"]}), flush=True)
    return 0 if not bad and not judged else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="")
    ap.add_argument("--url", default="https://localhost")
    ap.add_argument("--project", default="reader")
    ap.add_argument("--session-min", type=int, default=60)
    ap.add_argument("--questions-json", action="store_true")
    ap.add_argument("--ledger", default="", help="write the agent_spend row count and sum to this file")
    a = ap.parse_args()
    if a.questions_json:
        sys.stdout.write(json.dumps(questions(), ensure_ascii=False))
        return 0
    if a.ledger:
        snap = ledger(a.project)
        Path(a.ledger).write_text(json.dumps(snap) + "\n", encoding="utf-8")
        return 0 if snap["ok"] else 1
    from reader.agent.ledger import CHARS_PER_TOKEN_FLOOR

    if float(CHARS_PER_TOKEN_FLOOR) != CHARS_PER_TOKEN:
        print("refused: reader's token estimator changed; update CHARS_PER_TOKEN", file=sys.stderr)
        return 2
    if not a.out:
        ap.error("--out is required")
    out = Path(a.out)
    gate = json.loads(POLICY.read_text(encoding="utf-8"))["gate"]["mode"]
    if gate != "never_judge":
        print(f"refused: the search policy's gate is {gate}, not never_judge", file=sys.stderr)
        return 3
    root = out / "caddy-root.crt"
    if fetch_root(a.project, root) is None:
        print("refused: Caddy's local root could not be fetched (is `reader up` running?)", file=sys.stderr)
        return 3
    token = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip("=")
    insert, delete = session_sql(token, a.session_min)
    if psql(a.project, insert)[0] != 0:
        print("refused: this run's owner session could not be created", file=sys.stderr)
        return 3
    try:
        with httpx.Client(base_url=a.url, verify=str(root), timeout=120, cookies={COOKIE: token},
                          headers={"Origin": a.url}) as c:
            return run(c, out)
    except Stop as stop:
        print(f"stopped: {stop}", file=sys.stderr)
        return 1
    finally:
        deleted = psql(a.project, delete)[0] == 0
        print(f"prefix-find: this run's owner session deleted: {deleted}", file=sys.stderr)
        del token


if __name__ == "__main__":
    sys.exit(main())
