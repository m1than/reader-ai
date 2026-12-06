"""pack-links spike: the shared model of a pair link run (ADR-0039 B2, B4). Not imported by shipped code.

A material has base packs (one per parse version). A pack's spans and their concept mentions are a pure function
of (material, version), so a rebuild (a new parse version) is a new base pack whose spans may differ. A pair run
for the unordered pair {P, Q} sees only P, Q and the owner-approved concept set (B2): blocking by shared concept
(B4 step 3), a symmetric top-m similarity cut (step 4), then the link judge (step 5) replayed from the recorded
outputs in `recorded.json`, keyed by (pair input hash, judge@version). A missing key is an error: no model call
exists in this spike.
"""

from __future__ import annotations

import hashlib
import json
import random
from dataclasses import dataclass
from functools import cache
from pathlib import Path

JUDGE = "judge.link@v1"
M = 2  # top-m per span (initial value, B4)
TAU = 0.35  # cosine floor (initial value, B4)
LABELS = ("agrees", "contradicts", "refines", "supersedes", "none")
RECORDED = Path(__file__).with_name("recorded.json")

# Approved concept sets by version: version 2 merges the term concept `t-key` into `con:bip-32` (an alias merge,
# B2 "Concept identity across packs"), so every run whose blocking sees those concepts changes.
APPROVED: dict[int, dict[str, str]] = {
    1: {},
    2: {"t-key": "con:bip-32"},
}
# Concept families per material, so pack-level blocking matters: m0-m3 share the Bitcoin family; m4 and m5 share
# only the Ethereum family; m6 mentions only `t-key`, so it shares with m0-m3 only once approved set 2 merges
# `t-key` into `con:bip-32` (m0-m3 never mention `t-key`); m7 shares with nobody.
FAMILY: dict[str, tuple[str, ...]] = {
    **{m: ("con:bip-32", "con:bip-39", "con:bip-341", "con:ecdsa", "con:schnorr", "t-utxo", "t-fee", "t-mempool",
           "t-script") for m in ("m0", "m1", "m2", "m3")},
    "m4": ("con:eip-1559", "con:erc-20", "t-gas"),
    "m5": ("con:eip-1559", "con:erc-20", "t-gas"),
    "m6": ("t-key",),
    "m7": ("t-isolated",),
}


def h(*parts: object) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


@dataclass(frozen=True)
class Span:
    loc: str  # spn:<material>:p<page>:<start>-<end>, no pack id (P2)
    concepts: frozenset[str]


@dataclass(frozen=True)
class Pack:
    id: str
    material: str
    version: int
    spans: tuple[Span, ...]


@cache
def pack(material: str, version: int) -> Pack:
    """The base pack of a material at a parse version; offsets shift between versions (a converter upgrade)."""
    rng = random.Random(h("pack", material, version))
    spans = []
    for i in range(12):
        start = i * 100 + (version - 1) * 3 * (i % 2)
        family = FAMILY[material]
        chosen = frozenset(c for c in family if rng.random() < max(0.18, 1.5 / len(family)))
        spans.append(Span(f"spn:{material}:p{1 + i // 4}:{start}-{start + 90}", chosen))
    return Pack(h("base", material, version)[:16], material, version, tuple(spans))


def canon(concept: str, approved: int) -> str:
    return APPROVED[approved].get(concept, concept)


def shares(p: Pack, q: Pack, approved: int) -> bool:
    """Pack-level blocking (B2): a run exists only for a pair that shares at least one concept."""
    def concepts(x: Pack) -> set[str]:
        return {canon(c, approved) for s in x.spans for c in s.concepts}

    return bool(concepts(p) & concepts(q))


def sim(a: str, b: str) -> float:
    """A stand-in for the vector overlay's cosine: symmetric and deterministic per span pair."""
    lo, hi = sorted((a, b))
    return int(h("sim", lo, hi)[:8], 16) / 0xFFFFFFFF


def pair_input(a: Span, b: Span) -> str:
    lo, hi = sorted((a.loc, b.loc))
    return h("pair", lo, hi)


def candidates(p: Pack, q: Pack, approved: int) -> list[tuple[Span, Span]]:
    """B4 steps 3-4: span pairs sharing a canonical concept, kept if in the top m of either span with sim >= TAU."""
    block = [(a, b) for a in p.spans for b in q.spans
             if {canon(c, approved) for c in a.concepts} & {canon(c, approved) for c in b.concepts}]
    top: dict[str, set[str]] = {}
    for span in [*p.spans, *q.spans]:
        mine = [(sim(a.loc, b.loc), (a.loc, b.loc)) for a, b in block if span in (a, b)]
        top[span.loc] = {pair for _, pair in sorted(mine, key=lambda x: (-x[0], x[1]))[:M]}
    return sorted(((a, b) for a, b in block if sim(a.loc, b.loc) >= TAU
                   and ((a.loc, b.loc) in top[a.loc] or (a.loc, b.loc) in top[b.loc])),
                  key=lambda ab: (ab[0].loc, ab[1].loc))


@cache
def recorded() -> dict[str, str]:
    return dict(json.loads(RECORDED.read_text()))


Link = tuple[str, str, str]  # (lower locator, higher locator, label)


def run(p: Pack, q: Pack, approved: int) -> frozenset[Link]:
    """One pair run: its links. Depends only on P, Q and the approved set, never on order or a third pack."""
    out = set()
    for a, b in candidates(p, q, approved):
        label = recorded()[h(pair_input(a, b), JUDGE)]
        if label != "none":
            lo, hi = sorted((a.loc, b.loc))
            out.add((lo, hi, label))
    return frozenset(out)


def run_version(p: Pack, q: Pack, approved: int) -> str:
    """B2: the run version hashes both pack ids, the approved-set version and the builder version. The packs'
    profile, vector and concept-evidence overlay versions are not modelled (README, deviation 3)."""
    lo, hi = sorted((p.id, q.id))
    return h("run", lo, hi, approved, JUDGE, "builder@1")[:16]


def fresh(active: dict[str, Pack], approved: int) -> frozenset[Link]:
    """The reference: a fresh build of the same pack set."""
    packs = sorted(active.values(), key=lambda x: x.id)
    links: set[Link] = set()
    for i, p in enumerate(packs):
        for q in packs[i + 1:]:
            if shares(p, q, approved):
                links |= run(p, q, approved)
    return frozenset(links)
