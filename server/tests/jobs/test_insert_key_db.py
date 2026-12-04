"""SRV-EVENTS FR-EVENTS-35: a `job_keys` row inserted on the caller's transaction, deferred by the sweep. [db]

@trace FR-EVENTS-35
"""

from __future__ import annotations

from typing import Any

import anyio
import pytest
from sqlalchemy import text

from .conftest import HANDLER_RUNS, KIND, Pg, jobs_env, require_jobs

pytestmark = pytest.mark.anyio
EFFECT = "INSERT INTO t_effects (key, job_id) VALUES ('caller', 0)"
MY_ADVISORY_LOCKS = "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND pid = pg_backend_pid()"


async def _updated_at(env: Any, name: str) -> Any:
    return await env.scalar("SELECT updated_at FROM job_keys WHERE key = :k", k=env.key(name))


async def _jobs(env: Any, name: str) -> int:
    return len(await env.job_statuses(name))


async def test_insert_commits_with_the_caller(pg: Pg) -> None:
    async with jobs_env(pg) as env:
        async with env.engine.begin() as conn:
            await conn.execute(text(EFFECT))
            key = await env.jobs.insert_key(conn, KIND, {"name": "c"})
            assert key == env.key("c")
            assert await env.key_row("c") is None  # another connection sees nothing before the commit
            assert (await conn.execute(text(MY_ADVISORY_LOCKS))).scalar() == 0  # the key lock was free
        row = await env.rows("SELECT args, attempts, outcome FROM job_keys WHERE key = :k", k=key)
        args = {"name": "c", "mode": "ok", "sleep_s": 0.0, "message": ""}
        assert [tuple(r) for r in row] == [(args, 0, None)]
        assert await _jobs(env, "c") == 0
        assert await env.scalar("SELECT count(*) FROM t_effects WHERE key = 'caller'") == 1


async def test_rollback_removes_the_row_and_the_callers_write(pg: Pg) -> None:
    async with jobs_env(pg) as env:
        async def caller() -> None:
            async with env.engine.begin() as conn:
                await conn.execute(text(EFFECT))
                await env.jobs.insert_key(conn, KIND, {"name": "r"})
                raise RuntimeError("caller fails")

        with pytest.raises(RuntimeError, match="caller fails"):
            await caller()
        assert await env.key_row("r") is None
        assert await env.scalar("SELECT count(*) FROM t_effects WHERE key = 'caller'") == 0


async def test_the_sweep_defers_it_after_60_s_and_it_runs_once(pg: Pg) -> None:
    async with jobs_env(pg) as env:
        async with env.engine.begin() as conn:
            await env.jobs.insert_key(conn, KIND, {"name": "ik-s"})
        early = await env.jobs.sweep()
        assert env.key("ik-s") not in early.reenqueued
        assert await _jobs(env, "ik-s") == 0
        await env.age_keys()
        late = await env.jobs.sweep()
        assert late.reenqueued == [env.key("ik-s")]
        assert await env.job_statuses("ik-s") == ["todo"]
        assert (await env.key_row("ik-s")).attempts == 0
        again = await env.jobs.sweep(reconcile_age_s=0)
        assert env.key("ik-s") not in again.reenqueued
        assert await env.job_statuses("ik-s") == ["todo"]
        await env.work()
        assert env.runs("ik-s") == 1
        assert tuple(await env.key_row("ik-s")) == (0, "succeeded", None)


async def test_a_repeated_insert_changes_nothing(pg: Pg) -> None:
    async with jobs_env(pg) as env:
        async with env.engine.begin() as conn:
            await env.jobs.insert_key(conn, KIND, {"name": "ik-d"})
        first = await _updated_at(env, "ik-d")
        async with env.engine.begin() as conn:  # same key, another non-key arg
            again = await env.jobs.insert_key(conn, KIND, {"name": "ik-d", "mode": "transient"})
            assert again == env.key("ik-d")
        assert await _updated_at(env, "ik-d") == first
        stored = await env.scalar("SELECT args->>'mode' FROM job_keys WHERE key = :k", k=env.key("ik-d"))
        assert stored == "ok"
        await env.age_keys()
        await env.jobs.sweep()
        await env.work()
        decided = tuple(await env.key_row("ik-d"))
        assert decided == (0, "succeeded", None)
        finished = await _updated_at(env, "ik-d")
        async with env.engine.begin() as conn:
            await env.jobs.insert_key(conn, KIND, {"name": "ik-d"})
        assert await _updated_at(env, "ik-d") == finished
        assert tuple(await env.key_row("ik-d")) == decided
        await env.age_keys()
        report = await env.jobs.sweep()
        assert env.key("ik-d") not in report.reenqueued
        assert await env.job_statuses("ik-d") == ["succeeded"]
        assert env.runs("ik-d") == 1


