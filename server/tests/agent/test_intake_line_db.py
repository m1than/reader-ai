# @trace FR-AGENT-6, FR-AGENT-19, FR-AGENT-12, FR-AGENT-23
"""[db, fake CLI] goal_line_amendment (ADR-0046 Rework row 4): SRV-GOAL's intake call through the Provider port.

The StageCall is built as SRV-GOAL FR-GOAL-7 builds it (reader.goal.params and the goal prompt), so a drift in the
caller's shape shows here. No model is called: the CLI is the fake of conftest.
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from .conftest import CONFIG, FakeCli, FakeProxyClient, Pg, Script, need, rows, world

pytestmark = pytest.mark.anyio
D = Decimal
THINKING_KEYS = {"MAX_THINKING_TOKENS", "CLAUDE_CODE_MODEL_CAPABILITIES", "CLAUDE_CODE_DISABLE_THINKING",
                 "CLAUDE_CODE_EXTRA_BODY"}
PROMPT = '{"slot": "outcome", "answers": []}'


def _intake(w: Any, run: uuid.UUID | None = None, **kw: Any) -> Any:
    """FR-GOAL-7's StageCall: no lesson, task and stage `intake`, thinking off without the opt-in, the caps."""
    provider = need("reader.agent.provider")
    params = need("reader.goal.params")
    prompt = need("reader.goal.prompt")
    base: dict[str, Any] = {
        "owner_id": w.users["ivan"], "handle": "ivan", "run_id": run or uuid.uuid4(), "lesson_id": None,
        "stage": params.STAGE, "task": params.TASK, "attempt": 1, "system": prompt.system_text(),
        "prompt": PROMPT, "max_output_tokens": params.MAX_OUTPUT_TOKENS, "floor_usd": D(0),
        "run_cap_usd": params.INTAKE_CAP_USD, "daily_budget_usd": params.INTAKE_DAILY_USD, "thinking_off": True,
        "abort_on_retry": True, "deadline_s": 10.0, "api_thinking_off": False,
    }
    base.update(kw)
    return provider.StageCall(**base)


def _provider(w: Any, scripts: list[Script], tmp: Path) -> tuple[Any, FakeCli]:
    provider = need("reader.agent.provider")
    cli = FakeCli(scripts)
    return provider.AgentProvider(w.engine, w.config, FakeProxyClient(cli), cli=cli, home_root=tmp), cli


def _reserve(model: str) -> Decimal:
    ledger = need("reader.agent.ledger")
    params = need("reader.goal.params")
    prompt = need("reader.goal.prompt")
    chars = len(prompt.system_text()) + len(PROMPT)
    usd: Decimal = ledger.reserve_for(model, chars, params.MAX_OUTPUT_TOKENS, D(0), custom_system=True)
    return usd


