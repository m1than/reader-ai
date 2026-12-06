"""ADR-0039 B10 `pack-links` property: after random add, remove, rebuild and approve sequences, the active link set
of each variant equals a fresh build of the same pack set (recorded model outputs only).

The reference is independent of the store: `Model` keeps the expected state (material -> parse version, active
set, approved version, activation order) and `links.fresh` builds from it. Storage invariants are checked too: the
runs each variant holds are exactly the runs of pairs that were active together and shared a concept, and Variant
A puts each new run in the overlay of the pair's later-activated pack. Coverage of each hazard is counted and must
reach the pre-registered floors (README, void conditions); `results/property-coverage.json` records the counts.

Usage: uv run --project ../../server pytest -q -p no:cacheprovider test_property.py
"""

from __future__ import annotations

import json
import subprocess
from collections import Counter
from datetime import UTC, datetime
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

import links
import mutants
import variant_a
import variant_b

MATERIALS = [f"m{i}" for i in range(8)]
MAX_VERSION = 3  # the recorded universe (record.py VERSIONS)
EXAMPLES = 500  # pre-registered N per variant (README)
FLOORS = {  # pre-registered: examples (of 500) per variant that must contain each hazard (README)
    # half the minimum over five seeds of probe.py (README), rounded down
    "pair_active": 232,
    "approve_with_pair": 62,
    "rebuild_active_with_partner": 59,
    "readd_with_partner": 19,
    "rebuild_inactive_then_add": 12,
    "non_sharing_pair_active": 207,
    "merge_creates_sharing": 22,
}
COVERAGE: dict[str, Counter[str]] = {"A": Counter(), "B": Counter()}
RESULTS = Path(__file__).with_name("results")

op = st.one_of(  # add and remove listed twice: twice the weight, for re-adds (README, floors)
    st.tuples(st.just("add"), st.sampled_from(MATERIALS)),
    st.tuples(st.just("add"), st.sampled_from(MATERIALS)),
    st.tuples(st.just("remove"), st.sampled_from(MATERIALS)),
    st.tuples(st.just("remove"), st.sampled_from(MATERIALS)),
    st.tuples(st.just("rebuild"), st.sampled_from(MATERIALS)),
    st.tuples(st.just("approve"), st.sampled_from([1, 2])),
)
# Seeded with 2-4 adds so most examples hold pairs, then 3-36 operations of any kind.
ops = st.tuples(st.lists(st.tuples(st.just("add"), st.sampled_from(MATERIALS)), min_size=2, max_size=4),
                st.lists(op, min_size=3, max_size=36)).map(lambda t: t[0] + t[1])


class Model:
    """The expected state, kept by the test alone."""

    def __init__(self) -> None:
        self.version: dict[str, int] = {}
        self.active: set[str] = set()
        self.approved = 1
        self.order: dict[str, int] = {}  # pack id -> latest activation
        self.tick = 0
        self.runs: set[tuple[str, str, int]] = set()  # every run that must have been built
        self.removed: set[str] = set()
        self.rebuilt_inactive: set[str] = set()

    def packs(self) -> dict[str, links.Pack]:
        return {m: links.pack(m, self.version[m]) for m in self.active}

    def apply(self, op: str, arg: str | int, seen: set[str]) -> None:
        before = len(self.active)
        if op == "approve":
            if self.approved != arg and before >= 2:
                seen.add("approve_with_pair")
            self.approved = int(arg)
        elif op == "add":
            m = str(arg)
            if m not in self.active:
                if m in self.removed and before >= 1:
                    seen.add("readd_with_partner")
                if m in self.rebuilt_inactive:
                    seen.add("rebuild_inactive_then_add")
                self.active.add(m)
                self._activate(m)
        elif op == "remove":
            if str(arg) in self.active:
                self.removed.add(str(arg))
            self.active.discard(str(arg))
        else:
            m = str(arg)
            self.version[m] = self.version.get(m, 1) + 1
            if m in self.active:
                if before >= 2:
                    seen.add("rebuild_active_with_partner")
                self._activate(m)
            else:
                self.rebuilt_inactive.add(m)
        self._expect(seen)

    def _activate(self, m: str) -> None:
        self.version.setdefault(m, 1)
        self.tick += 1
        self.order[links.pack(m, self.version[m]).id] = self.tick

    def _expect(self, seen: set[str]) -> None:
        packs = sorted(self.packs().values(), key=lambda p: p.id)
        if len(packs) >= 2:
            seen.add("pair_active")
        for i, p in enumerate(packs):
            for q in packs[i + 1:]:
                if links.shares(p, q, self.approved):
                    lo, hi = sorted((p.id, q.id))
                    self.runs.add((lo, hi, self.approved))
                    if not links.shares(p, q, 1) and self.approved == 2:
                        seen.add("merge_creates_sharing")
                else:
                    seen.add("non_sharing_pair_active")


