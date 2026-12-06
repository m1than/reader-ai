"""ADR-0039 B10 `pack-links` property: after random add, remove, rebuild and approve sequences, the active link set
of each variant equals a fresh build of the same pack set (recorded model outputs only).

Usage: uv run --project ../../server pytest -q -p no:cacheprovider test_property.py
"""

from __future__ import annotations

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

import variant_a
import variant_b

MATERIALS = [f"m{i}" for i in range(8)]
MAX_VERSION = 3  # the recorded universe (record.py VERSIONS)
EXAMPLES = 500  # pre-registered N per variant (README)

ops = st.lists(
    st.one_of(
        st.tuples(st.just("add"), st.sampled_from(MATERIALS)),
        st.tuples(st.just("remove"), st.sampled_from(MATERIALS)),
        st.tuples(st.just("rebuild"), st.sampled_from(MATERIALS)),
        st.tuples(st.just("approve"), st.sampled_from([1, 2])),
    ),
    min_size=1,
    max_size=40,
)


def apply(store: variant_a.Store | variant_b.Store, op: str, arg: str | int) -> None:
    if op == "approve":
        store.approve(int(arg))
    elif op == "rebuild":
        if store.version.get(str(arg), 1) < MAX_VERSION:
            store.rebuild(str(arg))
    else:
        getattr(store, op)(str(arg))


@pytest.mark.parametrize("variant", [variant_a, variant_b], ids=["A", "B"])
@settings(max_examples=EXAMPLES, deadline=None, derandomize=True,
          suppress_health_check=[HealthCheck.too_slow])
@given(sequence=ops)
def test_active_links_equal_a_fresh_build(variant: object, sequence: list[tuple[str, str | int]]) -> None:
    store = variant.Store()  # type: ignore[attr-defined]
    for op, arg in sequence:
        apply(store, op, arg)
        assert store.links() == store.fresh()


def test_positive_control_links_exist() -> None:
    """Void guard: the universe must produce links at all, or the property is vacuous."""
    store = variant_b.Store()
    for m in MATERIALS:
        store.add(m)
    assert len(store.links()) > 0
