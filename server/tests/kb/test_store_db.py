"""SRV-KB store: propose, the owner's G2 decision, versions, load and review, the migration.
[db]

@trace FR-KB-5 FR-KB-6 FR-KB-7 FR-KB-8 FR-KB-9 INV-KB-2
"""

from __future__ import annotations

import uuid
from collections import Counter
from typing import Any

import anyio
import pytest

from .conftest import Pg, World, need, world

pytestmark = pytest.mark.anyio
TABLES = ("kb_batches", "kb_concepts", "kb_aliases", "kb_edges", "kb_registries")


def store() -> Any:
    return need("reader.kb.store")


async def counts(w: World) -> dict[str, int]:
    from sqlalchemy import text

    out = {}
    async with w.engine.connect() as conn:
        for table in TABLES:
            sql = "SELECT count(*) FROM " + table  # noqa: S608 - a name from the TABLES constant
            out[table] = int((await conn.execute(text(sql))).scalar_one())
    return out


async def propose(w: World, handle: str = "ivan", **kw: Any) -> uuid.UUID:
    # No lesson by default: a lesson's new batch withdraws its earlier proposed one (FR-KB-10).
    args: dict[str, Any] = {"lesson_id": None, "concepts": [], "aliases": [], "edges": []}
    args.update(kw)
    async with w.engine.begin() as conn:
        batch: uuid.UUID = await store().propose(conn, w.users[handle], **args)
    return batch


async def decide(w: World, batch: uuid.UUID, approve: bool = True, handle: str = "ivan") -> Any:
    async with w.engine.begin() as conn:
        return await store().decide(conn, w.users[handle], batch, approve=approve)


async def load(w: World, version: int | None = None, handle: str = "ivan") -> Any:
    async with w.engine.connect() as conn:
        return await store().load(conn, w.users[handle], version)


def drops(x: Any) -> list[tuple[Any, ...]]:
    return [(d.version, d.kind, d.item, d.reason) for d in x.dropped]


BASE = {
    "concepts": [("con:a", "A"), ("con:b", "B")],
    "aliases": [("Альфа", "con:a")],
    "edges": [("con:a", "con:b", "BIP-32 § 2, model-named")],
}


async def test_propose_writes_one_proposed_batch(pg: Pg) -> None:
    from sqlalchemy import text

    async with world(pg) as w:
        b = await propose(w, **BASE)
        async with w.engine.connect() as conn:
            sql = "SELECT status, version, owner_id FROM kb_batches WHERE id = :b"
            row = (await conn.execute(text(sql), {"b": b})).one()
            alias = (
                await conn.execute(text("SELECT alias FROM kb_aliases WHERE batch_id = :b"), {"b": b})
            ).scalar_one()
            source = (
                await conn.execute(text("SELECT source FROM kb_edges WHERE batch_id = :b"), {"b": b})
            ).scalar_one()
        assert tuple(row) == ("proposed", None, w.users["ivan"])
        assert alias == "альфа"  # stored normalized (FR-KB-2)
        assert source == "BIP-32 § 2, model-named"
        r = await load(w)
        assert (r.version, dict(r.concepts)) == (0, {})  # nothing approved yet


A = [("con:a", "A")]
AB = [("con:a", "A"), ("con:b", "B")]


