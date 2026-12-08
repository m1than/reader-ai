"""SRV-KB withdrawal of a lesson's stale batch, the pending list, one proposed batch per lesson. [db]

@trace FR-KB-10 FR-KB-11 INV-KB-5
"""

from __future__ import annotations

import uuid
from collections import Counter
from datetime import UTC, datetime
from typing import Any

import anyio
import pytest

from .conftest import Pg, World, world
from .test_store_db import BASE, decide, propose, store

pytestmark = pytest.mark.anyio
STATUS = "SELECT status, version, decided_at IS NOT NULL FROM kb_batches WHERE id = :b"


async def status(w: World, batch: uuid.UUID) -> tuple[str, Any, bool]:
    from sqlalchemy import text

    async with w.engine.connect() as conn:
        row = (await conn.execute(text(STATUS), {"b": batch})).one()
    return str(row[0]), row[1], bool(row[2])


async def pending(w: World, handle: str = "ivan") -> Any:
    async with w.engine.connect() as conn:
        return await store().pending(conn, w.users[handle])


async def withdraw(w: World, handle: str = "ivan") -> int:
    async with w.engine.begin() as conn:
        count: int = await store().withdraw(conn, w.users[handle], w.lessons[handle])
    return count


async def current(w: World) -> int:
    async with w.engine.connect() as conn:
        return int((await store().load(conn, w.users["ivan"])).version)


async def test_a_new_lesson_batch_withdraws_the_stale_one(pg: Pg) -> None:
    async with world(pg) as w:
        lesson = w.lessons["ivan"]
        first = await propose(w, lesson_id=lesson, **BASE)
        own = await propose(w, concepts=[("con:own", "Own")])
        second = await propose(w, lesson_id=lesson, concepts=[("con:c", "C")])
        assert await status(w, first) == ("withdrawn", None, True)
        assert await status(w, own) == ("proposed", None, False)
        assert await status(w, second) == ("proposed", None, False)
        with pytest.raises(store().KbError) as reviewed:
            async with w.engine.connect() as conn:
                await store().review(conn, w.users["ivan"], first)
        assert reviewed.value.code == "batch_decided"
        with pytest.raises(store().KbError) as decided:
            await decide(w, first)
        assert decided.value.code == "batch_decided"
        assert [p.id for p in (await pending(w))[1]] == [own, second]
        assert await withdraw(w) == 1
        assert await withdraw(w) == 0
        assert await status(w, second) == ("withdrawn", None, True)
        assert await status(w, own) == ("proposed", None, False)  # a batch without a lesson stays


async def test_a_withdrawn_batch_is_immutable_and_one_proposed_per_lesson(pg: Pg) -> None:
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    async with world(pg) as w:
        lesson = w.lessons["ivan"]
        first = await propose(w, lesson_id=lesson, **BASE)
        second = await propose(w, lesson_id=lesson, concepts=[("con:c", "C")])
        refusals = (
            "INSERT INTO kb_concepts (batch_id, owner_id, id, label)"
            " SELECT id, owner_id, 'con:late', 'x' FROM kb_batches WHERE id = :first",
            "UPDATE kb_batches SET status = 'rejected' WHERE id = :first",
            "DELETE FROM kb_batches WHERE id = :first",
            # a second proposed batch of the same lesson, written around propose
            "INSERT INTO kb_batches (owner_id, lesson_id) VALUES (:o, :l)",
        )
        for sql in refusals:
            with pytest.raises(DBAPIError):
                async with w.engine.begin() as conn:
                    await conn.execute(text(sql), {"first": first, "o": w.users["ivan"], "l": lesson})
        assert await status(w, first) == ("withdrawn", None, True)
        assert await status(w, second) == ("proposed", None, False)


