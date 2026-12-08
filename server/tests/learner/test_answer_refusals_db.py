"""SRV-LEARNER answer responses of the wrong shape (diagram_revision FR-LEARNER-5, FR-LEARNER-6): a list
of pairs on a non-graph item and a scalar on a graph item are refused event_invalid; nothing is written. [api]

@trace FR-LEARNER-5 FR-LEARNER-6
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import pytest

from .conftest import Pg, answer, client, diagram_learner, make_world, open_lesson, post, scalar

pytestmark = pytest.mark.anyio
PAIRS = [["x", "y"]]


@pytest.mark.parametrize(
    ("item", "response", "extra"),
    [
        ("k1", PAIRS, {}),  # choice
        ("k2", PAIRS, {}),  # number
        ("k3", PAIRS, {}),  # exact
        ("k4", PAIRS, {"self_verdict": "correct"}),  # self
        ("g1", 3, {}),  # graph: a number
        ("g1", "x", {}),  # graph: a string
    ],
)
async def test_a_wrong_shape_response_is_refused_and_writes_nothing(
    pg: Pg, tmp_path: Path, item: str, response: Any, extra: dict[str, Any]
) -> None:
    w = await make_world(pg, tmp_path)
    try:
        handle = await diagram_learner(w)
        async with client(w, handle) as c:
            sid = (await open_lesson(c, w.lessons[handle]))["session_id"]
            (refused,) = await post(c, answer(sid, item, response, cell_id="f01-check", **extra))
        assert (refused["status"], refused.get("code")) == ("refused", "event_invalid")
        count = await scalar(
            w,
            "SELECT count(*) FROM learner_events WHERE owner_id = :o AND kind = 'answer' AND session_id = :s",
            o=w.users[handle],
            s=uuid.UUID(sid),
        )
        assert count == 0
    finally:
        await w.engine.dispose()


async def test_a_diagram_event_failing_the_shape_check_has_a_null_id_even_with_a_client_id(
    pg: Pg, tmp_path: Path
) -> None:
    """A diagram kind has no client id: a shape failure (no cell_id here) reports null, even if sent one."""
    w = await make_world(pg, tmp_path)
    try:
        handle = await diagram_learner(w)
        async with client(w, handle) as c:
            sid = (await open_lesson(c, w.lessons[handle]))["session_id"]
            (refused,) = await post(
                c,
                {
                    "id": str(uuid.uuid4()),
                    "kind": "diagram_shown",
                    "session_id": sid,
                    "diagram_id": "dia:fork",
                },
            )
        assert (refused["status"], refused.get("code")) == ("refused", "event_invalid")
        assert refused["id"] is None
    finally:
        await w.engine.dispose()
