"""SRV-GOAL FR-GOAL-1: the intake script as data (VEC-GOAL-1). [unit]

@trace FR-GOAL-1 VEC-GOAL-1
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml import YAML

from .conftest import FIXTURES, REPO, fixture, need

RUNTIME = REPO / "server" / "src" / "reader" / "goal" / "intake.yaml"


def test_runtime_file_equals_the_fixture() -> None:
    need("reader.goal.script")
    assert RUNTIME.read_bytes() == (FIXTURES / "intake.yaml").read_bytes()


def test_load_reads_every_slot_and_cap() -> None:
    script = need("reader.goal.script").load()
    assert [s.id for s in script.slots] == [f"Q{i}" for i in range(9)]
    assert [s.kind for s in script.slots] == [
        "frame", "text", "text", "text", "text", "form", "pick", "text", "confirm",
    ]
    by_id = {s.id: s for s in script.slots}
    assert {k: by_id[k].probe_cap for k in ("Q1", "Q2", "Q3", "Q4", "Q7")} == {
        "Q1": 2, "Q2": 1, "Q3": 1, "Q4": 1, "Q7": 1,
    }
    assert [k for k in ("Q1", "Q2", "Q3", "Q4", "Q6", "Q7") if by_id[k].skippable] == ["Q4", "Q6", "Q7"]
    assert script.caps.learner_turns == 12
    assert script.caps.active_seconds == 480
    assert script.caps.deadline_s == 10
    assert script.caps.probe_chars == 300
    assert script.caps.statement_chars == 500
    assert script.caps.answer_chars == 500
    assert script.caps.redo_max == 3


def _write(tmp: Path, data: Any) -> Path:
    path = tmp / "intake.yaml"
    yaml = YAML()
    with path.open("w", encoding="utf-8") as f:
        yaml.dump(data, f)
    return path


def _slot(data: dict[str, Any], sid: str) -> dict[str, Any]:
    found: dict[str, Any] = next(s for s in data["slots"] if s["id"] == sid)
    return found


MUTATIONS: list[tuple[str, Any]] = [
    ("unknown top key", lambda d: d.__setitem__("extra", 1)),
    ("missing caps", lambda d: d.pop("caps")),
    ("slot order", lambda d: d["slots"].insert(1, d["slots"].pop(2))),
    ("wrong kind", lambda d: _slot(d, "Q5").__setitem__("kind", "text")),
    ("probe count", lambda d: _slot(d, "Q1")["scripted_probes"]["ru"].pop()),
    ("missing language", lambda d: _slot(d, "Q2")["question"].pop("en")),
    ("probe without question mark", lambda d: _slot(d, "Q3")["scripted_probes"]["en"].__setitem__(0, "Tell me.")),
    ("probe with two marks", lambda d: _slot(d, "Q4")["scripted_probes"]["ru"].__setitem__(0, "Что? Где?")),
    ("question too long", lambda d: _slot(d, "Q7")["question"].__setitem__("en", "a" * 301)),
    ("fills target", lambda d: _slot(d, "Q1")["fills"].__setitem__("probes", "goal_kind")),
    ("chips value", lambda d: _slot(d, "Q2").__setitem__("chips", "focus_lessons")),
    ("template placeholder", lambda d: d["summary_template"][0].__setitem__("ru", "Цель: {Q1}.")),
]


@pytest.mark.parametrize(("name", "mutate"), MUTATIONS, ids=[m[0] for m in MUTATIONS])
def test_load_refuses_each_mutation(tmp_path: Path, name: str, mutate: Any) -> None:
    script = need("reader.goal.script")
    data = copy.deepcopy(fixture("intake.yaml"))
    mutate(data)
    with pytest.raises(script.ScriptError):
        script.load(_write(tmp_path, data))


def test_the_machine_follows_a_script_copy_with_other_caps(tmp_path: Path) -> None:
    script = need("reader.goal.script")
    machine = need("reader.goal.machine")
    data = copy.deepcopy(fixture("intake.yaml"))
    data["caps"]["learner_turns"] = 2
    s = script.load(_write(tmp_path, data))
    st = machine.start(s, has_course=True, consent=False)
    st = machine.advance(st, {"answer": "Q1", "seconds": 1})
    assert machine.describe(st) == "ask Q1.1 script t=1 c=0"
    st = machine.advance(st, {"answer": "Q1", "seconds": 1})
    assert machine.describe(st) == "summary Q8.0 template t=2 c=0 cap=turns"
