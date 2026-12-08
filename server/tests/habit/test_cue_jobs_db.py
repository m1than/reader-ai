"""SRV-HABIT cue jobs: `habit.cues` lists due cues and `habit.send_cue` sends each one (FR-HABIT-11, INV-HABIT-2).

Runs through SRV-EVENTS' job harness (`jobs.conftest.jobs_env`) over the habit schema, so each test body
starts its own worker. In the Red phase these fail on the `need()` calls (the job kinds do not exist yet).
"""

# @trace FR-HABIT-5
# @trace FR-HABIT-6
# @trace FR-HABIT-10
# @trace FR-HABIT-11
# @trace INV-HABIT-2

import dataclasses
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy.exc import OperationalError

from jobs.conftest import effect_kind  # SRV-EVENTS' job harness (Env.work, Env.jobs.enqueue) via serving_jobs
from notify.conftest import link_chat

from .conftest import ZONE, client, need, scalar, serving_jobs


async def _save_intention(world: Any, cue_time: str) -> None:
    async with client(world, "anna") as c:
        saved = await c.post("/api/habit/intention", json={"course_id": str(world.courses["anna"]),
                                                            "cue_time": cue_time, "place": "Desk"})
        assert saved.status_code == 200, saved.text


async def _cue_time_before_now(world: Any, minutes: int) -> tuple[Any, str]:
    now = await scalar(world, "SELECT now()")
    return now, (now.astimezone(ZONE) - timedelta(minutes=minutes)).strftime("%H:%M")


def _kinds(notifier: Any) -> list[Any]:
    """The declared shape with the periodic entry removed: these tests enqueue each tick themselves, so the
    harness' own tick (a second slot, the same candidates) does not add to the counts. The entry is tested in
    test_jobs_unit.py and test_the_declared_kinds_have_priority_retention_and_the_habit_queue."""
    cues, send = need("reader.habit.jobs").make_kinds(notifier=notifier)
    return [dataclasses.replace(cues, periodic=None), send]


def _kind(name: str) -> Any:
    for kind in need("reader.habit.jobs").JOB_KINDS:
        if kind.name == name:
            return kind
    pytest.fail(f"{name} is not a declared habit job kind (SRV-HABIT FR-HABIT-11)")


class _Recording:
    def __init__(self, fail_first: int = 0, error: type[BaseException] = OperationalError) -> None:
        self.calls: list[Any] = []
        self._fail_first = fail_first
        self._error = error

    async def notify(self, conn: Any, user_id: Any, cue: Any) -> None:
        self.calls.append(cue)
        if len(self.calls) <= self._fail_first:
            if self._error is OperationalError:
                raise OperationalError("INSERT", {}, Exception("connection lost"))
            raise self._error("notifier refused")


@asynccontextmanager
async def _env(habit_world: Any, pg: Any, notifier: Any) -> AsyncIterator[Any]:
    async with serving_jobs(pg, _kinds(notifier)) as env:
        yield env


async def _send_keys(env: Any, slot: int) -> int:
    """The `habit.send_cue` keys of one tick's slot. The harness' own periodic tick also runs, under its own
    slot: duplicates across slots are the habit_cues primary key's job, not the job key's (FR-HABIT-11)."""
    return int(await env.scalar(
        "SELECT count(*) FROM job_keys WHERE kind = 'habit.send_cue' AND (args->>'slot')::int = :s", s=slot))


@pytest.mark.anyio
async def test_tick_enqueues_one_send_per_due_candidate(habit_world: Any, pg: Any) -> None:
    _, cue_time = await _cue_time_before_now(habit_world, 1)
    await _save_intention(habit_world, cue_time)
    async with _env(habit_world, pg, _Recording()) as env:
        await env.jobs.enqueue("habit.cues", {"slot": 1})
        await env.work()
        assert await _send_keys(env, 1) == 1
        assert await env.scalar("SELECT count(*) FROM habit_cues") == 1


