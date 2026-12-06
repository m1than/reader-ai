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


def package_scope(nodeid: str) -> str:
    """`tests/<package>` for a test inside a package; the file itself for a top-level test file."""
    path = nodeid.split("::", 1)[0]
    parts = path.split("/")
    return "/".join(parts[:2]) if len(parts) > 2 else path


def pytest_xdist_make_scheduler(config: pytest.Config, log: Any) -> Any:
    if config.getvalue("dist") != "loadscope":
        return None
    from xdist.scheduler import LoadScopeScheduling

    class PackageScheduling(LoadScopeScheduling):
        def _split_scope(self, nodeid: str) -> str:
            return package_scope(nodeid)

    return PackageScheduling(config, log)
