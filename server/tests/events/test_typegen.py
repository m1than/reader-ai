"""SRV-EVENTS [unit]: the TypeScript event types are generated from the registry (FR-EVENTS-47).

Interpretation: `generate()` takes no argument and renders the integrated registry. The type-mapping cases
render a test-only registry through its documented keyword `generate(registry=...)`, so each mapping has its
own case.

@trace FR-EVENTS-47
"""

from __future__ import annotations

import types
from pathlib import Path
from typing import Any

import pytest

from .conftest import REPO, require_events

COMMITTED = REPO / "web" / "src" / "events" / "types.ts"


def _registry(annotation: Any, name: str = "test.field") -> Any:
    from pydantic import ConfigDict, create_model

    events = require_events()
    payload = create_model("P", __config__=ConfigDict(extra="forbid"), value=(annotation, ...))
    module = types.ModuleType("typegen_fake")
    kind = events.EventKind(name=name, payload=payload, notify=False)
    module.EVENT_KINDS = (kind,)  # type: ignore[attr-defined]
    return events.load_registry(modules=[module])


def _field_type(annotation: Any) -> str:
    from reader.events import typegen

    text = typegen.generate(registry=_registry(annotation))
    line = next(x for x in text.splitlines() if x.strip().startswith("value:"))
    return line.split("value:", 1)[1].strip().rstrip(";")


def test_committed_file_equals_generate() -> None:
    from reader.events import typegen

    assert COMMITTED.read_text(encoding="utf-8") == typegen.generate()


@pytest.mark.parametrize(
    ("annotation", "expected"),
    [
        (str, "string"),
        (int, "number"),
        (bool, "boolean"),
        ("UUID", "string"),
        ("Literal['a', 'b']", "'a' | 'b'"),
        (list[str], "string[]"),
        ("list[Literal['a', 'b']]", "('a' | 'b')[]"),
        (str | None, "string | null"),
        (list[str] | None, "string[] | null"),
    ],
    ids=["str", "int", "bool", "uuid", "literal", "list", "list of union", "optional", "optional list"],
)
def test_each_type_mapping(annotation: Any, expected: str) -> None:
    from typing import Literal
    from uuid import UUID

    namespace = {"UUID": UUID, "Literal": Literal}
    resolved = eval(annotation, namespace) if isinstance(annotation, str) else annotation  # noqa: S307
    assert _field_type(resolved) == expected


def test_the_empty_payload_is_record_of_never() -> None:
    from pydantic import ConfigDict, create_model

    from reader.events import typegen

    events = require_events()
    empty = create_model("E", __config__=ConfigDict(extra="forbid"))
    module = types.ModuleType("typegen_empty")
    kind = events.EventKind(name="test.empty", payload=empty, notify=False)
    module.EVENT_KINDS = (kind,)  # type: ignore[attr-defined]
    text = typegen.generate(registry=events.load_registry(modules=[module]))
    assert "Record<string, never>" in text


def test_check_exits_one_on_a_changed_file(tmp_path: Path, monkeypatch: Any) -> None:
    from reader.events import typegen

    changed = tmp_path / "types.ts"
    changed.write_text("// stale\n", encoding="utf-8")
    monkeypatch.setattr(typegen, "OUTPUT", changed)
    assert typegen.main(["--check"]) == 1
    assert typegen.main(["--write"]) == 0
    assert changed.read_text(encoding="utf-8") == typegen.generate()
    assert typegen.main(["--check"]) == 0
