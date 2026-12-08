"""SRV-OBS INV-OBS-2 (goal_canary_revision): goal text in a compile stage's prompt (a `draft` StageCall, the stand-in
until SRV-PIPELINE reads the goal) reaches the model and no span or log record (ADR-0046 D6). [db]

@trace INV-OBS-2
"""

from __future__ import annotations

import dataclasses
import json
import logging
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from obs.conftest import finished, obs_setup

from .conftest import CONFIG, FakeCli, FakeProxyClient, Pg, Script, need, world, write_config

pytestmark = pytest.mark.anyio
GOAL_SYSTEM = "GOALCANARY-system-3d1e"
GOAL_PROMPT = "GOALCANARY-prompt-9a77"


async def test_goal_text_in_a_stage_prompt_reaches_the_model_and_no_span_or_log(
    pg: Pg, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    from reader.config import load_config

    caplog.set_level(logging.DEBUG)
    w = await world(pg, tmp_path)
    (tmp_path / "cfg").mkdir(exist_ok=True)
    text = CONFIG.replace("observability: { enabled: false }", "observability: { enabled: true }")
    w = dataclasses.replace(w, config=load_config(write_config(tmp_path / "cfg", text)))
    provider_mod = need("reader.agent.provider")
    call = provider_mod.StageCall(
        owner_id=w.users["ivan"], handle="ivan", run_id=uuid.uuid4(), lesson_id=None, stage="draft", task="draft",
        attempt=0, system=f"You draft. Mission: {GOAL_SYSTEM}",
        prompt=json.dumps({"mission": {"outcome": GOAL_PROMPT}}), max_output_tokens=16000,
        floor_usd=Decimal("0.25"), run_cap_usd=Decimal("8.00"),
    )
    cli = FakeCli([Script(text=f"draft echoing {GOAL_PROMPT}", cost=0.05)])
    home = tmp_path / "homes"
    home.mkdir()
    with obs_setup("worker") as (handle, memory):
        await provider_mod.AgentProvider(w.engine, w.config, FakeProxyClient(cli), cli=cli, home_root=home).run(call)
        spans = finished(handle, memory)
    # The walk reached the model: the CLI got the canary in the system prompt and in the prompt.
    assert cli.systems[0] is not None and GOAL_SYSTEM in cli.systems[0][0]
    assert GOAL_PROMPT in cli.requests[0].prompt
    assert [s.name for s in spans].count("agent.call") == 1
    assert not [r for r in caplog.records if "obs dropped" in r.getMessage()]
    texts: list[str] = [s.name for s in spans]
    texts += [json.dumps(dict(s.attributes or {}), default=str) for s in spans]
    texts += [json.dumps(dict(e.attributes or {}), default=str) for s in spans for e in s.events]
    for r in caplog.records:
        texts.append(r.getMessage())
        if r.exc_info:
            texts.append(logging.Formatter().formatException(r.exc_info))
    leaks: list[Any] = [t for t in texts if "GOALCANARY" in t]
    assert leaks == []