@pytest.mark.parametrize(
    "bad",
    [
        {"concepts": [("con:A", "A")]},
        {"concepts": [("con:a", "")]},
        {"concepts": [("con:a", "x" * 201)]},
        {"concepts": A, "aliases": [(" \t", "con:a")]},
        {"concepts": A, "aliases": [("y" * 201, "con:a")]},
        {"concepts": A, "aliases": [("t", "con:zzz")]},
        {"concepts": AB, "aliases": [("con:b", "con:a")], "lesson_id": "ivan"},  # a merge in a lesson batch
        {"concepts": A, "edges": [("con:a", "con:zzz", None)]},
        {"concepts": A, "edges": [("con:zzz", "con:a", None)]},
        {"concepts": AB, "edges": [("con:a", "con:b", "s" * 501)]},
        {"concepts": [("con:a", "A"), ("con:a", "A2")]},
        {"concepts": A, "aliases": [("T", "con:a"), (" t ", "con:a")]},
        {"concepts": AB, "edges": [("con:a", "con:b", None), ("con:a", "con:b", "s")]},
        {"concepts": [(f"con:c{i}", "C") for i in range(201)]},
        {},
        {"concepts": A, "lesson_id": None, "aliases": [("con:nope", "con:a")]},  # unknown merge key
        {"concepts": [("con:a", "A" + chr(0))]},
        {"concepts": A, "aliases": [("x" + chr(0xD800), "con:a")]},
        {"concepts": AB, "edges": [("con:a", "con:b", chr(0))]},
        {"concepts": A, "lesson_id": "anna"},
        {"concepts": A, "lesson_id": uuid.uuid4()},
    ],
)
async def test_propose_refuses_an_invalid_batch_and_writes_nothing(pg: Pg, bad: dict[str, Any]) -> None:
    async with world(pg) as w:
        if bad.get("lesson_id") in ("anna", "ivan"):
            bad = {**bad, "lesson_id": w.lessons[bad["lesson_id"]]}
        before = await counts(w)
        with pytest.raises(store().KbError) as e:
            await propose(w, **bad)
        assert e.value.code == "batch_invalid"
        assert await counts(w) == before


async def test_propose_accepts_every_bound(pg: Pg) -> None:
    long_id = "con:" + "a" * 60
    async with world(pg) as w:
        concepts = [(long_id, "L" * 200), *((f"con:c{i}", "C") for i in range(196))]
        b = await propose(
            w,
            concepts=concepts,
            aliases=[("y" * 200, long_id), ("z", "con:c1")],
            edges=[(long_id, "con:c0", "s" * 500)],
        )
        assert (await decide(w, b)).version == 1
        r = await load(w)
        assert r.concepts[long_id] == "L" * 200
        assert r.aliases["y" * 200] == long_id
        assert len(r.concepts) == 197


async def test_registries_are_per_owner(pg: Pg) -> None:
    async with world(pg) as w:
        await decide(w, await propose(w, **BASE))
        await decide(w, await propose(w, concepts=[("con:c", "C")]))
        await decide(w, await propose(w, "anna", concepts=[("con:x", "X")]), handle="anna")
        ivan, anna = await load(w), await load(w, handle="anna")
        assert (ivan.version, sorted(ivan.concepts)) == (2, ["con:a", "con:b", "con:c"])
        assert (anna.version, sorted(anna.concepts)) == (1, ["con:x"])


async def test_an_insert_racing_decide_raises(pg: Pg) -> None:
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    async with world(pg) as w:
        b = await propose(w, **BASE)
        started = anyio.Event()
        outcome: list[str] = []

        async def late_insert() -> None:
            try:
                async with w.engine.begin() as conn:
                    started.set()
                    await conn.execute(
                        text(
                            "INSERT INTO kb_concepts (batch_id, owner_id, id, label)"
                            " SELECT id, owner_id, 'con:late', 'x' FROM kb_batches WHERE id = :b"
                        ),
                        {"b": b},
                    )
                outcome.append("committed")
            except DBAPIError as e:
                outcome.append("refused" if "only a proposed batch" in str(e) else str(e))

        async with w.engine.connect() as conn:
            await store().decide(conn, w.users["ivan"], b, approve=True)  # holds FOR UPDATE until commit
            async with anyio.create_task_group() as tg:
                tg.start_soon(late_insert)
                await started.wait()
                await anyio.sleep(0.5)  # the insert now waits on the batch row
                assert outcome == []
                await conn.commit()
        assert outcome == ["refused"]
        assert "con:late" not in (await load(w, 1)).concepts


async def test_propose_may_reference_approved_concepts_and_have_no_lesson(pg: Pg) -> None:
    async with world(pg) as w:
        await decide(w, await propose(w, **BASE))
        b = await propose(
            w,
            lesson_id=None,
            concepts=[("con:c", "C")],
            aliases=[("gamma", "con:b")],
            edges=[("con:c", "con:a", None)],
        )
        d = await decide(w, b)
        assert d.version == 2
        r = await load(w)
        assert set(r.requires) == {("con:a", "con:b"), ("con:c", "con:a")}
        assert dict(r.aliases) == {"альфа": "con:a", "gamma": "con:b"}


