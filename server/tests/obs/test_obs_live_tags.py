"""SRV-OBS [unit]: the [live] credit step's trace-tag check (e2e/live/lib/obs_live.py), offline.

@trace FR-OBS-6 FR-OBS-12
"""

from __future__ import annotations

import importlib.util
import sys
from types import ModuleType

from reader.obs.analytics import TRACE_TAGS

from .conftest import FIXTURES, REPO, load_yaml

SEVEN = [
    "reader.course.id", "reader.job.attempt", "reader.job.kind", "reader.job.outcome", "reader.lesson.id",
    "reader.question_id", "reader.version_key",
]  # the tags a real tutor.answer trace carried (live run 2026-12-09)


def helper() -> ModuleType:
    lib = REPO / "e2e" / "live" / "lib"
    sys.path.insert(0, str(lib))
    try:
        spec = importlib.util.spec_from_file_location("obs_live", lib / "obs_live.py")
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(lib))


def _check(tags: list[str]) -> set[str]:
    live = helper()
    vec2 = load_yaml(FIXTURES / "cli-span-keys.yaml")
    vec4 = load_yaml(FIXTURES / "analytics.yaml")
    assert set(vec4["trace_tags"]) == set(TRACE_TAGS)
    unknown: set[str] = live.unknown_trace_tags(tags, vec2["resource_keys"], live.OURS_RESOURCE, vec4["trace_tags"])
    return unknown


def test_the_trace_tags_of_a_real_trace_pass() -> None:
    assert _check([*SEVEN, "mlflow.traceName"]) == set()


def test_resource_keys_pass() -> None:
    assert _check(["service.name", "service.version", "host.arch", "os.type", "os.version"]) == set()


def test_an_extra_tag_fails() -> None:
    assert _check([*SEVEN, "mlflow.traceName", "reader.question.text"]) == {"reader.question.text"}
