"""SRV-SEARCH [db]: the `POST /api/search` log line FR-SEARCH-8 requires: the parameters' lengths and the
result count on success, one line per refusal, never `q` (OPS-DOD search.query, observability).

@trace FR-SEARCH-8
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
    MAT_RU,
    ORIGIN,
    SESSION_COOKIE,
    EmbedServer,
    Pg,
    World,
    add_material,
    embed_material,
    world,
)

pytestmark = pytest.mark.anyio
QUERY = "кошелёк ключи querycanary"
FILL = " Здесь больше ничего не сказано ни о чём другом, это просто заполнитель для абзаца."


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


@asynccontextmanager
async def _client(w: World) -> AsyncIterator[httpx.AsyncClient]:
    from reader.api.app import create_app
    from reader.auth.store import _start_session

    async with w.engine.begin() as conn:
        cookie: str = await _start_session(conn, w.users["ivan"], None)
    app = create_app(w.settings, w.engine, run_cleanup_task=False)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=ORIGIN, headers={"Origin": ORIGIN},
        cookies={SESSION_COOKIE: cookie},
    ) as c:
        yield c


async def test_search_logs_lengths_and_counts_never_the_query(
    w: World, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    from reader.search import routes
    spans = [(1, "Кошелёк хранит закрытые ключи владельца." + FILL)]
    ingest = await add_material(w, "ivan", MAT_RU, spans, config_id="book-ru")
    await embed_material(w, ingest, MAT_RU)
    caplog.set_level(logging.DEBUG)
    async with _client(w) as c:
        ok = await c.post("/api/search", json={"q": f"  {QUERY} ", "k": 3})
        assert ok.status_code == 200, ok.text
        results = len(ok.json()["results"])
        assert results >= 1
        assert (await c.post("/api/search", json={"q": QUERY, "k": 0})).status_code == 400
        missing = await c.post("/api/search", json={"q": QUERY, "material": "c" * 64})
        assert (missing.status_code, missing.json()) == (404, {"error": "not_found"})

        async def unreadable(*_args: Any) -> Any:
            raise OSError(QUERY)

        monkeypatch.setattr(routes, "search", unreadable)
        broken = await c.post("/api/search", json={"q": QUERY})
        assert (broken.status_code, broken.json()) == (503, {"error": "config_unavailable"})
    lines = [
        (r.levelno, r.getMessage())
        for r in caplog.records
        if r.name == "reader.search" and r.getMessage().startswith("search ")
    ]
    assert lines == [
        (logging.INFO, f"search q_len={len(QUERY)} k=3 results={results} degraded=False"),  # q trimmed first
        (logging.INFO, "search refused: invalid input"),
        (logging.INFO, "search refused: not_found"),
        (logging.WARNING, "search refused: config_unavailable"),
    ]
    for record in caplog.records:
        assert "querycanary" not in record.getMessage()
        assert "querycanary" not in repr(record.args)
        assert "querycanary" not in (record.exc_text or "")
