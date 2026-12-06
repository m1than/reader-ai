# @trace FR-PIPELINE-26, FR-PIPELINE-5, FR-PIPELINE-23, INV-PIPELINE-2, INV-PIPELINE-3
"""The fact-check route on the real job machinery with a fake find (SRV-PIPELINE FR-PIPELINE-26,
kl_route_revision). The lesson's pack is a legacy (r2) pack, so lesson span ids are `<sha>:<seq>` while card ids
are locators (choice 3). [db]"""

from __future__ import annotations

import dataclasses
import json
import uuid
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from .conftest import (
    CLAIMS,
    GRADED_CHECK,
    GRADED_PRETEST,
    TEACHES,
    Pg,
    config_text,
    fresh_pg,
    import_material,
    need,
    pipeline_env,
    scripts_for,
)

pytestmark = pytest.mark.anyio
PASS = [
    {"stage": "draft", "cost": 0.6},
    {"stage": "fact_check", "cost": 0.24},
    {"stage": "adversarial_review", "cost": 0.5},
    {"stage": "prerequisites", "cost": 0.43},  # SRV-PIPELINE graded_revision: after a passed stop
]
OTHER = "cd" * 32  # a second material: the route's cards from outside the lesson


def default_cards(fake: FakeFind, _i: int, _query: str) -> list[dict[str, Any]]:
    """The first a cited span (deduplicated by locator), then one route card, then an L2 card (not evidence)."""
    return [{"id": fake.locators[0], "layer": "L1", "text": "cited again"},
            {"id": fake.locators[4], "layer": "L1", "text": "Route card about consensus."},
            {"id": "x", "layer": "L2", "text": "not evidence"}]


class FakeFind:
    """Records each call; answers `cards(self, call index, query)`; installed as the per-phase factory."""

    def __init__(self, *, degraded: bool = False, judge_skip: str | None = "gate", error: str | None = None,
                 hook: Any = None, cards: Callable[..., list[dict[str, Any]]] = default_cards,
                 brain: str | None = None) -> None:
        self.degraded, self.judge_skip, self.error, self.hook = degraded, judge_skip, error, hook
        self.cards, self.brain = cards, brain
        self.calls: list[dict[str, Any]] = []
        self.phases = 0
        self.locators: dict[int, str] = {}

    def phase(self, _conn: Any, _prep: Any) -> Any:
        self.phases += 1
        return self

    async def __call__(self, conn: Any, caller: Any, query: str, *, budget: int, judge_ctx: Any, prep: Any) -> Any:
        self.calls.append({"query": query, "budget": budget, "judge_ctx": dict(judge_ctx), "caller": caller})
        if self.hook is not None:
            await self.hook()
        if self.error is not None:
            from reader.search.find import FindError

            raise FindError(self.error)
        return {"brain_version": self.brain or prep.brain_version, "cards": self.cards(self, len(self.calls) - 1,
                                                                                      query),
                "degraded": self.degraded, "judge_ran": False, "judge_skip": self.judge_skip}


async def _route_env(env: Any, fake: FakeFind | None) -> None:
    source = need("reader.pipeline.source")
    rows = await env.rows("SELECT seq, locator FROM material_spans WHERE owner_id = :o ORDER BY seq",
                          o=env.users["ivan"])
    locators = {int(r[0]): str(r[1]) for r in rows}
    env.spans.spans[:] = [source.Span(s.span_id, s.page, s.kind, s.text, s.quote_sha256,
                                      locators[int(s.span_id.split(":")[1])]) for s in env.spans.spans]
    env.runtime.pipeline = dataclasses.replace(env.runtime.pipeline, fact_source="route")
    if fake is not None:
        fake.locators = locators
        env.runtime.find = fake.phase


@pytest.fixture(autouse=True)
def _shipped_policy(monkeypatch: pytest.MonkeyPatch) -> None:
    """The policy file as shipped, with a fixed version (`current()` would need reader.yaml)."""
    from reader.search import policy as policy_mod

    fs = need("reader.pipeline.fact_source")
    monkeypatch.setattr(fs, "POLICY", [lambda: (policy_mod.policy(), "p" * 64)])


