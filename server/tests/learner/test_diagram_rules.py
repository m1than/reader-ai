"""SRV-LEARNER rules_version 2 for diagrams (FR-LEARNER-1, VEC-LEARNER-1): graph counts, graph minutes and the
diagram roles, and refusals of malformed copies. [unit]

Red until the fixture and `rules.load` carry the v2 keys (ADR-0047 D3, D4, D5).

@trace FR-LEARNER-1 VEC-LEARNER-1
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml import YAML

from .conftest import FIXTURES, need


def raw_fixture() -> Any:
    return YAML(typ="safe", pure=True).load((FIXTURES / "rules.yaml").read_text(encoding="utf-8"))


def write_copy(tmp_path: Path, raw: Any) -> Path:
    path = tmp_path / "rules.yaml"
    with path.open("w", encoding="utf-8") as out:
        YAML(typ="safe", pure=True).dump(raw, out)
    return path


def test_v2_values_load() -> None:
    rules = need("reader.learner.rules").load(FIXTURES / "rules.yaml")
    assert rules.rules_version == 2
    assert "graph" in rules.counted.answer_types  # ADR-0047 D3
    assert rules.review.minutes_by_type == {"graph": 3}  # ADR-0047 D4
    assert rules.diagram_roles == {  # ADR-0047 D5
        "new": "worked",
        "learning": "completion",
        "gap": "draw",
        "mastered": "none",
        "disputed": "worked",
    }


def test_v2_fixture_is_the_runtime_file() -> None:
    rules_mod = need("reader.learner.rules")
    assert rules_mod.RULES_FILE.read_bytes() == (FIXTURES / "rules.yaml").read_bytes()


CASES = [
    ("role outside the list", lambda raw: raw["diagram_roles"].update({"gap": "sketch"})),
    ("a missing state", lambda raw: raw["diagram_roles"].pop("disputed")),
    ("an unknown answer type", lambda raw: raw["review"]["minutes_by_type"].update({"essay": 2})),
    ("a weight of 0", lambda raw: raw["review"]["minutes_by_type"].update({"graph": 0})),
]


@pytest.mark.parametrize(("name", "mutate"), CASES, ids=[c[0] for c in CASES])
def test_load_refuses_malformed_v2_copies(tmp_path: Path, name: str, mutate: Any) -> None:
    rules_mod = need("reader.learner.rules")
    raw = raw_fixture()
    mutate(raw)
    with pytest.raises(rules_mod.RulesError):
        rules_mod.load(write_copy(tmp_path, raw))


def test_altered_graph_weight_and_role_drive_the_minutes_and_roles(tmp_path: Path) -> None:
    """FR-LEARNER-27 and FR-LEARNER-25 follow the copy they are given, not the runtime file."""
    rules_mod = need("reader.learner.rules")
    raw = raw_fixture()
    raw["review"]["minutes_by_type"]["graph"] = 5
    raw["diagram_roles"]["gap"] = "worked"
    rules = rules_mod.load(write_copy(tmp_path, raw))
    serve = need("reader.learner.serve")
    state = need("reader.learner.state")
    gap = state.ConceptState("gap", 0, 0, 0, None, None, None)
    assert rules.review.minutes_by_type["graph"] == 5
    assert serve.role(gap, True, True, rules) == "worked"