async def test_decide_assigns_versions_and_reports_new_drops(pg: Pg) -> None:
    from sqlalchemy import text

    async with world(pg) as w:
        first = await decide(w, await propose(w, **BASE))
        assert (first.version, drops(first)) == (1, [])
        rejected = await propose(w, concepts=[("con:r", "R")])
        assert (await decide(w, rejected, approve=False)).version == 1
        # a duplicate concept, a taken alias and a cycle-closing edge: approved, and each reported
        b = await propose(
            w,
            concepts=[("con:a", "A again"), ("con:c", "C")],
            aliases=[("альфа", "con:c")],
            edges=[("con:b", "con:a", None), ("con:c", "con:b", None)],
        )
        d = await decide(w, b)
        assert d.version == 2
        assert drops(d) == [
            (2, "concept", "con:a", "duplicate"),
            (2, "alias", "альфа", "conflict"),
            (2, "edge", ("con:b", "con:a"), "cycle"),
        ]
        # the same duplicate again in a third version is reported again (multiset difference)
        d3 = await decide(w, await propose(w, concepts=[("con:a", "A thrice")]))
        assert drops(d3) == [(3, "concept", "con:a", "duplicate")]
        async with w.engine.connect() as conn:
            rows = (
                await conn.execute(
                    text("SELECT status, version, decided_at IS NOT NULL FROM kb_batches ORDER BY created_at")
                )
            ).all()
            reg = (await conn.execute(text("SELECT owner_id, version FROM kb_registries"))).all()
        assert [tuple(r) for r in rows] == [
            ("approved", 1, True),
            ("rejected", None, True),
            ("approved", 2, True),
            ("approved", 3, True),
        ]
        assert [tuple(r) for r in reg] == [(w.users["ivan"], 3)]
        assert "con:r" not in (await load(w)).concepts


async def test_a_merge_reports_restored_drops(pg: Pg) -> None:
    async with world(pg) as w:
        concepts = [("con:a", "A"), ("con:a2", "A2"), ("con:b", "B"), ("con:c", "C")]
        pairs = (("con:a", "con:b"), ("con:a2", "con:c"), ("con:b", "con:a2"), ("con:c", "con:b"))
        edges = [(x, y, None) for x, y in pairs]
        first = await decide(w, await propose(w, concepts=concepts, edges=edges))
        assert drops(first) == [(1, "edge", ("con:c", "con:b"), "cycle")]  # b -> a2 -> c -> b
        d = await decide(w, await propose(w, lesson_id=None, aliases=[("con:a2", "con:a")]))
        assert drops(d) == [(1, "edge", ("con:b", "con:a2"), "cycle")]
        restored = [(x.version, x.kind, x.item, x.reason) for x in d.restored]
        assert restored == [(1, "edge", ("con:c", "con:b"), "cycle")]
        assert (await decide(w, await propose(w, concepts=[("con:e", "E")]), approve=False)).restored == ()


async def test_decide_only_once_and_only_by_the_owner(pg: Pg) -> None:
    async with world(pg) as w:
        b = await propose(w, **BASE)
        for handle, batch in (("anna", b), ("ivan", uuid.uuid4())):
            before = await counts(w)
            with pytest.raises(store().KbError) as e:
                await decide(w, batch, handle=handle)
            assert e.value.code == "batch_not_found"
            assert await counts(w) == before
        await decide(w, b)
        before = await counts(w)
        for approve in (True, False):
            with pytest.raises(store().KbError) as e:
                await decide(w, b, approve=approve)
            assert e.value.code == "batch_decided"
        assert await counts(w) == before
        assert (await load(w)).version == 1
        assert dict((await load(w, handle="anna")).concepts) == {}  # owners never see each other's registry


