"""SRV-EVENTS [unit]: the event registry as data (FR-EVENTS-40). Each refusal, the integrated list, and the
import order: `reader.events` imports no kind module, and a kind module may import `EventKind` without a
cycle.

Interpretation: a field typed `Secret` is refused at top level only (the spec's "at any depth" is tested with
a nested model, which is refused as a type before its fields are inspected).

@trace FR-EVENTS-40
"""

from __future__ import annotations

import subprocess
import sys
import types
from typing import Any

import pytest

from .conftest import require_events


def _module(*kinds: Any) -> types.ModuleType:
    module = types.ModuleType("fake_kinds")
    module.EVENT_KINDS = tuple(kinds)  # type: ignore[attr-defined]
    return module


def _payload(forbid: bool = True, **fields: Any) -> Any:
    from pydantic import ConfigDict, create_model

    # arbitrary_types_allowed: the `Secret` refusal case needs a model that holds a Secret field to be built.
    config = ConfigDict(extra="forbid" if forbid else "ignore", arbitrary_types_allowed=True)
    return create_model("P", __config__=config, **fields)


def _kind(name: str, payload: Any = None, notify: bool = False) -> Any:
    events = require_events()
    return events.EventKind(name=name, payload=payload or _payload(), notify=notify)


def _secret() -> Any:
    from reader.config import Secret

    return Secret


@pytest.mark.parametrize(
    ("modules", "code"),
    [
        (lambda: [_module(_kind("dev.ping"), _kind("dev.ping"))], "event_kind_duplicate"),
        (lambda: [_module(_kind("Dev.ping"))], "event_kind_name"),
        (lambda: [_module(_kind("dev"))], "event_kind_name"),
        (lambda: [_module(_kind("a." + "b" * 63))], "event_kind_name"),
        (lambda: [_module(_kind("a_b.c"), _kind("a.b_c"))], "event_kind_collision"),  # both `ABC`
        (lambda: [_module(_kind("dev.ping", _payload(forbid=False)))], "event_payload_not_forbid"),
        (lambda: [_module(_kind("dev.ping", _payload(token=(_secret(), ...))))], "secret_in_payload"),
        (lambda: [_module(_kind("dev.ping", _payload(x=(float, ...))))], "event_payload_type"),
        (lambda: [_module(_kind("dev.ping", _payload(x=(list[list[str]], ...))))], "event_payload_type"),
        (lambda: [_module(_kind("dev.ping", _payload(x=(dict[str, str], ...))))], "event_payload_type"),
    ],
    ids=[
        "duplicate",
        "uppercase",
        "no dot",
        "too long",
        "pascal collision",
        "payload not forbid",
        "secret field",
        "float",
        "list of lists",
        "mapping",
    ],
)
def test_each_refusal_of_load_registry_has_its_code(modules: Any, code: str) -> None:
    events = require_events()
    with pytest.raises(events.EventError) as caught:
        events.load_registry(modules=modules())
    assert caught.value.code == code


def test_nested_model_is_refused_as_a_payload_type() -> None:
    from pydantic import BaseModel

    events = require_events()

    class Inner(BaseModel):
        x: str

    with pytest.raises(events.EventError) as caught:
        events.load_registry(modules=[_module(_kind("dev.ping", _payload(inner=(Inner, ...))))])
    assert caught.value.code == "event_payload_type"


def test_the_accepted_field_types_load() -> None:
    from typing import Literal
    from uuid import UUID

    events = require_events()
    payload = _payload(
        s=(str, ...),
        i=(int, ...),
        b=(bool, ...),
        u=(UUID, ...),
        lit=(Literal["a", "b"], ...),
        names=(list[str], ...),
        maybe=(str | None, None),
        maybe_names=(list[str] | None, None),
    )
    registry = events.load_registry(modules=[_module(_kind("dev.ping", payload))])
    assert list(registry) == ["dev.ping"]


def test_integrated_registry_lists_the_declared_kinds_in_order() -> None:
    events = require_events()
    registry = events.registry()
    assert list(registry) == ["dev.ping", "dev.slept", "notify.test", "notify.linked"]
    assert registry["notify.test"].notify is True
    assert registry["notify.linked"].notify is False


def test_importing_the_package_imports_no_kind_module_and_kind_modules_do_not_cycle() -> None:
    require_events()
    code = (
        "import sys\n"
        "import reader.events\n"
        "kinds = ('reader.events.dev', 'reader.notify.events')\n"
        "print('loaded-early', [m for m in kinds if m in sys.modules])\n"
        "import reader.notify.events\n"
        # not `reader.events.registry.x`: the package re-exports a function of that name
        "from reader.events.registry import load_registry\n"
        "print('cycle-free', load_registry() is not None)\n"
    )
    result = subprocess.run(  # noqa: S603 (this interpreter, a fixed argv)
        [sys.executable, "-c", code], capture_output=True, text=True, check=False, timeout=120
    )
    assert result.returncode == 0, result.stderr
    assert "loaded-early []" in result.stdout
    assert "cycle-free True" in result.stdout
