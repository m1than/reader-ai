"""SRV-KB revision 2, pure part: sector ids (FR-KB-13), finding shapes (FR-KB-14) and the book turned
around (FR-KB-19, VEC-KB-2). [unit]

@trace FR-KB-13 FR-KB-14 FR-KB-19 VEC-KB-2
"""

from __future__ import annotations

import uuid

import pytest

from .conftest import fixture, need


def test_sector_ids() -> None:
    m = need("reader.kb.model")
    for good in ("crypto", "crypto/hash", "crypto/ecc/signatures", "bip-32", "a1/b-2/c3"):
        assert m.is_sector_id(good), good
    for bad in (
        "",
        "Crypto",
        "crypto/",
        "/crypto",
        "a/b/c/d",
        "a//b",
        "a-",
        "-a",
        "a--b",
        "a b",
        "a_b",
        "a" * 97,
        "con:x",
        "top:a",
    ):
        assert not m.is_sector_id(bad), bad
    assert m.is_sector_id("a" * 96)
    assert m.parent("a") is None
    assert m.parent("a/b") == "a"
    assert m.parent("a/b/c") == "a/b"
    assert m.lineage("a/b/c") == ["a", "a/b", "a/b/c"]


def _new(m: object, **over: object) -> object:
    args: dict[str, object] = {
        "kind": "conclusion",
        "body": "A claim in my own words.",
        "origin": "learner",
        "citations": ["spn:" + "a" * 64 + ":p1:0-10"],
        "sectors": ["crypto"],
    }
    args.update(over)
    return m.NewFinding(**args)  # type: ignore[attr-defined]


def test_finding_shape() -> None:
    m = need("reader.kb.model")
    assert m.shape_ok(_new(m))
    assert m.shape_ok(_new(m, body=" x " * 1 + "y" * 236))
    assert m.shape_ok(_new(m, origin="pipeline", verified=True, credibility=1))
    assert m.shape_ok(_new(m, lesson_id=uuid.uuid4(), cell_id="c" * 128))
    bad = [
        {"kind": "rumour"},
        {"origin": "web"},
        {"body": "   "},
        {"body": "x" * 241},
        {"body": "a\x00b"},
        {"citations": []},
        {"citations": ["s"] * 9},
        {"citations": ["x", "x"]},
        {"sectors": []},
        {"sectors": ["a", "b", "c", "d", "e"]},
        {"sectors": ["Bad"]},
        {"sectors": ["a", "a"]},
        {"concepts": ["con:a"] * 11},
        {"verified": True},
        {"credibility": 0},
        {"credibility": 7},
        {"credibility": True},
        {"cell_id": "c"},
        {"lesson_id": uuid.uuid4(), "cell_id": "c" * 129},
        {"lesson_id": uuid.uuid4(), "cell_id": ""},
    ]
    for over in bad:
        assert not m.shape_ok(_new(m, **over)), over
    assert m.INITIAL_STATUS == {
        "pipeline": "proposed",
        "mcp": "proposed",
        "tutor": "reviewed",
        "learner": "reviewed",
    }
    assert m.AUTHOR == {"pipeline": "agent", "mcp": "agent", "tutor": "learner", "learner": "learner"}


@pytest.mark.parametrize("case", fixture("turned.yaml")["cases"], ids=lambda c: c["name"])
def test_turned_vector(case: dict) -> None:  # type: ignore[type-arg]
    m = need("reader.kb.model")
    sections = [m.Section(seq, level, title, page) for seq, level, title, page in case["sections"]]
    findings = [
        m.Cited(frozenset(f["pages"]), tuple(f["sectors"]), tuple(f["concepts"])) for f in case["findings"]
    ]
    rows = m.turn(
        sections,
        case["last_page"],
        findings,
        case["states"],
        [tuple(p) for p in case["requires"]],
        case["concept_sectors"],
    )
    got = [
        {
            "seq": r.seq,
            "pages": None if r.pages is None else list(r.pages),
            "findings": r.findings,
            "sectors": list(r.sectors),
            "concepts": list(r.concepts),
            "mark": r.mark,
            "missing": [{"concept": x.concept, "sectors": list(x.sectors)} for x in r.missing],
        }
        for r in rows
    ]
    assert got == case["expect"]
    assert [r.title for r in rows] == [s[2] for s in case["sections"]]