async def test_concurrent_decisions_serialize(pg: Pg) -> None:
    async with world(pg) as w:
        version = 0
        for _ in range(50):  # bounds.concurrent_runs
            same = await propose(w, concepts=[("con:same", "S")])
            others = [await propose(w, concepts=[("con:dup", "D")]) for _ in range(3)]
            results: list[Any] = []

            async def run(batch: uuid.UUID, out: list[Any] = results) -> None:
                try:
                    out.append(await decide(w, batch))
                except store().KbError as e:
                    out.append(e.code)

            async with anyio.create_task_group() as tg:
                for b in [same, same, same, *others]:
                    tg.start_soon(run, b)
            decisions = [r for r in results if not isinstance(r, str)]
            assert Counter(r for r in results if isinstance(r, str)) == Counter({"batch_decided": 2})
            assert sorted(d.version for d in decisions) == list(range(version + 1, version + 5))
            version += 4
            for d in decisions:
                before, after = await load(w, d.version - 1), await load(w, d.version)
                new = Counter(drops(after))
                new.subtract(Counter(drops(before)))
                assert Counter(drops(d)) == +new
                assert Counter((x.version, x.kind, x.item, x.reason) for x in d.restored) == +(-new)
        assert (await load(w)).version == 200


async def test_an_approval_racing_a_rejection_decides_once(pg: Pg) -> None:
    from sqlalchemy import text

    async with world(pg) as w:
        for _ in range(50):  # bounds.concurrent_runs
            before = (await load(w)).version
            b = await propose(w, concepts=[("con:m", "M")])
            results: list[Any] = []

            async def run(approve: bool, batch: uuid.UUID = b, out: list[Any] = results) -> None:
                try:
                    out.append(await decide(w, batch, approve=approve))
                except store().KbError as e:
                    out.append(e.code)

            async with anyio.create_task_group() as tg:
                for approve in (True, False, True, False):
                    tg.start_soon(run, approve)
            assert sorted(r for r in results if isinstance(r, str)) == ["batch_decided"] * 3
            async with w.engine.connect() as conn:
                status = (
                    await conn.execute(text("SELECT status FROM kb_batches WHERE id = :b"), {"b": b})
                ).scalar_one()
            assert (await load(w)).version == before + (1 if status == "approved" else 0)


async def test_load_at_a_version_is_stable_and_review_does_not_write(pg: Pg) -> None:
    async with world(pg) as w:
        await decide(w, await propose(w, **BASE))
        v1 = await load(w, 1)
        b = await propose(w, lesson_id=None, aliases=[("con:b", "con:a")])  # merge: a->b becomes a cycle
        before = await counts(w)
        async with w.engine.connect() as conn:
            rv = await store().review(conn, w.users["ivan"], b)
        assert drops(rv) == [(1, "edge", ("con:a", "con:b"), "cycle")]
        assert list(rv.aliases) == [("con:b", "con:a")]
        assert await counts(w) == before
        d = await decide(w, b)
        assert drops(d) == [(1, "edge", ("con:a", "con:b"), "cycle")]
        assert await load(w, 1) == v1  # INV-KB-2: an earlier version replays unchanged
        assert (await load(w, 0)).concepts == {}
        assert (await load(w)).canonical["con:b"] == "con:a"
        for bad in (3, -1):
            with pytest.raises(store().KbError) as e:
                await load(w, bad)
            assert e.value.code == "version_unknown"
        async with w.engine.connect() as conn:
            with pytest.raises(store().KbError) as e:
                await store().review(conn, w.users["ivan"], b)
            assert e.value.code == "batch_decided"
            with pytest.raises(store().KbError) as e:
                await store().review(conn, w.users["anna"], b)
            assert e.value.code == "batch_not_found"


