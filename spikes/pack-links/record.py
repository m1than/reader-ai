"""Writes `recorded.json`: the link judge's outputs for every candidate pair of the spike's universe, keyed by
(pair input hash, judge@version) (ADR-0039 B4 step 5). No model is called: the labels are drawn once from a seeded
generator and committed, so every run replays the same outputs and a missing key fails the run.

Usage: uv run --project ../../server python record.py  (writes recorded.json next to this file)
"""

from __future__ import annotations

import json
import random

from links import APPROVED, JUDGE, LABELS, RECORDED, candidates, h, pack, pair_input

MATERIALS = tuple(f"m{i}" for i in range(8))
VERSIONS = (1, 2, 3)


def main() -> None:
    out: dict[str, str] = {}
    packs = [pack(m, v) for m in MATERIALS for v in VERSIONS]
    for i, p in enumerate(packs):
        for q in packs[i + 1:]:
            if p.material == q.material:
                continue
            for approved in APPROVED:
                for a, b in candidates(p, q, approved):
                    key = h(pair_input(a, b), JUDGE)
                    out.setdefault(key, random.Random(key).choice(LABELS))
    RECORDED.write_text(json.dumps(dict(sorted(out.items())), indent=0) + "\n")
    print(f"recorded {len(out)} outputs")


if __name__ == "__main__":
    main()
