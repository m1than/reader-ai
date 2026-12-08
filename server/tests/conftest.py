"""Parallel runs (V.ci-parallel): with pytest-xdist, `--dist loadscope` schedules one test package per unit.

`uv run pytest -n <N> --dist loadscope` (tools/ci-local.sh) sends every test of one package (tests/<package>/)
to the same worker, in collection order, instead of xdist's default scope (one module or class). So each
package's session-scoped fixtures (its testcontainers Postgres, the sandbox image, the host-wide [vm] lock in
tests/sandbox/vm_support.py) start once per run, as in a serial run, and tests of one package never run
concurrently with each other. Packages run concurrently with each other; what they share on the host (the
Docker daemon, ports, networks, image tags) is already per-process or randomised, because concurrent sessions
from other worktrees share it too.

xdist's own `--dist loadgroup` with an `xdist_group` marker per package would say the same, but pytest-xdist
3.8 marks the group by rewriting `item._nodeid`, which pytest 9 no longer reads (nodes keep `_id`), so the
groups are silently lost. A scheduler subclass is the hook xdist provides for this
(`pytest_xdist_make_scheduler`).

Without `-n`, and with any other `--dist` mode, nothing here applies.
"""

from typing import Any

import pytest

# SRV-HABIT's fixtures come from learner's conftest (integration note 2026-12-08, wave5: pytest_plugins may only be
# declared in the top-level conftest, so the declaration moved from tests/habit/conftest.py).
pytest_plugins = ("learner.conftest",)


def package_scope(nodeid: str) -> str:
    """`tests/<package>` for a test inside a package; the file itself for a top-level test file."""
    path = nodeid.split("::", 1)[0]
    parts = path.split("/")
    return "/".join(parts[:2]) if len(parts) > 2 else path


# Longest package first (LPT order), so a long package never starts last and sets the wall time alone. Seconds
# per package summed from the junit times of a full `-n 8` run on the owner's Mac (V.ci-parallel, 2026-12-06);
# only the order matters, and a package missing here (weight 0) simply runs after the listed ones.
WEIGHT_S = {
    "tests/ingest": 352, "tests/agent": 340, "tests/search": 312, "tests/sandbox": 306, "tests/lessons": 260,
    "tests/pipeline": 240, "tests/auth": 224, "tests/jobs": 174, "tests/goal": 173, "tests/tutor": 142,
    "tests/obs": 137, "tests/freshness": 104, "tests/learner": 85, "tests/deploy": 69, "tests/kb": 69,
    "tests/plan": 57, "tests/kernels": 57, "tests/config": 20, "tests/cli": 19,
}


@pytest.hookimpl(optionalhook=True)  # `-p no:xdist` or an environment without xdist: no such hook
def pytest_xdist_make_scheduler(config: pytest.Config, log: Any) -> Any:
    if config.getvalue("dist") != "loadscope":
        return None
    from xdist.scheduler import LoadScopeScheduling

    class PackageScheduling(LoadScopeScheduling):
        def _split_scope(self, nodeid: str) -> str:
            return package_scope(nodeid)

        def _assign_work_unit(self, node: Any) -> None:
            heaviest = max(self.workqueue, key=lambda scope: WEIGHT_S.get(scope, 0))
            self.workqueue.move_to_end(heaviest, last=False)
            super()._assign_work_unit(node)

    return PackageScheduling(config, log)
