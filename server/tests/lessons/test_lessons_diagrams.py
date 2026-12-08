"""SRV-LESSON diagrams without a database: the notebook checks (FR-LESSON-1 step 7d, FR-LESSON-33), the graded and
diagram reads (FR-LESSON-34) and the Mermaid fallback (FR-LESSON-36), over VEC-LESSON-5
(spec/fixtures/SRV-LESSON/diagrams.yaml) and VEC-DIAGRAM-1 (spec/fixtures/WEB-DIAGRAM/specs.json). [unit]

Red until `reader.lessons.schema` has `with_fallbacks`, `parse_fallback`, `cell_diagrams` and the diagram checks
(ADR-0047 D2, D3).

@trace FR-LESSON-1 FR-LESSON-33 FR-LESSON-34 FR-LESSON-36 VEC-LESSON-1 VEC-LESSON-5
"""

from __future__ import annotations

import copy
import json
from typing import Any

import pytest
from ruamel.yaml import YAML

from .conftest import F01, FIXTURES, REPO, apply_ops, need

VEC: dict[str, Any] = YAML(typ="safe", pure=True).load((FIXTURES / "diagrams.yaml").read_text(encoding="utf-8"))
DIAG_SPECS: dict[str, Any] = json.loads((REPO / "spec" / "fixtures" / "WEB-DIAGRAM" / "specs.json").read_text("utf-8"))
EXPLAIN = 2  # cell index of f01-explain in F01


def base_doc() -> dict[str, Any]:
    return apply_ops(json.loads(F01), VEC["base_ops"])


def data_of(doc: dict[str, Any]) -> bytes:
    return json.dumps(doc, ensure_ascii=False).encode("utf-8")


@pytest.mark.parametrize("case", VEC["cases"], ids=lambda c: c["id"])
def test_write_cases_vec_lesson_5(case: dict[str, Any]) -> None:
    schema = need("reader.lessons.schema")
    doc = apply_ops(base_doc(), case["ops"])
    try:
        schema.validate(data_of(doc))
        code = None
    except schema.LessonWriteError as error:
        code = error.code
    assert code == case["write"]


@pytest.mark.parametrize("spec", DIAG_SPECS["valid"].values(), ids=list(DIAG_SPECS["valid"]))
def test_valid_diagram_specs_validate_in_a_notebook_that_names_none(spec: dict[str, Any]) -> None:
    schema = need("reader.lessons.schema")
    doc = json.loads(F01)
    doc["metadata"]["reader"]["diagrams"] = [copy.deepcopy(spec)]
    schema.validate(data_of(doc))  # no LessonWriteError


@pytest.mark.parametrize("case", DIAG_SPECS["invalid"], ids=[c["name"] for c in DIAG_SPECS["invalid"]])
def test_invalid_diagram_specs_are_cell_schema(case: dict[str, Any]) -> None:
    schema = need("reader.lessons.schema")
    doc = json.loads(F01)
    doc["metadata"]["reader"]["diagrams"] = [copy.deepcopy(case["spec"])]
    with pytest.raises(schema.LessonWriteError) as refused:
        schema.validate(data_of(doc))
    assert refused.value.code == "cell_schema"


def _joined(source: Any) -> str:
    return "".join(source) if isinstance(source, list) else str(source)


def test_golden_block_is_written_after_the_cell_source() -> None:
    schema = need("reader.lessons.schema")
    out = schema.with_fallbacks(base_doc())
    expected = _joined(json.loads(F01)["cells"][EXPLAIN]["source"]) + "\n\n" + VEC["expected"]["block"]
    assert out["cells"][EXPLAIN]["source"] == expected


@pytest.mark.parametrize("case", VEC["sources"], ids=lambda c: c["name"])
def test_fallback_sources_vec_lesson_5(case: dict[str, Any]) -> None:
    schema = need("reader.lessons.schema")
    doc = base_doc()
    cell = doc["cells"][EXPLAIN]
    cell["source"] = case["source"]
    if case["shows"] is None:
        cell["metadata"]["reader"].pop("diagram", None)
    else:
        cell["metadata"]["reader"]["diagram"] = case["shows"]
    out = schema.with_fallbacks(doc)
    assert out["cells"][EXPLAIN]["source"] == case["stored"].replace("{block}", VEC["expected"]["block"])
    # FR-LESSON-36: idempotent, and one application reaches the fixed point
    assert schema.with_fallbacks(out) == out


def test_code_cell_with_the_fence_is_untouched() -> None:
    schema = need("reader.lessons.schema")
    doc = base_doc()
    code_index = next(i for i, c in enumerate(doc["cells"]) if c["cell_type"] == "code")
    fence = "FENCE = '''\n```mermaid reader-diagram\nflowchart LR\n```\n'''"
    doc["cells"][code_index]["source"] = fence
    assert schema.with_fallbacks(doc)["cells"][code_index]["source"] == fence


@pytest.mark.parametrize("label", [e["label"] for e in VEC["escapes"]])
def test_escapes_vec_lesson_5(label: str) -> None:
    schema = need("reader.lessons.schema")
    written = next(e["written"] for e in VEC["escapes"] if e["label"] == label)
    doc = base_doc()
    doc["metadata"]["reader"]["diagrams"] = [
        {
            "id": "dia:esc",
            "nodes": [{"id": "a", "label": label}, {"id": "b", "label": "B"}],
            "edges": [{"id": "e", "from": "a", "to": "b", "rel": "causes", "cite": "spn:" + "0" * 63 + "1:p2:0-10"}],
        }
    ]
    doc["cells"][EXPLAIN]["metadata"]["reader"]["diagram"] = "dia:esc"
    out = schema.with_fallbacks(doc)["cells"][EXPLAIN]["source"]
    assert f'  n1["{written}"]' in out


def test_parse_fallback_reads_the_golden_block_back() -> None:
    schema = need("reader.lessons.schema")
    labels, edges = schema.parse_fallback(VEC["expected"]["block"])
    assert list(labels) == VEC["expected"]["parsed"]["labels"]
    assert [tuple(e) for e in edges] == [tuple(e) for e in VEC["expected"]["parsed"]["edges"]]


def test_graded_items_carry_the_graph_key_of_the_item() -> None:
    schema = need("reader.lessons.schema")
    items = {(i.cell_id, i.item_id): i for i in schema.graded_items(base_doc())}
    for want in VEC["expected"]["graph_items"]:
        got = items[(want["cell_id"], want["item_id"])].graph
        if want["graph"] is None:
            assert got is None
        else:
            nodes, key = got
            assert list(nodes) == want["graph"]["nodes"]
            assert [list(p) for p in key] == want["graph"]["key"]


def test_cell_diagrams_show_the_explain_diagram_and_not_the_graph_items() -> None:
    schema = need("reader.lessons.schema")
    shown = schema.cell_diagrams(base_doc())
    assert [d.diagram_id for d in shown] == ["dia:fork"]
    want = VEC["expected"]["cell_diagrams"][0]
    diagram = shown[0]
    assert diagram.cell_id == want["cell_id"]
    assert diagram.concept == want["concept"]
    assert list(diagram.nodes) == want["nodes"]
    assert [list(e) for e in diagram.edges] == want["edges"]
    assert list(diagram.blank) == want["blank"]


def test_graph_item_diagram_is_shown_by_no_cell() -> None:
    """FR-LESSON-34: a diagram a graph item names is in no cell's diagrams (FR-LESSON-33)."""
    schema = need("reader.lessons.schema")
    assert all(d.diagram_id != "dia:graph" for d in schema.cell_diagrams(base_doc()))
