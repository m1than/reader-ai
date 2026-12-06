"""ADR-0039 B10 `pack-links` measures: lines of code per variant, and overlays built and link rows written when one
pack is rebuilt, on three sources (judged) and eight (reported). Prints one JSON object.

Usage: uv run --project ../../server python measure.py > results/<UTC>.json
"""

from __future__ import annotations

import ast
import io
import json
import tokenize
from pathlib import Path
from statistics import mean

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


def rebuild_costs(module: object, materials: list[str]) -> dict[str, object]:
    """Activate every material, then rebuild each once in turn: overlays built and rows written per rebuild."""
    built, rows = [], []
    for target in materials:
        store = module.Store()  # type: ignore[attr-defined]
        for m in materials:
            store.add(m)
        b0, r0 = store.built, store.rows
        store.rebuild(target)
        assert store.links() == store.fresh()
        built.append(store.built - b0)
        rows.append(store.rows - r0)
    return {"overlays_per_rebuild": built, "mean_overlays": mean(built), "rows_per_rebuild": rows,
            "mean_rows": mean(rows)}


def approve_cost(module: object, materials: list[str]) -> dict[str, int]:
    store = module.Store()  # type: ignore[attr-defined]
    for m in materials:
        store.add(m)
    b0, r0 = store.built, store.rows
    store.approve(2)
    assert store.links() == store.fresh()
    return {"overlays": store.built - b0, "rows": store.rows - r0, "stored_runs_total": store.built}


def main() -> None:
    three = ["m0", "m1", "m2"]  # Bashir, BIP texts, Optech topics (stand-ins, README "Data")
    eight = [f"m{i}" for i in range(8)]
    out: dict[str, object] = {}
    for name, module in (("A", variant_a), ("B", variant_b)):
        out[name] = {
            "loc": loc(HERE / f"variant_{name.lower()}.py"),
            "three": rebuild_costs(module, three),
            "eight": rebuild_costs(module, eight),
            "approve_three": approve_cost(module, three),
            "approve_eight": approve_cost(module, eight),
        }
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
