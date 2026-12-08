"""SRV-HABIT route and data boundary checks (FR-HABIT-3/-9)."""

# @trace FR-HABIT-3
# @trace FR-HABIT-9
# @trace INV-HABIT-3

import re
from pathlib import Path

from .conftest import REPO, need

SRC = REPO / "server" / "src" / "reader" / "habit"


def _sources() -> dict[Path, str]:
    need("reader.habit.routes")
    return {path: path.read_text(encoding="utf-8") for path in SRC.rglob("*.py")}


def test_route_table_equals_the_spec() -> None:
    routes = need("reader.habit.routes").ROUTES
    assert {(route.method, route.path, route.auth) for route in routes} == {
        ("GET", "/api/habit/intention", "session"),
        ("POST", "/api/habit/intention", "session"),
        ("GET", "/api/habit/plan", "session"),
        ("GET", "/api/habit/tracker", "session"),
        ("GET", "/api/habit/metrics", "session"),
        ("POST", "/api/habit/entries", "session"),
        ("DELETE", "/api/habit/data", "session"),
    }


def test_study_kinds_are_declared_data() -> None:
    assert need("reader.habit.days").STUDY_KINDS == ("answer", "recall_rating", "lab_run")


def test_habit_module_has_no_model_or_span_dependencies() -> None:
    for path, source in _sources().items():
        assert not re.search(r"^\s*(from|import)\s+reader\.(agent|tutor|pipeline)\b", source, re.M), path
        assert not re.search(r"\.(set_attribute|add_event|start_as_current_span)\s*\(", source), path


def test_only_the_event_notify_and_job_calls_leave_habit() -> None:
    # FR-HABIT-9 (B4): the notifier and the job kinds write through SRV-EVENTS and SRV-NOTIFY calls only.
    sources = {path.name: source for path, source in _sources().items()}
    assert re.search(r"\bappend\(", sources["notify.py"]), "EventsNotifier appends its event on the caller's connection"
    assert re.search(r"\bfanout\(", sources["notify.py"]), "EventsNotifier fans its delivery rows out"
    assert re.search(r"\.enqueue\(", sources["jobs.py"]), "habit.cues enqueues habit.send_cue through the Jobs"
    for name in ("cues.py", "store.py", "routes.py"):
        assert not re.search(r"\b(append|fanout)\(\s*conn\b|\.enqueue\(", sources[name]), name


def test_only_habit_tables_are_written() -> None:
    writes = re.compile(r"\b(INSERT\s+INTO|UPDATE|DELETE\s+FROM|TRUNCATE)\s+(?!SET\b)([a-z_]+)", re.I)
    seen: set[str] = set()
    for path, source in _sources().items():
        if path.parent.name != "migrations":
            seen.update(match.group(2).lower() for match in writes.finditer(source))
    assert seen <= {"habit_intentions", "habit_cues", "habit_entries"}, seen
    assert seen == {"habit_intentions", "habit_cues", "habit_entries"}
