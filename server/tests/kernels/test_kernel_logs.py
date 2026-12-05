# @trace FR-KERNEL-15
"""SRV-KERNEL [unit]: the kernel action log lines (FR-KERNEL-15) against FakeUpstream with a fake clock: session
created, one `kernel_execute` per execute_reply with a closed-set status and its duration (Run all: one per cell),
interrupt and reset, each once per action and with no cell code, output or reply text in any record."""

from __future__ import annotations

import logging

import pytest

from .conftest import FakeClock, FakeUpstream, connect, execute, kernel_msg, make_service, settle, tick_sleep

pytestmark = pytest.mark.anyio
CODE, OUTPUT, STATUS = "CANARY-CODE-41", "CANARY-OUT-42", "CANARY-STATUS-43"


def _lines(caplog: pytest.LogCaptureFixture, prefix: str) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == "reader.kernels" and r.getMessage().startswith(prefix)]


async def test_kernel_actions_log_one_line_each(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    clock = FakeClock()
    up = FakeUpstream()
    svc = make_service(up, clock, tick_sleep)
    _, session = await svc.create("ivan", "L02")
    assert _lines(caplog, "kernel_session_created") == [f"kernel_session_created handle=ivan session={session.id}"]
    run = await connect(svc, up, session)

    # One cell, then "Run all" over three cells: one in flight, the others queued; one line per reply.
    for msg_id in ("a", "b", "c", "d"):
        run.browser.send(execute(msg_id, code=f"print('{CODE}')"))
    await settle()
    replies = (("a", "ok", 0.25), ("b", "error", 1.5), ("c", "aborted", 0.0), ("d", STATUS, 0.5))  # exact binary fractions
    for msg_id, status, seconds in replies:
        clock.advance(seconds)
        run.upstream.push(kernel_msg("iopub", "stream", msg_id, {"name": "stdout", "text": OUTPUT}))
        run.upstream.push(kernel_msg("shell", "execute_reply", msg_id, {"status": status, "evalue": OUTPUT}))
        await settle()
    assert _lines(caplog, "kernel_execute") == [
        f"kernel_execute session={session.id} status=ok ms=250",
        f"kernel_execute session={session.id} status=error ms=1500",
        f"kernel_execute session={session.id} status=aborted ms=0",
        f"kernel_execute session={session.id} status=other ms=500",
    ]

    await svc.interrupt("ivan", session.id)
    assert _lines(caplog, "kernel_interrupt") == [f"kernel_interrupt handle=ivan session={session.id}"]

    before = len(_lines(caplog, "kernel_reset handle="))
    await svc.reset("ivan")
    await settle()
    assert len(_lines(caplog, "kernel_reset handle=")) == before + 1
    assert _lines(caplog, "kernel_reset handle=")[-1] == "kernel_reset handle=ivan"

    for record in caplog.records:
        if record.name == "reader.kernels":
            assert record.levelno == logging.INFO or record.getMessage().startswith("kernel_reset_failed")
        text = record.getMessage() + repr(record.args)
        for canary in (CODE, OUTPUT, STATUS):
            assert canary not in text
