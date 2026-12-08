"""SRV-TUTOR goal_tutor_revision [unit]: the M3 arm, the goal key and its sizing, the goal prompt file, the
closing question's parse and check (ADR-0046 D4, D9).

@trace FR-TUTOR-23 FR-TUTOR-24 VEC-TUTOR-10 FR-TUTOR-6 FR-TUTOR-8 INV-TUTOR-3
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

import pytest

from .conftest import REPO, bounds, fixture, need, spec

GOAL = fixture("goal.yaml")
ANSWERS = fixture("answers.yaml")


def _spans(texts: list[str]) -> list[Any]:
    answer = need("reader.tutor.answer")
    return [answer.Span(f"{'a' * 64}:{i}", 1, t) for i, t in enumerate(texts)]


def _sent() -> list[Any]:
    answer = need("reader.tutor.answer")
    return [answer.Source(a, v["span"], v["page"], v["text"], v["quote_sha256"]) for a, v in ANSWERS["sent"].items()]


def _goal(statement: str, where: str = "", how: str = "") -> Any:
    return need("reader.tutor.goal").GoalKey(statement, where, how)


def _size(text: str) -> int:
    return len(text.encode("utf-8"))


# ---- (a) the arm


@pytest.mark.parametrize("case", GOAL["arms"], ids=lambda c: c["question_id"])
def test_arms(case: dict[str, Any]) -> None:
    import uuid

    goal = need("reader.tutor.goal")
    assert hashlib.sha256(case["question_id"].encode()).digest()[-1] == case["last_byte"]
    assert goal.arm(uuid.UUID(case["question_id"])) == case["arm"]
    assert goal.arm(case["question_id"]) == case["arm"]


def test_the_switch_ships_off() -> None:
    params = need("reader.tutor.params")
    assert params.GOAL_FRAMING == bounds()["goal_framing"] == "off"
    assert params.CLOSING_QUESTION_CHARS_MAX == bounds()["closing_question_chars_max"] == 300
    assert params.SYSTEM_BYTES_MAX == bounds()["system_bytes_max"] == 2500


@pytest.mark.parametrize(
    ("kind", "allowed"),
    [(None, True), ("explain", True), ("tradeoff", True), ("check", False), ("diagnostic", False),
     ("principle_pair", False)],
)
def test_graded_and_principle_cells_never_get_the_goal(kind: str | None, allowed: bool) -> None:
    goal = need("reader.tutor.goal")
    assert goal.cell_allows_goal(kind) is allowed


# ---- (c), (d) the key and its sizing


@pytest.mark.parametrize("case", GOAL["prompt"], ids=lambda c: c["name"])
def test_goal_key_order_and_value(case: dict[str, Any]) -> None:
    answer = need("reader.tutor.answer")
    g = case["goal"]
    prompt = answer.build_prompt("q", answer.Cell("c", "explain", "t"), _spans(["a b"]),
                                 _goal(g["statement"], g["use_where"], g["use_how"]))
    doc = json.loads(prompt.text)
    assert list(doc) == ["question", "cell", "goal", "sources"]
    assert doc["goal"] == case["expect"]
    assert prompt.goal_sent is True
    assert len(doc["sources"]) == 1  # the goal adds no source and no alias (INV-TUTOR-3)


def test_without_a_goal_the_document_is_unchanged() -> None:
    answer = need("reader.tutor.answer")
    spans = _spans(["first", "second"])
    cell = answer.Cell("c", "explain", "text")
    plain = answer.build_prompt("q", cell, spans)
    assert answer.build_prompt("q", cell, spans, None).text == plain.text
    assert "goal" not in json.loads(plain.text)
    assert plain.goal_sent is False


def test_the_goal_is_cut_first_and_never_shrinks_question_or_cell() -> None:
    answer = need("reader.tutor.answer")
    params = need("reader.tutor.params")
    question, cell_text = "q" * 2900, "c" * 4000
    goal = _goal("\u0001" * 600, "\u0002" * 300, "\u0003" * 300)  # 6 bytes each once escaped
    prompt = answer.build_prompt(question, answer.Cell("c", "explain", cell_text), _spans(["a"]), goal)
    doc = json.loads(prompt.text)
    assert doc["question"] == question and doc["cell"]["text"] == cell_text
    without_sources = json.dumps({k: v for k, v in doc.items() if k != "sources"}, ensure_ascii=False)
    assert _size(without_sources) <= params.QUESTION_CELL_BYTES_MAX + len(', "sources": []')
    # About 1 KB is left for the goal: how and where are cut away (use null), the statement is cut, not emptied.
    assert doc["goal"]["use"] is None
    assert 0 < len(doc["goal"]["statement"]) < 600


def test_cut_order_how_then_where_then_statement() -> None:
    answer = need("reader.tutor.answer")
    big = "\u0001" * 4000
    # Only `how` is over: the statement and where survive whole.
    p = json.loads(answer.build_prompt("q", None, _spans(["a"]), _goal("S", "W", big)).text)
    assert p["goal"]["statement"] == "S" and p["goal"]["use"]["where"] == "W"
    assert 0 < len(p["goal"]["use"]["how"]) < 4000
    # With question and cell at their caps about 0.9 KB is left: how is cut, where and the statement are whole.
    p = json.loads(answer.build_prompt("q" * 3000, answer.Cell("c", "explain", "x" * 4000), _spans(["a"]),
                                       _goal("S", "W" * 10, "\u0001" * 4000)).text)
    assert p["question"] == "q" * 3000 and p["cell"]["text"] == "x" * 4000
    assert p["goal"]["statement"] == "S" and p["goal"]["use"]["where"] == "W" * 10
    assert 0 < len(p["goal"]["use"]["how"]) < 4000


def test_a_statement_cut_to_nothing_sends_no_goal() -> None:
    answer = need("reader.tutor.answer")
    question, cell = "q" * 3000, answer.Cell("c", "explain", "\u0002" * 4000)
    spans = _spans(["a"])
    prompt = answer.build_prompt(question, cell, spans, _goal("\u0001" * 4000, "w", "h"))
    assert prompt.goal_sent is False
    assert prompt.text == answer.build_prompt(question, cell, spans).text


def test_goal_injection_stays_one_string_value() -> None:
    answer = need("reader.tutor.answer")
    case = next(c for c in GOAL["prompt"] if c["name"] == "injection")
    g = case["goal"]
    prompt = answer.build_prompt("q", None, _spans(["a b"]), _goal(g["statement"], g["use_where"], g["use_how"]))
    doc = json.loads(prompt.text)
    assert doc["goal"] == case["expect"]
    assert [s["id"] for s in doc["sources"]] == ["s1"] and doc["sources"][0]["text"] == "a b"
    assert [s.alias for s in prompt.sources] == ["s1"]


# ---- (e) the goal prompt file


def test_goal_prompt_file() -> None:
    goal = need("reader.tutor.goal")
    answer = need("reader.tutor.answer")
    params = need("reader.tutor.params")
    pin = spec()["goal_tutor_revision"]["prompt"]
    path = REPO / pin["file"]
    assert goal.SYSTEM_PROMPT == path.resolve()
    data = path.read_bytes()
    assert len(data) == pin["bytes"] <= params.SYSTEM_BYTES_MAX
    assert hashlib.sha256(data).hexdigest() == pin["sha256"]
    text, sha = goal.system_prompt()
    assert (text, sha) == (data.decode("utf-8"), pin["sha256"])
    assert "The goal is never a source" in text and '"closing_question"' in text
    assert "Never use the goal's words in a block." in text and "Ask, never assert." in text
    # answer-v2 stays the prompt of every question without a goal.
    v2 = spec()["tutor_partial_v2"]["prompt"]
    assert answer.system_prompt()[1] == v2["sha256"]
    derived = REPO / pin["derived_from"]["file"]
    assert hashlib.sha256(derived.read_bytes()).hexdigest() == pin["derived_from"]["sha256"]


# ---- FR-TUTOR-24 the closing question


def _value(case: dict[str, Any]) -> Any:
    if "repeat" in case:
        text, count, suffix = case["repeat"]
        return text * count + suffix
    return case["value"]


def _output(case: dict[str, Any], with_key: bool) -> str:
    out: dict[str, Any] = {"blocks": [GOAL["closing"]["block"]], "insufficient": case.get("insufficient", False)}
    if with_key:
        out["closing_question"] = _value(case)
    return json.dumps(out, ensure_ascii=False)


@pytest.mark.parametrize("case", GOAL["closing"]["cases"], ids=lambda c: c["name"])
def test_closing_question_cases(case: dict[str, Any]) -> None:
    answer = need("reader.tutor.answer")
    goal = need("reader.tutor.goal")
    sent = _sent()
    parsed = answer.parse(_output(case, True), allow_closing=True)
    checked = answer.check(parsed, sent)
    kept = goal.closing_question(parsed.get("closing_question"), checked, sent)
    plain = answer.check(answer.parse(_output(case, False)), sent)
    assert (checked.outcome, checked.grounded) == (plain.outcome, plain.grounded)
    if case["expect"] == "kept":
        assert kept == case.get("stored", _value(case).strip())
    else:
        assert kept is None


def test_the_key_without_a_goal_is_output_invalid() -> None:
    answer = need("reader.tutor.answer")
    errors = need("reader.tutor.errors")
    out = {"blocks": [GOAL["closing"]["block"]], "insufficient": False,
           "closing_question": GOAL["closing"]["without_goal"]["value"]}
    with pytest.raises(errors.TutorTransient) as failure:
        answer.parse(json.dumps(out))
    assert failure.value.code == "output_invalid"
    with pytest.raises(errors.TutorTransient):
        answer.parse(json.dumps({**out, "other": 1}), allow_closing=True)
