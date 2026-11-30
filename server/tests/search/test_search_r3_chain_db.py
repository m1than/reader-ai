"""SRV-SEARCH [db]: an r3 re-conversion beside an embedded r2 head runs through to `appended` with the real
handlers, and search is never dark on the way (kl_r3_embed, V.kl-r3-embed; the blocker of PR #48's
review).

The chain: r2 imported and embedded (active with its vectors overlay) → an r3 pack imported over the same
pages (seal + request_activation {profile}) → the r3 search.embed job seals its overlay and try_activate
waits on seqmap_missing (ingest.seqmap enqueued) → the seq-map handler accepts and try_activate waits on
anchors_missing (ingest.reanchor enqueued) → the reanchor handler writes anchor_runs and try_activate
appends. The follow-ups try_activate enqueues through `enqueue_known` are recorded and run in order with the
handlers of the ingest job catalog.

@trace FR-SEARCH-5 FR-SEARCH-9
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
import pytest

from .conftest import (
    MAT_EN,
    ORIGIN,
    SESSION_COOKIE,
    EmbedServer,
    Pg,
    World,
    add_material,
    embed_material,
    need,
    run_embed,
    scalar,
    world,
)

pytestmark = pytest.mark.anyio
FILL = " Nothing further is said here about anything else in this paragraph."
SPANS = [
    (1, "A blockchain keeps a chain of blocks, each block linked to the previous one." + FILL),
    (2, "Wallet keys sign every transfer of the owner." + FILL),
]
QUERY = "blockchain chain of blocks"
CANARY = "blockchain"


@pytest.fixture
async def w(
    pg: Pg, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, embed_server: EmbedServer
) -> AsyncIterator[World]:
    monkeypatch.setenv("READER_EMBED_URL", embed_server.url)
    built = await world(pg, tmp_path, monkeypatch)
    try:
        yield built
    finally:
        await built.engine.dispose()


class Recorder:
    """The worker's queue as `enqueue_known` sees it: serves the follow-up kinds and records each enqueue."""

    def __init__(self, kinds: dict[str, Any]) -> None:
        self.catalog = kinds
        self.queued: list[tuple[str, dict[str, Any]]] = []

    async def enqueue(self, kind: str, args: Any) -> None:
        self.queued.append((kind, dict(args)))


@asynccontextmanager
async def client(w: World) -> AsyncIterator[httpx.AsyncClient]:
    from reader.api.app import create_app
    from reader.auth.store import _start_session

    async with w.engine.begin() as conn:
        session = await _start_session(conn, w.users["ivan"], None)
    app = create_app(w.settings, w.engine, run_cleanup_task=False)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url=ORIGIN,
        headers={"Origin": ORIGIN}, cookies={SESSION_COOKIE: session},
    ) as c:
        yield c


async def searchable(w: World) -> tuple[set[tuple[str, str]], set[tuple[str, str]]]:
    """Search and find on the owner channel both answer from the material (never dark): the (pack id, locator)
    of each search candidate behind the hits and the find cards' (spn, quote_sha256) cites."""
    store = need("reader.search.store")
    hits = (await store.search(w.engine, w.users["ivan"], QUERY, k=5)).results
    assert hits
    async with w.engine.connect() as conn:
        found_hits = (await store.candidates(conn, w.users["ivan"], QUERY, limit=5)).hits
    named = {(h.pack_id, h.locator) for h in found_hits}
    assert {h.span_id for h in hits} <= {loc for _, loc in named}
    async with client(w) as c:
        found = await c.post("/api/find", json={"q": QUERY})
    assert found.status_code == 200, found.text
    cards = found.json()["cards"]
    assert cards
    return named, {(c["spn"], c["quote_sha256"]) for card in cards for c in card["cite"]}


async def spans_of(w: World, pid: str) -> set[tuple[str, str]]:
    """The pack's stored (locator, quote_sha256) pairs."""
    views = need("reader.ingest.views")
    async with w.engine.connect() as conn:
        (pack,) = [p for p in await views.live_packs(conn, w.users["ivan"]) if p.pack_id == pid]
        rows = await views.pack_spans(conn, pack)
    return {(str(r.locator), str(r.quote_sha256)) for r in rows}


async def head_packs(w: World) -> dict[str, dict[str, str]]:
    async with w.engine.connect() as conn:
        view = await need("reader.ingest.manifest").active_view(conn, w.users["ivan"])
    return {e["pack_id"]: e["overlays"] for e in view.entry["packs"]}


