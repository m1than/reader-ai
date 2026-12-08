"""SRV-HABIT stores each cue and its transactional notifier write atomically (FR-HABIT-5/-6/-10, INV-HABIT-2)."""

# @trace FR-HABIT-5
# @trace FR-HABIT-6
# @trace FR-HABIT-10
# @trace INV-HABIT-2

import asyncio
import secrets
from datetime import UTC, datetime, time, timedelta
from typing import Any

import pytest
from sqlalchemy import text

from notify.conftest import link_chat

from .conftest import ZONE, client, need, scalar


class _Recording:
    """A notifier that records each cue; `fail_for` names learners whose notify raises a RuntimeError."""

    def __init__(self, fail_for: Any = None) -> None:
        self.calls: list[Any] = []
        self._fail_for = fail_for

    async def notify(self, conn: Any, user_id: Any, cue: Any) -> None:
        if user_id == self._fail_for:
            raise RuntimeError("outbox unavailable")
        self.calls.append((user_id, cue))


async def _send_one(world: Any, notifier: Any, now: Any) -> None:
    """One candidate's `habit.send_cue` transaction for Anna's cue of the zone's day of `now` (FR-HABIT-11)."""
    cues = need("reader.habit.cues")
    async with world.engine.begin() as conn:
        await cues.send_one(conn, notifier, world.users["anna"], world.courses["anna"],
                            now.astimezone(ZONE).date(), now)


async def _save_intention(world: Any, cue_time: str, **extra: Any) -> None:
    async with client(world, "anna") as c:
        saved = await c.post("/api/habit/intention", json={"course_id": str(world.courses["anna"]),
                                                            "cue_time": cue_time, "place": "Desk", **extra})
        assert saved.status_code == 200, saved.text


def test_cue_runner_is_declared() -> None:
    cues = need("reader.habit.cues")
    jobs = need("reader.habit.jobs")
    assert callable(cues.send_one)
    assert callable(jobs.make_kinds)
    assert not hasattr(cues, "send_due")


@pytest.mark.anyio
async def test_notifier_failure_rolls_back_cue_and_noop_produces_it(habit_world: Any) -> None:
    notify = need("reader.habit.notify")
    now = await scalar(habit_world, "SELECT now()")
    cue_time = (now.astimezone(ZONE) - timedelta(minutes=1)).strftime("%H:%M")
    await _save_intention(habit_world, cue_time)

    class RaisingNotifier:
        async def notify(self, conn: Any, user_id: Any, cue: Any) -> None:
            raise RuntimeError("outbox unavailable")

    with pytest.raises(RuntimeError):
        await _send_one(habit_world, RaisingNotifier(), now)
    assert await scalar(habit_world, "SELECT count(*) FROM habit_cues") == 0
    await _send_one(habit_world, notify.NOOP, now)  # NOOP still records the produced cue, with no delivery work.
    assert await scalar(habit_world, "SELECT count(*) FROM habit_cues") == 1


@pytest.mark.anyio
async def test_recording_notifier_receives_the_cue_fields(habit_world: Any) -> None:
    now = await scalar(habit_world, "SELECT now()")
    cue_time = (now.astimezone(ZONE) - timedelta(minutes=1)).strftime("%H:%M")
    await _save_intention(habit_world, cue_time, stack="After coffee")
    received: list[Any] = []

    class RecordingNotifier:
        async def notify(self, conn: Any, user_id: Any, cue: Any) -> None:
            received.append((user_id, cue))

    await _send_one(habit_world, RecordingNotifier(), now)
    assert len(received) == 1
    user_id, cue = received[0]
    assert user_id == habit_world.users["anna"]
    assert cue.kind == "daily_cue"
    assert cue.plan == "normal"
    assert cue.cue_time == cue_time
    assert cue.place == "Desk"
    assert cue.stack == "After coffee"
    assert cue.event_id == f"habit:{habit_world.courses['anna']}:{now.astimezone(ZONE).date().isoformat()}"


@pytest.mark.anyio
async def test_events_notifier_appends_the_cue_event_with_its_row(habit_world: Any) -> None:
    notify = need("reader.habit.notify")
    now = await scalar(habit_world, "SELECT now()")
    cue_time = (now.astimezone(ZONE) - timedelta(minutes=1)).strftime("%H:%M")
    await _save_intention(habit_world, cue_time)
    await _send_one(habit_world, notify.EventsNotifier(), now)

    assert await scalar(habit_world, "SELECT count(*) FROM habit_cues") == 1
    kind = await scalar(habit_world, "SELECT kind FROM events WHERE owner_id = :o", o=habit_world.users["anna"])
    assert kind == "habit.daily_cue"
    payload = await scalar(habit_world, "SELECT payload FROM events WHERE owner_id = :o",
                           o=habit_world.users["anna"])
    assert payload["day"] == now.astimezone(ZONE).date().isoformat()
    assert payload["cue_time"] == cue_time
    assert payload["plan"] == "normal"
    assert payload["place"] == "Desk"
    assert payload["stack"] is None
    start = datetime.combine(now.astimezone(ZONE).date(), time.fromisoformat(cue_time), tzinfo=ZONE)
    assert payload["until"] == (start + timedelta(minutes=120)).astimezone(UTC).isoformat()
    assert len(str(payload).encode("utf-8")) < 4096