@pytest.mark.anyio
async def test_second_run_of_the_same_slot_enqueues_nothing_new(habit_world: Any, pg: Any) -> None:
    _, cue_time = await _cue_time_before_now(habit_world, 1)
    await _save_intention(habit_world, cue_time)
    async with _env(habit_world, pg, _Recording()) as env:
        await env.jobs.enqueue("habit.cues", {"slot": 2})
        await env.work()
        again = await env.jobs.enqueue("habit.cues", {"slot": 2})
        assert again.kind in {"already_queued", "already_done"}
        assert await _send_keys(env, 2) == 1


@pytest.mark.anyio
async def test_a_later_tick_reenqueues_a_due_cue_whose_send_failed(habit_world: Any, pg: Any) -> None:
    _, cue_time = await _cue_time_before_now(habit_world, 1)
    await _save_intention(habit_world, cue_time)
    async with _env(habit_world, pg, _Recording(fail_first=99, error=RuntimeError)) as env:
        await env.jobs.enqueue("habit.cues", {"slot": 10})
        await env.work()
        await env.jobs.enqueue("habit.cues", {"slot": 11})
        await env.work()
        assert await _send_keys(env, 10) == 1
        assert await _send_keys(env, 11) == 1  # a new key: the first failure ended its own slot's key dead
        assert await env.scalar("SELECT count(*) FROM habit_cues") == 0


@pytest.mark.anyio
async def test_moved_cue_time_makes_the_queued_send_a_noop(habit_world: Any, pg: Any) -> None:
    now, cue_time = await _cue_time_before_now(habit_world, 1)
    await _save_intention(habit_world, cue_time)
    owner, course = habit_world.users["anna"], habit_world.courses["anna"]
    recording = _Recording()
    async with _env(habit_world, pg, recording) as env:
        # The send for the old cue time is queued; the learner then moves the cue time away before it runs.
        await env.jobs.enqueue("habit.send_cue", {"owner_id": str(owner), "course_id": str(course),
                                                  "day": now.astimezone(ZONE).date().isoformat(), "slot": 20})
        await env.execute("UPDATE habit_intentions SET cue_time = :t WHERE owner_id = :o",
                          t=(now.astimezone(ZONE) + timedelta(hours=12)).time().replace(second=0, microsecond=0),
                          o=owner)
        await env.work()
        assert recording.calls == []
        assert await env.scalar("SELECT count(*) FROM habit_cues") == 0


@pytest.mark.anyio
async def test_a_send_outside_the_cue_window_is_a_noop(habit_world: Any, pg: Any) -> None:
    _, cue_time = await _cue_time_before_now(habit_world, 3 * 60)  # three hours ago: past the 120-minute window
    await _save_intention(habit_world, cue_time)
    recording = _Recording()
    async with _env(habit_world, pg, recording) as env:
        await env.jobs.enqueue("habit.cues", {"slot": 30})
        await env.work()
        assert recording.calls == []
        assert await env.scalar("SELECT count(*) FROM habit_cues") == 0


@pytest.mark.anyio
async def test_transient_errors_are_retried_within_the_run(habit_world: Any, pg: Any) -> None:
    _, cue_time = await _cue_time_before_now(habit_world, 1)
    await _save_intention(habit_world, cue_time)
    recording = _Recording(fail_first=2)  # two OperationalErrors, then the third attempt sends
    async with _env(habit_world, pg, recording) as env:
        await env.jobs.enqueue("habit.cues", {"slot": 40})
        await env.work()
        assert len(recording.calls) == 3
        assert await env.scalar("SELECT count(*) FROM habit_cues") == 1


@pytest.mark.anyio
async def test_a_permanent_error_is_not_retried_within_the_run(habit_world: Any, pg: Any) -> None:
    need_events = need("reader.events.registry")
    _, cue_time = await _cue_time_before_now(habit_world, 1)
    await _save_intention(habit_world, cue_time)
    recording = _Recording(fail_first=99, error=need_events.EventError)
    async with _env(habit_world, pg, recording) as env:
        await env.jobs.enqueue("habit.cues", {"slot": 50})
        await env.work()
        assert len(recording.calls) == 1


