"""The context-prefix overlay on the job machinery: start, batches, failures and stops, resume, the owner
command, activation, GC and purge (SRV-INGEST FR-INGEST-47 and its paired revisions; [db]; fake providers
only, synthetic texts, no credit).

@trace FR-INGEST-47 FR-INGEST-13 FR-INGEST-36 FR-INGEST-39 FR-INGEST-44 FR-INGEST-45
"""

from __future__ import annotations

import json
import logging
import os
import textwrap
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text

from .conftest import CONFIG, MATERIAL_SHA, Pg, World, need, world
from .test_gc_db import Calls, policy
from .test_overlays_db import activate
from .test_seqmap_db import R2, R3, synthetic_pack

pytestmark = pytest.mark.anyio
CANARY = "PREFIXCANARY"
CAP = "5.75"


def configure(w: World, tmp: Path, *, cap: str | None = CAP, slot: bool = True) -> None:
    """Rewrite READER_CONFIG (the world's reader.yaml) with the prefix cap and slot as asked."""
    body = textwrap.dedent(CONFIG.format(sha=MATERIAL_SHA, other="b" * 64))
    if slot:
        body += "tasks:\n  ingest.context_prefix: { model: haiku }\n"
    if cap is not None:
        body += f"budgets: {{ monthly_usd: 200, index_usd_per_pack: {cap} }}\n"
    (tmp / "reader.yaml").write_text(body, encoding="utf-8")


class Fake:
    """A provider whose reply is a function of the call: text, an exception, or None for an empty reply."""

    def __init__(self, reply: Callable[[Any, int], Any] | None = None,
                 cache_read: Callable[[Any], int] | None = None) -> None:
        self.calls: list[Any] = []
        self.reply = reply or (lambda call, n: f"{CANARY} context {n}")
        self.cache_read = cache_read or (lambda call: 10**6)
        self.uncached: Callable[[Any], int] = lambda call: 10  # input tokens not read from cache
        self.cache_write: Callable[[Any], int] = lambda call: 0
        self.hook: Callable[[int], Awaitable[None]] | None = None  # runs before the reply of call n

    async def run(self, call: Any) -> Any:
        provider = need("reader.agent.provider")
        pricing = need("reader.agent.pricing")
        self.calls.append(call)
        if self.hook is not None:
            await self.hook(len(self.calls))
        got = self.reply(call, len(self.calls))
        if isinstance(got, BaseException):
            raise got
        usage = pricing.Usage(input=self.uncached(call), output=5, cache_write_5m=0,
                              cache_write_1h=self.cache_write(call), cache_read=self.cache_read(call))
        return provider.StageResult(text=got or "", usage=usage, sdk_usd=Decimal("0.0001"),
                                    model="claude-haiku-test")


@pytest.fixture
def fake() -> Any:
    prefixes = need("reader.ingest.prefixes")
    made = Fake()

    @asynccontextmanager
    async def provide(engine: Any, config: Any) -> AsyncIterator[Any]:
        del engine, config
        yield made

    saved = prefixes.PROVIDER[0]
    prefixes.PROVIDER[0] = provide
    yield made
    prefixes.PROVIDER[0] = saved


