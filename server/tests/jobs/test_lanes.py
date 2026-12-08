"""SRV-EVENTS [unit]: the worker lanes as data (FR-EVENTS-9 amended for ADR-0039 B7b).

@trace FR-EVENTS-9 FR-EVENTS-1
"""

from __future__ import annotations

from types import MappingProxyType

import pytest

from .conftest import require_jobs


def test_lanes_declare_queues_concurrency_pools_and_hooks() -> None:
    """FR-EVENTS-9 amended (FR-EVENTS-49): three lanes; main serves every queue but judge and notify."""
    require_jobs()
    from reader.jobs.catalog import load_kinds
    from reader.jobs.lanes import LANES, lane_queues
    from reader.jobs.model import SWEEP_TASK

    catalog = load_kinds()
    main, judge, notify = LANES["main"], LANES["judge"], LANES["notify"]
    assert lane_queues(main, catalog.queues) == [
        *(q for q in catalog.queues if q not in ("judge", "notify")),
        SWEEP_TASK,
    ]
    assert lane_queues(judge, catalog.queues) == ["judge"]
    # FR-EVENTS-49: exactly the notify queue, no sweep
    assert lane_queues(notify, catalog.queues) == ["notify"]
    assert (main.concurrency, judge.concurrency, notify.concurrency) == (1, 4, 1)
    assert (main.pool_size, judge.pool_size, notify.pool_size) == (5, 8, 5)
    assert (main.sweep, judge.sweep, notify.sweep) == (True, False, False)
    assert main.hook_modules is None
    assert judge.hook_modules == ("reader.agent.lane",)
    assert notify.hook_modules == ()  # FR-EVENTS-49: start hooks none


def test_the_notify_queue_admits_only_its_two_kinds_and_its_ticks_follow_the_lane() -> None:
    """FR-EVENTS-49: `RESERVED_QUEUES` generalizes the judge reservation; a periodic tick sits on its kind's
    queue when a lane other than main claims that queue, else on the sweep queue (FR-EVENTS-32 as amended)."""
    jobs = require_jobs()
    import dataclasses

    from reader.jobs.lanes import tick_queue
    from reader.jobs.model import SWEEP_TASK

    from .test_jobs_unit import _kind_named

    catalog = jobs.load_kinds()
    assert tick_queue(catalog["notify.pump"]) == "notify"  # the pump's tick runs on the notify lane
    assert tick_queue(catalog["search.embed"]) == SWEEP_TASK  # no lane claims its queue: the sweep queue
    with pytest.raises(jobs.JobError) as caught:
        jobs.Catalog([dataclasses.replace(_kind_named("other.kind"), queue="notify")])
    assert caught.value.code == "queue_reserved"


def test_a_queue_no_lane_serves_is_refused() -> None:
    require_jobs()
    from reader.jobs.catalog import load_kinds
    from reader.jobs.lanes import LANES, Lane
    from reader.jobs.model import JobError

    narrow = MappingProxyType(
        {"main": Lane("main", 1, ("search",), True, None), "judge": LANES["judge"]}
    )
    with pytest.raises(JobError) as caught:
        load_kinds(lanes=narrow)
    assert caught.value.code == "queue_unserved"


def test_only_judge_find_may_use_the_judge_queue() -> None:
    import dataclasses

    jobs = require_jobs()
    from .test_jobs_unit import _kind_named

    with pytest.raises(jobs.JobError) as caught:
        jobs.Catalog([dataclasses.replace(_kind_named("other.kind"), queue="judge")])
    assert caught.value.code == "queue_reserved"


async def test_unknown_lane_fails_before_the_database() -> None:
    require_jobs()
    import asyncio

    from reader.jobs.model import JobError
    from reader.jobs.worker import run

    with pytest.raises(JobError) as caught:
        await run(None, None, asyncio.Event(), lane="fast")  # type: ignore[arg-type]
    assert caught.value.code == "lane_unknown"


pytestmark = pytest.mark.anyio