async def test_migration_constraints_and_append_only(pg: Pg) -> None:
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    async with world(pg) as w:
        b = await propose(w, **BASE)
        proposed_refusals = (
            "UPDATE kb_concepts SET label = 'x'",
            "UPDATE kb_aliases SET concept_id = 'con:b'",
            "UPDATE kb_edges SET source = 'x'",
            "DELETE FROM kb_concepts",
            "DELETE FROM kb_aliases",
            "DELETE FROM kb_edges",
            "TRUNCATE kb_concepts",
            "TRUNCATE kb_aliases",
            "TRUNCATE kb_edges",
            "UPDATE kb_batches SET created_at = now()",  # an update that leaves the batch proposed
            "UPDATE kb_batches SET status = 'approved'",  # approved without a version
            "UPDATE kb_batches SET version = 1",  # a version while proposed
            "INSERT INTO kb_concepts (batch_id, owner_id, id, label)"
            " SELECT id, owner_id, 'con:Bad', 'x' FROM kb_batches",
            "INSERT INTO kb_concepts (batch_id, owner_id, id, label)"
            " SELECT id, owner_id, 'con:' || repeat('a', 61), 'x' FROM kb_batches",
        )
        for sql in proposed_refusals:
            with pytest.raises(DBAPIError):
                async with w.engine.begin() as conn:
                    await conn.execute(text(sql))
        await decide(w, b)
        b2 = await propose(w, concepts=[("con:z", "Z")])
        decided_refusals = (
            "UPDATE kb_batches SET status = 'rejected', version = NULL WHERE status = 'approved'",
            "DELETE FROM kb_batches WHERE status = 'approved'",
            "TRUNCATE kb_batches CASCADE",
            "INSERT INTO kb_concepts (batch_id, owner_id, id, label)"
            " SELECT id, owner_id, 'con:late', 'x' FROM kb_batches WHERE status = 'approved'",
            # (owner, version) is unique
            "UPDATE kb_batches SET status = 'approved', version = 1 WHERE id = :b2",
            # the CHECKs of the other item columns, on the proposed batch b2
            "INSERT INTO kb_concepts (batch_id, owner_id, id, label)"
            " SELECT :b2, owner_id, 'con:q', repeat('l', 201) FROM kb_batches WHERE id = :b2",
            "INSERT INTO kb_aliases (batch_id, owner_id, alias, concept_id)"
            " SELECT :b2, owner_id, repeat('a', 201), 'con:z' FROM kb_batches WHERE id = :b2",
            "INSERT INTO kb_aliases (batch_id, owner_id, alias, concept_id)"
            " SELECT :b2, owner_id, 'q', 'con:Z' FROM kb_batches WHERE id = :b2",
            "INSERT INTO kb_edges (batch_id, owner_id, concept_id, requires_id, source) SELECT :b2, owner_id,"
            " 'con:z', 'con:a', repeat('s', 501) FROM kb_batches WHERE id = :b2",
            "INSERT INTO kb_edges (batch_id, owner_id, concept_id, requires_id) SELECT :b2, owner_id,"
            " 'con:z', 'con:A' FROM kb_batches WHERE id = :b2",
        )
        for sql in decided_refusals:
            with pytest.raises(DBAPIError):
                async with w.engine.begin() as conn:
                    await conn.execute(text(sql), {"b2": b2} if ":b2" in sql else {})
        assert (await counts(w))["kb_concepts"] == 3
        # a rejected row is immutable too, and a decided row without items cannot be deleted
        await decide(w, b2, approve=False)
        async with w.engine.begin() as conn:
            bare = (
                await conn.execute(
                    text("INSERT INTO kb_batches (owner_id) VALUES (:o) RETURNING id"), {"o": w.users["ivan"]}
                )
            ).scalar_one()
        await decide(w, bare, approve=False)
        for sql in (
            "UPDATE kb_batches SET status = 'approved', version = 9 WHERE id = :b2",
            "UPDATE kb_batches SET decided_at = now() WHERE id = :b2",
            "DELETE FROM kb_batches WHERE id = :bare",
        ):
            with pytest.raises(DBAPIError):
                async with w.engine.begin() as conn:
                    await conn.execute(text(sql), {"b2": b2, "bare": bare})
        async with w.engine.connect() as conn:
            fks = (
                (
                    await conn.execute(
                        text(
                            "SELECT c.conrelid::regclass::text FROM pg_constraint c"
                            " WHERE c.contype = 'f' AND c.confrelid = 'users'::regclass"
                            " AND c.confdeltype = 'r'"
                            " AND c.conrelid::regclass::text LIKE 'kb_%'"
                        )
                    )
                )
                .scalars()
                .all()
            )
            lesson_fk = (
                await conn.execute(
                    text(
                        "SELECT confdeltype::text, condeferrable FROM pg_constraint"
                        " WHERE contype = 'f' AND conrelid = 'kb_batches'::regclass"
                        " AND confrelid = 'lessons'::regclass"
                    )
                )
            ).one()
        assert sorted(fks) == [
            "kb_aliases",
            "kb_batches",
            "kb_concepts",
            "kb_edges",
            "kb_findings",
            "kb_links",
            "kb_registries",
            "kb_sectors",
        ]
        assert tuple(lesson_fk) == ("r", False)