@pytest.mark.anyio
async def test_events_notifier_raise_after_append_rolls_back_event_and_cue(habit_world: Any,
                                                                             monkeypatch: pytest.MonkeyPatch) -> None:
    notify = need("reader.habit.notify")
    now = await scalar(habit_world, "SELECT now()")
    cue_time = (now.astimezone(ZONE) - timedelta(minutes=1)).strftime("%H:%M")
    await _save_intention(habit_world, cue_time)

    def boom(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("fanout failed after the append")

    monkeypatch.setattr(notify, "fanout", boom)
    with pytest.raises(RuntimeError):
        await _send_one(habit_world, notify.EventsNotifier(), now)
    assert await scalar(habit_world, "SELECT count(*) FROM habit_cues") == 0
    assert await scalar(habit_world, "SELECT count(*) FROM events WHERE owner_id = :o",
                        o=habit_world.users["anna"]) == 0


@pytest.mark.anyio
async def test_enqueue_rechecks_intention_after_listing(habit_world: Any) -> None:
    notify = need("reader.habit.notify")
    course = habit_world.courses["anna"]
    now = await scalar(habit_world, "SELECT now()")
    at_0801 = now.astimezone(ZONE).replace(hour=8, minute=1, second=0, microsecond=0).astimezone(now.tzinfo)
    await _save_intention(habit_world, "08:00")

    # Hold an update uncommitted. The candidate was listed on the committed 08:00 version, then its row lock must
    # wait; after the update commits the send_cue run must reread 20:00 and send nothing at 08:01.
    conn = await habit_world.engine.connect()
    transaction = await conn.begin()
    await conn.execute(text("UPDATE habit_intentions SET cue_time = '20:00' WHERE owner_id = :owner "
                            "AND course_id = :course"),
                       {"owner": habit_world.users["anna"], "course": course})
    runner = asyncio.create_task(_send_one(habit_world, notify.NOOP, at_0801))
    try:
        waiting = False
        for _ in range(500):
            waiting = bool(await scalar(habit_world,
                                        "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock' "
                                        "AND query ILIKE '%habit_intentions%'"))
            if waiting:
                break
            if runner.done():
                break
            await asyncio.sleep(0.01)
        assert waiting, "send_one must reach the current-intention row lock after the candidate was listed"
    finally:
        await transaction.commit()
        await conn.close()
    await runner
    assert await scalar(habit_world, "SELECT count(*) FROM habit_cues") == 0


@pytest.mark.anyio
async def test_prefs_that_exclude_the_cue_kind_write_the_event_and_no_delivery(habit_world: Any) -> None:
    notify = need("reader.habit.notify")
    owner = habit_world.users["anna"]
    now = await scalar(habit_world, "SELECT now()")
    cue_time = (now.astimezone(ZONE) - timedelta(minutes=1)).strftime("%H:%M")
    await _save_intention(habit_world, cue_time)
    await link_chat(habit_world.engine, owner)
    async with habit_world.engine.begin() as conn:
        await conn.execute(
            text("INSERT INTO notify_prefs (owner_id, events, updated_at) VALUES (:o, ARRAY['pipeline.g2_waiting'], now())"),
            {"o": owner},
        )
    await _send_one(habit_world, notify.EventsNotifier(), now)
    assert await scalar(habit_world, "SELECT count(*) FROM habit_cues") == 1
    assert await scalar(habit_world, "SELECT count(*) FROM events WHERE kind = 'habit.daily_cue'") == 1
    assert await scalar(habit_world, "SELECT count(*) FROM notify_deliveries") == 0


@pytest.mark.anyio
@pytest.mark.parametrize(
    "change",
    [
        "DELETE FROM habit_intentions WHERE owner_id = :o",
        "UPDATE courses SET deleted_at = now(), position = NULL WHERE owner_id = :o",  # courses_position_state
    ],
    ids=["intention deleted", "course deleted"],
)
async def test_a_deleted_intention_or_course_makes_the_send_a_noop(habit_world: Any, change: str) -> None:
    now = await scalar(habit_world, "SELECT now()")
    cue_time = (now.astimezone(ZONE) - timedelta(minutes=1)).strftime("%H:%M")
    await _save_intention(habit_world, cue_time)
    async with habit_world.engine.begin() as conn:
        await conn.execute(text(change), {"o": habit_world.users["anna"]})
    recording = _Recording()
    await _send_one(habit_world, recording, now)
    assert recording.calls == []
    assert await scalar(habit_world, "SELECT count(*) FROM habit_cues") == 0


async def _second_learner(world: Any, handle: str, now: Any) -> tuple[Any, Any]:
    """A learner with one course and an intention whose cue is due at `now` (the same shape as Anna's)."""
    cue_time = (now.astimezone(ZONE) - timedelta(minutes=1)).time().replace(second=0, microsecond=0)
    async with world.engine.begin() as conn:
        owner = (await conn.execute(
            text("INSERT INTO users (handle, role, webauthn_user_id, display_name, consent_evaluation,"
                 " handle_skeleton) VALUES (:h, 'learner', :w, :h, false, :h) RETURNING id"),
            {"h": handle, "w": secrets.token_bytes(64)},
        )).scalar_one()
        course = (await conn.execute(
            text("INSERT INTO courses (owner_id, title, position) VALUES (:o, :t, 1) RETURNING id"),
            {"o": owner, "t": f"Course {handle}"},
        )).scalar_one()
        await conn.execute(
            text("INSERT INTO habit_intentions (owner_id, course_id, cue_time, place, started_on)"
                 " VALUES (:o, :c, :t, 'Desk', :d)"),
            {"o": owner, "c": course, "t": cue_time, "d": now.astimezone(ZONE).date()},
        )
    return owner, course


@pytest.mark.anyio
async def test_one_learners_failure_does_not_stop_another(habit_world: Any) -> None:
    cues = need("reader.habit.cues")
    now = await scalar(habit_world, "SELECT now()")
    anna, anna_course = habit_world.users["anna"], habit_world.courses["anna"]
    await _save_intention(habit_world, (now.astimezone(ZONE) - timedelta(minutes=1)).strftime("%H:%M"))
    ben, ben_course = await _second_learner(habit_world, "ben", now)
    recording = _Recording(fail_for=anna)
    day = now.astimezone(ZONE).date()

    async def send(owner: Any, course: Any) -> bool:
        async with habit_world.engine.begin() as conn:
            return bool(await cues.send_one(conn, recording, owner, course, day, now))

    with pytest.raises(RuntimeError):
        await send(anna, anna_course)
    assert await send(ben, ben_course) is True
    assert [user for user, _ in recording.calls] == [ben]
    assert await scalar(habit_world, "SELECT count(*) FROM habit_cues") == 1  # Ben's only; Anna's rolled back


@pytest.mark.anyio
async def test_a_downstream_delivery_failure_leaves_the_produced_count_unchanged(
    habit_world: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    notify = need("reader.habit.notify")
    now = await scalar(habit_world, "SELECT now()")
    await _save_intention(habit_world, (now.astimezone(ZONE) - timedelta(minutes=1)).strftime("%H:%M"))
    produced = await scalar(habit_world, "SELECT count(*) FROM habit_cues")

    async def failing_fanout(conn: Any, *, event_id: Any, bypass: bool = False) -> None:
        raise RuntimeError("delivery rows unavailable")

    monkeypatch.setattr(notify, "fanout", failing_fanout)
    with pytest.raises(RuntimeError):
        await _send_one(habit_world, notify.EventsNotifier(), now)
    assert await scalar(habit_world, "SELECT count(*) FROM habit_cues") == produced == 0
    monkeypatch.undo()
    await _send_one(habit_world, notify.EventsNotifier(), now)  # the retry produces the cue once
    assert await scalar(habit_world, "SELECT count(*) FROM habit_cues") == 1


@pytest.mark.anyio
async def test_a_retry_after_the_cue_window_is_dropped(habit_world: Any) -> None:
    cues = need("reader.habit.cues")
    # A fixed daytime cue (10:00) with moments on today's zone date, so the retry is always on the same day.
    day = (await scalar(habit_world, "SELECT now()")).astimezone(ZONE).date()
    anna, course = habit_world.users["anna"], habit_world.courses["anna"]
    await _save_intention(habit_world, "10:00")
    recording = _Recording(fail_for=anna)
    attempt = datetime.combine(day, time(10, 1), tzinfo=ZONE)  # inside the window
    with pytest.raises(RuntimeError):  # the failed transaction rolls back, the cue row with it
        async with habit_world.engine.begin() as conn:
            await cues.send_one(conn, recording, anna, course, day, attempt)
    later = datetime.combine(day, time(13, 0), tzinfo=ZONE)  # 180 minutes on: past the 120-minute window
    async with habit_world.engine.begin() as conn:
        assert await cues.send_one(conn, recording, anna, course, day, later) is False
    assert recording.calls == []
    assert await scalar(habit_world, "SELECT count(*) FROM habit_cues") == 0


@pytest.mark.anyio
async def test_insert_cue_is_true_once_and_leaves_one_row(habit_world: Any) -> None:
    store = need("reader.habit.store")
    now = await scalar(habit_world, "SELECT now()")
    await _save_intention(habit_world, (now.astimezone(ZONE) - timedelta(minutes=1)).strftime("%H:%M"))
    owner, course = habit_world.users["anna"], habit_world.courses["anna"]
    day = now.astimezone(ZONE).date()
    async with habit_world.engine.begin() as conn:
        first = await store.insert_cue(conn, owner, course, day, "daily_cue", "normal")
    async with habit_world.engine.begin() as conn:
        second = await store.insert_cue(conn, owner, course, day, "daily_cue", "normal")
    assert (first, second) == (True, False)
    assert await scalar(habit_world, "SELECT count(*) FROM habit_cues") == 1
