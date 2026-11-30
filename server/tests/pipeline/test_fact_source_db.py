# @trace FR-PIPELINE-26, FR-PIPELINE-5, FR-PIPELINE-23, INV-PIPELINE-2, INV-PIPELINE-3
"""The fact-check route on the real job machinery with a fake find (SRV-PIPELINE FR-PIPELINE-26,
kl_route_revision). The lesson's pack is a legacy (r2) pack, so lesson span ids are `<sha>:<seq>` while card ids
are locators (choice 3). [db]"""

from __future__ import annotations

import dataclasses
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from .conftest import Pg, fresh_pg, need, pipeline_env, scripts_for

pytestmark = pytest.mark.anyio
PASS = [
    {"stage": "draft", "cost": 0.6},
    {"stage": "fact_check", "cost": 0.24},
    {"stage": "adversarial_review", "cost": 0.5},
]


class FakeFind:
    """Records each call; answers one L1 card per call from `cards` (span seqs), the first a cited span."""

    def __init__(self, env: Any, *, degraded: bool = False, error: str | None = None, hook: Any = None) -> None:
        self.env, self.degraded, self.error, self.hook = env, degraded, error, hook
        self.calls: list[dict[str, Any]] = []
        self.locators: dict[int, str] = {}

    async def __call__(self, conn: Any, caller: Any, query: str, *, budget: int, judge_ctx: Any, prep: Any) -> Any:
        self.calls.append({"query": query, "budget": budget, "judge_ctx": dict(judge_ctx), "caller": caller})
        if self.hook is not None:
            await self.hook()
        if self.error is not None:
            from reader.search.find import FindError

            raise FindError(self.error)
        cards = [{"id": self.locators[0], "layer": "L1", "text": "cited again"},
                 {"id": self.locators[4], "layer": "L1", "text": "Route card about consensus."},
                 {"id": "x", "layer": "L2", "text": "not evidence"}]
        return {"brain_version": prep.brain_version, "cards": cards, "degraded": self.degraded,
                "judge_ran": False, "judge_skip": "gate"}


async def _route_env(env: Any, fake: FakeFind) -> None:
    source = need("reader.pipeline.source")
    rows = await env.rows("SELECT seq, locator FROM material_spans WHERE owner_id = :o ORDER BY seq",
                          o=env.users["ivan"])
    fake.locators = {int(r[0]): str(r[1]) for r in rows}
    env.spans.spans[:] = [source.Span(s.span_id, s.page, s.kind, s.text, s.quote_sha256,
                                      fake.locators[int(s.span_id.split(":")[1])]) for s in env.spans.spans]
    env.runtime.pipeline = dataclasses.replace(env.runtime.pipeline, fact_source="route")
    env.runtime.find = fake


@pytest.fixture(autouse=True)
def _shipped_policy(monkeypatch: pytest.MonkeyPatch) -> None:
    """The policy file as shipped, with a fixed version (`current()` would need reader.yaml)."""
    from reader.search import policy as policy_mod

    fs = need("reader.pipeline.fact_source")
    monkeypatch.setattr(fs, "POLICY", [lambda: (policy_mod.policy(), "p" * 64)])


async def _compile(env: Any, results: list[dict[str, Any]]) -> uuid.UUID:
    env.cli.scripts[:] = scripts_for(results, "pass")
    if not env.lesson:
        await env.import_plan()
    run = await env.compile("8.00")
    for _ in range(6):
        await env.work()
    return run


async def _step(env: Any, run: uuid.UUID, stage: str) -> Any:
    return await env.scalar("SELECT report FROM compile_steps WHERE run_id = :r AND stage = :s ORDER BY step DESC"
                            " LIMIT 1", r=run, s=stage)


async def test_route_finds_render_and_record(pg: Pg, tmp_path: Path) -> None:
    async with pipeline_env(pg, tmp_path) as env:
        fake = FakeFind(env)
        await _route_env(env, fake)
        run = await _compile(env, PASS)
        assert [c["query"] for c in fake.calls] == [f"Claim {i}." for i in range(1, 7)]
        ctx = fake.calls[0]["judge_ctx"]
        assert ctx == {"line": "compile", "run_id": run, "run_cap_usd": Decimal("8.00"), "lesson_id": env.lesson,
                       "daily_budget_usd": None}
        assert fake.calls[0]["caller"].user_id == env.users["ivan"]
        fs = need("reader.pipeline.fact_source")
        assert fake.calls[0]["budget"] <= fs.find_budget(0, 6)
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


