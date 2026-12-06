"""The rule check: the first check after drafting, 0 model calls (FR-PIPELINE-24, -25; VEC-PIPELINE-7).

Each rule is a pure function over the stored notebook (span ids, not aliases), the lesson's source spans, the
model step's citation strip list and the declared reference libraries. The rules are named in stages.yaml
`rules` and run in that order; the report lists failures in cell order, then rule order. Failure texts are
fixed sentences with ids only, never book or model text.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from reader.pipeline.source import Span

RULES_VERSION: Final = "2"  # graded_revision: FR-PIPELINE-31's graded rules
ITEMS_MAX: Final = 400  # bounds.items_max_per_report

Key = tuple[str, str | None]


@dataclass(frozen=True)
class RuleInput:
    notebook: Mapping[str, Any]
    spans: Mapping[str, Span]  # span id → span of the lesson's source
    stripped: Collection[Key]  # (cell, claim) whose citations named an alias not in the source
    libraries: Collection[str]


@dataclass(frozen=True)
class Failure:
    rule: str
    cell: str | None
    claim: str | None
    text: str

    def as_json(self) -> dict[str, Any]:
        return {"rule": self.rule, "cell": self.cell, "claim": self.claim, "text": self.text}


def _cells(notebook: Mapping[str, Any]) -> list[tuple[str, dict[str, Any], dict[str, Any]]]:
    out = []
    for cell in notebook.get("cells", []):
        reader = cell.get("metadata", {}).get("reader", {})
        out.append((str(cell["id"]), reader, cell))
    return out


def explain_without_claims(data: RuleInput) -> list[Failure]:
    return [
        Failure("explain_without_claims", cid, None, f"The explain cell {cid} states no claim.")
        for cid, reader, _ in _cells(data.notebook)
        if reader.get("kind") == "explain" and not reader.get("claims")
    ]


def claim_uncited(data: RuleInput) -> list[Failure]:
    return [
        Failure("claim_uncited", cid, str(claim["id"]), f"The claim {cid}/{claim['id']} cites no source.")
        for cid, reader, _ in _cells(data.notebook)
        if reader.get("kind") == "explain"
        for claim in reader.get("claims", [])
        if not claim.get("citations")
    ]


def cell_uncited(data: RuleInput) -> list[Failure]:
    return [
        Failure("cell_uncited", cid, None, f"The {reader['kind']} cell {cid} cites no source.")
        for cid, reader, _ in _cells(data.notebook)
        if reader.get("kind") in ("changed", "erratum") and not reader.get("citations")
    ]


def citation_stripped(data: RuleInput) -> list[Failure]:
    out = []
    for cell, claim in sorted(data.stripped, key=lambda k: (k[0], k[1] or "")):
        where = f"{cell}/{claim}" if claim else cell
        out.append(
            Failure("citation_stripped", cell, claim, f"{where} cited a source span that does not exist.")
        )
    return out


def _labs(notebook: Mapping[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    return [(cid, reader) for cid, reader, _ in _cells(notebook) if reader.get("kind") == "lab"]


def lab_reference_missing(data: RuleInput) -> list[Failure]:
    return [
        Failure("lab_reference_missing", cid, None, f"The lab {cid} declares no independent reference.")
        for cid, reader in _labs(data.notebook)
        if not isinstance(reader.get("reference"), dict)
    ]


def _nfc(value: str) -> str:
    return unicodedata.normalize("NFC", value)


def _named(module: str, asserts: Sequence[str]) -> bool:
    pattern = re.compile(r"(?<![A-Za-z0-9_.])" + re.escape(module) + r"(?![A-Za-z0-9_])")
    return any(pattern.search(a) for a in asserts)


def reference_problem(reference: Mapping[str, Any], asserts: Sequence[str], data: RuleInput) -> str | None:
    """Why a declared reference does not resolve, or None (FR-PIPELINE-25)."""
    kind = reference.get("kind")
    if kind == "test_vector":
        span = data.spans.get(str(reference.get("span"))) if reference.get("span") else None
        if span is None:
            return "its test vector names no span of the source"
        text = _nfc(span.text)
        for expected in reference.get("expected", []):
            if _nfc(str(expected)) not in text:
                return "an expected value is not in the cited span"
            if not any(_nfc(str(expected)) in _nfc(a) for a in asserts):
                return "an expected value is in no assert"
        return None
    if kind == "library":
        module = str(reference.get("module", ""))
        if module not in data.libraries:
            return "its reference library is not declared"
        if not _named(module, asserts):
            return "its reference library is named in no assert"
        return None
    if kind == "second_implementation":
        return None
    return "its reference kind is unknown"


def lab_reference_unresolved(data: RuleInput) -> list[Failure]:
    out = []
    for cid, reader in _labs(data.notebook):
        reference = reader.get("reference")
        if not isinstance(reference, dict):
            continue  # lab_reference_missing reports it
        problem = reference_problem(reference, [str(a) for a in reader.get("asserts", [])], data)
        if problem is not None:
            out.append(Failure("lab_reference_unresolved", cid, None, f"The lab {cid}: {problem}."))
    return out


def labs_needed_s(notebook: Mapping[str, Any]) -> float:
    """FR-PIPELINE-9's time bound for the labs, in seconds."""
    from reader.pipeline.verify import INTERRUPT_GRACE_S, LAB_EXEC_TIMEOUT_S, LAB_RUNS, RESET_DEADLINE_S

    steps = sum(1 + len(reader.get("asserts", [])) for _, reader in _labs(notebook))
    if steps == 0:
        return 0.0
    return steps * (LAB_EXEC_TIMEOUT_S + INTERRUPT_GRACE_S) * LAB_RUNS + LAB_RUNS * RESET_DEADLINE_S


