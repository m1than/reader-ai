"""SRV-OBS [unit] FR-OBS-2 (paired with SRV-CONFIG FR-CONFIG-31, V.goal-agent-line): the `tasks` catalog holds
reader.yaml's task names plus the defaulted ones, so the goal intake's `agent.call` keeps `reader.task` when the
file has no `tasks.intake`.

@trace FR-OBS-2
"""

from __future__ import annotations

from .conftest import config, require


def test_a_defaulted_task_is_in_the_catalog() -> None:
    setup = require("reader.obs.setup")
    cats = setup.default_catalogs(config(tasks=("tutor",)))
    assert cats.tasks == frozenset({"tutor", "intake"})
    assert setup.default_catalogs(config(tasks=("intake",))).tasks == frozenset({"intake"})


def test_the_intake_agent_call_keeps_its_task() -> None:
    setup = require("reader.obs.setup")
    allow = require("reader.obs.attributes").AllowList(setup.default_catalogs(config(tasks=("tutor",))))
    kept = allow.clean("agent.call", {"reader.task": "intake", "gen_ai.request.model": "claude-sonnet-5-5"})
    assert kept == {"reader.task": "intake", "gen_ai.request.model": "claude-sonnet-5-5"}
    assert allow.valid("reader.task", "no-such-task") is False
