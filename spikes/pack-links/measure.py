"""ADR-0039 B10 `pack-links` measures: lines of code per variant, and overlays built and link rows written when one
pack is rebuilt, on three sources (judged) and eight (reported); plus the reported alternative reading of "later"
for Variant A (README, "Later"). Writes results/measure-<UTC>.json and prints its path.

Usage: uv run --project ../../server python measure.py
"""

from __future__ import annotations

import ast
import io
import json
import subprocess
import tokenize
from datetime import UTC, datetime
from pathlib import Path
from statistics import mean
from typing import Any

import links
import variant_a
import variant_b

HERE = Path(__file__).parent
SKIP = {tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.ENCODING,
        tokenize.ENDMARKER}


def loc(path: Path) -> int:
    """Lines holding a code token, docstrings excluded (README, "Lines of code")."""
    source = path.read_text()
    docs: set[int] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(
                first.value.value, str
            ):
                docs |= set(range(first.lineno, (first.end_lineno or first.lineno) + 1))
    lines = {t.start[0] for t in tokenize.generate_tokens(io.StringIO(source).readline) if t.type not in SKIP}
    return len(lines - docs)


class SourceOrderA(variant_a.Store):
    """Reported only: "later" read as the later-added source, so a rebuilt pack keeps its material's place."""

    def __init__(self) -> None:
        super().__init__()
        self.first: dict[str, int] = {}

    def add(self, material: str) -> None:
        if material in self.active:
            return
        p = links.pack(material, self.version.setdefault(material, 1))
        self.active[material] = p
        self.tick += 1
        self.first.setdefault(material, self.tick)
        self.order[p.id] = self.first[material]
        self._fill()


def expected(materials: list[str], versions: dict[str, int], approved: int) -> frozenset[links.Link]:
    return links.fresh({m: links.pack(m, versions.get(m, 1)) for m in materials}, approved)


def rebuild_costs(cls: type, materials: list[str]) -> dict[str, Any]:
    """Activate every material in order, then rebuild one; once per material."""
    built, rows = [], []
    for target in materials:
        store = cls()
        for m in materials:
            store.add(m)
        b0, r0 = store.built, store.rows
        store.rebuild(target)
        assert store.links() == expected(materials, {target: 2}, 1)
        built.append(store.built - b0)
        rows.append(store.rows - r0)
    return {"overlays_per_rebuild": built, "mean_overlays": mean(built), "rows_per_rebuild": rows,
            "mean_rows": mean(rows)}


def approve_cost(cls: type, materials: list[str]) -> dict[str, int]:
    store = cls()
    for m in materials:
        store.add(m)
    b0, r0 = store.built, store.rows
    store.approve(2)
    assert store.links() == expected(materials, {}, 2)
    return {"overlays": store.built - b0, "rows": store.rows - r0}


def main() -> None:
    three = ["m0", "m1", "m2"]  # stand-ins for Bashir, BIP texts, Optech topics (README, "Data")
    eight = [f"m{i}" for i in range(8)]
    out: dict[str, Any] = {
        "commit": subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True,
                                 check=True).stdout.strip(),
        "dirty": bool(subprocess.run(["git", "status", "--porcelain", "--", ".", ":!results"], capture_output=True,
                                     text=True, check=True).stdout.strip()),
    }
    for name, cls in (("A", variant_a.Store), ("B", variant_b.Store)):
        out[name] = {
            "loc": loc(HERE / f"variant_{name.lower()}.py"),
            "three": rebuild_costs(cls, three),
            "eight": rebuild_costs(cls, eight),
            "approve_three": approve_cost(cls, three),
            "approve_eight": approve_cost(cls, eight),
        }
    out["A_source_order_reported"] = {"three": rebuild_costs(SourceOrderA, three),
                                      "eight": rebuild_costs(SourceOrderA, eight)}
    results = HERE / "results"
    results.mkdir(exist_ok=True)
    path = results / f"measure-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}.json"
    path.write_text(json.dumps(out, indent=1) + "\n")
    print(path)


if __name__ == "__main__":
    main()
