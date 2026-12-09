"""SRV-EVENTS [db]: the dev routes of the stage-2 live check (FR-EVENTS-45) and the `dev.sleep` job kind
(FR-EVENTS-46).

Interpretation: the integrated catalog (`reader.jobs.catalog.load_kinds()`) is the Jobs catalog of every test
here; the worker runs with `reader.jobs.worker.run(..., lane="main")` as in the lanes tests. The rp_id
refusal is tested with an instance URL other than localhost (the api_client fixture's `url`).

@trace FR-EVENTS-45 FR-EVENTS-46
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import anyio
import pytest

from .conftest import Pg, api_client, jobs_env, migrated_engine, require_events, rows, target

pytestmark = pytest.mark.anyio
ENQUEUE_TIMEOUT_S = 20


def _catalog() -> list[Any]:
    from reader.jobs.catalog import load_kinds

    return list(load_kinds().values())


async def _run_main(env: Any, until: Any, timeout_s: float = 60) -> None:
    from reader.jobs.worker import run

    stop = asyncio.Event()
    task = asyncio.create_task(run(env.engine, target(env.pg), stop, env.jobs.catalog, hooks=(), lane="main"))
    try:
        with anyio.fail_after(timeout_s):
            while not await until():  # noqa: ASYNC110 (polls database state)
                await asyncio.sleep(0.1)
    finally:
        stop.set()
        with anyio.fail_after(20):
            await task


async def test_dev_routes_answer_404_for_a_learner_and_for_a_non_localhost_instance(
    pg: Pg, tmp_path: Path
) -> None:
    require_events()
    async with api_client(pg, tmp_path, handle="anna") as learner:
        response = await learner.post("/api/dev/ping", json={})
        assert response.status_code == 404
        assert response.json()["error"] == "not_found"
    remote_url = "https://reader.example.test"
    async with api_client(pg, tmp_path / "remote", handle="ivan", url=remote_url) as remote:
        response = await remote.post("/api/dev/ping", json={})
        assert response.status_code == 404
        assert response.json()["error"] == "not_found"


async def test_ping_answers_201_and_the_event_is_stored_for_the_caller(pg: Pg, tmp_path: Path) -> None:
    require_events()
    async with api_client(pg, tmp_path) as client:
        response = await client.post("/api/dev/ping", json={"nonce": "abc-123"})
        assert response.status_code == 201
        body = response.json()
        assert body["nonce"] == "abc-123"
        assert set(body) == {"id", "pos", "nonce"}
        engine_rows = await _event_rows(pg, "dev.ping")
    assert [row[0] for row in engine_rows] == ["abc-123"]


async def _event_rows(pg: Pg, kind: str) -> list[Any]:
    async with migrated_engine(pg) as engine:
        return await rows(engine, "SELECT payload->>'nonce' FROM events WHERE kind = :k", k=kind)


async def test_ping_without_a_nonce_draws_a_random_sixteen_hex_one_and_a_bad_body_is_400(
    pg: Pg, tmp_path: Path
) -> None:
    require_events()
    async with api_client(pg, tmp_path) as client:
        drawn = await client.post("/api/dev/ping", json={})
        assert drawn.status_code == 201
        assert len(drawn.json()["nonce"]) == 16
        bad = await client.post("/api/dev/ping", json={"nonce": "bad nonce!"})
        assert bad.status_code == 400
        assert bad.json()["error"] == "body_invalid"
        extra = await client.post("/api/dev/ping", json={"nonce": "ok", "other": 1})
        assert extra.status_code == 400


async def test_sleep_answers_202_and_enqueues_dev_sleep(pg: Pg, tmp_path: Path) -> None:
    require_events()
    async with jobs_env(pg, kinds=_catalog()) as env:
        async with api_client(pg, tmp_path, jobs=env.jobs) as client:
            response = await client.post("/api/dev/sleep", json={"seconds": 1, "nonce": "s-1"})
            assert response.status_code == 202
            assert set(response.json()) == {"result", "key"}
            bad = await client.post("/api/dev/sleep", json={"seconds": 0, "nonce": "s-1"})
            assert bad.status_code == 400
        queued = await env.rows(
            "SELECT task_name, queue_name FROM procrastinate_jobs WHERE task_name = 'dev.sleep'"
        )
        assert queued == [("dev.sleep", "dev")]


async def test_a_worker_run_writes_the_one_dev_slept_and_the_status_route_reports_it(
    pg: Pg, tmp_path: Path
) -> None:
    require_events()
    async with (
        jobs_env(pg, kinds=_catalog()) as env,
        api_client(pg, tmp_path, jobs=env.jobs) as client,
    ):
        await client.post("/api/dev/sleep", json={"seconds": 1, "nonce": "run-1"})
        await _run_main(env, lambda: _slept(env, "run-1"))
        status = await client.get("/api/dev/sleep/run-1")
    assert status.status_code == 200
    assert status.json() == {"status": "succeeded", "slept": 1}


async def _slept(env: Any, nonce: str) -> bool:
    count = await env.scalar(
        "SELECT count(*) FROM events WHERE kind = 'dev.slept' AND payload->>'nonce' = :n", n=nonce
    )
    return bool(count)


async def test_a_run_killed_mid_sleep_is_re_enqueued_and_writes_one_dev_slept(
    pg: Pg, tmp_path: Path
) -> None:
    require_events()
    async with (
        jobs_env(pg, kinds=_catalog()) as env,
        api_client(pg, tmp_path, jobs=env.jobs) as client,
    ):
        await client.post("/api/dev/sleep", json={"seconds": 2, "nonce": "kill-1"})
        stalled = await env.stall_next()
        assert stalled is not None
        await env.jobs.sweep(stalled_after_s=0)
        await _run_main(env, lambda: _slept(env, "kill-1"))
        status = await client.get("/api/dev/sleep/kill-1")
    assert status.json()["slept"] == 1
    assert status.json()["status"] == "succeeded"


async def test_the_status_route_refuses_a_bad_nonce(pg: Pg, tmp_path: Path) -> None:
    require_events()
    async with api_client(pg, tmp_path) as client:
        response = await client.get("/api/dev/sleep/not%20valid")
    assert response.status_code == 400
    assert response.json()["error"] == "body_invalid"


def test_dev_sleep_kind_declares_its_queue_bounds_and_arguments() -> None:
    require_events()
    from reader.jobs.catalog import load_kinds

    kind = load_kinds()["dev.sleep"]
    assert kind.queue == "dev"
    assert kind.max_attempts == 3
    assert kind.timeout_s == 180
    assert kind.key == ("owner_id", "nonce")
