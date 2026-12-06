"""Coverage probe for the floors (README, void conditions): drives only the test's reference `Model` with the
property test's operation strategy, 500 examples at each of five explicit seeds, and prints the per-hazard counts
and their minimum. No variant code runs, so this measures nothing the decision rule judges.

Usage: uv run --project ../../server python probe.py
"""

from __future__ import annotations

import json
from collections import Counter

from hypothesis import HealthCheck, given, seed, settings

from test_property import EXAMPLES, MAX_VERSION, Model, ops


def counts(s: int) -> Counter[str]:
    out: Counter[str] = Counter()

    @seed(s)
    @settings(max_examples=EXAMPLES, deadline=None, database=None, suppress_health_check=list(HealthCheck))
    @given(sequence=ops)
    def run(sequence: list[tuple[str, str | int]]) -> None:
        model, seen = Model(), set()
        for op, arg in sequence:
            if op == "rebuild" and model.version.get(str(arg), 1) >= MAX_VERSION:
                continue
            model.apply(op, arg, seen)
        out["examples"] += 1
        out.update(seen)

    run()
    return out


def main() -> None:
    per_seed = {s: counts(s) for s in range(1, 6)}
    hazards = sorted({k for c in per_seed.values() for k in c} - {"examples"})
    print(json.dumps({"per_seed": {s: dict(c) for s, c in per_seed.items()},
                      "min": {h: min(c[h] for c in per_seed.values()) for h in hazards}}, indent=1))


if __name__ == "__main__":
    main()