async def test_reuse_without_finds_and_degraded_reruns(pg_container: tuple[Pg, Any], tmp_path: Path) -> None:
    async with pipeline_env(fresh_pg(pg_container), tmp_path) as env:
        fake = FakeFind(env)
        await _route_env(env, fake)
        await _compile(env, PASS)
        second = await _compile(env, [])
        assert len(fake.calls) == 6  # INV-PIPELINE-2: a reused route fact_check makes no find
        reused = await env.scalar("SELECT reused_from IS NOT NULL FROM compile_steps WHERE run_id = :r"
                                  " AND stage = 'fact_check'", r=second)
        assert reused
    (tmp_path / "b").mkdir()
    async with pipeline_env(fresh_pg(pg_container), tmp_path / "b") as env:
        fake = FakeFind(env, degraded=True)
        await _route_env(env, fake)
        await _compile(env, PASS)
        await _compile(env, [{"stage": "fact_check", "cost": 0.24}])
        assert len(fake.calls) == 12  # a degraded find is never the source of a reuse
        report = await env.scalar("SELECT report FROM compile_steps WHERE stage = 'fact_check' ORDER BY id LIMIT 1")
        assert report["route"]["reusable"] is False and report["route"]["degraded"] is True


async def test_section_mode_makes_no_find(pg: Pg, tmp_path: Path) -> None:
    async with pipeline_env(pg, tmp_path) as env:
        fake = FakeFind(env)
        env.runtime.find = fake
        run = await _compile(env, PASS)
        assert fake.calls == []
        assert "route" not in await _step(env, run, "fact_check")


async def test_deadline_makes_unsupported_source_too_large(pg: Pg, tmp_path: Path,
                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    fs = need("reader.pipeline.fact_source")
    ticks = iter([0.0] + [1000.0] * 50)
    monkeypatch.setattr(fs, "CLOCK", [lambda: next(ticks)])
    async with pipeline_env(pg, tmp_path) as env:
        fake = FakeFind(env)
        await _route_env(env, fake)
        run = await _compile(env, [PASS[0], {"stage": "fact_check", "cost": 0.24, "unsupported": 6},
                                   PASS[2]])
        assert fake.calls == []  # past the deadline before the first find
        report = await _step(env, run, "fact_check")
        assert {f["skipped"] for f in report["route"]["finds"]} == {"deadline"}
        assert report["route"]["reusable"] is False and len(report["route"]["incomplete"]) == 6
        assert {v["verdict"] for v in report["verdicts"]} == {"source_too_large"}
        assert report["next"] == "adversarial_review"  # source_too_large does not fail the check
        problems = (await _step(env, run, "findings"))["problems"]
        assert sum(1 for p in problems if p["text"].startswith("source_too_large:") and p["blocking"]) == 6


async def test_find_error_is_incomplete_and_not_reusable(pg: Pg, tmp_path: Path) -> None:
    async with pipeline_env(pg, tmp_path) as env:
        fake = FakeFind(env, error="query_invalid")
        await _route_env(env, fake)
        run = await _compile(env, PASS)
        report = await _step(env, run, "fact_check")
        assert {f["skipped"] for f in report["route"]["finds"]} == {"error"}
        assert report["route"]["reusable"] is False


async def test_budget_refused_during_the_finds_makes_no_model_call(pg: Pg, tmp_path: Path) -> None:
    async with pipeline_env(pg, tmp_path) as env:
        from sqlalchemy import text

        async def refuse() -> None:
            async with env.engine.begin() as conn:
                await conn.execute(text("UPDATE compile_runs SET budget_refused = 'task_budget_exhausted'"))

        fake = FakeFind(env, hook=refuse)
        await _route_env(env, fake)
        run = await _compile(env, PASS)
        stages = [r[0] for r in await env.rows("SELECT stage FROM compile_steps WHERE run_id = :r ORDER BY step",
                                               r=run)]
        assert "fact_check" not in stages and stages[-1] == "findings"
        assert len(env.cli.requests) == 1  # the draft only


async def test_loop_plan_sizes_the_route_fact_check(pg: Pg, tmp_path: Path) -> None:
    async with pipeline_env(pg, tmp_path) as env:
        planned: list[Any] = []

        async def fits(owner: Any, run_id: Any, cap: Any, calls: Any) -> str | None:
            planned.extend(calls)
            return "run"

        fake = FakeFind(env)
        await _route_env(env, fake)
        env.runtime.provider.loop_fits_limit = fits
        run = await _compile(env, [PASS[0], {"stage": "fact_check", "cost": 0.24, "unsupported": 1}])
        assert [p.task for p in planned] == ["draft", "fact_check", "review"]  # no judge.find slot configured
        assert next(p for p in planned if p.task == "fact_check").prompt_chars >= 300000
        report = await _step(env, run, "fact_check")
        assert report["planned_judge_usd"] == "0"
