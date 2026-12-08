"""The job kinds the worker serves, built from a declared list of kind modules (SRV-EVENTS FR-EVENTS-1).

Each module named in `KIND_MODULES` exports `JOB_KINDS: tuple[JobKind, ...]`. SRV-INGEST and SRV-SEARCH add
their module names here (a one-line change each, with their spec).
"""

from __future__ import annotations

import importlib
import re
from collections.abc import Awaitable, Callable, Iterable, Iterator, Mapping
from typing import Any, Final

from reader.jobs.lanes import LANES, RESERVED_QUEUES, Lane, check_served
from reader.jobs.model import (
    NAME_PATTERN,
    RESERVED_TASKS,
    TICK_SUFFIX,
    JobError,
    JobKind,
    model_has_secret_field,
)

SWEEP_PRIORITY: Final = 1_000_000  # jobs.sweep runs before every kind; a kind's priority stays below it

KIND_MODULES: Final[tuple[str, ...]] = (
    "reader.ingest.jobs",  # SRV-INGEST paired change (FR-EVENTS-1)
    "reader.search.jobs",
    "reader.pipeline.jobs",  # SRV-PIPELINE paired change
    "reader.tutor.jobs",  # SRV-TUTOR paired change (FR-EVENTS-1)
    "reader.obs.jobs",  # SRV-OBS paired change (FR-EVENTS-19): obs.retention
    "reader.freshness.jobs",  # SRV-FRESH paired change (FR-EVENTS-1)
    "reader.agent.lane",  # SRV-AGENT FR-AGENT-21: judge.find on the judge lane (FR-EVENTS-9 amended)
    "reader.learner.jobs",  # SRV-LEARNER FR-LEARNER-22 paired change (FR-EVENTS-1, FR-EVENTS-35)
    "reader.goal.jobs",  # SRV-GOAL FR-GOAL-9, -18 paired change (FR-EVENTS-1)
    "reader.jobs.dev",  # SRV-EVENTS FR-EVENTS-46: dev.sleep on the main lane
    "reader.notify.jobs",  # SRV-NOTIFY paired change (FR-EVENTS-49): notify.deliver, notify.pump on `notify`
    "reader.habit.jobs",  # SRV-HABIT FR-HABIT-11 (B4 wiring, FR-EVENTS-51): habit.cues, habit.send_cue
)
StartHook = Callable[[Any], Awaitable[None]]


class Catalog(Mapping[str, JobKind]):
    def __init__(self, kinds: Iterable[JobKind]) -> None:
        by_name: dict[str, JobKind] = {}
        for kind in kinds:
            if not re.fullmatch(NAME_PATTERN, kind.name):
                raise JobError("kind_name_invalid")
            if kind.name in RESERVED_TASKS or kind.name.endswith(TICK_SUFFIX):  # periodic task names
                raise JobError("kind_name_reserved")
            if kind.name in by_name:
                raise JobError("kind_name_duplicate")
            if kind.args.model_config.get("extra") != "forbid":
                raise JobError("kind_args_not_forbid")
            if not kind.key or any(f not in kind.args.model_fields for f in kind.key):
                raise JobError("kind_key_field_missing")
            if model_has_secret_field(kind.args):
                raise JobError("secret_in_payload")
            if kind.max_attempts < 1 or kind.timeout_s <= 0 or not 0 <= kind.priority < SWEEP_PRIORITY:
                raise JobError("kind_bounds_invalid")
            if kind.key_retention_s is not None and kind.key_retention_s <= 0:
                raise JobError("kind_bounds_invalid")
            admitted = RESERVED_QUEUES.get(kind.queue)
            if admitted is not None and kind.name not in admitted:
                raise JobError("queue_reserved")
            by_name[kind.name] = kind
        self._kinds = by_name

    def __getitem__(self, name: str) -> JobKind:
        return self._kinds[name]

    def __iter__(self) -> Iterator[str]:
        return iter(self._kinds)

    def __len__(self) -> int:
        return len(self._kinds)

    @property
    def queues(self) -> list[str]:
        return sorted({k.queue for k in self._kinds.values()})

    @property
    def periodic_tasks(self) -> frozenset[str]:
        """The reserved periodic task names this catalog registers besides the fixed ones (FR-EVENTS-15)."""
        return frozenset(f"{k.name}{TICK_SUFFIX}" for k in self._kinds.values() if k.periodic is not None)


def load_kinds(modules: Iterable[str] = KIND_MODULES, lanes: Mapping[str, Lane] = LANES) -> Catalog:
    kinds: list[JobKind] = []
    for name in modules:
        kinds.extend(importlib.import_module(name).JOB_KINDS)
    catalog = Catalog(kinds)
    check_served(catalog.queues, lanes)  # FR-EVENTS-9: every queue has a lane
    return catalog


def start_hooks(modules: Iterable[str] = KIND_MODULES) -> list[StartHook]:
    """Each kind module's optional `on_worker_start(jobs)` (paired SRV-PIPELINE amendment)."""
    hooks: list[StartHook] = []
    for name in modules:
        hook = getattr(importlib.import_module(name), "on_worker_start", None)
        if callable(hook):
            hooks.append(hook)
    return hooks