def _script(text: str, cost: float) -> Any:
    from agent.conftest import Script

    return Script(text=text, cost=cost)


def draft_with(texts: dict[int, str]) -> str:
    """A draft whose claim c<i> text is `texts[i]` (else `Claim i.`), each citing s((i % 3) + 1)."""
    claims = [{"id": f"c{i}", "text": texts.get(i, f"Claim {i}."), "citations": [{"span": f"s{(i % 3) + 1}"}]}
              for i in range(1, CLAIMS + 1)]
    return json.dumps({"teaches": list(TEACHES), "cells": [  # graded_revision: the fake drafter's graded lesson
        GRADED_PRETEST,
        {"id": "e1", "kind": "explain", "sectors": ["consensus"], "source": "## Consensus\n\nText.",
         "claims": claims},
        GRADED_CHECK,
        {"id": "notes", "kind": "notes", "source": "## Your notes\n"}]})


def fact_with(verdicts: dict[int, tuple[str, list[str]]]) -> str:
    """A fact report: c<i> → (verdict, aliases); unlisted claims supported on s1."""
    cred = {"supported": 2, "unsupported": 6, "contradicted": 5}
    out = []
    for i in range(1, CLAIMS + 1):
        verdict, spans = verdicts.get(i, ("supported", ["s1"]))
        out.append({"cell": "e1", "claim": f"c{i}", "verdict": verdict, "spans": spans,
                    "credibility": cred[verdict], "note": ""})
    return json.dumps({"verdicts": out})


async def _compile(env: Any, results: list[dict[str, Any]] | list[Any], *, raw: bool = False) -> uuid.UUID:
    env.cli.scripts[:] = list(results) if raw else scripts_for(results, "pass")  # type: ignore[arg-type]
    if not env.lesson:
        await env.import_plan()
    run = await env.compile("8.00")
    for _ in range(6):
        await env.work()
    return run


async def _step(env: Any, run: uuid.UUID, stage: str) -> Any:
    return await env.scalar("SELECT report FROM compile_steps WHERE run_id = :r AND stage = :s ORDER BY step DESC"
                            " LIMIT 1", r=run, s=stage)


def _cited_chars(env: Any) -> int:
    """The rendered length of the cited lesson spans s1..s3 (the claims cite them), no cards."""
    fs = need("reader.pipeline.fact_source")
    spans = env.spans.spans
    return len(fs.render([(f"s{k + 1}", spans[k]) for k in range(3)], []).text)


async def test_route_finds_render_and_record(pg: Pg, tmp_path: Path) -> None:
    async with pipeline_env(pg, tmp_path) as env:
        fake = FakeFind()
        await _route_env(env, fake)
        run = await _compile(env, PASS)
        assert [c["query"] for c in fake.calls] == [f"Claim {i}." for i in range(1, 7)]
        ctx = fake.calls[0]["judge_ctx"]
        assert ctx == {"line": "compile", "run_id": run, "run_cap_usd": Decimal("8.00"), "lesson_id": env.lesson,
                       "daily_budget_usd": None}
        caller = fake.calls[0]["caller"]
        assert caller.user_id == env.users["ivan"] and caller.provider is True and fake.phases == 1
        assert caller.roles == ("owner",)
        fs = need("reader.pipeline.fact_source")
        r0 = _cited_chars(env)  # exact per-find budgets: the one new card counts after the first find
        r1 = r0 + fs.card_cost(fs.Card(fake.locators[4], 0, "Route card about consensus."))
        assert [c["budget"] for c in fake.calls] == [fs.find_budget(r0, 6)] + [
            fs.find_budget(r1, n) for n in (5, 4, 3, 2, 1)]
        system = env.cli.systems[1][0]  # the fact_check call
        assert system.count("⟦source⟧ r1 p.62 L1 ⟦/source⟧") == 1 and "r2 p." not in system
        for k in (1, 2, 3):  # the cited lesson spans, as their lesson aliases
            assert f"⟦source⟧ s{k} p.61 text ⟦/source⟧" in system
        assert "⟦source⟧ s5 " not in system and "cited again" not in system and "not evidence" not in system
        report = await _step(env, run, "fact_check")
        route = report["route"]
        assert route["reusable"] is True and route["degraded"] is False and route["incomplete"] == []
        assert [f["cards"] for f in route["finds"]] == [1, 0, 0, 0, 0, 0]
        assert all(set(f) == {"cell", "claim", "cards", "degraded", "judge_ran", "judge_skip", "skipped",
                              "brain_version"} for f in route["finds"])
        assert all(v["verdict"] == "supported" for v in report["verdicts"])
        assert await env.scalar("SELECT finished_at IS NOT NULL FROM compile_runs WHERE id = :r", r=run)
        # code review round 1, blocker 2: the row keeps its job's args hash (SRV-OBS rebuilds the job key from
        # it); the route key lives on the report
        row_sha = await env.scalar("SELECT input_sha256 FROM compile_steps WHERE run_id = :r AND stage ="
                                   " 'fact_check'", r=run)
        assert await env.scalar("SELECT count(*) FROM job_keys WHERE kind = 'pipeline.stage' AND args->>'run_id'"
                                " = :r AND args->>'stage' = 'fact_check' AND args->>'input_sha256' = :h",
                                r=str(run), h=row_sha) == 1
        assert len(route["key"]) == 64 and route["key"] != row_sha


