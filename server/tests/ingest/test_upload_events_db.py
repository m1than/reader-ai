"""Upload progress as events: every state or page write appends `ingest.upload_state` in its transaction
(FR-INGEST-52).

[db] Uses the upload harness of test_upload_db.py (the host's inbox commands and the API) over the real
migrated database. Each test reads the owner's `events` rows of kind `ingest.upload_state`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from .conftest import Pg, World, need, world
from .test_upload_db import api, claim, claim_args, cmd, lease_passed, pdf, receive_upload, state_of, uploaded

pytestmark = pytest.mark.anyio

# @trace FR-INGEST-52


async def _events(w: World, upload_id: str) -> list[dict[str, Any]]:
    rows = await w.rows("SELECT payload FROM events WHERE kind = 'ingest.upload_state' ORDER BY id")
    return [dict(payload) for (payload,) in rows if payload["upload_id"] == upload_id]


async def test_each_state_and_page_write_appends_one_event_in_order(pg: Pg, tmp_path: Path) -> None:
    async with world(pg, tmp_path) as w:
        body = pdf(b"stream")
        view = await uploaded(w, body)
        got = await claim(w)
        base = ("progress", "--upload-id", got["id"], "--claim", got["claim"])
        assert (await cmd(w, *base, "--pages-done", "50", "--pages-total", "120"))[0] == 0
        assert (await cmd(w, *base, "--phase", "sending"))[0] == 0
        result = await receive_upload(w, body, got["id"], got["claim"])
        assert result is not None
        events = await _events(w, view["id"])
        assert [e["state"] for e in events] == ["queued", "claimed", "converting", "sending", "received"]
        converting = events[2]
        assert (converting["pages_done"], converting["pages_total"]) == (50, 120)
        assert events[0]["pages_done"] is None and events[0]["pages_total"] is None


async def test_an_unchanged_progress_write_and_a_lease_renewal_append_nothing(pg: Pg, tmp_path: Path) -> None:
    async with world(pg, tmp_path) as w:
        view = await uploaded(w, pdf(b"unchanged"))
        got = await claim(w)
        base = ("progress", "--upload-id", got["id"], "--claim", got["claim"])
        assert (await cmd(w, *base, "--pages-done", "50", "--pages-total", "120"))[0] == 0
        before = len(await _events(w, view["id"]))
        assert (await cmd(w, *base, "--pages-done", "50", "--pages-total", "120"))[0] == 0
        await lease_passed(w, got["id"], 119)
        assert (await cmd(w, *base, "--phase", "convert"))[0] == 0  # a renewal changes no value
        assert len(await _events(w, view["id"])) == before


async def test_a_lease_expiry_appends_queued_once_and_a_third_expiry_failed(pg: Pg, tmp_path: Path) -> None:
    async with world(pg, tmp_path) as w:
        view = await uploaded(w, pdf(b"expiry"))
        got = await claim(w)
        await lease_passed(w, got["id"])
        async with api(w) as c:
            await c.get(f"/api/materials/uploads/{view['id']}")
            await c.get(f"/api/materials/uploads/{view['id']}")  # a second reader applies the same expiry
        queued = [e for e in await _events(w, view["id"]) if e["state"] == "queued"]
        assert len(queued) == 2  # the insert and the one expiry; the second reader appended nothing
        assert queued[-1]["pages_done"] is None
        for _ in range(2):
            got = await claim(w)
            await lease_passed(w, got["id"])
            async with api(w) as c:
                await c.get(f"/api/materials/uploads/{view['id']}")
        assert (await _events(w, view["id"]))[-1]["state"] == "failed"


async def test_fail_and_retry_append_failed_then_queued(pg: Pg, tmp_path: Path) -> None:
    async with world(pg, tmp_path) as w:
        view = await uploaded(w, pdf(b"fail"))
        got = await claim(w)
        assert (await cmd(w, "fail", *claim_args(got), "--code", "convert_failed"))[0] == 0
        async with api(w) as c:
            assert (await c.post(f"/api/materials/uploads/{view['id']}/retry")).status_code == 200
        assert [e["state"] for e in await _events(w, view["id"])] == ["queued", "claimed", "failed", "queued"]


async def test_cancel_and_discard_delete_the_row_and_append_nothing(pg: Pg, tmp_path: Path) -> None:
    async with world(pg, tmp_path) as w:
        queued = await uploaded(w, pdf(b"cancel"))
        before = len(await _events(w, queued["id"]))
        async with api(w) as c:
            assert (await c.post(f"/api/materials/uploads/{queued['id']}/cancel")).status_code == 200
        assert len(await _events(w, queued["id"])) == before
        assert (await w.rows("SELECT count(*) FROM uploads WHERE id = :i", i=queued["id"]))[0][0] == 0

        failed = await uploaded(w, pdf(b"discard"))
        got = await claim(w)
        assert (await cmd(w, "fail", *claim_args(got), "--code", "convert_failed"))[0] == 0
        before = len(await _events(w, failed["id"]))
        async with api(w) as c:
            assert (await c.delete(f"/api/materials/uploads/{failed['id']}")).status_code in {200, 204}
        assert len(await _events(w, failed["id"])) == before
        assert (await w.rows("SELECT count(*) FROM uploads WHERE id = :i", i=failed["id"]))[0][0] == 0


async def test_an_upload_write_that_rolls_back_appends_no_event(pg: Pg, tmp_path: Path,
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    async with world(pg, tmp_path) as w:
        view = await uploaded(w, pdf(b"rollback"))
        got = await claim(w)
        before = len(await _events(w, view["id"]))
        uploads_module = need("reader.ingest.uploads")  # the emit calls the name imported there

        def failing_append(*_args: Any, **_kwargs: Any) -> None:
            raise RuntimeError("the event append fails after the row write")

        monkeypatch.setattr(uploads_module, "append", failing_append)
        base = ("progress", "--upload-id", got["id"], "--claim", got["claim"])
        assert (await cmd(w, *base, "--pages-done", "9", "--pages-total", "120"))[0] != 0
        assert len(await _events(w, view["id"])) == before
        assert (await w.rows("SELECT pages_done FROM uploads WHERE id = :i", i=view["id"]))[0][0] is None


async def test_the_events_belong_to_the_upload_owner_only(pg: Pg, tmp_path: Path) -> None:
    async with world(pg, tmp_path) as w:
        view = await uploaded(w, pdf(b"owner"))
        rows = await w.rows("SELECT owner_id FROM events WHERE kind = 'ingest.upload_state'")
        assert rows and all(str(owner) == str(w.users["ivan"]) for (owner,) in rows)
        assert (await state_of(w, view["id"]))[0] == "queued"
