"""The section-vs-route fact-check comparison (SRV-PIPELINE kl_route_revision owner_script; owner-run only).

Three parts, one file:
  prepare  (host)    : pilot-eval-v1's 30 fact-check records + pilot/bashir/course.yaml -> JSON on stdout
                       (id, claim, claim_holds, chapter page range; the claim is the question without
                       "Верно ли, что" and the final "?"). Question text goes only to the worker, never to a file.
  run      (worker)  : `docker compose exec -T worker python -I -c "$(cat this file)" run < prepared.json`;
                       per question one fact_check call in section mode (the chapter's spans) and one in route
                       mode (FR-PIPELINE-26 route_source over a one-claim notebook), back to back, each under a
                       fresh run id with run cap $1.00, through the production provider. Stops before a pair whose
                       two reserves would cross CAP_USD. Prints `FC {json}` rows: ids, enums, counts, USD only.
  analyze  (host)    : rows.jsonl -> the summary (both scorings, discordant pairs, exact McNemar p, net, USD per
                       mode, supported-on-false counts, the B10 recommendation; `incomplete` below 30 pairs).

No secret is read or printed: the worker already holds its own provider path (agent-proxy).
"""

from __future__ import annotations

import json
import math
import sys
from decimal import Decimal
from typing import Any

PAIRS = 30
RUN_CAP_USD = Decimal("1.00")
LEAD = "Верно ли, что "


def claim_of(question: str) -> str:
    text = question.strip()
    if text.startswith(LEAD):
        text = text[len(LEAD):]
    return text[:-1].strip() if text.endswith("?") else text


# ---- prepare (host) -----------------------------------------------------------------------------------------


def prepare(eval_path: str, course_path: str) -> list[dict[str, Any]]:
    from ruamel.yaml import YAML

    yaml = YAML(typ="safe")
    with open(eval_path, encoding="utf-8") as f:
        records = yaml.load(f)["questions"]
    with open(course_path, encoding="utf-8") as f:
        course = yaml.load(f)
    pages: dict[int, list[int]] = {}
    for stage in course["stages"]:
        for lesson in stage["lessons"]:
            first, last = lesson["pages"]["pdf"]
            span = pages.setdefault(int(lesson["chapter"]), [first, last])
            span[0], span[1] = min(span[0], first), max(span[1], last)
    out = []
    for r in records:
        if r["type"] != "fact-check":
            continue
        first, last = pages[int(r["chapter"])]
        out.append({"id": r["id"], "claim": claim_of(r["question"]), "claim_holds": bool(r["claim_holds"]),
                    "first": first, "last": last})
    return out


# ---- run (worker) -------------------------------------------------------------------------------------------


def _emit(row: dict[str, Any]) -> None:
    sys.stdout.write("FC " + json.dumps(row, sort_keys=True, default=str) + "\n")
    sys.stdout.flush()


def _notebook(claim: str) -> dict[str, Any]:
    return {"cells": [{"id": "e1", "cell_type": "markdown", "source": "## Claim", "metadata": {"reader": {
        "kind": "explain", "claims": [{"id": "c1", "text": claim, "citations": []}]}}}]}


