"""SRV-KB pure functions: concept ids, alias normalization, the cycle check and the registry view. [unit]

@trace FR-KB-1 FR-KB-2 FR-KB-3 FR-KB-4 INV-KB-1 INV-KB-2 INV-KB-3 INV-KB-4 VEC-KB-1
"""

from __future__ import annotations

import random
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from .conftest import fixture, need


def kb() -> Any:
    return need("reader.kb.registry")


# ---- FR-KB-1 -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("s", ["con:bip-32", "con:hardened-derivation", "con:a", "con:" + "a" * 60])
def test_concept_ids(s: str) -> None:
    assert kb().is_concept_id(s) is True


NOT_IDS = [
    *("con:", "con:-a", "con:a-", "con:A", "con:a--b", "bip-32", "con:a b", "con:a_b", ""),
    "con:" + "a" * 61,
]


@pytest.mark.parametrize("s", NOT_IDS)
def test_not_concept_ids(s: str) -> None:
    assert kb().is_concept_id(s) is False


# ---- FR-KB-2 -----------------------------------------------------------------------------------------------

NBSP, EM_SPACE, ACUTE, E_ACUTE = chr(0xA0), chr(0x2003), chr(0x301), chr(0xE9)


@pytest.mark.parametrize(
    ("term", "expected"),
    [
        ("  Gamma \t Ray\n", "gamma ray"),
        ("Альфа", "альфа"),
        ("STRASSE", "strasse"),
        ("Stra" + chr(0xDF) + "e", "strasse"),  # casefold (sharp s), not lower
        ("e" + ACUTE, E_ACUTE),  # NFC: e + combining acute -> precomposed
        ("a" + NBSP + EM_SPACE + "b", "a b"),  # Unicode white space
        ("con:bip-32", "con:bip-32"),
        (" \t ", ""),
    ],
)
def test_normalize(term: str, expected: str) -> None:
    assert kb().normalize(term) == expected


# Greek capital alpha with combining marks: casefold of NFC alone is not idempotent on this sequence.
MARKED = [chr(0x391) + chr(0x31C) + chr(0x342), *[chr(c) for c in (0x1C, 0x1F, 0x85, 0x2028)]]


PIECES = st.lists(st.sampled_from([*MARKED, "a", " ", chr(0x345)]), max_size=6).map("".join)


@settings(max_examples=500)
@given(st.text(max_size=12) | PIECES)
def test_normalize_is_idempotent(term: str) -> None:
    once = kb().normalize(term)
    assert kb().normalize(once) == once
    assert once == once.strip()
    assert "  " not in once


# ---- FR-KB-3 -----------------------------------------------------------------------------------------------


def test_acyclic_drops_self_and_cycle_closing_candidates_in_order() -> None:
    edges = {("a", "b"), ("b", "c")}
    candidates = [("c", "a"), ("a", "a"), ("d", "a"), ("a", "b"), ("a", "d"), ("c", "d")]
    kept, dropped = kb().acyclic(edges, candidates)
    # c->a closes a->b->c; a->a is a self pair; d->a is new; a->b is present; a->d closes d->a;
    # c->d closes d->a->b->c
    assert list(kept) == [("d", "a"), ("a", "b")]
    assert list(dropped) == [("c", "a"), ("a", "a"), ("a", "d"), ("c", "d")]


def test_acyclic_does_not_mutate_its_input() -> None:
    edges = {("a", "b")}
    kb().acyclic(edges, [("b", "c")])
    assert edges == {("a", "b")}


NODES = st.sampled_from(list("abcdef"))
PAIRS = st.lists(st.tuples(NODES, NODES), max_size=30)


def _reachable(edges: set[tuple[str, str]], start: str, goal: str) -> bool:
    seen, stack = set(), [start]
    while stack:
        n = stack.pop()
        if n == goal:
            return True
        if n not in seen:
            seen.add(n)
            stack.extend(b for a, b in edges if a == n)
    return False


@given(PAIRS)
def test_acyclic_property(candidates: list[tuple[str, str]]) -> None:
    kept, dropped = kb().acyclic(set(), candidates)
    graph = set(kept)
    assert all(a != b and not _reachable(graph - {(a, b)}, b, a) for a, b in graph)  # acyclic
    # the oracle: in order, a candidate not yet present is dropped iff a = b or a is reachable from b
    so_far: set[tuple[str, str]] = set()
    want_kept, want_dropped = [], []
    for a, b in candidates:
        if (a, b) not in so_far and (a == b or _reachable(so_far, b, a)):
            want_dropped.append((a, b))
        else:
            so_far.add((a, b))
            want_kept.append((a, b))
    assert (list(kept), list(dropped)) == (want_kept, want_dropped)


