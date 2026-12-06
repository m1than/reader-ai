"""SRV-LESSON graded cells and their pure reads, without a database (graded_cells_revision).

@trace FR-LESSON-33 FR-LESSON-34 VEC-LESSON-4 FR-LESSON-1
"""

from __future__ import annotations

import copy
import json
from typing import Any

from ruamel.yaml import YAML

from .conftest import F01, FIXTURES, apply_ops, cases, need


def graded() -> dict[str, Any]:
    data: dict[str, Any] = YAML(typ="safe").load((FIXTURES / "graded.yaml").read_text(encoding="utf-8"))
    return data


def graded_bytes() -> bytes:
    return json.dumps(apply_ops(json.loads(F01), graded()["ops"]), ensure_ascii=False).encode("utf-8")


def _code(data: bytes) -> str | None:
    schema = need("reader.lessons.schema")
    try:
        schema.validate(data)
    except schema.LessonWriteError as error:
        return str(error.code)
    return None


def as_dict(item: Any) -> dict[str, Any]:
    return {
        "cell_id": item.cell_id,
        "cell_index": item.cell_index,
        "item_id": item.item_id,
        "item_index": item.item_index,
        "cell_kind": item.cell_kind,
        "answer_type": item.answer_type,
        "concepts": list(item.concepts),
        "answer": item.answer,
    }


def test_vector_items_and_meta() -> None:
    schema = need("reader.lessons.schema")
    notebook = schema.validate(graded_bytes()).notebook
    expected = graded()["expected"]
    items = schema.graded_items(notebook)
    assert [as_dict(i) for i in items] == expected["items"]
    assert all(isinstance(i.concepts, tuple) for i in items)
    teaches, language = schema.lesson_meta(notebook)
    assert teaches == tuple(expected["teaches"])
    assert language == expected["language"]


def test_f01_has_no_graded_item() -> None:
    schema = need("reader.lessons.schema")
    notebook = schema.validate(F01).notebook
    expected = graded()["f01_expected"]
    assert schema.graded_items(notebook) == expected["items"]
    assert schema.lesson_meta(notebook) == (tuple(expected["teaches"]), expected["language"])


def test_graded_positions_come_from_the_schema() -> None:
    """Code names no kind: the graded-item locations are the schema's `x-graded-items` map."""
    schema = need("reader.lessons.schema")
    vector = json.loads((FIXTURES / "cell.schema.json").read_text(encoding="utf-8"))
    assert vector["x-graded-items"] == {"diagnostic": "questions", "check": "items", "recall": "$cell"}
    assert vector["x-cell-type"]["check"] == "markdown"
    assert vector["x-graded-items"] == schema.GRADED_ITEMS


def _check_doc() -> dict[str, Any]:
    case = next(c for c in cases()["cases"] if c["id"] == "graded-check")
    doc: dict[str, Any] = apply_ops(json.loads(F01), case["ops"])
    return doc


def test_check_item_count_bounds() -> None:
    """FR-LESSON-33: a check cell holds 1-20 items."""
    doc = _check_doc()
    template = doc["cells"][10]["metadata"]["reader"]["items"][0]
    for count, code in ((20, None), (21, "cell_schema")):
        many = copy.deepcopy(doc)
        many["cells"][10]["metadata"]["reader"]["items"] = [dict(template, id=f"k{i}") for i in range(count)]
        assert _code(json.dumps(many, ensure_ascii=False).encode()) == code, count


def test_exact_value_length_bound() -> None:
    """FR-LESSON-33: an exact value holds 1-200 characters (SRV-LEARNER exact_answer_chars)."""
    for length, code in ((200, None), (201, "cell_schema")):
        doc = _check_doc()
        doc["cells"][10]["metadata"]["reader"]["items"][2]["answer"]["values"] = ["я" * length]
        assert _code(json.dumps(doc, ensure_ascii=False).encode()) == code, length


def test_choice_option_count_bound() -> None:
    """FR-LESSON-33: a choice answer has 2-10 options."""
    for count, code in ((10, None), (11, "cell_schema")):
        doc = _check_doc()
        answer = doc["cells"][10]["metadata"]["reader"]["items"][0]["answer"]
        answer["options"] = [f"option {i}" for i in range(count)]
        assert _code(json.dumps(doc, ensure_ascii=False).encode()) == code, count


def test_several_check_cells_validate() -> None:
    """FR-LESSON-33: one check cell per lesson is a compile rule, not a write refusal; ids may repeat across
    cells."""
    schema = need("reader.lessons.schema")
    doc = _check_doc()
    second = copy.deepcopy(doc["cells"][10])
    second["id"] = "f01-check-2"
    doc["cells"].append(second)
    notebook = schema.validate(json.dumps(doc, ensure_ascii=False).encode()).notebook
    pairs = [(i.cell_id, i.item_id) for i in schema.graded_items(notebook) if i.cell_kind == "check"]
    assert pairs == [(c, k) for c in ("f01-check", "f01-check-2") for k in ("k1", "k2", "k3", "k4")]