def context_cards(fake: FakeFind, _i: int, _query: str) -> list[dict[str, Any]]:
    """One route card with a context line (kl_route_revision amendment_1)."""
    return [{"id": fake.locators[4], "layer": "L1", "text": "Route card about consensus.",
             "context": "CTXLINE where the card sits."}]


async def test_route_card_context_is_rendered_and_counted(pg: Pg, tmp_path: Path) -> None:
    async with pipeline_env(pg, tmp_path) as env:
        fake = FakeFind(cards=context_cards)
        await _route_env(env, fake)
        run = await _compile(env, PASS)
        fs = need("reader.pipeline.fact_source")
        r0 = _cited_chars(env)
        card = fs.Card(fake.locators[4], 0, "Route card about consensus.", "CTXLINE where the card sits.")
        r1 = r0 + fs.card_cost(card)
        assert [c["budget"] for c in fake.calls] == [fs.find_budget(r0, 6)] + [
            fs.find_budget(r1, n) for n in (5, 4, 3, 2, 1)]
        system = env.cli.systems[1][0]
        assert "⟦source⟧ r1 p.62 L1 ⟦/source⟧\nCTXLINE where the card sits.\nRoute card about consensus." in system
        report = await _step(env, run, "fact_check")
        assert "CTXLINE" not in json.dumps(report)


async def test_fact_report_spans_are_rendered_lines_and_citations_unchanged(pg: Pg, tmp_path: Path) -> None:
    """INV-PIPELINE-3 in route mode: a fact report's spans are among the rendered s- and r-lines' span ids, and the
    fact_check step changes no citation of the stored revision."""
    async with pipeline_env(pg, tmp_path) as env:
        fake = FakeFind()
        await _route_env(env, fake)
        await env.import_plan()
        run = await _compile(env, [_script(draft_with({}), 0.6),
                                   _script(fact_with({1: ("supported", ["s1", "r1"])}), 0.24),
                                   *scripts_for([PASS[2]], "pass")], raw=True)
        report = await _step(env, run, "fact_check")
        rendered = {env.spans.spans[k].span_id for k in range(3)} | {fake.locators[4]}
        assert all(set(v["spans"]) <= rendered for v in report["verdicts"])
        assert report["verdicts"][0]["spans"] == [env.spans.spans[0].span_id, fake.locators[4]]
        shas = dict(await env.rows("SELECT stage, output_sha256 FROM compile_steps WHERE run_id = :r", r=run))

        def citations(nb: dict[str, Any]) -> list[Any]:
            return [c.get("metadata", {}).get("reader", {}).get("claims") and
                    [cl["citations"] for cl in c["metadata"]["reader"]["claims"]] for c in nb["cells"]]

        assert citations(await env.notebook(shas["draft"])) == citations(await env.notebook(shas["fact_check"]))


