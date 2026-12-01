"""SRV-SEARCH's side of the context prefixes: prefixed embedding windows, the vector overlay's prefix input,
the per-channel card context and its judge input (kl_prefixes_revision; synthetic text only).

@trace FR-SEARCH-3 FR-SEARCH-5 FR-SEARCH-9 FR-SEARCH-35 INV-SEARCH-2
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import logging
import random
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text

from .conftest import (
    MAT_RU,
    EmbedServer,
    Pg,
    World,
    add_material,
    hash_vector,
    need,
    run_embed,
    set_profile,
    world,
)
from .test_find_unit import Corpus, Judge, _card, _policy

pytestmark = pytest.mark.anyio
CANARY = "PREFIXCANARY"
SPANS =[(1, "Первый абзац книги о реках и горах."), (2, "Второй абзац про озёра и леса."),
         (3, "Третий абзац о морях."), (4, "Четвёртый абзац без контекста.")]
OUTLINE = [(1, "Глава", 1)]


@pytest.fixture
async def w(pg: Pg, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[World]:
    built = await world(pg, tmp_path, monkeypatch)
    try:
        yield built
    finally:
        await built.engine.dispose()


async def pack_of(w: World, handle: str, sha: str) -> Any:
    from reader.ingest import views

    async with w.engine.connect() as conn:
        pack = await views.active_pack(conn, w.users[handle], sha)
    assert pack is not None
    return pack


async def locators(w: World, pack: Any) -> list[str]:
    from reader.ingest import views

    async with w.engine.connect() as conn:
        return [str(s.locator) for s in await views.pack_spans(conn, pack) if s.locator]


async def prefixes_overlay(w: World, handle: str, sha: str, texts: dict[str, str | None], *,
                           head: bool = True, prompt: str = "1" * 64) -> str:
    """A sealed prefixes overlay of the active pack with these rows; named by the head entry when asked."""
    from reader.ingest import manifest, overlays

    owner = w.users[handle]
    pack = await pack_of(w, handle, sha)
    inputs = {"prompt_sha256": prompt, "model": "claude-haiku-test"}
    oid = overlays.overlay_id("prefixes", pack.pack_id, inputs, "ingest.prefix/1")
    async with w.engine.begin() as conn:
        await overlays.begin(conn, owner, oid, kind="prefixes", pack_id=pack.pack_id, inputs=inputs,
                             builder_version="ingest.prefix/1")
        for loc, body in texts.items():
            await conn.execute(text(
                "INSERT INTO span_prefixes (owner_id, overlay_id, pack_id, locator, text, unit_no)"
                " VALUES (:o, :i, :p, :l, :t, 0)"),
                {"o": owner, "i": oid, "p": pack.pack_id, "l": loc, "t": body})
        await overlays.seal(conn, owner, oid)
        if head:
            seq, top = await manifest.head(conn, owner)
            elements = {e["pack_id"]: dict(e["overlays"]) for e in top["packs"]}
            elements[pack.pack_id]["prefixes"] = oid
            await manifest.append(conn, owner, seq, manifest.make_entry(elements), "test_fixture")
    return oid


async def book(w: World, handle: str, sha: str) -> Any:
    opening = need("reader.search.opening")
    policy = need("reader.search.policy").policy()
    async with w.engine.connect() as conn:
        return await opening.load_book(conn, await pack_of(w, handle, sha), policy)


# ---- [unit] the policy field, the embedded prefix and the card JSON ----------------------------------------


def test_policy_card_context_per_channel() -> None:
    policy = need("reader.search.policy")
    loaded = policy.policy()
    assert {c: loaded.card_context(c) for c in ("owner", "mcp", "pipeline", "tutor")} == {
        "owner": True, "mcp": True, "pipeline": True, "tutor": False}
    schema = json.loads((Path(policy.__file__).parent / "policy" / "policy.schema.json").read_text())
    assert "card_context" in schema["$defs"]["channel"]["required"]


def test_the_embedded_prefix_and_passages() -> None:
    jobs = need("reader.search.jobs")
    params = need("reader.search.params")
    assert params.PREFIX_EMBED_CHARS_MAX == 600
    stored = ("слово " * 120).strip()  # 719 characters
    cut = jobs.embed_prefix(stored)
    assert len(cut) <= 600 and stored.startswith(cut) and not cut.endswith(" ")
    body = "текст окна " * 300
    with_prefix = jobs.passages(body, cut)
    assert with_prefix and all(p.startswith(cut + "\n") and len(p) <= 1200 for _, p, _ in with_prefix)
    for window, passage, fts_text in with_prefix:
        assert fts_text == body[window.char_start:window.char_stop] and passage == cut + "\n" + fts_text
    plain = jobs.passages(body, None)
    assert all(p == f for _, p, f in plain)


def test_card_json_and_cost_carry_the_context() -> None:
    cards = need("reader.search.cards")
    plain = _card("spn:x", 0.5, "span text")
    with_context = dataclasses.replace(plain, context=f"{CANARY} context")
    assert "context" not in cards.to_json(plain, False)
    assert cards.to_json(with_context, False)["context"] == f"{CANARY} context"
    assert cards.cost(with_context) > cards.cost(plain)


def test_the_judge_reads_context_newline_text() -> None:
    find = need("reader.search.find")
    a = dataclasses.replace(_card("spn:a", 0.50, "alpha text"), context="ctx a")
    b = _card("spn:b", 0.49, "beta text")
    judge = Judge()
    always = _policy(gate={"mode": "always_judge", "margin": None})
    deps = find.Deps(corpus=Corpus([a, b]), judge=judge, policy=always, policy_version=lambda: "p" * 64)
    caller = find.Caller(user_id=uuid.UUID(int=1), roles=("owner",), provider=True)
    out = asyncio.run(find.find(caller, "owner", "a query", deps=deps))
    sent = dict(judge.calls[0].cards)
    assert sent["spn:a"] == "ctx a\nalpha text" and sent["spn:b"] == "beta text"
    assert [c.get("context") for c in out["cards"] if c["id"] == "spn:a"] == ["ctx a"]


# ---- [db] cards per channel ----------------------------------------------------------------------------


async def test_card_context_per_channel_and_row(w: World, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    await add_material(w, "ivan", MAT_RU, SPANS, outline=OUTLINE)
    pack = await pack_of(w, "ivan", MAT_RU)
    locs = await locators(w, pack)
    before = await book(w, "ivan", MAT_RU)
    await prefixes_overlay(w, "ivan", MAT_RU, {locs[0]: f"{CANARY} первый", locs[1]: None})
    after = await book(w, "ivan", MAT_RU)
    owner = after.span_card(0, "owner", True)
    assert owner.context == f"{CANARY} первый" and owner.text == before.span_card(0, "owner", True).text
    assert after.span_card(0, "pipeline", True).context == f"{CANARY} первый"
    assert after.span_card(1, "owner", True).context is None  # a null row
    assert after.span_card(2, "owner", True).context is None  # no row
    tutor = [after.span_card(j, "tutor", True) for j in range(len(SPANS))]
    assert all(c.context is None for c in tutor)
    cards = need("reader.search.cards")
    plain = [before.span_card(j, "tutor", True) for j in range(len(SPANS))]
    assert [(c.id, cards.cost(c)) for c in tutor] == [(c.id, cards.cost(c)) for c in plain]
    pipeline = after.span_card(0, "pipeline", True)
    assert cards.cost(pipeline) > cards.cost(before.span_card(0, "pipeline", True))
    for card in [after.node_card(i, "owner", True) for i in range(len(after.nodes))]:
        assert card.context is None and CANARY not in json.dumps(cards.to_json(card, False))
    assert after.card(locs[0], "mcp", True) is None  # personal-use: no L1 card on mcp, so no context
    assert CANARY not in caplog.text


async def test_a_shareable_pack_serves_context_on_mcp_and_no_overlay_means_none(w: World) -> None:
    await add_material(w, "ivan", MAT_RU, SPANS, outline=OUTLINE)
    locs = await locators(w, await pack_of(w, "ivan", MAT_RU))
    assert (await book(w, "ivan", MAT_RU)).span_card(0, "owner", True).context is None
    await set_profile(w, "ivan", MAT_RU, "shareable", "ru")
    await prefixes_overlay(w, "ivan", MAT_RU, {locs[0]: "shared context"})
    mcp = (await book(w, "ivan", MAT_RU)).card(locs[0], "mcp", True)
    assert mcp is not None and mcp.context == "shared context"


async def test_inv_search_2_prefixes_over_generated_packs(w: World) -> None:
    prefixes = need("reader.ingest.prefixes")
    rng = random.Random(7)  # noqa: S311 (test data, not security)
    for n, sha in enumerate(("c" * 64, "d" * 64, "e" * 64)):
        spans = [(1 + i, f"абзац {n} {i} " + "слово " * rng.randint(1, 30)) for i in range(rng.randint(2, 6))]
        await add_material(w, "ivan", sha, spans, config_id=f"book-{n}", outline=OUTLINE)
        locs = await locators(w, await pack_of(w, "ivan", sha))
        oid = None
        if n:
            rows = {loc: (None if rng.random() < 0.3 else f"ctx {n} {k}") for k, loc in enumerate(locs)}
            oid = await prefixes_overlay(w, "ivan", sha, rows)
        b = await book(w, "ivan", sha)
        async with w.engine.connect() as conn:
            stored = {} if oid is None else await prefixes.prefix_of(conn, w.users["ivan"], oid, locs)
        for channel in ("owner", "mcp", "pipeline", "tutor"):
            for j, loc in enumerate(locs):
                card = b.card(loc, channel, True)
                if card is None:
                    continue
                expected = stored.get(loc) if b.policy.card_context(channel) else None
                assert card.context == expected
                assert b.spans[j].text.startswith(card.text)


# ---- [db] the prefixed embed ---------------------------------------------------------------------------


async def test_the_embed_names_the_desired_prefix_overlay_and_embeds_prefix_plus_window(
    w: World, embed_server: EmbedServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("READER_EMBED_URL", embed_server.url)
    jobs = need("reader.search.jobs")
    manifest = need("reader.ingest.manifest")
    await add_material(w, "ivan", MAT_RU, SPANS, outline=OUTLINE)
    owner = w.users["ivan"]
    pack = await pack_of(w, "ivan", MAT_RU)
    locs = await locators(w, pack)
    async with w.engine.connect() as conn:
        assert (await jobs.args_for(conn, owner, pack.pack_id)).overlay_id == await jobs.overlay_for(
            conn, owner, pack.pack_id, prefix_overlay_id=None)
    rows = {locs[0]: "зефир облако", locs[1]: None}  # words no span holds
    oid = await prefixes_overlay(w, "ivan", MAT_RU, rows, head=False)
    async with w.engine.begin() as conn:
        await manifest.request_activation(conn, owner, pack.pack_id, {"prefixes": oid})
    async with w.engine.connect() as conn:
        args = await jobs.args_for(conn, owner, pack.pack_id)
        assert args.overlay_id == await jobs.overlay_for(conn, owner, pack.pack_id, prefix_overlay_id=oid)
    await run_embed(w, args)
    inputs = await scalar_json(w, "SELECT inputs FROM overlays WHERE overlay_id = :i", i=args.overlay_id)
    assert inputs["prefix_overlay_id"] == oid
    rows = await rows_of(w, "SELECT locator, char_start, char_stop, embedding::text FROM search_span_vectors"
                            " WHERE overlay_id = :i ORDER BY locator, window_no", i=args.overlay_id)
    by_loc = {s.locator: s.text for s in await spans_of(w, pack)}
    for loc, a, b, emb in rows:
        window = by_loc[loc][a:b]
        expected = hash_vector(("зефир облако\n" + window) if loc == locs[0] else window)
        got = json.loads(emb)
        assert max(abs(x - y) for x, y in zip(got, expected, strict=True)) < 1e-5
    hit = await scalar_json(w, "SELECT count(*) FROM search_span_vectors WHERE overlay_id = :i"
                               " AND fts @@ plainto_tsquery('russian', 'зефир')", i=args.overlay_id)
    assert hit == 0  # full text never matches model text
    head = await scalar_json(w, "SELECT entry FROM manifest_entries ORDER BY seq DESC LIMIT 1")
    element = next(e for e in head["packs"] if e["pack_id"] == pack.pack_id)
    assert element["overlays"]["prefixes"] == oid and element["overlays"]["vectors"] == args.overlay_id


async def test_a_prefix_change_between_enqueue_and_run_is_superseded(
    w: World, embed_server: EmbedServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("READER_EMBED_URL", embed_server.url)
    jobs = need("reader.search.jobs")
    errors = need("reader.search.errors")
    manifest = need("reader.ingest.manifest")
    await add_material(w, "ivan", MAT_RU, SPANS, outline=OUTLINE)
    owner = w.users["ivan"]
    pack = await pack_of(w, "ivan", MAT_RU)
    locs = await locators(w, pack)
    first = await prefixes_overlay(w, "ivan", MAT_RU, {locs[0]: "один"}, head=False)
    async with w.engine.begin() as conn:
        await manifest.request_activation(conn, owner, pack.pack_id, {"prefixes": first})
    async with w.engine.connect() as conn:
        args = await jobs.args_for(conn, owner, pack.pack_id)
    second = await prefixes_overlay(w, "ivan", MAT_RU, {locs[0]: "два"}, head=False, prompt="2" * 64)
    async with w.engine.begin() as conn:
        await manifest.request_activation(conn, owner, pack.pack_id, {"prefixes": second})
    with pytest.raises(errors.SearchError) as caught:
        await run_embed(w, args)
    assert caught.value.code == "overlay_superseded"
    assert await scalar_json(w, "SELECT count(*) FROM search_span_vectors WHERE overlay_id = :i",
                             i=args.overlay_id) == 0


async def test_ensure_after_a_prefixes_request_enqueues_the_one_matching_key(w: World) -> None:
    jobs = need("reader.search.jobs")
    manifest = need("reader.ingest.manifest")
    await add_material(w, "ivan", MAT_RU, SPANS, outline=OUTLINE)
    owner = w.users["ivan"]
    pack = await pack_of(w, "ivan", MAT_RU)
    locs = await locators(w, pack)
    oid = await prefixes_overlay(w, "ivan", MAT_RU, {locs[0]: "ctx"}, head=False)
    async with w.engine.begin() as conn:
        await manifest.request_activation(conn, owner, pack.pack_id, {"prefixes": oid})
    queue = Queue()
    async with w.engine.connect() as conn:
        await jobs.ensure_material(conn, owner, MAT_RU, queue=queue)
        expected = await jobs.overlay_for(conn, owner, pack.pack_id, prefix_overlay_id=oid)
        status = await jobs.status_args(conn, owner, MAT_RU)
    assert [a.overlay_id for _, a in queue.enqueued] == [expected]
    assert status is not None and status.overlay_id == expected


class Queue:
    """A queue double with a catalog that serves search.embed."""

    def __init__(self) -> None:
        self.enqueued: list[tuple[str, Any]] = []
        self.catalog = {"search.embed": object()}

    async def job_status(self, kind: str, key: str) -> str:
        del kind, key
        return "none"

    async def enqueue(self, kind: str, args: Any) -> Any:
        self.enqueued.append((kind, args))

    async def requeue_dead(self, kind: str, key: str) -> Any:
        raise AssertionError("not dead")


async def scalar_json(w: World, sql: str, **params: Any) -> Any:
    async with w.engine.connect() as conn:
        return (await conn.execute(text(sql), params)).scalar()


async def rows_of(w: World, sql: str, **params: Any) -> list[Any]:
    async with w.engine.connect() as conn:
        return list((await conn.execute(text(sql), params)).all())


async def spans_of(w: World, pack: Any) -> list[Any]:
    from reader.ingest import views

    async with w.engine.connect() as conn:
        return [s for s in await views.pack_spans(conn, pack) if s.locator]
