"""Spike prefix-find: the offline analysis (no model call, no stack). Runs in the server environment:

    uv run --project server python -I spikes/prefix-find/analyze.py OUT [--baseline-rows ROWS]
    uv run --project server python -I spikes/prefix-find/analyze.py --baseline-only [--baseline-rows ROWS]
    uv run --project server python -I spikes/prefix-find/analyze.py --self-test

OUT holds run.sh's outputs: http.jsonl (http_find.py), tutor.jsonl (tutor_driver.py), ledger-before.json,
ledger-after.json. Baselines, all BEFORE the prefixes overlay was active (2026-12-01 10:36Z):
- tutor 40: spikes/tutor-retrieval/results.json, configuration P2, rule e (the shipped tutor code on the P2
  policy; 34 of 40 gold_in_sources, equal to the live P2 bench's 34 gold_in_find), per question, with
  gold-page bytes;
- brain-eval 90: spikes/judge-gate rows.jsonl (owner run 20261130T113510Z), phase `score` (never_judge,
  owner channel, the material only): `mcp` = budget 2,000, `tutor` = budget 21,000.
A gold hit is a card (find) or a sent span (tutor sources) on one of the question's gold pages. Pairs are
compared with the exact two-sided McNemar test. Writes OUT/summary.json and prints the summary JSON.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import sys
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

REPO = Path(__file__).resolve().parents[2]
BRAIN_SET = REPO / "spec" / "fixtures" / "SRV-OBS" / "brain-eval-v1.yaml"
TUTOR_SET = REPO / "spec" / "fixtures" / "SRV-OBS" / "bench-tutor-v2.yaml"
TUTOR_BASELINE = REPO / "spikes" / "tutor-retrieval" / "results.json"
GATE_ROWS = Path("/Users/m1than/Developer/reader-ai-live/spikes/judge-gate/results/20261130T113510Z"
                 "/rows.jsonl")
CONTEXT_HTTP = Path.home() / "reader-live" / "prefix-find-1530" / "http.jsonl"  # the main run, 2026-12-01
LOCATOR = re.compile(r"^spn:(?P<sha>[0-9a-f]{64}):p(?P<page>[0-9]+):")
TYPES = ("exact", "fact_check", "thematic")

# Pre-registered (RESULT.md "Thresholds"), fixed before any post-prefix number was read.
TUTOR_GOLD_MIN = 37         # spikes/tutor-retrieval criterion 1 (P2: 34)
TUTOR_LESS_GOLD_MAX = 2     # criterion 2: of P2's 34 found, at most 2 with less gold-page text
SOURCES_BYTES_MAX = 21000   # criterion 3 (reader.tutor.params)
PROMPT_BYTES_MAX = 29000
ALPHA = 0.05                # MCP: a significant gain = gains > losses and McNemar p < ALPHA
TYPE_NET_LOSS_MAX = 2       # and no type worse by a net 2 of 30 or more (ADR-0039 B10's type rule)
BUDGET_LEVER_SHARE = 0.5    # MCP lever: at least half of the MCP misses have gold at 21,000 tokens
BUDGET_LEVER_TOKENS = 4000  # ... and their median tokens to the first gold card is <= 2x MCP's budget


def mcnemar_p(gains: int, losses: int) -> float:
    """Exact two-sided McNemar: binomial(n = gains + losses, 0.5) (spikes/judge-gate/analyze.py)."""
    n = gains + losses
    if n == 0:
        return 1.0
    k = min(gains, losses)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / (1 << n))


def page(card_id: str, sha: str) -> int | None:
    m = LOCATOR.match(card_id)
    return int(m["page"]) if m and m["sha"] == sha else None


def gold_hit(cards: list[str], gold: set[int], sha: str) -> bool:
    return any(page(c, sha) in gold for c in cards)


def paired(base: dict[str, bool], new: dict[str, bool]) -> dict[str, Any]:
    ids = sorted(set(base) & set(new))
    gained = [i for i in ids if new[i] and not base[i]]
    lost = [i for i in ids if base[i] and not new[i]]
    return {"n": len(ids), "baseline": sum(base[i] for i in ids), "now": sum(new[i] for i in ids),
            "gains": len(gained), "losses": len(lost), "gained_ids": gained, "lost_ids": lost,
            "mcnemar_p": round(mcnemar_p(len(gained), len(lost)), 4)}


def by_type(base: dict[str, bool], new: dict[str, bool], types: dict[str, str]) -> dict[str, Any]:
    out = {}
    for t in TYPES:
        ids = {i for i, ty in types.items() if ty == t}
        out[t] = paired({i: v for i, v in base.items() if i in ids},
                        {i: v for i, v in new.items() if i in ids})
    return out


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def sets() -> tuple[str, dict[str, set[int]], dict[str, str], dict[str, set[int]]]:
    yaml = YAML(typ="safe")
    brain = yaml.load(BRAIN_SET.read_text(encoding="utf-8"))
    tutor = yaml.load(TUTOR_SET.read_text(encoding="utf-8"))
    return (str(brain["source_sha256"]), {q["id"]: set(q["gold_pages"]) for q in brain["questions"]},
            {q["id"]: q["question_type"] for q in brain["questions"]},
            {q["id"]: set(q["gold_pages"]) for q in tutor["questions"]})


def mean(values: list[float], digits: int) -> float | None:
    return round(statistics.mean(values), digits) if values else None


def gate_baseline(rows: list[dict[str, Any]], sha: str, gold: dict[str, set[int]]) -> dict[str, Any]:
    version = next((r.get("policy_version_shipped") for r in rows if r.get("kind") == "start"), None)
    out: dict[str, Any] = {}
    for channel in ("mcp", "tutor"):
        finds = {r["qid"]: r for r in rows if r.get("kind") == "find" and r.get("phase") == "score"
                 and r.get("channel") == channel}
        out[channel] = {
            "hits": {q: gold_hit(r["cards"], gold[q], sha) for q, r in finds.items() if q in gold},
            "cards_mean": mean([len(r["cards"]) for r in finds.values()], 2),
            "tokens_mean": mean([r["card_tokens"] for r in finds.values()], 1),
            "policy_version": version,
        }
    return out


def tutor_baseline(path: Path) -> dict[str, dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return {q["id"]: {"gold_in_find": q["configs"]["P2"]["gold_in_find"],
                      "gold_in_sources": q["configs"]["P2"]["e"]["gold_in_sources"],
                      "gold_bytes": q["configs"]["P2"]["e"]["gold_bytes"]} for q in data["questions"]}


def summarize_baselines(gate: dict[str, Any], tutor: dict[str, dict[str, Any]],
                        types: dict[str, str]) -> dict[str, Any]:
    out: dict[str, Any] = {"tutor40": {
        "gold_in_sources": sum(v["gold_in_sources"] for v in tutor.values()),
        "gold_in_find": sum(v["gold_in_find"] for v in tutor.values()), "n": len(tutor),
        "missed": sorted(q for q, v in tutor.items() if not v["gold_in_sources"])}}
    for channel, label in (("mcp", "brain90_mcp_2000"), ("tutor", "brain90_owner_21000")):
        hits = gate[channel]["hits"]
        out[label] = {"gold_recall": sum(hits.values()), "n": len(hits),
                      "per_type": {t: sum(v for q, v in hits.items() if types[q] == t) for t in TYPES},
                      "cards_mean": gate[channel]["cards_mean"], "tokens_mean": gate[channel]["tokens_mean"]}
    out["policy_version_before"] = gate["mcp"]["policy_version"]
    return out


def tokens_to_gold(row: dict[str, Any], gold: set[int], sha: str) -> int | None:
    """Cumulative card-token estimate up to and including the first gold card, in response order (an
    approximation of the budget the selection would need; the greedy may order cards differently)."""
    total = 0
    for card, tokens in zip(row["cards"], row["card_tokens"], strict=True):
        total += int(tokens)
        if page(card, sha) in gold:
            return total
    return None


def tutor_part(t40: dict[str, dict[str, Any]], tbase: dict[str, dict[str, Any]],
               p2pred: dict[str, dict[str, Any]], tgold: dict[str, set[int]], sha: str) -> dict[str, Any]:
    found_p2 = [q for q, v in tbase.items() if v["gold_in_sources"]]
    less = sorted(q for q in found_p2 if q in t40 and t40[q]["gold_bytes"] < tbase[q]["gold_bytes"])
    src = paired({q: v["gold_in_sources"] for q, v in tbase.items()},
                 {q: r["gold_in_sources"] for q, r in t40.items()})
    sources_max = max((int(r["sources_json_bytes"]) for r in t40.values()), default=None)
    prompt_max = max((int(r["prompt_bytes"]) for r in t40.values()), default=None)
    caps_ok = sources_max is not None and prompt_max is not None \
        and sources_max <= SOURCES_BYTES_MAX and prompt_max <= PROMPT_BYTES_MAX
    return {
        "gold_in_sources": src, "less_gold_than_p2": less,
        "sources_json_bytes_max": sources_max, "prompt_bytes_max": prompt_max,
        "gold_in_find_tutor_channel": paired({q: v["gold_in_find"] for q, v in tbase.items()},
                                             {q: r["gold_in_find"] for q, r in t40.items()}),
        "gold_in_find_owner_21000": sum(gold_hit(r["cards"], tgold[q], sha) for q, r in p2pred.items()),
        "gold_bytes_mean_on_p2_found": mean([t40[q]["gold_bytes"] for q in found_p2 if q in t40], 0),
        "gold_bytes_mean_on_p2_found_before": mean([tbase[q]["gold_bytes"] for q in found_p2], 0),
        "threshold": {"gold_min": TUTOR_GOLD_MIN, "less_gold_max": TUTOR_LESS_GOLD_MAX, "caps": caps_ok,
                      "met": src["now"] >= TUTOR_GOLD_MIN and len(less) <= TUTOR_LESS_GOLD_MAX and caps_ok},
    }


def mcp_lever(m2000: dict[str, dict[str, Any]], m21000: dict[str, dict[str, Any]],
              gold: dict[str, set[int]], sha: str) -> dict[str, Any]:
    """What the MCP number points at: a budget limit (gold just past 2,000 tokens) or a ranking limit."""
    misses = [q for q in m2000 if not gold_hit(m2000[q]["cards"], gold[q], sha)]
    reach = [t for q in misses if q in m21000 and (t := tokens_to_gold(m21000[q], gold[q], sha)) is not None]
    share = len(reach) / len(misses) if misses else 0.0
    median = statistics.median(reach) if reach else None
    budget = share >= BUDGET_LEVER_SHARE and median is not None and median <= BUDGET_LEVER_TOKENS
    return {"misses_at_2000": len(misses), "gold_within_21000": len(reach), "share": round(share, 3),
            "median_tokens_to_first_gold": median,
            "within_4000": sum(t <= BUDGET_LEVER_TOKENS for t in reach),
            "pick": "budget" if budget else "judge_before_selection"}


def analyze(out: Path, rows_path: Path, tutor_path: Path) -> dict[str, Any]:
    sha, gold, types, tgold = sets()
    gate = gate_baseline(read_jsonl(rows_path), sha, gold)
    tbase = tutor_baseline(tutor_path)
    http = read_jsonl(out / "http.jsonl")
    tutor = read_jsonl(out / "tutor.jsonl")
    before = json.loads((out / "ledger-before.json").read_text(encoding="utf-8"))
    after = json.loads((out / "ledger-after.json").read_text(encoding="utf-8"))
    hf = [r for r in http if r["kind"] == "find"]
    tf = [r for r in tutor if r["kind"] == "find"]
    start = next((r for r in tutor if r["kind"] == "start"), {})
    meta = next((r for r in http if r["kind"] == "materials"), {})

    def http_rows(channel: str) -> dict[str, dict[str, Any]]:
        return {r["qid"]: r for r in hf if r["channel"] == channel and r["status"] == 200}

    checks = {
        "gate_never_judge": start.get("gate") == "never_judge",
        "judge_ran_false_everywhere": bool(hf and tf) and all(r.get("judge_ran") is False for r in hf + tf),
        "ledger_unchanged": bool(before.get("ok") and after.get("ok") and before["rows"] == after["rows"]
                                 and before["usd"] == after["usd"]),
        "http_all_200": len(hf) == 220 and all(r["status"] == 200 for r in hf),
        "tutor_all_answered": len(tf) == 130 and not any(r["kind"] == "find_error" for r in tutor),
    }
    notes = {
        "one_material": meta.get("listed") == 1,  # HTTP owner-channel finds are not material-scoped
        "prefix_overlays_active": [o["overlay"] for o in tutor if o["kind"] == "overlay" and o.get("active")],
        "mcp_responses_with_context": sum(r.get("context_cards", 0) > 0 for r in http_rows("mcp").values()),
    }
    valid = all(checks.values())
    result: dict[str, Any] = {"spike": "prefix-find", "model_calls": 0, "valid": valid, "checks": checks,
                              "notes": notes, "ledger": {"before": before, "after": after},
                              "policy_version_now": start.get("policy_version"),
                              "policy_version_before": gate["mcp"]["policy_version"],
                              "brain_versions": sorted({str(r.get("brain_version")) for r in hf + tf})}
    result["tutor40"] = tutor_part({r["qid"]: r for r in tf if r["set"] == "tutor40"}, tbase,
                                   http_rows("p2_predictor"), tgold, sha)
    for channel, label in (("mcp", "brain90_mcp_2000"), ("tutor", "brain90_owner_21000")):
        now_rows = http_rows(channel)
        now = {q: gold_hit(r["cards"], gold[q], sha) for q, r in now_rows.items()}
        base = gate[channel]["hits"]
        result[label] = {
            **paired(base, now), "per_type": by_type(base, now, types),
            "cards_mean": mean([len(r["cards"]) for r in now_rows.values()], 2),
            "cards_mean_before": gate[channel]["cards_mean"],
            "context_tokens_mean": mean([r["context_tokens"] for r in now_rows.values()], 1),
        }
    mcp = result["brain90_mcp_2000"]
    type_ok = all(v["losses"] - v["gains"] < TYPE_NET_LOSS_MAX for v in mcp["per_type"].values())
    gain = mcp["gains"] > mcp["losses"] and mcp["mcnemar_p"] < ALPHA
    mcp["threshold"] = {"significant_gain": gain, "no_type_net_loss": type_ok, "met": gain and type_ok}
    b90 = {r["qid"]: r for r in tf if r["set"] == "brain90"}  # no paired baseline: judge-gate ran owner
    result["brain90_tutor_channel"] = {
        "n": len(b90), "gold_in_find": sum(r["gold_in_find"] for r in b90.values()),
        "gold_in_sources": sum(r["gold_in_sources"] for r in b90.values()),
        "per_type_gold_in_sources": {t: sum(r["gold_in_sources"] for q, r in b90.items() if types[q] == t)
                                     for t in TYPES},
    }
    result["mcp_lever"] = mcp_lever(http_rows("mcp"), http_rows("tutor"), gold, sha)
    result["decision"] = {
        "tutor_card_context_paid_bench": valid and result["tutor40"]["threshold"]["met"],
        "mcp_prefix_gain_significant": valid and mcp["threshold"]["met"],
        "mcp_lever": result["mcp_lever"]["pick"] if valid else "run invalid",
    }
    return result


def not_worse(ref: dict[str, bool], arm: dict[str, bool], types: dict[str, str]) -> dict[str, Any]:
    """Arm E's pre-registered rule against a reference: not significantly worse (losses > gains with
    McNemar p < ALPHA) and no type losing a net TYPE_NET_LOSS_MAX or more."""
    p = paired(ref, arm)
    per = by_type(ref, arm, types)
    worse = p["losses"] > p["gains"] and p["mcnemar_p"] < ALPHA
    type_ok = all(v["losses"] - v["gains"] < TYPE_NET_LOSS_MAX for v in per.values())
    return {**p, "per_type": per, "significantly_worse": worse, "no_type_net_loss": type_ok,
            "met": not worse and type_ok}


def analyze_e(out: Path, rows_path: Path, context_http: Path) -> dict[str, Any]:
    """Arm E (prefixed vectors, cards without context, owner channel at 2,000) against the pre-prefix run
    (judge-gate score phase, mcp) and the prefixed-with-context run (the main run's http.jsonl, mcp)."""
    sha, gold, types, _ = sets()
    before = gate_baseline(read_jsonl(rows_path), sha, gold)["mcp"]
    ctx = {r["qid"]: r for r in read_jsonl(context_http)
           if r["kind"] == "find" and r["channel"] == "mcp" and r["status"] == 200}
    rows = read_jsonl(out / "e.jsonl")
    start = next((r for r in rows if r["kind"] == "start"), {})
    finds = {r["qid"]: r for r in rows if r["kind"] == "find"}
    lb = json.loads((out / "ledger-before.json").read_text(encoding="utf-8"))
    la = json.loads((out / "ledger-after.json").read_text(encoding="utf-8"))
    checks = {
        "gate_never_judge": start.get("gate") == "never_judge",
        "card_context_off": start.get("card_context_owner") is False,
        "no_card_carries_context": bool(finds) and all(r["context_cards"] == 0 for r in finds.values()),
        "judge_ran_false_everywhere": bool(finds) and all(r["judge_ran"] is False for r in finds.values()),
        "ledger_unchanged": bool(lb.get("ok") and la.get("ok") and lb["rows"] == la["rows"]
                                 and lb["usd"] == la["usd"]),
        "all_90_answered": len(finds) == 90 and not any(r["kind"] == "find_error" for r in rows),
        "context_run_has_90": len(ctx) == 90,
    }
    arm = {q: gold_hit(r["cards"], gold[q], sha) for q, r in finds.items()}
    with_ctx = {q: gold_hit(r["cards"], gold[q], sha) for q, r in ctx.items()}
    vs_ctx = not_worse(with_ctx, arm, types)
    valid = all(checks.values())
    return {
        "spike": "prefix-find", "arm": "E", "model_calls": 0, "valid": valid, "checks": checks,
        "ledger": {"before": lb, "after": la}, "policy_version_arm": start.get("policy_version_arm"),
        "gold_recall": sum(arm.values()), "n": len(arm),
        "per_type": {t: sum(v for q, v in arm.items() if types[q] == t) for t in TYPES},
        "cards_mean": mean([len(r["cards"]) for r in finds.values()], 2),
        "tokens_mean": mean([sum(r["card_tokens"]) for r in finds.values()], 1),
        "cards_mean_with_context": mean([len(r["cards"]) for r in ctx.values()], 2),
        "cards_mean_before": before["cards_mean"],
        "vs_before": {**paired(before["hits"], arm), "per_type": by_type(before["hits"], arm, types)},
        "vs_with_context": vs_ctx,
        "decision": {"e_preferred_for_mcp": valid and vs_ctx["met"]},
    }


def check(ok: bool, what: str) -> None:
    if not ok:
        raise SystemExit(f"self-test failed: {what}")


def self_test() -> None:
    check(mcnemar_p(0, 0) == 1.0, "mcnemar n 0")
    check(abs(mcnemar_p(9, 2) - 0.0654) < 1e-3, "mcnemar 9/2")
    check(mcnemar_p(6, 0) < 0.05, "mcnemar 6/0")
    sha = "a" * 64
    check(page(f"spn:{sha}:p12:0-5", sha) == 12, "page")
    check(page(f"spn:{'b' * 64}:p12:0-5", sha) is None, "page of another material")
    check(gold_hit([f"spn:{sha}:p3:0-1", f"spn:{sha}:p9:2-3"], {9}, sha), "gold hit")
    p = paired({"a": True, "b": False, "c": False}, {"a": False, "b": True, "c": True})
    check((p["gains"], p["losses"], p["now"], p["baseline"]) == (2, 1, 2, 1), "paired")
    row = {"cards": [f"spn:{sha}:p1:0-1", f"spn:{sha}:p7:0-1"], "card_tokens": [300, 500]}
    check(tokens_to_gold(row, {7}, sha) == 800, "tokens to gold")
    check(tokens_to_gold(row, {8}, sha) is None, "no gold")
    _, gold, types, tgold = sets()
    check(len(gold) == 90 and len(tgold) == 40, "set sizes")
    check(set(types.values()) == set(TYPES), "types")
    base = tutor_baseline(TUTOR_BASELINE)
    check(sum(v["gold_in_sources"] for v in base.values()) == 34, "P2 baseline 34")
    t = {"a": "exact", "b": "exact", "c": "thematic"}
    check(not_worse({"a": True, "b": True, "c": False}, {"a": False, "b": False, "c": True}, t)["met"]
          is False, "a net type loss of 2 fails arm E")
    check(not_worse({"a": True, "b": False, "c": False}, {"a": False, "b": True, "c": False}, t)["met"],
          "a swap passes arm E")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out", nargs="?")
    ap.add_argument("--baseline-rows", type=Path, default=GATE_ROWS)
    ap.add_argument("--tutor-baseline", type=Path, default=TUTOR_BASELINE)
    ap.add_argument("--baseline-only", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--arm-e", action="store_true", help="OUT is an arm E run (run_e.sh)")
    ap.add_argument("--with-context", type=Path, default=CONTEXT_HTTP,
                    help="the prefixed-with-context run's http.jsonl (arm E's reference)")
    a = ap.parse_args()
    if a.self_test:
        self_test()
        print(json.dumps({"self_test": "ok"}))
        return 0
    if a.baseline_only:
        sha, gold, types, _ = sets()
        gate = gate_baseline(read_jsonl(a.baseline_rows), sha, gold)
        print(json.dumps(summarize_baselines(gate, tutor_baseline(a.tutor_baseline), types), sort_keys=True))
        return 0
    if not a.out:
        ap.error("OUT is required")
    if a.arm_e:
        e = analyze_e(Path(a.out), a.baseline_rows, a.with_context)
        (Path(a.out) / "summary-e.json").write_text(json.dumps(e, indent=1, sort_keys=True) + "\n",
                                                    encoding="utf-8")
        print(json.dumps(e, sort_keys=True))
        return 0
    result = analyze(Path(a.out), a.baseline_rows, a.tutor_baseline)
    (Path(a.out) / "summary.json").write_text(json.dumps(result, indent=1, sort_keys=True) + "\n",
                                              encoding="utf-8")
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