def rows(n: int, *, empty: int = 0, size: int = 40) -> list[tuple[int, str]]:
    body = [(1 + i // 10, f"span {i} " + "lorem " * (size // 6)) for i in range(n)]
    return body + [(99, "") for _ in range(empty)]


def span_of(call: Any) -> str:
    return str(call.prompt).removeprefix("<chunk>\n").removesuffix("\n</chunk>")


def agent_error(code: str) -> Exception:
    return need("reader.agent.errors").agent_error(code)


async def begin(w: World, pid: str) -> str:
    """The owner command's start for one pack, committed, then flushed; returns the outcome."""
    prefixes = need("reader.ingest.prefixes")
    queue = prefixes.DeferringQueue(w.jobs)
    async with w.engine.begin() as conn:
        outcome = str(await prefixes.start(conn, w.users["ivan"], pid, queue))
    await queue.flush()
    return outcome


async def overlay_of(w: World, pid: str) -> str:
    return str(await w.scalar(
        "SELECT overlay_id FROM overlays WHERE pack_id = :p AND kind = 'prefixes'"
        " ORDER BY created_at DESC LIMIT 1", p=pid))


async def build_row(w: World, oid: str) -> tuple[int, int, str | None]:
    row = (await w.rows("SELECT next_batch, resume, stopped FROM prefix_builds WHERE overlay_id = :i",
                        i=oid))[0]
    return int(row[0]), int(row[1]), row[2]


async def batch(w: World, oid: str, batch_no: int, resume: int = 0, attempts: int = 0) -> None:
    """Run one ingest.prefix batch in its own transaction, as the worker does."""
    prefixes = need("reader.ingest.prefixes")
    model = need("reader.jobs.model")
    args = prefixes.PrefixArgs(owner_id=w.users["ivan"], overlay_id=oid, batch_no=batch_no, resume=resume)
    async with w.engine.begin() as conn:
        await prefixes.handle(args, conn, model.JobContext(job_id=1, key="k", attempts=attempts))


async def unstop(conn: Any, oid: str) -> None:
    await conn.execute(text("UPDATE prefix_builds SET stopped = NULL WHERE overlay_id = :i"), {"i": oid})


async def start_cmd(w: World, spend: str) -> int:
    prefixes = need("reader.ingest.prefixes")
    return int(await prefixes.command(["start", "--material", "synthetic", "--spend-up-to", spend], Rt(w)))


async def prefix_keys(w: World) -> list[dict[str, Any]]:
    return [dict(r[0]) for r in await w.rows(
        "SELECT args FROM job_keys WHERE kind = 'ingest.prefix' ORDER BY created_at, key")]


async def text_rows(w: World, oid: str) -> dict[str, str | None]:
    return {str(r[0]): r[1] for r in await w.rows(
        "SELECT locator, text FROM span_prefixes WHERE overlay_id = :i", i=oid)}


async def active_pack(w: World, n: int = 60, empty: int = 0, size: int = 40, sha: str = MATERIAL_SHA) -> str:
    pid = await synthetic_pack(w, sha, R3, rows(n, empty=empty, size=size))
    await activate(w, pid)
    return pid


# ---- start, the chain and the seal ------------------------------------------------------------------------


async def test_start_outcomes(pg: Pg, tmp_path: Path, fake: Any) -> None:
    prefixes = need("reader.ingest.prefixes")
    async with world(pg, tmp_path) as w:
        pid = await active_pack(w, 5)
        for cap, slot in ((None, True), (CAP, False)):
            configure(w, tmp_path, cap=cap, slot=slot)
            assert await begin(w, pid) == "not_configured"
            assert await w.scalar("SELECT count(*) FROM overlays WHERE kind = 'prefixes'") == 0
            assert await prefix_keys(w) == []
        configure(w, tmp_path)
        old = await synthetic_pack(w, MATERIAL_SHA, R2, rows(3))  # older than the head's r3 pack
        assert await begin(w, old) == "not_buildable"
        queue = prefixes.DeferringQueue(w.jobs)
        async with w.engine.begin() as conn:
            assert await prefixes.start(conn, w.users["ivan"], pid, queue) == "begun"
            assert await prefix_keys(w) == []  # nothing reaches the Jobs while the transaction is open
        assert await prefix_keys(w) == []
        await queue.flush()
        oid = await overlay_of(w, pid)
        assert await build_row(w, oid) == (0, 0, None)
        assert await prefix_keys(w) == [{"owner_id": str(w.users["ivan"]), "overlay_id": oid, "batch_no": 0,
                                         "resume": 0}]
        assert await begin(w, pid) == "building"
        assert len(await prefix_keys(w)) == 1
        assert fake.calls == []


async def test_a_rolled_back_start_enqueues_nothing(pg: Pg, tmp_path: Path, fake: Any) -> None:
    prefixes = need("reader.ingest.prefixes")
    async with world(pg, tmp_path) as w:
        pid = await active_pack(w, 5)
        configure(w, tmp_path)
        queue = prefixes.DeferringQueue(w.jobs)
        async with w.engine.connect() as conn:
            await conn.begin()
            assert await prefixes.start(conn, w.users["ivan"], pid, queue) == "begun"
            await conn.rollback()
        queue.drop()
        assert await queue.flush() == []
        assert await prefix_keys(w) == []
        assert await w.scalar("SELECT count(*) FROM overlays WHERE kind = 'prefixes'") == 0


async def test_the_chain_builds_and_seals(pg: Pg, tmp_path: Path, fake: Any,
                                          caplog: pytest.LogCaptureFixture) -> None:
    prefixes = need("reader.ingest.prefixes")
    judges = need("reader.agent.judges")
    search_jobs = need("reader.search.jobs")
    caplog.set_level(logging.DEBUG)
    async with world(pg, tmp_path) as w:
        owner = w.users["ivan"]
        pid = await active_pack(w, 60, empty=3)
        configure(w, tmp_path)
        entries = await w.scalar("SELECT count(*) FROM manifest_entries")
        assert await begin(w, pid) == "begun"
        oid = await overlay_of(w, pid)
        await w.work()
        assert len(fake.calls) == 60  # no call for the empty spans
        assert sorted(k["batch_no"] for k in await prefix_keys(w)) == [0, 1, 2]
        assert {k["resume"] for k in await prefix_keys(w)} == {0}
        got = await text_rows(w, oid)
        assert len(got) == 60 and all(v and v.startswith(CANARY) for v in got.values())
        assert await w.scalar("SELECT state FROM overlays WHERE overlay_id = :i", i=oid) == "sealed"
        assert await w.scalar("SELECT count(*) FROM manifest_entries") == entries  # the seal appends nothing
        pending = await w.scalar("SELECT overlays FROM pending_activations WHERE pack_id = :p", p=pid)
        assert pending["prefixes"] == oid
        async with w.engine.connect() as conn:
            vid = await search_jobs.overlay_for(conn, owner, pid, prefix_overlay_id=oid)
        embeds = [dict(r[0]) for r in await w.rows("SELECT args FROM job_keys WHERE kind = 'search.embed'")]
        assert {"owner_id": str(owner), "pack_id": pid, "overlay_id": vid} in embeds
        call = fake.calls[0]
        assert (call.task, call.stage, call.max_output_tokens, call.thinking_off, call.deadline_s) == (
            "ingest.context_prefix", "context_prefix", 300, True, 60)
        assert call.run_id == judges.scope_run_id(owner, "overlay", oid)
        assert (call.handle, call.lesson_id, call.floor_usd, call.run_cap_usd) == (
            "ivan", None, Decimal("0.0005"), Decimal(CAP))
        instructions = prefixes.instructions(prefixes.PROMPT_FILE.read_bytes())
        assert call.system.startswith(instructions + "\n\n<document>\n")
        assert call.prompt.startswith("<chunk>\n") and call.prompt.endswith("\n</chunk>")
        assert CANARY not in caplog.text


async def test_a_fault_mid_batch_keeps_the_rows_already_written(pg: Pg, tmp_path: Path, fake: Any) -> None:
    async with world(pg, tmp_path) as w:
        pid = await active_pack(w, 30)
        configure(w, tmp_path)
        await begin(w, pid)
        oid = await overlay_of(w, pid)
        fake.reply = lambda call, n: RuntimeError("crash") if n == 8 else f"{CANARY} {n}"
        with pytest.raises(RuntimeError):
            await batch(w, oid, 0)
        assert len(await text_rows(w, oid)) == 7
        fake.reply = lambda call, n: f"{CANARY} {n}"
        before = len(fake.calls)
        await batch(w, oid, 0)
        assert len(fake.calls) - before == 18


async def test_failed_calls_and_pending_none(pg: Pg, tmp_path: Path, fake: Any) -> None:
    async with world(pg, tmp_path) as w:
        pid = await active_pack(w, 30)
        configure(w, tmp_path)
        await begin(w, pid)
        oid = await overlay_of(w, pid)
        tried: dict[str, int] = {}

        def reply(call: Any, n: int) -> Any:
            span = span_of(call)
            tried[span] = tried.get(span, 0) + 1
            if span.startswith("span 1 ") and tried[span] == 1:
                return agent_error("sdk_error")  # fails once, then succeeds
            if span.startswith(("span 2 ", "span 24 ")):
                return None  # an empty text fails twice
            return f"{CANARY} {n}"

        fake.reply = reply
        await batch(w, oid, 0)
        got = {k: v for k, v in (await text_rows(w, oid)).items()}
        assert len(got) == 24  # span 24 failed twice with no later success in this run: no row
        assert sum(1 for v in got.values() if v is None) == 1  # span 2: a later call succeeded
        assert sum(1 for v in got.values() if v and v.startswith(CANARY)) == 23
        assert await build_row(w, oid) == (1, 0, None)


async def test_the_last_batch_probes_and_seals_or_stops(pg: Pg, tmp_path: Path, fake: Any) -> None:
    async with world(pg, tmp_path) as w:
        pid = await active_pack(w, 30)
        configure(w, tmp_path)
        await begin(w, pid)
        oid = await overlay_of(w, pid)
        bad = ("span 28 ", "span 29 ")
        fake.reply = lambda call, n: None if span_of(call).startswith(bad) else f"{CANARY} {n}"
        await batch(w, oid, 0)
        probes: list[str] = []

        def failing_probe(call: Any, n: int) -> Any:
            if span_of(call).startswith(bad):
                return None
            if int(span_of(call).split()[1]) < 25:  # a span of batch 0, which has its text row: the probe
                probes.append(span_of(call))
                return None  # the probe fails too
            return f"{CANARY} {n}"

        fake.reply = failing_probe
        await batch(w, oid, 1)
        assert len(probes) == 1 and not probes[0].startswith(bad)
        assert (await build_row(w, oid))[2] == "failures"
        assert len(await text_rows(w, oid)) == 28
        async with w.engine.begin() as conn:
            await unstop(conn, oid)
        fake.reply = lambda call, n: None if span_of(call).startswith(bad) else f"{CANARY} {n}"
        await batch(w, oid, 1)
        got = await text_rows(w, oid)
        assert len(got) == 30 and sum(1 for v in got.values() if v is None) == 2
        assert await w.scalar("SELECT state FROM overlays WHERE overlay_id = :i", i=oid) == "sealed"


async def test_transient_errors_propagate_and_stop_on_the_last_attempt(
    pg: Pg, tmp_path: Path, fake: Any, caplog: pytest.LogCaptureFixture
) -> None:
    errors = need("reader.agent.errors")
    caplog.set_level(logging.INFO, logger="reader.ingest")
    async with world(pg, tmp_path) as w:
        pid = await active_pack(w, 10)
        configure(w, tmp_path)
        await begin(w, pid)
        oid = await overlay_of(w, pid)
        fake.reply = lambda call, n: agent_error("rate_limited") if n == 3 else f"{CANARY} {n}"
        with pytest.raises(errors.TransientAgentError):
            await batch(w, oid, 0)
        assert len(await text_rows(w, oid)) == 2
        fake.calls.clear()
        fake.reply = lambda call, n: agent_error("rate_limited")
        await batch(w, oid, 0, attempts=2)
        assert (await build_row(w, oid))[2] == "transient"
        assert caplog.text.count("ingest.prefix stopped transient") == 1


async def test_ten_spans_failing_twice_stop_without_null_rows(pg: Pg, tmp_path: Path, fake: Any) -> None:
    prefixes = need("reader.ingest.prefixes")
    async with world(pg, tmp_path) as w:
        pid = await active_pack(w, 25)
        configure(w, tmp_path)
        await begin(w, pid)
        oid = await overlay_of(w, pid)
        fake.reply = lambda call, n: agent_error("sdk_error")
        await w.work()  # batch 0 runs on the worker and ends succeeded, stopped
        assert (await build_row(w, oid))[2] == "failures"
        assert await text_rows(w, oid) == {}
        assert len(fake.calls) == 2 * 10  # no probe: no text row to probe
        fake.calls.clear()
        fake.reply = lambda call, n: f"{CANARY} {n}"
        queue = prefixes.DeferringQueue(w.jobs)
        async with w.engine.begin() as conn:
            assert await prefixes.resume(conn, w.users["ivan"], MATERIAL_SHA, queue) == 1
        await queue.flush()
        assert await build_row(w, oid) == (0, 1, None)
        await w.work()
        assert len(await text_rows(w, oid)) == 25 and len(fake.calls) == 25


@pytest.mark.parametrize(("code", "stop"), [("provider_missing", "failures"), ("tools_mismatch", "failures"),
                                       ("index_budget_exhausted", "budget"), ("cap_missing", "budget"),
                                       ("unknown_model", "budget"), ("monthly_budget_exhausted", "budget")])
async def test_at_once_stops(pg: Pg, tmp_path: Path, fake: Any, code: str, stop: str) -> None:
    async with world(pg, tmp_path) as w:
        pid = await active_pack(w, 30)
        configure(w, tmp_path)
        await begin(w, pid)
        oid = await overlay_of(w, pid)
        head = await w.scalar("SELECT max(seq) FROM manifest_entries")
        fake.reply = lambda call, n: agent_error(code) if n == 4 else f"{CANARY} {n}"
        await batch(w, oid, 0)
        assert len(fake.calls) == 4
        assert await build_row(w, oid) == (0, 0, stop)
        assert len(await text_rows(w, oid)) == 3
        assert await w.scalar("SELECT state FROM overlays WHERE overlay_id = :i", i=oid) == "building"
        assert await w.scalar("SELECT max(seq) FROM manifest_entries") == head
        assert [k["batch_no"] for k in await prefix_keys(w)] == [0]


async def test_the_cache_miss_stop(pg: Pg, tmp_path: Path, fake: Any) -> None:
    prefixes = need("reader.ingest.prefixes")
    async with world(pg, tmp_path) as w:
        pid = await active_pack(w, 25, size=600)  # one unit of about 16,000 characters: above the floor
        configure(w, tmp_path)
        await begin(w, pid)
        oid = await overlay_of(w, pid)
        fake.uncached = lambda call: 20_000  # a measured prompt above floor + 1,000, nothing read from cache
        fake.cache_read = lambda call: 0
        await batch(w, oid, 0)
        assert (await build_row(w, oid))[2] == "cache_miss"
        assert len(fake.calls) == 4  # the unit's first call, then three misses
        async with w.engine.begin() as conn:
            await unstop(conn, oid)
        fake.calls.clear()
        reads = iter([0, 0, 10**6] * 30)
        fake.cache_read = lambda call: next(reads)
        await batch(w, oid, 0)
        assert (await build_row(w, oid))[2] is None
        assert prefixes.CACHE_FLOOR_TOKENS == 4096 and prefixes.CACHE_RULE_TOKENS == 5096


async def test_the_measured_cache_hit_never_stops(pg: Pg, tmp_path: Path, fake: Any) -> None:
    """The owner's run of 2026-11-30: a front-matter unit of about 110,000 characters measured about 16,300
    tokens, so the first rule (80% of 0.38 tokens per character) stopped a build whose calls hit the cache."""
    async with world(pg, tmp_path) as w:
        pid = await active_pack(w, 25, size=4400)  # one unit of about 110,000 characters
        configure(w, tmp_path)
        await begin(w, pid)
        oid = await overlay_of(w, pid)
        def seen(call: Any) -> tuple[int, int, int]:  # (uncached input, cache write, cache read)
            n = len(fake.calls)
            return {1: (100, 16_200, 0), 4: (600, 0, 32_000)}.get(n, (300, 0, 16_000))

        fake.uncached = lambda call: seen(call)[0]
        fake.cache_write = lambda call: seen(call)[1]
        fake.cache_read = lambda call: seen(call)[2]
        await batch(w, oid, 0)
        assert len(fake.calls) == 25
        assert (await build_row(w, oid))[2] is None and len(await text_rows(w, oid)) == 25


async def test_a_long_call_does_not_raise_the_unit_size(pg: Pg, tmp_path: Path, fake: Any) -> None:
    async with world(pg, tmp_path) as w:
        pid = await active_pack(w, 25, size=40)
        configure(w, tmp_path)
        await begin(w, pid)
        oid = await overlay_of(w, pid)
        fake.uncached = lambda call: 20_000 if len(fake.calls) == 2 else 5_000  # one call of four requests
        fake.cache_read = lambda call: 0
        await batch(w, oid, 0)
        assert (await build_row(w, oid))[2] is None and len(await text_rows(w, oid)) == 25


async def test_a_small_unit_never_stops_on_cache(pg: Pg, tmp_path: Path, fake: Any) -> None:
    async with world(pg, tmp_path) as w:
        pid = await active_pack(w, 25, size=40)
        configure(w, tmp_path)
        await begin(w, pid)
        oid = await overlay_of(w, pid)
        fake.uncached = lambda call: 5_000  # a measured prompt below floor + 1,000
        fake.cache_read = lambda call: 0
        await batch(w, oid, 0)
        assert (await build_row(w, oid))[2] is None and len(await text_rows(w, oid)) == 25


async def test_the_leftover_sweep(pg: Pg, tmp_path: Path, fake: Any) -> None:
    async with world(pg, tmp_path) as w:
        pid = await active_pack(w, 30)
        configure(w, tmp_path)
        await begin(w, pid)
        oid = await overlay_of(w, pid)
        fake.reply = lambda call, n: agent_error("sdk_error") if span_of(call).startswith("span 24 ") \
            else f"{CANARY} {n}"
        await batch(w, oid, 0)  # span 24: twice failed, last of its batch, no row
        fake.reply = lambda call, n: f"{CANARY} {n}"
        fake.calls.clear()
        await batch(w, oid, 1)
        assert any(span_of(c).startswith("span 24 ") for c in fake.calls)
        assert len(await text_rows(w, oid)) == 30


# ---- wanted, no-ops and resume -----------------------------------------------------------------------------


async def test_a_prompt_change_supersedes_and_start_begins_the_new_overlay(
    pg: Pg, tmp_path: Path, fake: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    prefixes = need("reader.ingest.prefixes")
    async with world(pg, tmp_path) as w:
        pid = await active_pack(w, 30)
        configure(w, tmp_path)
        await begin(w, pid)
        old = await overlay_of(w, pid)
        changed = tmp_path / "context_prefix.md"
        changed.write_bytes(prefixes.PROMPT_FILE.read_bytes() + b"\n")
        monkeypatch.setattr(prefixes, "PROMPT_FILE", changed)
        await batch(w, old, 0)
        assert fake.calls == [] and (await build_row(w, old))[2] == "superseded"
        assert await begin(w, pid) == "begun"
        new = await overlay_of(w, pid)
        assert new != old
        await w.work()
        assert len(await text_rows(w, new)) == 30 and await text_rows(w, old) == {}


async def test_a_deleted_material_and_a_removed_cap_stop_and_resume_continues(
    pg: Pg, tmp_path: Path, fake: Any
) -> None:
    prefixes = need("reader.ingest.prefixes")
    manifest = need("reader.ingest.manifest")
    async with world(pg, tmp_path) as w:
        owner = w.users["ivan"]
        pid = await active_pack(w, 30)
        configure(w, tmp_path)
        await begin(w, pid)
        oid = await overlay_of(w, pid)
        configure(w, tmp_path, cap=None)
        await w.work()
        assert fake.calls == [] and (await build_row(w, oid))[2] == "not_configured"
        configure(w, tmp_path)
        queue = prefixes.DeferringQueue(w.jobs)
        async with w.engine.begin() as conn:
            assert await prefixes.resume(conn, owner, MATERIAL_SHA, queue) == 1
        await queue.flush()
        assert await build_row(w, oid) == (0, 1, None)

        async def delete_during_batch_0(n: int) -> None:
            if n == 25:
                async with w.engine.begin() as conn:
                    await conn.execute(text("UPDATE materials SET deleted_at = now() WHERE sha256 = :s"),
                                       {"s": MATERIAL_SHA})
                    await manifest.remove_material(conn, owner, MATERIAL_SHA)

        fake.hook = delete_during_batch_0
        await w.work()  # batch 0 finishes its 25 calls; batch 1 meets the deleted material
        fake.hook = None
        assert len(fake.calls) == 25 and await build_row(w, oid) == (1, 1, "superseded")
        async with w.engine.begin() as conn:
            await conn.execute(text("UPDATE materials SET deleted_at = NULL WHERE sha256 = :s"),
                               {"s": MATERIAL_SHA})
            await manifest.restore_material(conn, owner, MATERIAL_SHA, ensure=_no_ensure)
        queue = prefixes.DeferringQueue(w.jobs)
        async with w.engine.begin() as conn:
            assert await prefixes.resume(conn, owner, MATERIAL_SHA, queue) == 1
        await queue.flush()
        assert await build_row(w, oid) == (1, 2, None)


async def _no_ensure(conn: Any, owner: Any, sha: str, queue: Any = None) -> None:
    del conn, owner, sha, queue


async def test_stale_batches_are_no_ops_and_resume_leaves_a_queued_chain(pg: Pg, tmp_path: Path,
                                                                         fake: Any) -> None:
    prefixes = need("reader.ingest.prefixes")
    async with world(pg, tmp_path) as w:
        pid = await active_pack(w, 30)
        configure(w, tmp_path)
        await begin(w, pid)
        oid = await overlay_of(w, pid)
        await batch(w, oid, 0, resume=7)  # an older or newer chain's batch
        assert fake.calls == []
        queue = prefixes.DeferringQueue(w.jobs)
        async with w.engine.begin() as conn:  # batch 0 of resume 0 is queued: left alone
            assert await prefixes.resume(conn, w.users["ivan"], MATERIAL_SHA, queue) == 0
        await queue.flush()
        assert await build_row(w, oid) == (0, 0, None)
        async with w.engine.begin() as conn:
            await conn.execute(text("UPDATE prefix_builds SET stopped = 'budget' WHERE overlay_id = :i"),
                               {"i": oid})
        await batch(w, oid, 0)
        assert fake.calls == []


async def test_an_already_done_key_after_the_commit_leads_to_one_resume(pg: Pg, tmp_path: Path,
                                                                         fake: Any) -> None:
    prefixes = need("reader.ingest.prefixes")
    async with world(pg, tmp_path) as w:
        pid = await active_pack(w, 5)
        configure(w, tmp_path)
        args = {"owner_id": str(w.users["ivan"]), "overlay_id": None, "batch_no": 0, "resume": 0}
        queue = prefixes.DeferringQueue(w.jobs)
        async with w.engine.begin() as conn:
            assert await prefixes.start(conn, w.users["ivan"], pid, queue) == "begun"
        oid = await overlay_of(w, pid)
        args["overlay_id"] = oid
        key = need("reader.jobs.model").idempotency_key(w.jobs.catalog.get("ingest.prefix"), args)
        async with w.engine.begin() as conn:  # a key left behind by an earlier crash
            await conn.execute(text(
                "INSERT INTO job_keys (kind, key, args, outcome, created_at, updated_at)"
                " VALUES ('ingest.prefix', :k, CAST(:a AS jsonb), 'succeeded', now(), now())"),
                {"k": key, "a": json.dumps(args)})
        results = await queue.flush()
        assert [r.kind for r in results] == ["already_done"]
        assert await prefixes.after_flush(w.engine, w.jobs, w.users["ivan"], MATERIAL_SHA, results) == 1
        assert await build_row(w, oid) == (0, 1, None)
        assert {k["resume"] for k in await prefix_keys(w)} == {0, 1}


async def test_reconcile_and_import_followups_never_begin_a_build(pg: Pg, tmp_path: Path, fake: Any) -> None:
    ingest_jobs = need("reader.ingest.jobs")
    packs = need("reader.ingest.packs")
    search_jobs = need("reader.search.jobs")
    async with world(pg, tmp_path) as w:
        configure(w, tmp_path)
        pid = await active_pack(w, 5)
        await ingest_jobs.start_reconcile(w.jobs)
        async with w.engine.connect() as conn:
            await ingest_jobs.enqueue_followups(conn, w.users["ivan"], pid)
            args = await search_jobs.args_for(conn, w.users["ivan"], pid)
            assert args.overlay_id == await search_jobs.overlay_for(conn, w.users["ivan"], pid,
                                                                     prefix_overlay_id=None)
        await packs.reconcile(w.engine, w.users["ivan"], packs.load_materials())
        assert await w.scalar("SELECT count(*) FROM overlays WHERE kind = 'prefixes'") == 0
        assert await w.scalar("SELECT count(*) FROM prefix_builds") == 0
        assert await prefix_keys(w) == []


# ---- activation --------------------------------------------------------------------------------------------


async def test_desired_overlay(pg: Pg, tmp_path: Path, fake: Any) -> None:
    manifest = need("reader.ingest.manifest")
    async with world(pg, tmp_path) as w:
        owner = w.users["ivan"]
        pid = await active_pack(w, 5)
        async with w.engine.connect() as conn:
            assert await manifest.desired_overlay(conn, owner, pid, "prefixes") is None
            assert await manifest.desired_overlay(conn, owner, pid, "vectors") is not None  # the head's
        async with w.engine.begin() as conn:
            await manifest.request_activation(conn, owner, pid, {"prefixes": "f" * 64})
        async with w.engine.connect() as conn:
            assert await manifest.desired_overlay(conn, owner, pid, "prefixes") == "f" * 64
        assert "desired_overlay" in manifest.VIEWS


async def _vectors_over(w: World, pid: str, prefix: str | None) -> str:
    overlays = need("reader.ingest.overlays")
    inputs = {"model": "m", "params_sha256": "0" * 64, "prefix_overlay_id": prefix}
    oid = overlays.overlay_id("vectors", pid, inputs, "test/1")
    async with w.engine.begin() as conn:
        await overlays.begin(conn, w.users["ivan"], oid, kind="vectors", pack_id=pid, inputs=inputs,
                             builder_version="test/1")
        await overlays.seal(conn, w.users["ivan"], oid)
    return oid


async def test_prefix_mismatch_both_ways(pg: Pg, tmp_path: Path, fake: Any) -> None:
    manifest = need("reader.ingest.manifest")
    async with world(pg, tmp_path) as w:
        owner = w.users["ivan"]
        pid = await active_pack(w, 25)
        configure(w, tmp_path)
        await begin(w, pid)
        oid = await overlay_of(w, pid)
        await w.work()  # sealed; {prefixes} pending
        head = await w.scalar("SELECT max(seq) FROM manifest_entries")
        plain = await _vectors_over(w, pid, None)
        async with w.engine.begin() as conn:
            await manifest.request_activation(conn, owner, pid, {"vectors": plain})
            assert await manifest.try_activate(conn, owner, pid) == "prefix_mismatch"
        assert await w.scalar("SELECT max(seq) FROM manifest_entries") == head
        matching = await _vectors_over(w, pid, oid)
        async with w.engine.begin() as conn:
            await manifest.request_activation(conn, owner, pid, {"vectors": matching})
            assert await manifest.try_activate(conn, owner, pid) == "appended"
        named = await w.scalar("SELECT entry FROM manifest_entries ORDER BY seq DESC LIMIT 1")
        assert named["packs"][0]["overlays"]["prefixes"] == oid
        assert named["packs"][0]["overlays"]["vectors"] == matching
        other = await synthetic_pack(w, "c" * 64, R3, rows(3))
        over = await _vectors_over(w, other, "e" * 64)  # no prefixes desired, vectors over a prefix id
        async with w.engine.begin() as conn:
            await manifest.request_activation(conn, owner, other, {"vectors": over})
            assert await manifest.try_activate(conn, owner, other) == "prefix_mismatch"
        assert await w.scalar("SELECT count(*) FROM pending_activations WHERE pack_id = :p", p=other) == 1


async def test_start_over_a_sealed_overlay_activates_both_when_its_vectors_are_sealed(
    pg: Pg, tmp_path: Path, fake: Any
) -> None:
    search_jobs = need("reader.search.jobs")
    overlays = need("reader.ingest.overlays")
    async with world(pg, tmp_path) as w:
        owner = w.users["ivan"]
        pid = await active_pack(w, 25)
        configure(w, tmp_path)
        await begin(w, pid)
        oid = await overlay_of(w, pid)
        await w.work()
        assert await begin(w, pid) == "sealed"  # vectors not built: request {prefixes} and the seam only
        async with w.engine.begin() as conn:  # the embed over these prefixes has sealed
            vid = await search_jobs.overlay_for(conn, owner, pid, prefix_overlay_id=oid)
            inputs = search_jobs.vector_inputs(await search_jobs.fts_config_of(conn, owner, pid), oid)
            await overlays.begin(conn, owner, vid, kind="vectors", pack_id=pid, inputs=inputs,
                                 builder_version=search_jobs.BUILDER)
            await overlays.seal(conn, owner, vid)
            await conn.execute(text("DELETE FROM pending_activations WHERE pack_id = :p"), {"p": pid})
        entries = await w.scalar("SELECT count(*) FROM manifest_entries")
        embeds = await w.scalar("SELECT count(*) FROM job_keys WHERE kind = 'search.embed'")
        assert await begin(w, pid) == "sealed"
        assert await w.scalar("SELECT count(*) FROM manifest_entries") == entries + 1
        head = await w.scalar("SELECT entry FROM manifest_entries ORDER BY seq DESC LIMIT 1")
        named = head["packs"][0]["overlays"]
        assert named["prefixes"] == oid and named["vectors"] == vid
        assert await w.scalar("SELECT count(*) FROM pending_activations WHERE pack_id = :p", p=pid) == 0
        assert await w.scalar("SELECT count(*) FROM job_keys WHERE kind = 'search.embed'") == embeds
        assert await begin(w, pid) == "active"


async def test_start_over_a_sealed_overlay_requeues_a_dead_embed_key_after_the_commit(
    pg: Pg, tmp_path: Path, fake: Any
) -> None:
    prefixes = need("reader.ingest.prefixes")
    async with world(pg, tmp_path) as w:
        pid = await active_pack(w, 25)
        configure(w, tmp_path)
        await begin(w, pid)
        await w.work()  # sealed; after_end ensured the embed over the prefixes (queued, not run here)
        async with w.engine.begin() as conn:
            await conn.execute(text("DELETE FROM procrastinate_jobs WHERE task_name = 'search.embed'"))
            await conn.execute(text("UPDATE job_keys SET outcome = 'dead' WHERE kind = 'search.embed'"
                                    " AND args->>'pack_id' = :p"), {"p": pid})
        queue = prefixes.DeferringQueue(w.jobs)
        async with w.engine.begin() as conn:
            assert await prefixes.start(conn, w.users["ivan"], pid, queue) == "sealed"
        dead = "SELECT count(*) FROM job_keys WHERE kind = 'search.embed' AND outcome = 'dead'"
        assert await w.scalar(dead) == 1  # recorded only, nothing reached the Jobs yet
        assert [op for op, _, _ in queue.records] == ["requeue"]
        await queue.flush()
        assert await w.scalar(dead) == 0


async def test_a_budget_stop_resumes_only_after_the_cap_is_raised(
    pg: Pg, tmp_path: Path, fake: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    prefixes = need("reader.ingest.prefixes")
    async with world(pg, tmp_path) as w:
        pid = await active_pack(w, 30)
        configure(w, tmp_path)
        await begin(w, pid)
        oid = await overlay_of(w, pid)
        # the ledger's line cap, as SRV-AGENT enforces it: refused while the configured cap is $5.75
        fake.reply = lambda call, n: agent_error("index_budget_exhausted") \
            if call.run_cap_usd == Decimal(CAP) else f"{CANARY} {n}"
        await w.work()
        assert (await build_row(w, oid))[2] == "budget" and len(fake.calls) == 1
        assert await text_rows(w, oid) == {}
        status = await prefixes.status(w.engine, w.users["ivan"], MATERIAL_SHA, w.jobs)
        assert status[-1]["stopped"] == "budget" and status[-1]["job"] == "succeeded"
        capsys.readouterr()
        resume = ["resume", "--material", "synthetic", "--spend-up-to"]
        assert await prefixes.command([*resume, "5.74"], Rt(w)) == 4
        assert lines(capsys.readouterr().out)[0]["count"] == 1
        assert await prefixes.command([*resume, "5.75"], Rt(w)) == 0
        assert {"resumed": 1} in lines(capsys.readouterr().out)
        await w.work()  # the cap unchanged: the resumed batch is refused again at its first call, no row
        assert await build_row(w, oid) == (0, 1, "budget") and len(fake.calls) == 2
        assert await text_rows(w, oid) == {}
        configure(w, tmp_path, cap="6.00")  # the top-up
        assert await prefixes.command([*resume, "6.00"], Rt(w)) == 0
        await w.work()
        rows_ = await text_rows(w, oid)
        assert len(rows_) == 30 and all(v and v.startswith(CANARY) for v in rows_.values())
        assert await w.scalar("SELECT state FROM overlays WHERE overlay_id = :i", i=oid) == "sealed"


async def test_prefix_of_reads_only_sealed_text_rows(pg: Pg, tmp_path: Path, fake: Any) -> None:
    prefixes = need("reader.ingest.prefixes")
    async with world(pg, tmp_path) as w:
        pid = await active_pack(w, 25)
        configure(w, tmp_path)
        await begin(w, pid)
        oid = await overlay_of(w, pid)
        locs = [str(r[0]) for r in await w.rows("SELECT locator FROM span_prefixes WHERE overlay_id = :i",
                                                 i=oid)]
        async with w.engine.connect() as conn:
            assert await prefixes.prefix_of(conn, w.users["ivan"], oid, locs) == {}  # building
        await w.work()
        locs = [str(r[0]) for r in await w.rows("SELECT locator FROM span_prefixes WHERE overlay_id = :i",
                                                 i=oid)]
        async with w.engine.connect() as conn:
            got = await prefixes.prefix_of(conn, w.users["ivan"], oid, locs[:3])
        assert len(got) == 3 and all(v.startswith(CANARY) for v in got.values())


# ---- the owner command -------------------------------------------------------------------------------------


class Rt:
    """The command's runtime (reader.ingest.runtime.Runtime's fields) over the test world."""

    def __init__(self, w: World) -> None:
        from reader.config import load_config

        self.engine, self.jobs = w.engine, w.jobs
        self.config = load_config(Path(os.environ["READER_CONFIG"]))


def lines(out: str) -> list[dict[str, Any]]:
    return [json.loads(x) for x in out.splitlines() if x.strip()]


async def test_the_command_guards(pg: Pg, tmp_path: Path, fake: Any,
                                  capsys: pytest.CaptureFixture[str]) -> None:
    prefixes = need("reader.ingest.prefixes")
    async with world(pg, tmp_path) as w:
        await active_pack(w, 5)
        configure(w, tmp_path, cap=None)
        assert await prefixes.command(["start", "--material", "synthetic", "--spend-up-to", "10"], Rt(w)) == 3
        configure(w, tmp_path)
        assert await prefixes.command(["start", "--material", "synthetic"], Rt(w)) == 2
        assert await prefixes.command(["resume", "--material", "synthetic"], Rt(w)) == 2
        assert await prefixes.command(["start", "--material", "nope", "--spend-up-to", "10"], Rt(w)) == 2
        capsys.readouterr()
        assert await start_cmd(w, "5.74") == 4
        printed = lines(capsys.readouterr().out)
        assert printed[0]["cap_usd"] == CAP and printed[0]["count"] == 1 and printed[0]["model"]
        assert await prefix_keys(w) == []
        assert await start_cmd(w, "5.75") == 0
        assert len(await prefix_keys(w)) == 1
        capsys.readouterr()
        assert await prefixes.command(["status", "--material", "synthetic"], Rt(w)) == 0
        status = lines(capsys.readouterr().out)
        assert status[-1]["state"] == "building" and status[-1]["rows"] == 0
        assert CANARY not in json.dumps(status)


async def test_two_buildable_packs_need_twice_the_cap(pg: Pg, tmp_path: Path, fake: Any,
                                                     capsys: pytest.CaptureFixture[str]) -> None:
    manifest = need("reader.ingest.manifest")
    async with world(pg, tmp_path) as w:
        owner = w.users["ivan"]
        head = await synthetic_pack(w, MATERIAL_SHA, R2, rows(5))
        await activate(w, head)
        successor = await synthetic_pack(w, MATERIAL_SHA, R3, rows(5))  # pending: its import requested it
        async with w.engine.connect() as conn:
            assert successor in await manifest.pending_packs(conn, owner, MATERIAL_SHA)
        configure(w, tmp_path)
        assert await start_cmd(w, "11.49") == 4
        assert lines(capsys.readouterr().out)[0]["count"] == 2
        assert await start_cmd(w, "11.50") == 0
        assert len(await prefix_keys(w)) == 2


# ---- GC and purge ------------------------------------------------------------------------------------------


async def test_gc_of_prefix_overlays(pg: Pg, tmp_path: Path, fake: Any,
                                     monkeypatch: pytest.MonkeyPatch) -> None:
    prefixes = need("reader.ingest.prefixes")
    gc = need("reader.ingest.gc")
    async with world(pg, tmp_path) as w:
        owner = w.users["ivan"]
        pid = await active_pack(w, 25)
        configure(w, tmp_path)
        await begin(w, pid)
        oid = await overlay_of(w, pid)
        calls = Calls()

        async def collect(o: str) -> bool:
            async with w.engine.begin() as conn:
                return bool(await gc.collect_overlay(conn, owner, o, policy(), calls.seams()))

        assert not await collect(oid)  # building, head pack, wanted: kept at any age
        async with w.engine.begin() as conn:
            await conn.execute(text(
                "UPDATE prefix_builds SET stopped = 'not_configured' WHERE overlay_id = :i"), {"i": oid})
        assert not await collect(oid)  # stopped but wanted again: kept
        changed = tmp_path / "context_prefix.md"
        changed.write_bytes(prefixes.PROMPT_FILE.read_bytes() + b"\n")
        monkeypatch.setattr(prefixes, "PROMPT_FILE", changed)
        assert await collect(oid)  # not wanted at the re-check: past the age floor, collected
        assert await w.scalar("SELECT count(*) FROM prefix_builds WHERE overlay_id = :i", i=oid) == 0
        assert await w.scalar("SELECT count(*) FROM span_prefixes WHERE overlay_id = :i", i=oid) == 0
        monkeypatch.undo()
        configure(w, tmp_path)
        sealed_pid = await active_pack(w, 25, sha="d" * 64)
        await begin(w, sealed_pid)
        sealed = await overlay_of(w, sealed_pid)
        await w.work()
        async with w.engine.begin() as conn:
            await conn.execute(text("DELETE FROM pending_activations WHERE pack_id = :p"), {"p": sealed_pid})
        named = await _vectors_over(w, sealed_pid, sealed)
        assert not await collect(sealed)  # a kept vectors overlay names it
        async with w.engine.begin() as conn:
            await conn.execute(text("UPDATE overlays SET collected_at = now() WHERE overlay_id = :i"),
                               {"i": named})
        assert await collect(sealed)
        assert await w.scalar("SELECT count(*) FROM span_prefixes WHERE overlay_id = :i", i=sealed) == 0


async def test_purge_drops_prefix_rows_and_a_racing_batch_writes_nothing(pg: Pg, tmp_path: Path,
                                                                         fake: Any) -> None:
    gc = need("reader.ingest.gc")
    async with world(pg, tmp_path) as w:
        owner = w.users["ivan"]
        pid = await active_pack(w, 30)
        configure(w, tmp_path)
        await begin(w, pid)
        oid = await overlay_of(w, pid)
        purged = {"done": False}

        def reply(call: Any, n: int) -> Any:
            if n == 3 and not purged["done"]:
                purged["done"] = True
                return PurgeNow()
            return f"{CANARY} {n}"

        class PurgeNow(Exception):
            pass

        fake.reply = reply
        with pytest.raises(PurgeNow):
            await batch(w, oid, 0)
        async with w.engine.begin() as conn:
            assert await gc.purge(conn, owner, pid, Calls().seams())
        assert await w.scalar("SELECT count(*) FROM span_prefixes WHERE pack_id = :p", p=pid) == 0
        assert await w.scalar("SELECT count(*) FROM prefix_builds WHERE overlay_id = :i", i=oid) == 0
        fake.reply = lambda call, n: f"{CANARY} {n}"
        await batch(w, oid, 0)  # the overlay and pack are gone: a no-op ending succeeded
        assert await w.scalar("SELECT count(*) FROM span_prefixes WHERE pack_id = :p", p=pid) == 0


async def test_a_row_transaction_after_a_purge_inserts_nothing(pg: Pg, tmp_path: Path, fake: Any) -> None:
    prefixes = need("reader.ingest.prefixes")
    gc = need("reader.ingest.gc")
    async with world(pg, tmp_path) as w:
        owner = w.users["ivan"]
        pid = await active_pack(w, 5)
        configure(w, tmp_path)
        await begin(w, pid)
        oid = await overlay_of(w, pid)
        loc = str(await w.scalar(
            "SELECT locator FROM material_spans s JOIN base_packs b ON b.ingest_id = s.ingest_id"
            " WHERE b.pack_id = :p AND s.locator IS NOT NULL LIMIT 1", p=pid))
        async with w.engine.begin() as conn:
            assert await gc.purge(conn, owner, pid, Calls().seams())
        assert await prefixes.write_row(w.engine, owner, oid, pid, loc, "x", 0) is False
        assert await w.scalar("SELECT count(*) FROM span_prefixes WHERE pack_id = :p", p=pid) == 0