async def test_an_item_insert_racing_withdraw_is_refused(pg: Pg) -> None:
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    async with world(pg) as w:
        batch = await propose(w, lesson_id=w.lessons["ivan"], **BASE)
        insert = (
            "INSERT INTO kb_concepts (batch_id, owner_id, id, label)"
            " SELECT id, owner_id, 'con:race', 'x' FROM kb_batches WHERE id = :b"
        )
        outcome: list[str] = []
        async with w.engine.connect() as holder:
            await holder.begin()
            assert await store().withdraw(holder, w.users["ivan"], w.lessons["ivan"]) == 1

            async def racer() -> None:
                try:
                    async with w.engine.begin() as conn:
                        await conn.execute(text(insert), {"b": batch})
                    outcome.append("inserted")
                except DBAPIError:
                    outcome.append("refused")

            async with anyio.create_task_group() as tg:
                tg.start_soon(racer)
                await anyio.sleep(0.5)
                assert outcome == []  # waits on withdraw's row lock
                await holder.commit()
        assert outcome == ["refused"]
        assert await status(w, batch) == ("withdrawn", None, True)


async def test_kb_0002_downgrade_restores_the_check(pg: Pg) -> None:
    import importlib

    from sqlalchemy import text

    async with world(pg) as w:
        async with w.engine.connect() as conn:
            heads = (await conn.execute(text("SELECT version_num FROM alembic_version"))).scalars().all()
        assert "kb_0003" in heads  # kb_0002 is applied; kb_0003 (revision 2) sits on top of it
        migration = importlib.import_module("reader.kb.migrations.kb_0002")
        async with w.engine.begin() as conn:
            for statement in migration.DOWNGRADE:
                await conn.execute(text(statement))
            check = (
                await conn.execute(
                    text(
                        "SELECT pg_get_constraintdef(oid) FROM pg_constraint"
                        " WHERE conname = 'kb_batches_status_check'"
                    )
                )
            ).scalar_one()
            index = (
                await conn.execute(
                    text("SELECT count(*) FROM pg_indexes WHERE indexname = 'kb_batches_one_proposed'")
                )
            ).scalar_one()
        assert "withdrawn" not in check
        assert "rejected" in check
        assert index == 0


async def test_kb_0002_downgrade_is_refused_while_a_withdrawn_row_exists(pg: Pg) -> None:
    import importlib

    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    async with world(pg) as w:
        await propose(w, lesson_id=w.lessons["ivan"], **BASE)
        await withdraw(w)
        migration = importlib.import_module("reader.kb.migrations.kb_0002")

        async def downgrade() -> None:
            async with w.engine.begin() as conn:
                for statement in migration.DOWNGRADE:
                    await conn.execute(text(statement))

        with pytest.raises(DBAPIError):
            await downgrade()
        async with w.engine.connect() as conn:
            sql = "SELECT count(*) FROM pg_indexes WHERE indexname = 'kb_batches_one_proposed'"
            assert (await conn.execute(text(sql))).scalar_one() == 1  # the failed downgrade rolled back


def test_the_lesson_lock_is_fr_events_13s_form_in_the_kb_namespace() -> None:
    import hashlib

    lesson = uuid.UUID("0b5c1f3e-6d2a-4f7e-9a41-2c8d5e7f9b10")
    digest = hashlib.sha256(b"reader.kb\0" + str(lesson).encode()).digest()
    assert store()._lesson_lock(lesson) == int.from_bytes(digest[:8], "big", signed=True)


async def test_concurrent_proposals_for_one_lesson_leave_one_proposed(pg: Pg) -> None:
    from sqlalchemy import text

    async with world(pg) as w:
        lesson = w.lessons["ivan"]
        for i in range(50):  # bounds.concurrent_runs
            made: list[uuid.UUID] = []

            async def run(n: int, out: list[uuid.UUID] = made, round_: int = i) -> None:
                out.append(await propose(w, lesson_id=lesson, concepts=[(f"con:r{round_}-{n}", "R")]))

            async with anyio.create_task_group() as tg:
                for n in range(2):
                    tg.start_soon(run, n)
            assert len(made) == 2
            async with w.engine.connect() as conn:
                sql = "SELECT status FROM kb_batches WHERE id = ANY(:ids)"
                rows = await conn.execute(text(sql), {"ids": made})
                assert Counter(r[0] for r in rows) == Counter({"proposed": 1, "withdrawn": 1})


