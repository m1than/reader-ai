"""SRV-OBS INV-OBS-2 (goal_canary_revision): goal text in the tutor's prompt and answer reaches no span, log record
or job args, on the answered path, an output_invalid reply and a provider error (ADR-0046 D6).

@trace INV-OBS-2 FR-TUTOR-23
"""

from __future__ import annotations

import json
import logging
import uuid
from pathlib import Path
from typing import Any

import pytest

from obs.conftest import finished, obs_setup, require

from .conftest import FakeProvider, Pg, Reply, answer_json, deps, execute, need, question_row, world
from .test_tutor_goal_db import ask, course_of, framing

pytestmark = pytest.mark.anyio
STATEMENT = "GOALCANARY-statement-41af"
WHERE = "GOALCANARY-where-7c02"
HOW = "GOALCANARY-how-b913"
CLOSING = "GOALCANARY-closing-55d1 where would you use it?"
BLOCK = "GOALCANARY-block-0e6a"
CANARIES = (STATEMENT, WHERE, HOW, CLOSING, BLOCK, "GOALCANARY")


class Captured:
    def __init__(self) -> None:
        self.enqueued: list[tuple[str, dict[str, Any], int]] = []

    async def enqueue(self, kind: str, args: Any, schedule_in: int = 0) -> Any:
        self.enqueued.append((kind, dict(args), schedule_in))
        return None


async def _goal(w: Any) -> None:
    import datetime as dt

    await execute(
        w.engine,
        "INSERT INTO learner_goals (owner_id, course_id, version, state, source, statement, consent_tutor,"
        " use_contexts, approved_at) VALUES (:o, :c, 1, 'approved', 'intake', :s, true, CAST(:u AS jsonb), :a)",
        o=w.users["ivan"], c=await course_of(w), s=STATEMENT, u=json.dumps([{"where": WHERE, "how": HOW}]),
        a=dt.datetime.now(dt.UTC),
    )


async def _walk(w: Any, qid: uuid.UUID, provider: Any, attempts: int, monkeypatch: pytest.MonkeyPatch) -> tuple[
        list[Any], list[Any]]:
    import reader.jobs
    from reader.jobs.model import JobContext

    captured = Captured()
    monkeypatch.setattr(reader.jobs, "running", lambda: captured)
    kind = need("reader.tutor.jobs").make_kind(deps(w, provider))
    args = kind.args.model_validate({"question_id": str(qid)})
    with obs_setup("worker") as (handle, memory):
        tracer = require("reader.obs").tracer()
        with tracer.start_as_current_span("job tutor.answer", attributes={"reader.job.kind": "tutor.answer"}):
            async with w.engine.connect() as conn, conn.begin():
                try:
                    await kind.handler(args, conn, JobContext(job_id=7, key="k", attempts=attempts))
                except Exception:  # noqa: BLE001 — a transient error re-raised for SRV-EVENTS; its text is checked
                    logging.getLogger("reader.tutor").exception("handler raised")
        return finished(handle, memory), captured.enqueued


def _texts(spans: list[Any], records: list[logging.LogRecord], enqueued: list[Any]) -> list[str]:
    out = [s.name for s in spans]
    out += [json.dumps(dict(s.attributes or {}), default=str) for s in spans]
    out += [json.dumps(dict(e.attributes or {}), default=str) for s in spans for e in s.events]
    for r in records:
        out.append(r.getMessage())
        if r.exc_info:
            out.append(logging.Formatter().formatException(r.exc_info))
    out.append(json.dumps(enqueued, default=str))
    return out


@pytest.mark.parametrize("path", ["answered", "output_invalid", "provider_error"])
async def test_goal_canaries_reach_no_span_log_or_args(
    path: str, pg: Pg, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    framing(monkeypatch, "all")
    w = await world(pg, tmp_path)
    await _goal(w)
    qid = await ask(w)
    if path == "answered":
        out = json.loads(answer_json([{"text": BLOCK, "spans": ["s1"], "quote": "Miners vary the nonce until the hash"}]))
        out["closing_question"] = CLOSING
        reply = Reply(json.dumps(out))
    elif path == "output_invalid":
        reply = Reply(f'{{"blocks": "{BLOCK}", "closing_question": "{CLOSING}"}}')
    else:
        reply = Reply(code="provider_unavailable")
    provider = FakeProvider([reply])
    spans, enqueued = await _walk(w, qid, provider, attempts=1, monkeypatch=monkeypatch)
    (call,) = provider.calls
    assert STATEMENT in call.prompt and WHERE in call.prompt  # the walk reached the prompt
    if path == "answered":
        assert (await question_row(w, qid))[1]["closing_question"] == CLOSING  # and the store
    assert spans, "the tracer exported spans"
    assert not [r for r in caplog.records if "obs dropped" in r.getMessage()]
    leaks = [t for t in _texts(spans, caplog.records, enqueued) if any(c in t for c in CANARIES)]
    assert leaks == []
