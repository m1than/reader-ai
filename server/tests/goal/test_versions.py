"""SRV-GOAL FR-GOAL-13: which version is current. [unit, Hypothesis]

@trace FR-GOAL-13
"""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from .conftest import need


def row(version: int | None, state: str) -> dict[str, object]:
    return {"version": version, "state": state}


def test_examples() -> None:
    versions = need("reader.goal.versions")
    assert versions.current([]) is None
    assert versions.current([row(None, "draft")]) is None
    assert versions.current([row(1, "approved")])["version"] == 1
    assert versions.current([row(1, "approved"), row(2, "withdrawn")]) is None
    assert versions.current([row(2, "withdrawn"), row(3, "approved"), row(1, "approved")])["version"] == 3
    assert versions.current([row(1, "approved"), row(None, "draft")])["version"] == 1


ROWS = st.lists(
    st.one_of(
        st.builds(lambda: row(None, "draft")),
        st.builds(lambda s: {"state": s}, st.sampled_from(["approved", "withdrawn"])),
    ),
    max_size=8,
)


@settings(max_examples=200, deadline=None)
@given(rows=ROWS, order=st.randoms())
def test_current_is_the_newest_non_draft_iff_approved(rows: list[dict[str, object]], order: object) -> None:
    versions = need("reader.goal.versions")
    numbered = []
    n = 0
    for r in rows:
        if r["state"] == "draft":
            numbered.append(r)
        else:
            n += 1
            numbered.append({"version": n, "state": r["state"]})
    shuffled = list(numbered)
    order.shuffle(shuffled)  # type: ignore[attr-defined]
    got = versions.current(shuffled)
    non_draft = [r for r in numbered if r["state"] != "draft"]
    if not non_draft or non_draft[-1]["state"] != "approved":
        assert got is None
    else:
        assert got["version"] == non_draft[-1]["version"]