async def test_never_takes_or_waits_for_the_key_lock(pg: Pg) -> None:
    jobs = require_jobs()
    async with jobs_env(pg) as env:
        async with env.engine.connect() as holder:
            lock = {"k": jobs.lock_id(env.key("held"))}
            await holder.execute(text("SELECT pg_advisory_xact_lock(:k)"), lock)
            with anyio.fail_after(2):
                async with env.engine.begin() as conn:
                    await env.jobs.insert_key(conn, KIND, {"name": "held"})
                    assert (await conn.execute(text(MY_ADVISORY_LOCKS))).scalar() == 0
            await holder.rollback()
        assert (await env.key_row("held")).attempts == 0


@pytest.mark.parametrize("commit", [True, False])
async def test_a_concurrent_enqueue_waits_for_the_caller(pg: Pg, commit: bool) -> None:
    async with jobs_env(pg) as env:
        result: list[Any] = []
        conn = await env.engine.connect()
        try:
            await conn.begin()
            await env.jobs.insert_key(conn, KIND, {"name": "race"})
            async with anyio.create_task_group() as tg:

                async def enqueue() -> None:
                    result.append(await env.jobs.enqueue(KIND, {"name": "race"}))

                tg.start_soon(enqueue)
                await anyio.sleep(0.5)
                assert result == []  # still waiting on the caller's uncommitted row
                if commit:
                    await conn.commit()
                else:
                    await conn.rollback()
        finally:
            await conn.close()
        assert [r.kind for r in result] == ["queued"]
        assert await env.scalar("SELECT count(*) FROM job_keys WHERE key = :k", k=env.key("race")) == 1
        assert await env.job_statuses("race") == ["todo"]
        await env.age_keys()
        report = await env.jobs.sweep()
        assert env.key("race") not in report.reenqueued
        assert await env.job_statuses("race") == ["todo"]


async def test_the_row_carries_the_statement_time(pg: Pg) -> None:
    async with jobs_env(pg) as env:
        async with env.engine.begin() as conn:
            started = (await conn.execute(text("SELECT now()"))).scalar()
            await conn.execute(text("SELECT pg_sleep(0.2)"))
            await env.jobs.insert_key(conn, KIND, {"name": "t"})
        stamps = await env.rows("SELECT created_at, updated_at FROM job_keys WHERE key = :k", k=env.key("t"))
        created, updated = stamps[0]
        assert created == updated
        assert (updated - started).total_seconds() >= 0.2


@pytest.mark.parametrize(
    ("kind", "args", "code"),
    [
        ("test.missing", {"name": "u"}, "unknown_kind"),
        (KIND, {"name": "u", "extra": 1}, "args_invalid"),
        (KIND, {"name": "CANARY-insert-key-secret"}, "secret_in_payload"),
    ],
)
async def test_refusals_write_nothing_and_keep_the_transaction(
    pg: Pg, kind: str, args: dict[str, Any], code: str
) -> None:
    jobs = require_jobs()
    async with jobs_env(pg, secret_values=("CANARY-insert-key-secret",)) as env:
        async with env.engine.begin() as conn:
            with pytest.raises(jobs.JobError) as refused:
                await env.jobs.insert_key(conn, kind, args)
            assert refused.value.code == code
            assert (await conn.execute(text("SELECT 1"))).scalar() == 1
            await conn.execute(text(EFFECT))
        assert await env.scalar("SELECT count(*) FROM job_keys") == 0
        assert await env.scalar("SELECT count(*) FROM t_effects WHERE key = 'caller'") == 1
        assert HANDLER_RUNS.count(env.key("u")) == 0