async def run(questions: list[dict[str, Any]], cap: Decimal) -> None:
    import dataclasses
    import uuid

    from reader.agent.ledger import reserve_for
    from reader.agent.pricing import resolve_model
    from sqlalchemy import text

    from reader.agent.provider import StageCall
    from reader.ingest import store, views
    from reader.ingest.runtime import runtime as ingest_runtime
    from reader.pipeline import fact_source, notebook as nb_mod, source as source_mod
    from reader.pipeline import runtime as runtime_mod
    from reader.pipeline.reports import parse_json, validate_fact_report
    from reader.search.find import Caller

    async with ingest_runtime() as irt:
        rt = dataclasses.replace(runtime_mod.default(irt.engine), jobs=lambda: irt.jobs)
        sdef = rt.pipeline.stages["fact_check"]
        assert sdef.task is not None
        model = resolve_model(rt.config.tasks[sdef.task].model)
        sha = next(m.sha256 for m in rt.config.materials if m.id == "bashir-2025")
        async with irt.engine.connect() as conn:
            owner = await store.owner_id(conn)
            assert owner is not None
            handle = str((await conn.execute(text("SELECT handle FROM users WHERE id = :o"),
                                             {"o": owner})).scalar())
        spent = Decimal(0)
        _emit({"kind": "start", "cap_usd": str(cap), "pairs": len(questions), "model": model})
        caller = Caller(owner, ("owner",), True)
        for q in questions:
            nb = _notebook(q["claim"])
            async with irt.engine.connect() as conn:
                pack = await views.active_pack(conn, owner, sha)
                assert pack is not None
                spans = [source_mod.Span(s.span_id, s.page, s.kind, s.text, s.quote_sha256, s.locator)
                         for s in await views.pack_spans(conn, pack, q["first"], q["last"]) if s.text.strip()]
                section = source_mod.render(spans)
                prep = await fact_source.prepare(conn, owner)
                route_run = uuid.uuid4()
                routed = await fact_source.route_source(
                    conn, rt.find_phase(conn, prep), owner_id=owner, caller=caller,
                    judge_ctx={"line": "compile", "run_id": route_run, "run_cap_usd": RUN_CAP_USD,
                               "lesson_id": None, "daily_budget_usd": None},
                    notebook=nb, lesson_aliases={}, prep=prep)
            calls = []
            for mode, checked, run_id in (("section", section, uuid.uuid4()), ("route", routed.source, route_run)):
                system = rt.prompts.system("fact_check", checked)
                prompt = json.dumps({"notebook": nb_mod.to_compact(nb, {}),
                                     "claims": [{"cell": "e1", "claim": "c1"}]}, ensure_ascii=False)
                reserve = reserve_for(model, len(system) + len(prompt), sdef.max_output_tokens,
                                      sdef.floor_reserve_usd, custom_system=True)
                calls.append((mode, checked, run_id, system, prompt, reserve))
            pair_reserve = sum((c[5] for c in calls), Decimal(0))
            if spent + pair_reserve > cap:
                _emit({"kind": "stopped", "reason": "cap", "id": q["id"], "spent_usd": str(spent),
                       "pair_reserve_usd": str(pair_reserve)})
                break
            for mode, checked, run_id, system, prompt, reserve in calls:
                row: dict[str, Any] = {"kind": "call", "id": q["id"], "mode": mode, "claim_holds": q["claim_holds"],
                                       "source_chars": len(checked.text), "reserve_usd": str(reserve)}
                try:
                    result = await rt.provider.run(StageCall(
                        owner_id=owner, handle=handle, run_id=run_id, lesson_id=None, stage="fact_check",
                        task=sdef.task, attempt=0, system=system, prompt=prompt,
                        max_output_tokens=sdef.max_output_tokens, floor_usd=sdef.floor_reserve_usd,
                        run_cap_usd=RUN_CAP_USD))
                except Exception as error:  # noqa: BLE001 (recorded by class and code only)
                    # a failed call may settle up to its reserve (SRV-AGENT settle_amount): count the reserve
                    spent += reserve
                    row |= {"verdict": None, "error": getattr(error, "code", type(error).__name__),
                            "usd": str(reserve), "usd_is_reserve": True}
                    _emit(row)
                    continue
                spent += result.sdk_usd
                row |= {"usd": str(result.sdk_usd),
                        "cards": sum(f["cards"] for f in routed.record["finds"]) if mode == "route" else None}
                try:
                    verdicts = validate_fact_report(parse_json(result.text), nb, checked.aliases, frozenset())
                except Exception as error:  # noqa: BLE001 (a malformed reply: the pair is not scored)
                    row |= {"verdict": None, "error": getattr(error, "code", type(error).__name__)}
                    _emit(row)
                    continue
                if mode == "route":
                    verdicts = fact_source.apply_incomplete(verdicts, routed.incomplete)
                row |= {"verdict": verdicts[0].verdict if verdicts else None,
                        "forced": verdicts[0].forced if verdicts else None}
                _emit(row)
        _emit({"kind": "end", "spent_usd": str(spent)})


# ---- analyze (host) -----------------------------------------------------------------------------------------


