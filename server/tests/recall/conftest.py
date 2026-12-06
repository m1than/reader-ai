"""Shared fixtures for the SRV-RECALL tests: the spec's vectors, pure builders of items and ratings, and the database
world of the SRV-LEARNER tests (a migrated database, learners with a course and a graded lesson, the ASGI app).

The module under test (`reader.recall`) is imported only through `need()` inside tests, so in the Red phase every
test fails on its own with an assertion, not a collection error.
"""

from __future__ import annotations

import importlib
import json
import uuid
from datetime import UTC, date, datetime, time
from pathlib import Path
from types import ModuleType
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from ruamel.yaml import YAML

from learner.conftest import (  # noqa: F401 - fixtures re-exported for this package
    Pg,
    World,
    anyio_backend,
    client,
    execute,
    fresh_learner,
    graded_notebook,
    make_world,
    new_id,
    open_lesson,
    pg,
    pg_container,
    post,
    rows,
    scalar,
    write,
)

REPO = Path(__file__).resolve().parents[3]
FIXTURES = REPO / "spec" / "fixtures" / "SRV-RECALL"
ZONE = ZoneInfo("Asia/Dubai")
BASE = date(2026, 1, 1)
LESSON = uuid.UUID(int=1)
SHA = "a" * 64


def fixture(name: str) -> Any:
    return YAML(typ="safe", pure=True).load((FIXTURES / name).read_text(encoding="utf-8"))


def need(name: str) -> ModuleType:
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as missing:
        if missing.name and (name == missing.name or name.startswith(missing.name + ".")):
            pytest.fail(f"{name} is not implemented yet (SRV-RECALL Red)")
        raise


def day(n: int) -> date:
    return date.fromordinal(BASE.toordinal() + n)


def at(n: int, hhmm: str = "12:00", zone: ZoneInfo = ZONE) -> datetime:
    """Local wall time `hhmm` on day `n` in `zone`, as a UTC datetime."""
    h, m = (int(x) for x in hhmm.split(":"))
    return datetime.combine(day(n), time(h, m), tzinfo=zone).astimezone(UTC)


def card_item(cell_id: str = "c1", concepts: tuple[str, ...] = ("con:a",), cell_index: int = 0) -> Any:
    from reader.lessons.schema import Item

    return Item(cell_id, cell_index, cell_id, 0, "recall", None, concepts, None)


def graded(item: Any, lesson: uuid.UUID = LESSON, ordinal: int = 1, sha: str = SHA) -> Any:
    from reader.lessons.store import GradedItem

    return GradedItem(lesson, ordinal, sha, item)


def rating_rows(specs: list[dict[str, Any]], lesson: uuid.UUID = LESSON, cell: str = "c1") -> list[Any]:
    cards = need("reader.recall.cards")
    return [
        cards.RatingRow(seq=i + 1, recorded_at=at(r["day"], r["at"]), lesson_id=lesson, cell_id=cell, rating=r["rating"])
        for i, r in enumerate(specs)
    ]


def route_rows(specs: list[dict[str, Any]]) -> tuple[list[Any], set[str]]:
    cards = need("reader.recall.cards")
    routes, declined = [], set()
    for i, r in enumerate(specs):
        rid = f"{i:064x}"
        routes.append(cards.RouteRow(id=rid, concepts=(r["concept"],), offered_from=day(r["offered_from"])))
        if r.get("declined"):
            declined.add(rid)
    return routes, declined


def empty_registry() -> Any:
    return need("reader.kb.registry").view([])


def build_case(case: dict[str, Any], today: int) -> Any:
    """The single card of a VEC-RECALL-2 case on day `today`."""
    cards = need("reader.recall.cards")
    routes, declined = route_rows(case.get("routes", []))
    built = cards.build(
        [graded(card_item())],
        rating_rows(case["ratings"]),
        routes,
        declined,
        set(case.get("disputed", [])),
        empty_registry(),
        case.get("retention_percent", 90),
        day(today),
        ZONE,
    )
    assert len(built) == 1
    return built[0]


def notebook_with_cards(extra: list[tuple[str, list[str]]], drop_default: bool = False) -> bytes:
    """The graded F01 notebook with extra recall cells (cell id, concepts) appended; `drop_default` removes the
    fixture's own card `f01-recall`."""
    doc = json.loads(graded_notebook())
    base = next(c for c in doc["cells"] if c["id"] == "f01-recall")
    if drop_default:
        doc["cells"] = [c for c in doc["cells"] if c["id"] != "f01-recall"]
    for cell_id, concepts in extra:
        cell = json.loads(json.dumps(base))
        cell["id"] = cell_id
        cell["metadata"]["reader"]["concepts"] = concepts
        doc["cells"].append(cell)
    return json.dumps(doc, ensure_ascii=False).encode("utf-8")


async def rate(c: Any, lesson: uuid.UUID, cell: str, rating: str) -> dict[str, Any]:
    """Rate a card through SRV-LEARNER: a lesson session on the card's lesson, a recall_rating, the end."""
    session = await open_lesson(c, lesson)
    results = await post(
        c, {"id": new_id(), "kind": "recall_rating", "session_id": session["session_id"], "cell_id": cell, "rating": rating}
    )
    assert results[0]["status"] == "inserted", results
    r = await c.post(f"/api/learner/sessions/{session['session_id']}/end")
    assert r.status_code == 200, r.text
    return results[0]


async def add_lesson_to(w: World, handle: str, ordinal: int, notebook: bytes) -> uuid.UUID:
    """A further lesson in the learner's course with `notebook` as its current revision."""
    from learner.conftest import add_lesson

    _, lesson = await add_lesson(w, handle, w.courses[handle], ordinal)
    await write(w, handle, lesson, notebook)
    return lesson


async def backdated_rating(w: World, handle: str, cell: str, rating: str, days_ago: int, lesson: uuid.UUID | None = None) -> None:
    """A recall_rating written straight into the log `days_ago` days back (learner_events is append-only and the
    server writes recorded_at itself, so a past day needs a direct insert, as SRV-LEARNER's tests do)."""
    from reader.lessons.store import current_sha256

    lesson = lesson or w.lessons[handle]
    async with w.engine.connect() as conn:
        sha = await current_sha256(conn, lesson)
    await execute(
        w,
        "INSERT INTO learner_events (id, owner_id, recorded_at, kind, session_id, course_id, lesson_id, revision_sha256,"
        " cell_id, item_id, cell_kind, concepts, served_as, detail) VALUES (:id, :o,"
        " now() - make_interval(days => :d), 'recall_rating', :s, :c, :l, :r, :cell, :cell, 'recall',"
        " CAST(:cs AS text[]), 'in_lesson', CAST(:detail AS jsonb))",
        id=uuid.uuid4(),
        o=w.users[handle],
        d=days_ago,
        s=uuid.uuid4(),
        c=w.courses[handle],
        l=lesson,
        r=sha,
        cell=cell,
        cs=["con:catch-up-probability"],
        detail=json.dumps({"rating": rating}),
    )