async def test_empty_text_and_query_cut(pg: Pg, tmp_path: Path) -> None:
    """An empty-text item gets no find and its unsupported verdict fails the check; the query is the NFC-trimmed
    text cut to 1,000 characters."""
    async with pipeline_env(pg, tmp_path) as env:
        fake = FakeFind()
        await _route_env(env, fake)
        await env.import_plan()
        run = await _compile(env, [_script(draft_with({1: "   ", 2: "x" * 1000, 3: " " + "y" * 1001}), 0.6),
                                   _script(fact_with({1: ("unsupported", [])}), 0.24)], raw=True)
        assert [c["query"] for c in fake.calls][:2] == ["x" * 1000, "y" * 1000]
        assert len(fake.calls) == 5
        fs = need("reader.pipeline.fact_source")  # the empty item is not counted in the divisor
        assert fake.calls[0]["budget"] == fs.find_budget(_cited_chars(env), 5)
        report = await _step(env, run, "fact_check")
        assert report["route"]["finds"][0]["skipped"] == "empty" and report["route"]["incomplete"] == []
        assert report["verdicts"][0]["verdict"] == "unsupported" and report["next"] == "revise"


async def test_reuse_without_finds_and_degraded_reruns(pg_container: tuple[Pg, Any], tmp_path: Path) -> None:
    async with pipeline_env(fresh_pg(pg_container), tmp_path) as env:
        fake = FakeFind()
        await _route_env(env, fake)
        await _compile(env, PASS)
        second = await _compile(env, [])
        assert len(fake.calls) == 6  # INV-PIPELINE-2: a reused (gate-skipped) route fact_check makes no find
        reused = await env.scalar("SELECT reused_from IS NOT NULL FROM compile_steps WHERE run_id = :r"
                                  " AND stage = 'fact_check'", r=second)
        assert reused


@pytest.mark.parametrize("judge_skip", ["timeout", None], ids=["judge-skip", "embed-failed"])
async def test_degraded_find_reruns_and_a_later_clean_row_is_reused(pg_container: tuple[Pg, Any], tmp_path: Path,
                                                                    judge_skip: str | None) -> None:
    async with pipeline_env(fresh_pg(pg_container), tmp_path) as env:
        fake = FakeFind(degraded=True, judge_skip=judge_skip)
        await _route_env(env, fake)
        first = await _compile(env, PASS)
        assert await env.scalar("SELECT budget_refused FROM compile_runs WHERE id = :r", r=first) is None
        await _compile(env, [{"stage": "fact_check", "cost": 0.24}])
        assert len(fake.calls) == 12  # a degraded find is never the source of a reuse
        report = await env.scalar("SELECT report FROM compile_steps WHERE stage = 'fact_check' ORDER BY id LIMIT 1")
        assert report["route"]["reusable"] is False and report["route"]["degraded"] is True
        fake.degraded, fake.judge_skip = False, "gate"
        clean = await _compile(env, [{"stage": "fact_check", "cost": 0.24}])
        assert len(fake.calls) == 18
        last = await _compile(env, [])
        assert len(fake.calls) == 18  # the clean row under the same key is reused past the degraded ones
        reused_from = await env.scalar("SELECT reused_from FROM compile_steps WHERE run_id = :r AND stage ="
                                       " 'fact_check'", r=last)
        assert reused_from == await env.scalar("SELECT id FROM compile_steps WHERE run_id = :r AND stage ="
                                               " 'fact_check'", r=clean)


async def test_section_mode_never_reuses_a_route_row(pg: Pg, tmp_path: Path) -> None:
    """Code review round 2, blocker 1: after a route compile, switching back to section reruns fact_check."""
    async with pipeline_env(pg, tmp_path) as env:
        fake = FakeFind()
        await _route_env(env, fake)
        await _compile(env, PASS)
        env.runtime.pipeline = dataclasses.replace(env.runtime.pipeline, fact_source="section")
        second = await _compile(env, [{"stage": "fact_check", "cost": 0.24}])
        row = (await env.rows("SELECT reused_from, report FROM compile_steps WHERE run_id = :r AND stage ="
                              " 'fact_check'", r=second))[0]
        assert row[0] is None and "route" not in row[1]