def correct(verdict: str | None, holds: bool, scoring: str) -> bool:
    if scoring == "primary":
        return (holds and verdict == "supported") or (not holds and verdict in ("contradicted", "unsupported"))
    return (holds and verdict == "supported") or (not holds and verdict == "contradicted")


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p over the discordant pairs (b route-only correct, c section-only correct)."""
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(b, c) + 1)) / 2**n
    return min(1.0, 2 * tail)


def analyze(rows: list[dict[str, Any]]) -> dict[str, Any]:
    calls = [r for r in rows if r.get("kind") == "call"]
    by: dict[str, dict[str, dict[str, Any]]] = {}
    for r in calls:
        by.setdefault(r["id"], {})[r["mode"]] = r
    both = {i: m for i, m in by.items() if "section" in m and "route" in m}
    # a pair with an errored call (no verdict) is not run: it is never scored as a wrong verdict
    pairs = {i: m for i, m in both.items() if not m["section"].get("error") and not m["route"].get("error")}
    out: dict[str, Any] = {"pairs": len(pairs), "pairs_with_errors": len(both) - len(pairs), "usd": {},
                           "scorings": {}}
    for mode in ("section", "route"):
        out["usd"][mode] = str(sum((Decimal(r["usd"]) for r in calls if r["mode"] == mode), Decimal(0)))
        out[f"supported_on_false_{mode}"] = sum(
            1 for m in pairs.values() if not m[mode]["claim_holds"] and m[mode]["verdict"] == "supported")
        out[f"errors_{mode}"] = sum(1 for m in both.values() if m[mode].get("error"))
    for scoring in ("primary", "strict"):
        s = sum(1 for m in pairs.values() if correct(m["section"]["verdict"], m["section"]["claim_holds"], scoring))
        r = sum(1 for m in pairs.values() if correct(m["route"]["verdict"], m["route"]["claim_holds"], scoring))
        b = sum(1 for m in pairs.values() if correct(m["route"]["verdict"], m["route"]["claim_holds"], scoring)
                and not correct(m["section"]["verdict"], m["section"]["claim_holds"], scoring))
        c = sum(1 for m in pairs.values() if correct(m["section"]["verdict"], m["section"]["claim_holds"], scoring)
                and not correct(m["route"]["verdict"], m["route"]["claim_holds"], scoring))
        out["scorings"][scoring] = {"section_correct": s, "route_correct": r, "route_only": b, "section_only": c,
                                    "net": r - s, "mcnemar_p": round(mcnemar_exact(b, c), 6)}
    primary = out["scorings"]["primary"]
    if len(pairs) < PAIRS:
        out["b10"] = "incomplete"  # a partial run makes no recommendation; `section` stays
    else:
        worse_significant = primary["section_only"] > primary["route_only"] and primary["mcnemar_p"] < 0.05
        out["b10"] = "route" if not worse_significant and primary["net"] >= -2 else "section"
    end = next((r for r in rows if r.get("kind") == "end"), None)
    # without an end row (the driver crashed) the spend is summed from the rows (failed calls at their reserve)
    out["spent_usd"] = end["spent_usd"] if end is not None else str(
        sum((Decimal(r["usd"]) for r in calls), Decimal(0)))
    out["ended"] = end is not None
    if end is None:
        out["b10"] = "incomplete"
    out["stopped"] = next((r["reason"] for r in rows if r.get("kind") == "stopped"), None)
    return out


def main(argv: list[str]) -> int:
    if argv[:1] == ["prepare"] and len(argv) == 3:
        json.dump(prepare(argv[1], argv[2]), sys.stdout, ensure_ascii=False)
        return 0
    if argv[:1] == ["analyze"] and len(argv) in (2, 4) and (len(argv) == 2 or argv[2] == "--prefixes-overlay"):
        with open(argv[1], encoding="utf-8") as f:
            rows = [json.loads(line) for line in f if line.strip()]
        summary = analyze(rows)
        summary["prefixes_active"] = len(argv) == 4
        summary["prefixes_overlay"] = argv[3] if len(argv) == 4 else None  # its first 12 hex digits
        json.dump(summary, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
        return 0
    if argv[:1] == ["run"]:
        import asyncio
        import os

        cap = Decimal(os.environ["CAP_USD"])
        asyncio.run(run(json.load(sys.stdin), cap))
        return 0
    sys.stderr.write("usage: factcheck_live.py prepare EVAL COURSE | run (CAP_USD, stdin) | analyze ROWS\n")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