async def test_decide_racing_withdraw_stores_one_outcome(pg: Pg) -> None:
    async with world(pg) as w:
        lesson = w.lessons["ivan"]
        for i in range(50):  # bounds.concurrent_runs
            b = await propose(w, lesson_id=lesson, concepts=[(f"con:w{i}", "W")])
            before = await current(w)
            results: list[Any] = []

            async def run_decide(approve: bool, out: list[Any] = results, batch: uuid.UUID = b) -> None:
                try:
                    out.append(await decide(w, batch, approve=approve))
                except store().KbError as e:
                    out.append(e.code)

            async def run_withdraw(out: list[Any] = results) -> None:
                out.append(("withdrew", await withdraw(w)))

            async with anyio.create_task_group() as tg:
                tg.start_soon(run_decide, i % 2 == 0)
                tg.start_soon(run_withdraw)
            final, version, decided = await status(w, b)
            assert decided
            withdrew = next(r[1] for r in results if isinstance(r, tuple))
            assert (final == "withdrawn") == (withdrew == 1)
            assert (final == "withdrawn") == ("batch_decided" in results)
            assert (version is not None) == (final == "approved")
            assert await current(w) == before + (1 if final == "approved" else 0)


async def test_pending_lists_the_owners_proposed_batches_oldest_first(pg: Pg) -> None:
    from sqlalchemy import text

    async with world(pg) as w:
        assert await pending(w) == (0, ())
        approved = await propose(w, concepts=[("con:d", "D")])
        await decide(w, approved)
        rejected = await propose(w, concepts=[("con:e", "E")])
        await decide(w, rejected, approve=False)
        async with w.engine.begin() as conn:  # one transaction, one now(): equal times order by id
            ivan = w.users["ivan"]
            own = await store().propose(
                conn,
                ivan,
                lesson_id=None,
                concepts=[("con:own", "Own")],
                aliases=[("свой", "con:own")],
                edges=[],
            )
            mine = await store().propose(conn, ivan, lesson_id=w.lessons["ivan"], **BASE)
            stamps = await conn.execute(
                text("SELECT DISTINCT created_at FROM kb_batches WHERE id = ANY(:ids)"), {"ids": [own, mine]}
            )
            assert len(stamps.all()) == 1
        others = await propose(w, "anna", lesson_id=w.lessons["anna"], concepts=[("con:x", "X")])
        version, rows = await pending(w)
        assert version == 1
        assert [r.id for r in rows] == sorted([own, mine])
        by_id = {r.id: r for r in rows}
        assert (by_id[own].lesson_id, by_id[own].lesson_title) == (None, None)
        assert (by_id[own].concepts, by_id[own].aliases, by_id[own].edges) == (1, 1, 0)
        assert (by_id[mine].lesson_id, by_id[mine].lesson_title) == (w.lessons["ivan"], "L1")
        assert (by_id[mine].concepts, by_id[mine].aliases, by_id[mine].edges) == (2, 1, 1)
        anna_version, anna_rows = await pending(w, "anna")
        assert (anna_version, [r.id for r in anna_rows]) == (0, [others])


async def test_pending_orders_by_time_before_id(pg: Pg) -> None:
    from sqlalchemy import text

    async with world(pg) as w:
        older, newer = uuid.UUID("ffffffff-ffff-4fff-bfff-ffffffffffff"), uuid.UUID(int=1)
        async with w.engine.begin() as conn:  # raw rows at fixed times: id order is the reverse of time order
            times = ((newer, datetime(2026, 12, 2, tzinfo=UTC)), (older, datetime(2026, 12, 1, tzinfo=UTC)))
            for batch, at in times:
                await conn.execute(
                    text("INSERT INTO kb_batches (id, owner_id, created_at) VALUES (:b, :o, :at)"),
                    {"b": batch, "o": w.users["ivan"], "at": at},
                )
        _, rows = await pending(w)
        assert [(r.id, r.concepts, r.aliases, r.edges) for r in rows] == [(older, 0, 0, 0), (newer, 0, 0, 0)]