async def test_brain_mismatch_mid_phase_is_not_reusable(pg: Pg, tmp_path: Path) -> None:
    async with pipeline_env(pg, tmp_path) as env:
        fake = FakeFind(brain="f" * 64)
        await _route_env(env, fake)
        run = await _compile(env, PASS)
        assert (await _step(env, run, "fact_check"))["route"]["reusable"] is False


async def test_section_mode_makes_no_find(pg: Pg, tmp_path: Path) -> None:
    async with pipeline_env(pg, tmp_path) as env:
        fake = FakeFind()
        env.runtime.find = fake.phase
        run = await _compile(env, PASS)
        second = await _compile(env, [])
        assert fake.calls == [] and fake.phases == 0
        assert "route" not in await _step(env, run, "fact_check")
        assert await env.scalar("SELECT reused_from IS NOT NULL FROM compile_steps WHERE run_id = :r"
                                " AND stage = 'fact_check'", r=second)  # a row without a route record reuses


async def test_deadline_makes_unsupported_source_too_large(pg: Pg, tmp_path: Path,
                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    fs = need("reader.pipeline.fact_source")
    ticks = iter([0.0] + [1000.0] * 50)
    monkeypatch.setattr(fs, "CLOCK", [lambda: next(ticks)])
    async with pipeline_env(pg, tmp_path) as env:
        fake = FakeFind()
        await _route_env(env, fake)
        run = await _compile(env, [PASS[0], {"stage": "fact_check", "cost": 0.24, "unsupported": 6},
                                   PASS[2], PASS[3]])
        assert fake.calls == []  # past the deadline before the first find
        report = await _step(env, run, "fact_check")
        assert {f["skipped"] for f in report["route"]["finds"]} == {"deadline"}
        assert report["route"]["reusable"] is False and len(report["route"]["incomplete"]) == 6
        assert {v["verdict"] for v in report["verdicts"]} == {"source_too_large"}
        assert report["next"] == "adversarial_review"  # source_too_large does not fail the check
        problems = (await _step(env, run, "findings"))["problems"]
        assert sum(1 for p in problems if p["text"].startswith("source_too_large:") and p["blocking"]) == 6


def _guard_cards(other: list[str]) -> Callable[..., list[dict[str, Any]]]:
    """Items 1-5 two small cards each; item 6 one top card larger than the bound: it cannot fit, so the guard
    stops there and every item loses a card."""

    def cards(_fake: FakeFind, i: int, _query: str) -> list[dict[str, Any]]:
        if i == 5:
            return [{"id": other[10], "layer": "L1", "text": "z" * 300000}]
        return [{"id": other[2 * i], "layer": "L1", "text": f"top {i}"},
                {"id": other[2 * i + 1], "layer": "L1", "text": f"next {i}"}]

    return cards


@pytest.mark.parametrize("branch", ["guard", "deadline", "budget"])
async def test_incomplete_rule_on_each_branch(pg: Pg, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                              branch: str) -> None:
    """On each branch an incomplete item's model-written unsupported becomes source_too_large; supported and
    contradicted stand; a supported verdict citing an unrendered alias is forced and stays unsupported."""
    fs = need("reader.pipeline.fact_source")
    source = need("reader.pipeline.source")
    async with pipeline_env(pg, tmp_path) as env:
        fake = FakeFind()
        await _route_env(env, fake)
        if branch == "guard":
            spans = [source.Span(f"{OTHER}:{i}", 1 + i, "text", f"Other {i}.") for i in range(12)]
            await import_material(env.engine, env.users["ivan"], spans, sha=OTHER)
            rows = await env.rows("SELECT locator FROM material_spans WHERE locator LIKE :p ORDER BY seq",
                                  p=f"spn:{OTHER}:%")
            fake.cards = _guard_cards([str(r[0]) for r in rows])
        elif branch == "deadline":
            ticks = iter([0.0] + [1000.0] * 50)
            monkeypatch.setattr(fs, "CLOCK", [lambda: next(ticks)])
        else:  # items 1-3 below budget_min (250, 300, 375 tokens), item 4 asked with 500
            monkeypatch.setattr(fs, "SOURCE_MAX_CHARS", _cited_chars(env) + 3000)
        await env.import_plan()
        verdicts = {1: ("unsupported", []), 2: ("supported", ["s1"]), 3: ("contradicted", ["s2"]),
                    4: ("supported", ["r77"])} if branch != "budget" else {
                    1: ("unsupported", []), 2: ("supported", ["s1"]), 3: ("contradicted", ["s2"])}
        run = await _compile(env, [_script(draft_with({}), 0.6), _script(fact_with(verdicts), 0.24)], raw=True)
        report = await _step(env, run, "fact_check")
        route = report["route"]
        incomplete = {(c, k) for c, k in route["incomplete"]}
        assert {("e1", "c1"), ("e1", "c2"), ("e1", "c3")} <= incomplete
        got = [v["verdict"] for v in report["verdicts"]]
        assert got[:3] == ["source_too_large", "supported", "contradicted"]
        if branch == "budget":
            assert [f["skipped"] for f in route["finds"]] == ["budget"] * 3 + [None] * 3
            assert fake.calls[0]["budget"] == 500
        else:
            assert got[3] == "unsupported"  # forced (unrendered alias): stays, the one rule does not apply
        if branch == "guard":
            assert len(incomplete) == 6 and route["rendered_chars"] <= fs.SOURCE_MAX_CHARS
            assert [f["skipped"] for f in route["finds"]] == [None] * 6


async def test_find_error_is_incomplete_not_reusable_and_reruns(pg_container: tuple[Pg, Any],
                                                                tmp_path: Path) -> None:
    async with pipeline_env(fresh_pg(pg_container), tmp_path) as env:
        fake = FakeFind(error="query_invalid")
        await _route_env(env, fake)
        await env.import_plan()
        run = await _compile(env, [_script(draft_with({}), 0.6), _script(fact_with({1: ("unsupported", [])}), 0.24),
                                   *scripts_for([PASS[2]], "pass")], raw=True)
        report = await _step(env, run, "fact_check")
        assert {f["skipped"] for f in report["route"]["finds"]} == {"error"}
        assert report["route"]["reusable"] is False
        assert report["verdicts"][0]["verdict"] == "source_too_large"
        await _compile(env, [{"stage": "fact_check", "cost": 0.24}])
        assert len(fake.calls) == 12  # a recompile reruns the step


async def test_policy_error_at_step_start_is_transient(pg: Pg, tmp_path: Path,
                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    from reader.search.policy import PolicyError

    fs = need("reader.pipeline.fact_source")

    def broken() -> Any:
        raise PolicyError("config_unavailable", "test")

    async with pipeline_env(pg, tmp_path) as env:
        fake = FakeFind()
        await _route_env(env, fake)
        monkeypatch.setattr(fs, "POLICY", [broken])
        run = await _compile(env, PASS)
        stages = [r[0] for r in await env.rows("SELECT stage FROM compile_steps WHERE run_id = :r", r=run)]
        assert "fact_check" not in stages and fake.calls == [] and fake.phases == 0
        assert len(env.cli.requests) == 1  # the draft only
        row = (await env.rows("SELECT attempts, error_code FROM job_keys WHERE kind = 'pipeline.stage'"
                              " AND args->>'stage' = 'fact_check'"))[0]
        assert row[0] >= 1 and row[1] == "InputNotReady"  # a transient error, retried


async def test_budget_refused_during_the_finds_makes_no_model_call(pg: Pg, tmp_path: Path) -> None:
    async with pipeline_env(pg, tmp_path) as env:
        from sqlalchemy import text

        async def refuse() -> None:
            async with env.engine.begin() as conn:
                await conn.execute(text("UPDATE compile_runs SET budget_refused = 'task_budget_exhausted'"))

        fake = FakeFind(hook=refuse)
        await _route_env(env, fake)
        run = await _compile(env, PASS)
        stages = [r[0] for r in await env.rows("SELECT stage FROM compile_steps WHERE run_id = :r ORDER BY step",
                                               r=run)]
        assert "fact_check" not in stages and stages[-1] == "findings"
        assert len(env.cli.requests) == 1  # the draft only


async def test_cancel_during_the_finds_makes_no_model_call(pg: Pg, tmp_path: Path) -> None:
    async with pipeline_env(pg, tmp_path) as env:
        from sqlalchemy import text

        async def cancel() -> None:
            async with env.engine.begin() as conn:
                await conn.execute(text("UPDATE compile_runs SET cancelled_at = now()"))

        fake = FakeFind(hook=cancel)
        await _route_env(env, fake)
        run = await _compile(env, PASS)
        stages = [r[0] for r in await env.rows("SELECT stage FROM compile_steps WHERE run_id = :r", r=run)]
        assert "fact_check" not in stages and len(env.cli.requests) == 1


async def test_revise_payload_maps_a_cited_route_card_to_its_lesson_alias(pg: Pg, tmp_path: Path) -> None:
    """Legacy pack: the route card r1 is the lesson span seq 4 (alias s5) by locator; a failing verdict citing it
    reaches revise as s5."""
    async with pipeline_env(pg, tmp_path) as env:
        fake = FakeFind()
        await _route_env(env, fake)
        await env.import_plan()
        await _compile(env, [_script(draft_with({}), 0.6),
                             _script(fact_with({1: ("contradicted", ["r1"])}), 0.24),
                             _script(draft_with({}), 0.6)], raw=True)
        revise = json.loads(env.cli.requests[2].prompt)
        assert revise["failed_check"] == "fact_check"
        assert revise["fact_report"][0]["spans"] == ["s5"]


async def test_two_route_steps_through_the_production_find_port(pg_container: tuple[Pg, Any], tmp_path: Path,
                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    """Code review round 1, blocker 1: each find phase builds its own StoreCorpus on its own connection; nothing
    phase-bound stays on the process-wide Runtime (the embed service is down: degraded finds, so the second
    compile reruns its finds)."""
    from reader.search import corpus as corpus_mod
    from reader.search import store
    from reader.search.errors import EmbedUnavailable

    async def down(_query: str) -> list[float]:
        raise EmbedUnavailable()

    made: list[Any] = []

    class Spy(corpus_mod.StoreCorpus):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            made.append(self)

    from reader.search import find as find_mod

    seen: list[tuple[str, str | None]] = []
    real = find_mod.find

    async def spy(caller: Any, channel: str, query: str, **kw: Any) -> Any:
        seen.append((channel, kw.get("question_type")))
        return await real(caller, channel, query, **kw)

    monkeypatch.setattr(find_mod, "find", spy)
    monkeypatch.setattr(store, "embed_query", down)
    monkeypatch.setattr(corpus_mod, "StoreCorpus", Spy)
    async with pipeline_env(fresh_pg(pg_container), tmp_path) as env:
        await _route_env(env, None)
        first = await _compile(env, PASS)
        second = await _compile(env, [{"stage": "fact_check", "cost": 0.24}])
        assert env.runtime.find is None and len(made) == 2 and made[0].conn is not made[1].conn
        assert seen == [("pipeline", "fact_check")] * 12
        for run in (first, second):
            route = (await _step(env, run, "fact_check"))["route"]
            assert [f["skipped"] for f in route["finds"]] == [None] * 6 and route["degraded"] is True


async def test_loop_plan_sizes_the_route_fact_check(pg: Pg, tmp_path: Path) -> None:
    async with pipeline_env(pg, tmp_path) as env:
        planned: list[Any] = []

        async def fits(owner: Any, run_id: Any, cap: Any, calls: Any) -> str | None:
            planned.extend(calls)
            return "run"

        fake = FakeFind()
        await _route_env(env, fake)
        env.runtime.provider.loop_fits_limit = fits
        run = await _compile(env, [PASS[0], {"stage": "fact_check", "cost": 0.24, "unsupported": 1}])
        # no judge.find slot configured; graded_revision: the prerequisites call (task draft) after the review
        assert [p.task for p in planned] == ["draft", "fact_check", "review", "draft"]
        assert next(p for p in planned if p.task == "fact_check").prompt_chars >= 300000
        report = await _step(env, run, "fact_check")
        assert report["planned_judge_usd"] == "0"


async def test_loop_plan_with_the_judge_slot(pg: Pg, tmp_path: Path) -> None:
    from reader.agent.judges import FIND, JUDGE_SLOTS
    from reader.config import load_config
    from reader.search import policy as policy_mod

    async with pipeline_env(pg, tmp_path) as env:
        planned: list[Any] = []

        async def fits(owner: Any, run_id: Any, cap: Any, calls: Any) -> str | None:
            planned.extend(calls)
            return "run"

        path = tmp_path / "judge.yaml"
        path.write_text(config_text().replace("\nbudgets:", "\n  judge.find: { model: haiku }\nbudgets:"),
                        encoding="utf-8")
        env.runtime.config = load_config(path)
        fake = FakeFind()
        await _route_env(env, fake)
        env.runtime.provider.loop_fits_limit = fits
        run = await _compile(env, [PASS[0], {"stage": "fact_check", "cost": 0.24, "unsupported": 1}])
        judge = [p for p in planned if p.task == FIND]
        slot = JUDGE_SLOTS[FIND]
        chars = int(policy_mod.policy().data["judge"]["input_cap_tokens"]) * 2
        assert len(judge) == CLAIMS
        assert all((p.prompt_chars, p.max_output_tokens, p.floor_usd, p.custom_system)
                   == (chars, slot.max_output_tokens, slot.floor_usd, True) for p in judge)
        report = await _step(env, run, "fact_check")
        steps = need("reader.pipeline.steps")
        assert Decimal(report["planned_judge_usd"]) == steps._planned_usd(env.runtime, judge) > 0


async def test_reusable_fact_check_plans_no_judge_find(pg_container: tuple[Pg, Any], tmp_path: Path) -> None:
    """A loop whose revised notebook's fact_check would be reused plans neither it nor its judge.find calls."""
    steps = need("reader.pipeline.steps")
    async with pipeline_env(fresh_pg(pg_container), tmp_path) as env:
        fake = FakeFind()
        await _route_env(env, fake)
        run = await _compile(env, PASS)
        rows = await env.rows("SELECT report ->> 'model_sha256' FROM compile_steps WHERE run_id = :r AND stage ="
                              " 'fact_check'", r=run)
        runs = need("reader.pipeline.runs")
        async with env.engine.connect() as conn:
            row = await runs.load_run(conn, run)
            lesson = await runs.load_lesson(conn, env.runtime, row.owner_id, row.lesson_id)
            assert await steps._reusable_check(conn, env.runtime, row, lesson, "fact_check", rows[0][0])
            # loop_plan itself (round 2, blocker 3): with the revise reused and its fact_check reusable, neither
            # fact_check nor any judge.find is planned, even with the judge slot configured
            from reader.config import load_config

            path = tmp_path / "judge.yaml"
            path.write_text(config_text().replace("\nbudgets:", "\n  judge.find: { model: haiku }\nbudgets:"),
                            encoding="utf-8")
            env.runtime.config = load_config(path)
            done = await runs.load_steps(conn, run)
            current = await env.notebook(next(s.output_sha256 for s in done if s.stage == "draft"))
            fake_revise = dataclasses.replace(done[0], stage="revise")
            real_reusable, real_check = steps._reusable, steps._reusable_check

            async def reusable(conn: Any, run: Any, stage: str, sha: str, **kw: Any) -> Any:
                return fake_revise if stage == "revise" else await real_reusable(conn, run, stage, sha, **kw)

            async def check(conn: Any, rt: Any, run: Any, lesson: Any, stage: str, model_sha: str) -> bool:
                return stage == "fact_check"

            steps._reusable, steps._reusable_check = reusable, check
            try:
                planned = await steps.loop_plan(conn, env.runtime, row, lesson, done, current)
            finally:
                steps._reusable, steps._reusable_check = real_reusable, real_check
            assert [p.task for p in planned] == ["review", "draft"]  # graded_revision: prerequisites follows
            fs = need("reader.pipeline.fact_source")
            fs.POLICY[:] = [lambda: (_ for _ in ()).throw(need("reader.search.policy").PolicyError("x", "y"))]
            # after the paid call a policy failure plans the check instead of failing the step
            assert not await steps._reusable_check(conn, env.runtime, row, lesson, "fact_check", rows[0][0])
