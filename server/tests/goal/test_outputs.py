"""SRV-GOAL FR-GOAL-8: model output validation and its JSON Schemas (VEC-GOAL-3). [unit]

@trace FR-GOAL-8 VEC-GOAL-3
"""

from __future__ import annotations

import json
from typing import Any

import jsonschema
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from .conftest import FIXTURES, fixture, need

CASES: list[dict[str, Any]] = fixture("outputs.yaml")["cases"]
SCHEMAS = {k: json.loads((FIXTURES / f"{k}.schema.json").read_text(encoding="utf-8")) for k in ("probe", "summary")}


def reply_of(case: dict[str, Any]) -> str:
    if "build" in case:
        b = case["build"]
        value = b["fill"] * (b["length"] - len(b["end"])) + b["end"]
        return json.dumps({b["key"]: value}, ensure_ascii=False)
    text: str = case["reply"]
    return text


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_vector_case(case: dict[str, Any]) -> None:
    outputs = need("reader.goal.outputs")
    codes, value = outputs.check(case["kind"], reply_of(case))
    assert list(codes) == case["codes"]
    if "value" in case:
        assert value == (outputs.DONE if case["value"] == "done" else case["value"])
    if codes:
        assert value is None


@pytest.mark.parametrize("case", [c for c in CASES if c["codes"] != ["json_parse"]], ids=lambda c: c["id"])
def test_schema_agrees_with_the_codes(case: dict[str, Any]) -> None:
    need("reader.goal.outputs")
    raw = reply_of(case).strip()
    if raw.startswith("```"):
        raw = raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    obj = json.loads(raw)
    valid = jsonschema.Draft202012Validator(SCHEMAS[case["kind"]]).is_valid(obj)
    assert valid == (case["codes"] == [])


TEXT = st.text(alphabet=st.sampled_from(list("аб? .\n\t\x07\x1f\"\\\ud800")), max_size=320)
OBJ = st.one_of(
    st.builds(lambda t: {"probe": t}, TEXT),
    st.builds(lambda t: {"statement": t}, TEXT),
    st.builds(lambda v: {"done": v}, st.one_of(st.booleans(), st.integers(0, 2), st.text(max_size=3))),
    st.builds(lambda t: {"probe": t, "x": 1}, TEXT),
)


@settings(max_examples=300, deadline=None)
@given(obj=OBJ, kind=st.sampled_from(["probe", "summary"]))
def test_schema_and_codes_agree_on_random_objects(obj: dict[str, Any], kind: str) -> None:
    outputs = need("reader.goal.outputs")
    codes, _ = outputs.check(kind, json.dumps(obj, ensure_ascii=False))
    assert jsonschema.Draft202012Validator(SCHEMAS[kind]).is_valid(obj) == (list(codes) == [])