async def test_the_intake_call_is_accepted_with_the_default_model(pg: Pg, tmp_path: Path) -> None:
    w = await world(pg, tmp_path)  # CONFIG has no tasks.intake
    assert "intake" not in w.config.tasks
    p, cli = _provider(w, [Script(text='{"probe": "Why?"}')], tmp_path)
    result = await p.run(_intake(w))
    assert result.text == '{"probe": "Why?"}'
    assert result.model == "claude-sonnet-5-5"
    got = await rows(w.engine, "SELECT kind, task, stage, line, lesson_id, model FROM agent_spend ORDER BY id")
    assert [tuple(r) for r in got] == [
        ("reserve", "intake", "intake", "tutor", None, "claude-sonnet-5-5"),
        ("settle", "intake", "intake", "tutor", None, "claude-sonnet-5-5"),
    ]
    env = cli.requests[0].env
    # FR-AGENT-13 (a3): no opt-in, so MAX_THINKING_TOKENS=0 alone (thinking budgeted, SRV-GOAL FR-GOAL-7).
    assert {k: env[k] for k in THINKING_KEYS & set(env) if env[k] != ""} == {"MAX_THINKING_TOKENS": "0"}
    assert env["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] == "1500"


async def test_a_file_binding_wins_over_the_default(pg: Pg, tmp_path: Path) -> None:
    w = await world(pg, tmp_path, CONFIG.replace("budgets:", "  intake: { model: opus }\nbudgets:", 1))
    p, _ = _provider(w, [Script(text='{"done": true}')], tmp_path)
    result = await p.run(_intake(w))
    assert result.model == "claude-opus-5-5"
    got = await rows(w.engine, "SELECT DISTINCT model, line FROM agent_spend")
    assert [tuple(r) for r in got] == [("claude-opus-5-5", "tutor")]


async def test_the_intake_has_its_own_daily_scope(pg: Pg, tmp_path: Path) -> None:
    """FR-AGENT-12: the intake's rows are on line tutor but its daily key is `intake`; tutor spend does not count
    in it, and intake spend does not count in the tutor's day."""
    errors = need("reader.agent.errors")
    ledger = need("reader.agent.ledger")
    w = await world(pg, tmp_path, CONFIG.replace("budgets:", "  tutor: { model: sonnet }\nbudgets:", 1))
    owner = w.users["ivan"]
    p, cli = _provider(w, [Script(cost=0.05), Script(cost=0.05), Script(cost=0.05), Script()], tmp_path)
    r = _reserve("claude-sonnet-5-5")
    await p.run(_intake(w, task="tutor", stage="tutor", daily_budget_usd=D("3.00")))  # the tutor day: 0.05
    await p.run(_intake(w, daily_budget_usd=r + D("0.01")))  # the intake day is empty: r fits
    assert await ledger.spent(w.engine, owner_id=owner, task="tutor", day=True) == D("0.05")
    assert await ledger.spent(w.engine, owner_id=owner, task="intake", day=True) == D("0.05")
    # The tutor's own pre-check: 0.05 + r ≤ 0.05 + r passes only if the intake's 0.05 is not in the tutor day.
    await p.run(_intake(w, task="tutor", stage="tutor", daily_budget_usd=D("0.05") + r))
    with pytest.raises(errors.BudgetRefused) as refused:  # 0.05 + r > r + 0.01
        await p.run(_intake(w, daily_budget_usd=r + D("0.01")))
    assert refused.value.code == "daily_budget_exhausted"
    assert len(cli.requests) == 3


async def test_the_intake_run_cap_refuses_before_the_cli(pg: Pg, tmp_path: Path) -> None:
    """The per-intake cap is the run cap over the intake's calls (SRV-GOAL FR-GOAL-7): 0.07 + 0.07 + r > 0.15."""
    errors = need("reader.agent.errors")
    w = await world(pg, tmp_path)
    run = uuid.uuid4()
    r = _reserve("claude-sonnet-5-5")
    assert D("0.01") < r <= D("0.08")  # so the first two calls fit the cap and the third does not
    p, cli = _provider(w, [Script(cost=0.07), Script(cost=0.07), Script()], tmp_path)
    await p.run(_intake(w, run))
    await p.run(_intake(w, run))
    with pytest.raises(errors.BudgetRefused) as refused:
        await p.run(_intake(w, run))
    assert refused.value.code == "budget_exhausted"
    assert len(cli.requests) == 2


async def test_loop_fits_resolves_the_default_model(pg: Pg, tmp_path: Path) -> None:
    provider = need("reader.agent.provider")
    w = await world(pg, tmp_path)
    p, _ = _provider(w, [], tmp_path)
    r = _reserve("claude-sonnet-5-5")
    chars = len(need("reader.goal.prompt").system_text()) + len(PROMPT)
    planned = [provider.PlannedCall("intake", chars, 1500, D(0), custom_system=True)]
    owner, run = w.users["ivan"], uuid.uuid4()
    assert await p.loop_fits(owner, run, r, planned) is True
    assert await p.loop_fits(owner, run, r - D("0.000001"), planned) is False


async def test_a_task_without_file_entry_or_default_is_still_unknown_model(pg: Pg, tmp_path: Path) -> None:
    errors = need("reader.agent.errors")
    w = await world(pg, tmp_path)  # no tasks.tutor in CONFIG, and tutor has no default
    p, cli = _provider(w, [Script()], tmp_path)
    with pytest.raises(errors.AgentError) as refused:
        await p.run(_intake(w, task="tutor", stage="tutor"))
    assert refused.value.code == "unknown_model"
    assert cli.requests == []
    assert await rows(w.engine, "SELECT id FROM agent_spend") == []