def apply(store: Any, op: str, arg: str | int, model: Model) -> None:
    if op == "rebuild" and model.version.get(str(arg), 1) >= MAX_VERSION:
        return
    if op == "approve":
        store.approve(int(arg))
    else:
        getattr(store, op)(str(arg))


def held_a(store: Any) -> dict[tuple[str, str, int], set[str]]:
    """Variant A: run key -> the pack ids whose current manifest overlay holds it (so a run recomputed after
    approve 1 -> 2 -> 1 counts as new again)."""
    out: dict[tuple[str, str, int], set[str]] = {}
    for pid, version in store.manifest.items():
        for key in store.overlays.get(version, {}):
            out.setdefault(key, set()).add(pid)
    return out


def check(name: str, store: Any, model: Model, new_a: set[tuple[str, str, int]]) -> None:
    assert store.links() == links.fresh(model.packs(), model.approved)
    if name == "A":
        held = held_a(store)
        ids = {p.id for p in model.packs().values()}
        live = {k for k in held if k[2] == model.approved and k[0] in ids and k[1] in ids}
        assert live == {k for k in model.runs if k[2] == model.approved and k[0] in ids and k[1] in ids}
        assert set(held) <= model.runs  # no run for a pair that never shared while active
        for lo, hi, approved in new_a:  # each new run sits in the later-activated pack's overlay
            later = max((lo, hi), key=lambda pid: (model.order[pid], pid))
            assert later in held[(lo, hi, approved)]
    else:
        ids = {p.id: p for m in MATERIALS for v in range(1, MAX_VERSION + 1) for p in [links.pack(m, v)]}
        expected = {links.run_version(ids[lo], ids[hi], a) for lo, hi, a in model.runs}
        assert set(store.overlays) == expected
        assert store.built == len(store.overlays)


def drive(name: str, store: Any, sequence: Sequence[tuple[str, str | int]]) -> set[str]:
    model, seen = Model(), set()
    for op, arg in sequence:
        before = set(held_a(store)) if name == "A" else set()
        apply(store, op, arg, model)
        if not (op == "rebuild" and model.version.get(str(arg), 1) >= MAX_VERSION):
            model.apply(op, arg, seen)
        new_a = (set(held_a(store)) - before) if name == "A" else set()
        check(name, store, model, new_a)
    return seen


@pytest.mark.parametrize("name", ["A", "B"])
@settings(max_examples=EXAMPLES, deadline=None, derandomize=True, database=None,
          suppress_health_check=[HealthCheck.too_slow])
@given(sequence=ops)
def test_active_links_equal_a_fresh_build(name: str, sequence: list[tuple[str, str | int]]) -> None:
    store = (variant_a if name == "A" else variant_b).Store()
    seen = drive(name, store, sequence)
    COVERAGE[name]["examples"] += 1
    COVERAGE[name].update(seen)


def test_zz_coverage_floors() -> None:
    """Void guard: each hazard occurred in at least its floor of examples, per variant."""
    RESULTS.mkdir(exist_ok=True)
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    body = {"commit": commit, "at": datetime.now(UTC).isoformat(timespec="seconds"),
            **{k: dict(v) for k, v in COVERAGE.items()}}
    (RESULTS / "property-coverage.json").write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
    for name in ("A", "B"):
        assert COVERAGE[name]["examples"] >= EXAMPLES
        for hazard, floor in FLOORS.items():
            assert COVERAGE[name][hazard] >= floor, (name, hazard, COVERAGE[name][hazard])


def test_positive_controls() -> None:
    """Void guard: links exist; one pair never shares; one pair shares only under approved set 2; the three
    stand-in sources share pairwise under both sets."""
    every = {m: links.pack(m, 1) for m in MATERIALS}
    assert len(links.fresh(every, 1)) > 0
    assert not links.shares(every["m0"], every["m7"], 1) and not links.shares(every["m0"], every["m7"], 2)
    assert not links.shares(every["m0"], every["m6"], 1) and links.shares(every["m0"], every["m6"], 2)
    for a, b in (("m0", "m1"), ("m0", "m2"), ("m1", "m2"), ("m1", "m0"), ("m2", "m0"), ("m2", "m1")):
        for v in (1, 2, 3):  # same versions, and the measure's pairs: a rebuilt to v against b at 1
            assert links.shares(links.pack(a, v), links.pack(b, v), 1)
            assert links.shares(links.pack(a, v), links.pack(b, 1), 1)


@pytest.mark.parametrize(("mutant", "name", "sequence"), mutants.CASES, ids=[c[0].__name__ for c in mutants.CASES])
def test_negative_controls(mutant: type, name: str, sequence: list[tuple[str, str | int]]) -> None:
    """Void guard: each committed mutant fails the checks on its sequence."""
    with pytest.raises(AssertionError):
        drive(name, mutant(), sequence)