@pytest.mark.anyio
async def test_a_notifier_that_always_fails_ends_the_slot_dead_and_the_window_drops_it(habit_world: Any,
                                                                                         pg: Any) -> None:
    _, cue_time = await _cue_time_before_now(habit_world, 1)
    await _save_intention(habit_world, cue_time)
    async with _env(habit_world, pg, _Recording(fail_first=99)) as env:
        await env.jobs.enqueue("habit.cues", {"slot": 60})
        await env.work()
        assert await env.scalar("SELECT count(*) FROM job_keys WHERE kind = 'habit.send_cue' "
                                "AND outcome = 'dead'") == 1
        assert await env.scalar("SELECT count(*) FROM habit_cues") == 0


@pytest.mark.anyio
async def test_a_tick_whose_slot_is_old_still_enqueues_the_cues_due_now(habit_world: Any, pg: Any) -> None:
    _, cue_time = await _cue_time_before_now(habit_world, 1)
    await _save_intention(habit_world, cue_time)
    async with _env(habit_world, pg, _Recording()) as env:
        await env.jobs.enqueue("habit.cues", {"slot": 1_000})  # a slot ten or more minutes behind the clock
        await env.work()
        assert await _send_keys(env, 1_000) == 1


@pytest.mark.anyio
async def test_the_declared_kinds_have_priority_retention_and_the_habit_queue(habit_world: Any) -> None:
    cues = _kind("habit.cues")
    send = _kind("habit.send_cue")
    for kind in (cues, send):
        assert kind.priority == 100
        assert kind.key_retention_s == 86_400
        assert kind.queue == "habit"
    assert cues.periodic is not None and cues.periodic[0] == "*/5 * * * *"  # every 5 minutes (FR-HABIT-11 (a))
    assert send.periodic is None


@pytest.mark.anyio
async def test_the_production_send_cue_commits_event_delivery_and_cue_row(habit_world: Any, pg: Any) -> None:
    owner = habit_world.users["anna"]
    _, cue_time = await _cue_time_before_now(habit_world, 1)
    await _save_intention(habit_world, cue_time)
    await link_chat(habit_world.engine, owner)
    async with serving_jobs(pg, list(need("reader.habit.jobs").JOB_KINDS)) as env:
        await env.jobs.enqueue("habit.cues", {"slot": 70})
        await env.work()
        assert await env.scalar("SELECT count(*) FROM habit_cues") == 1
        assert await env.scalar("SELECT count(*) FROM events WHERE kind = 'habit.daily_cue'") == 1
        assert await env.scalar("SELECT count(*) FROM notify_deliveries") == 1


@pytest.mark.anyio
async def test_habit_jobs_run_before_older_priority_zero_jobs(habit_world: Any, pg: Any) -> None:
    _, cue_time = await _cue_time_before_now(habit_world, 1)
    await _save_intention(habit_world, cue_time)
    async with serving_jobs(pg, [*_kinds(_Recording()), effect_kind()]) as env:
        await env.jobs.enqueue("test.effect", {"name": "older", "mode": "ok"})  # priority 0, queued first
        await env.jobs.enqueue("habit.cues", {"slot": 80})
        await env.work()
        first = await env.scalar(
            "SELECT j.task_name FROM procrastinate_events e JOIN procrastinate_jobs j ON j.id = e.job_id"
            " WHERE e.type = 'succeeded' AND j.task_name IN ('habit.cues', 'test.effect')"
            " ORDER BY e.at, e.id LIMIT 1")
        assert first == "habit.cues"  # the priority-100 tick ran before the priority-0 job queued earlier


@pytest.mark.anyio
async def test_concurrent_send_cue_runs_of_two_slots_write_one_row_and_one_event(habit_world: Any,
                                                                                    pg: Any) -> None:
    _, cue_time = await _cue_time_before_now(habit_world, 1)
    await _save_intention(habit_world, cue_time)
    recording = _Recording()
    async with _env(habit_world, pg, recording) as env:
        await env.jobs.enqueue("habit.cues", {"slot": 90})
        await env.jobs.enqueue("habit.cues", {"slot": 91})
        await env.work()
        assert await env.scalar("SELECT count(*) FROM habit_cues") == 1
        assert len(recording.calls) == 1
    assert await scalar(habit_world, "SELECT count(*) FROM habit_cues") == 1