async def test_an_r3_successor_runs_through_to_appended_and_search_is_never_dark(
    w: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    import reader.jobs
    from ingest.packseed import R3, add_pack
    from reader.ingest import manifest, overlays
    from reader.ingest.jobs import REANCHOR_KIND, SEQMAP_KIND, make_kinds
    from reader.jobs.model import JobContext

    caplog.set_level(logging.INFO)
    jobs = need("reader.search.jobs")
    owner = w.users["ivan"]
    kinds = {k.name: k for k in make_kinds(tmp_path / "blobs")}
    recorder = Recorder({SEQMAP_KIND: kinds[SEQMAP_KIND], REANCHOR_KIND: kinds[REANCHOR_KIND]})
    monkeypatch.setattr(reader.jobs, "running", lambda: recorder)

    r2_ingest = await add_material(w, "ivan", MAT_EN, SPANS, config_id="book-en")
    await embed_material(w, r2_ingest, MAT_EN)  # owner step (3): the legacy pack searchable
    (r2,) = await head_packs(w)
    assert "vectors" in (await head_packs(w))[r2]
    r2_spans = await spans_of(w, r2)

    async def served_by(pid: str, stored: set[tuple[str, str]]) -> set[tuple[str, str]]:
        """Every search candidate comes from pack `pid` and names one of its stored locators."""
        named, cites = await searchable(w)
        assert {p for p, _ in named} == {pid}
        assert {loc for _, loc in named} <= {loc for loc, _ in stored}
        assert cites and cites <= stored  # (equal pairs for r2 and r3: only the pack id tells them apart)
        return cites

    assert r2_spans and all(loc.startswith("spn:") and len(h) == 64 for loc, h in r2_spans)
    await served_by(r2, r2_spans)

    async with w.engine.begin() as conn:  # the r3 import: seal, profile, request_activation (no try_activate)
        r3 = await add_pack(conn, owner, MAT_EN, R3, [(page, "text", body) for page, body in SPANS])
        profile = await overlays.build_profile(conn, owner, r3, {"language": "en"})
        await manifest.request_activation(conn, owner, r3, {"profile": profile})
        args = await jobs.args_for(conn, owner, r3)  # what the import enqueues
    r3_spans = await spans_of(w, r3)
    assert r3_spans and all(loc.startswith("spn:") and len(h) == 64 for loc, h in r3_spans)
    await served_by(r2, r2_spans)

    await run_embed(w, args)  # the r3 embed: seals its overlay, then try_activate in the run transaction
    reason = "SELECT reason FROM pending_activations WHERE pack_id = :p"
    assert await scalar(w.engine, reason, p=r3) == "seqmap_missing"
    assert [k for k, _ in recorder.queued] == [SEQMAP_KIND]
    assert list(await head_packs(w)) == [r2]
    await served_by(r2, r2_spans)  # r3's vectors exist, but search still reads the head's

    async def run(kind_name: str, payload: dict[str, Any]) -> None:
        kind = kinds[kind_name]
        async with w.engine.begin() as conn:
            await kind.handler(kind.args(**payload), conn, JobContext(job_id=1, key="test", attempts=0))

    await run(*recorder.queued[0])  # the seq map accepts, try_activate waits on the anchors
    assert await scalar(w.engine, reason, p=r3) == "anchors_missing"
    assert [k for k, _ in recorder.queued] == [SEQMAP_KIND, REANCHOR_KIND]
    await served_by(r2, r2_spans)

    await run(*recorder.queued[1])  # the re-anchoring run, then try_activate appends
    assert await head_packs(w) == {r3: {"profile": profile, "vectors": args.overlay_id}}
    assert await scalar(w.engine, "SELECT count(*) FROM pending_activations") == 0
    await served_by(r3, r3_spans)  # the activated r3 pack's candidates and stored pairs, no r2 candidate left
    async with w.engine.connect() as conn:
        status = await jobs.status_args(conn, owner, MAT_EN)
    assert (status.pack_id, status.overlay_id) == (r3, args.overlay_id)

    messages = [r.getMessage() for r in caplog.records]
    for line in ("ingest activate_waiting seqmap_missing", "ingest activate_waiting anchors_missing",
                 "ingest activate_done appended"):
        assert line in messages, line
    assert not [m for m in messages if CANARY in m or "Wallet" in m]