# ---- FR-KB-4 / VEC-KB-1 ------------------------------------------------------------------------------------


def batch(raw: dict[str, Any]) -> Any:
    return kb().Batch(
        version=raw["version"],
        concepts=tuple((c[0], c[1]) for c in raw.get("concepts", [])),
        aliases=tuple((a[0], a[1]) for a in raw.get("aliases", [])),
        edges=tuple((e[0], e[1]) for e in raw.get("edges", [])),
    )


def drop_rows(registry: Any) -> list[list[Any]]:
    return [
        [d.version, d.kind, list(d.item) if isinstance(d.item, tuple) else d.item, d.reason]
        for d in registry.dropped
    ]


CASES = fixture("view.yaml")["cases"]


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_view_vectors(case: dict[str, Any]) -> None:
    r = kb().view([batch(b) for b in case["batches"]])
    want = case["expect"]
    assert r.version == want["version"]
    assert dict(r.concepts) == want["concepts"]
    assert dict(r.canonical) == want["canonical"]
    assert dict(r.aliases) == want["aliases"]
    assert sorted(r.requires) == sorted(tuple(p) for p in want["requires"])
    assert drop_rows(r) == want["dropped"]


def test_resolve_by_id_alias_and_merge() -> None:
    m = kb()
    r = m.view([batch(b) for b in CASES[1]["batches"]])  # z merged into x; alias "zed" -> z
    assert m.resolve(r, "con:z") == "con:x"
    assert m.resolve(r, "con:y") == "con:y"
    assert m.resolve(r, "  ZED ") == "con:x"
    assert m.resolve(r, "con:unknown") is None
    assert m.resolve(r, "nothing") is None
    assert m.resolve(r, "X") is None  # a label is not an alias


# ---- INV-KB-1..4: random batches with merges ---------------------------------------------------------------

IDS = [f"con:c{i}" for i in range(6)]
ID = st.sampled_from(IDS)
BATCH = st.fixed_dictionaries(
    {
        "concepts": st.lists(st.tuples(ID, st.sampled_from(["L1", "L2"])), max_size=4),
        "aliases": st.lists(st.tuples(st.one_of(ID, st.sampled_from(["t1", "T1 ", "t2"])), ID), max_size=4),
        "edges": st.lists(st.tuples(ID, ID), max_size=6),
    }
)
BATCHES = st.lists(BATCH, max_size=5)


def batches_of(raw: list[dict[str, Any]]) -> list[Any]:
    return [batch({"version": i + 1, **b}) for i, b in enumerate(raw)]


@settings(max_examples=300)
@given(BATCHES, st.randoms())
def test_view_invariants(raw: list[dict[str, Any]], rnd: random.Random) -> None:
    m = kb()
    batches = batches_of(raw)
    r = m.view(batches)
    requires = set(r.requires)
    # INV-KB-1: acyclic, no self pair, ends canonical
    canon = set(r.canonical.values())
    for a, b in requires:
        assert a != b
        assert {a, b} <= canon
        assert {a, b} <= set(r.concepts)
        assert not _reachable(requires - {(a, b)}, b, a)
    # INV-KB-2: order of the input does not matter; a prefix is the earlier version
    shuffled = list(batches)
    rnd.shuffle(shuffled)
    assert m.view(shuffled) == r
    if batches:
        assert m.view(batches[:-1]).version == len(batches) - 1
    # INV-KB-4: no chains, aliases point at canonical ids
    for i, c in r.canonical.items():
        assert r.canonical[c] == c, i
    assert set(r.aliases.values()) <= canon
    # INV-KB-3: every input item applied or dropped
    dropped = {(d.version, d.kind, d.item) for d in r.dropped}
    for b in batches:
        for cid, _ in b.concepts:
            assert cid in r.concepts
        for key, target in b.aliases:
            k = m.normalize(key)
            if (b.version, "alias", k) in dropped:
                continue
            if k in r.canonical:  # a merge
                assert r.canonical[k] == r.canonical[target]
            else:
                assert r.aliases[k] == r.canonical[target]
        for a, c in b.edges:
            if (b.version, "edge", (a, c)) not in dropped:
                assert (r.canonical[a], r.canonical[c]) in requires
    concepts_seen: set[str] = set()
    duplicates = [(d.version, d.item) for d in r.dropped if d.kind == "concept"]
    for b in sorted(batches, key=lambda x: x.version):
        for cid, _ in sorted(b.concepts):
            if cid in concepts_seen:
                assert (b.version, cid) in duplicates
            concepts_seen.add(cid)