def labs_unverifiable(data: RuleInput) -> list[Failure]:
    from reader.pipeline.verify import VERIFY_JOB_TIMEOUT_S

    if labs_needed_s(data.notebook) <= VERIFY_JOB_TIMEOUT_S:
        return []
    text = "The labs need more time than one verification may take."
    return [Failure("labs_unverifiable", None, None, text)]


# --- graded rules (FR-PIPELINE-31; ADR-0041 Decision 1): the cross-cell rules SRV-LESSON leaves here ---

MACHINE_GRADED: Final = frozenset({"choice", "number", "exact"})
ITEMS_PER_CONCEPT: Final = 2  # ADR-0041 Decision 1 (chosen)


def _teaches(notebook: Mapping[str, Any]) -> list[str] | None:
    teaches = notebook.get("metadata", {}).get("reader", {}).get("teaches")
    return [str(c) for c in teaches] if isinstance(teaches, list) else None


def _questions(notebook: Mapping[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    return [
        (cid, q)
        for cid, reader, _ in _cells(notebook)
        if reader.get("kind") == "diagnostic"
        for q in reader.get("questions", [])
        if isinstance(q, dict)
    ]


def _items(notebook: Mapping[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    return [
        (cid, item)
        for cid, reader, _ in _cells(notebook)
        if reader.get("kind") == "check"
        for item in reader.get("items", [])
        if isinstance(item, dict)
    ]


def _concept(entry: Mapping[str, Any]) -> str | None:
    concepts = entry.get("concepts")
    return str(concepts[0]) if isinstance(concepts, list) and concepts else None


def _graded(entry: Mapping[str, Any]) -> bool:
    return "concepts" in entry and isinstance(entry.get("answer"), dict)


def teaches_missing(data: RuleInput) -> list[Failure]:
    if _teaches(data.notebook) is not None:
        return []
    return [Failure("teaches_missing", None, None, "The lesson declares no taught concepts.")]


def pretest_missing(data: RuleInput) -> list[Failure]:
    if any(_graded(q) for _, q in _questions(data.notebook)):
        return []
    return [Failure("pretest_missing", None, None, "The lesson has no graded pretest question.")]


def pretest_ungraded(data: RuleInput) -> list[Failure]:
    return [
        Failure("pretest_ungraded", cid, str(q.get("id")),
                f"The pretest question {cid}/{q.get('id')} has no concept or answer key.")
        for cid, q in _questions(data.notebook)
        if not _graded(q)
    ]


def pretest_concept_untaught(data: RuleInput) -> list[Failure]:
    taught = _teaches(data.notebook)
    if taught is None:
        return []
    return [
        Failure("pretest_concept_untaught", cid, str(q.get("id")),
                f"The pretest question {cid}/{q.get('id')} names a concept the lesson does not teach.")
        for cid, q in _questions(data.notebook)
        if _graded(q) and _concept(q) not in taught
    ]


def check_cell_count(data: RuleInput) -> list[Failure]:
    n = sum(1 for _, reader, _ in _cells(data.notebook) if reader.get("kind") == "check")
    if n == 1:
        return []
    return [Failure("check_cell_count", None, None, f"The lesson has {n} check cells; it needs exactly one.")]


def check_concept_untaught(data: RuleInput) -> list[Failure]:
    taught = _teaches(data.notebook)
    if taught is None:
        return []
    return [
        Failure("check_concept_untaught", cid, str(item.get("id")),
                f"The check item {cid}/{item.get('id')} names a concept the lesson does not teach.")
        for cid, item in _items(data.notebook)
        if _concept(item) not in taught
    ]


def concept_items_missing(data: RuleInput) -> list[Failure]:
    taught = _teaches(data.notebook)
    if taught is None:
        return []
    counts: dict[str, int] = {}
    for _, item in _items(data.notebook):
        answer = item.get("answer")
        concept = _concept(item)
        if concept is not None and isinstance(answer, dict) and answer.get("type") in MACHINE_GRADED:
            counts[concept] = counts.get(concept, 0) + 1
    return [
        Failure("concept_items_missing", None, None,
                f"The taught concept {c} has fewer than {ITEMS_PER_CONCEPT} machine-graded check items.")
        for c in taught
        if counts.get(c, 0) < ITEMS_PER_CONCEPT
    ]


RULES: Final[Mapping[str, Callable[[RuleInput], list[Failure]]]] = {
    "explain_without_claims": explain_without_claims,
    "claim_uncited": claim_uncited,
    "cell_uncited": cell_uncited,
    "citation_stripped": citation_stripped,
    "lab_reference_missing": lab_reference_missing,
    "lab_reference_unresolved": lab_reference_unresolved,
    "labs_unverifiable": labs_unverifiable,
    "teaches_missing": teaches_missing,
    "pretest_missing": pretest_missing,
    "pretest_ungraded": pretest_ungraded,
    "pretest_concept_untaught": pretest_concept_untaught,
    "check_cell_count": check_cell_count,
    "check_concept_untaught": check_concept_untaught,
    "concept_items_missing": concept_items_missing,
}


def check(names: Sequence[str], data: RuleInput) -> list[Failure]:
    """The declared rules in order; failures sorted by cell order, then rule order, capped."""
    position = {cid: i for i, (cid, _, _) in enumerate(_cells(data.notebook))}
    rank = {name: i for i, name in enumerate(names)}
    failures = [f for name in names for f in RULES[name](data)]
    failures.sort(key=lambda f: (position.get(f.cell or "", len(position)), rank[f.rule]))
    return failures[:ITEMS_MAX]


def report(names: Sequence[str], data: RuleInput) -> dict[str, Any]:
    return {"failures": [f.as_json() for f in check(names, data)]}
