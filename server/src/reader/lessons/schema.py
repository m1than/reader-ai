"""Validation and canonical form of a lesson notebook (SRV-LESSON FR-LESSON-1, FR-LESSON-2; ADR-0004).

The kinds, their fields and the cell type each kind needs are data in cell.schema.json; nothing here names a
kind.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import re
import warnings
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import jsonschema
import nbformat

from reader.ingest import locator

# Structural bounds of the spec (`bounds`), each with its reason there.
INPUT_MAX_BYTES: Final = 16 * 1024 * 1024
NOTEBOOK_MAX_BYTES: Final = 8 * 1024 * 1024
CELLS_MAX: Final = 1000
LESSON_FORMAT: Final = 1
NBFORMAT: Final = 4
NBFORMAT_MINOR_MIN: Final = 5  # cell ids (nbformat 4.5)
# nbformat 4.5's cell id pattern, matched in full (its JSON Schema `$` would also accept a trailing newline).
CELL_ID_RE: Final = re.compile(r"[A-Za-z0-9_-]{1,64}")

SCHEMA: Final[dict[str, Any]] = json.loads(
    (Path(__file__).parent / "cell.schema.json").read_text(encoding="utf-8")
)
CELL_TYPES: Final[dict[str, str]] = SCHEMA["x-cell-type"]
# FR-LESSON-33: kind -> the list holding its graded items, or CELL_ITEM when the cell itself is one item.
GRADED_ITEMS: Final[dict[str, str]] = SCHEMA["x-graded-items"]
CELL_ITEM: Final = "$cell"
STAGES: Final[frozenset[str]] = frozenset(SCHEMA["$defs"]["provenance"]["properties"]["stage"]["enum"])
_VALIDATOR: Final = jsonschema.Draft202012Validator(
    SCHEMA, format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER
)
# Step 6b: the notebook-level `metadata.reader` against `$defs/notebook_reader` of the same document.
_NOTEBOOK_VALIDATOR: Final = jsonschema.Draft202012Validator(
    {"$schema": SCHEMA["$schema"], "$defs": SCHEMA["$defs"], "$ref": "#/$defs/notebook_reader"},
    format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER,
)


class LessonWriteError(Exception):
    """A refused write; `code` is one of the spec's `write_errors`."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Validated:
    notebook: dict[str, Any]
    canonical: bytes
    sha256: str
    cell_count: int


@dataclass(frozen=True)
class Item:
    """A graded item (FR-LESSON-33, FR-LESSON-34). `answer_type` and `answer` are None for a recall card."""

    cell_id: str
    cell_index: int
    item_id: str
    item_index: int
    cell_kind: str
    answer_type: str | None
    concepts: tuple[str, ...]
    answer: dict[str, Any] | None


def _refuse_constant(name: str) -> Any:
    raise ValueError(f"non-finite number {name}")


def _finite_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("non-finite number")
    return value


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON object key")
    return result


def _is_int(value: object) -> bool:
    return type(value) is int


def _parse(data: bytes) -> dict[str, Any]:
    if len(data) > INPUT_MAX_BYTES:
        raise LessonWriteError("too_large")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise LessonWriteError("not_utf8") from None
    try:
        doc = json.loads(
            text,
            parse_constant=_refuse_constant,
            parse_float=_finite_float,
            object_pairs_hook=_unique_keys,
        )
    except ValueError, RecursionError:
        raise LessonWriteError("not_nbformat") from None
    if not isinstance(doc, dict):
        raise LessonWriteError("not_nbformat")
    major, minor, cells = doc.get("nbformat"), doc.get("nbformat_minor"), doc.get("cells")
    if not (isinstance(major, int) and _is_int(major) and major == NBFORMAT):
        raise LessonWriteError("not_nbformat")
    if not (isinstance(minor, int) and _is_int(minor) and minor >= NBFORMAT_MINOR_MIN):
        raise LessonWriteError("not_nbformat")
    if not isinstance(cells, list) or not all(isinstance(cell, dict) for cell in cells):
        raise LessonWriteError("not_nbformat")
    return doc


def _check_ids(cells: list[dict[str, Any]]) -> None:
    ids = [cell.get("id") for cell in cells]
    if not all(isinstance(i, str) and CELL_ID_RE.fullmatch(i) for i in ids):
        raise LessonWriteError("not_nbformat")
    if len(set(ids)) != len(ids):
        raise LessonWriteError("duplicate_cell_id")


def _nbformat_valid(doc: dict[str, Any]) -> Any:
    """nbformat.validate on a copy; any exception (RecursionError included), warning-driven repair or mutation
    is a refusal."""
    try:
        node: Any = nbformat.from_dict(copy.deepcopy(doc))  # type: ignore[no-untyped-call]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            nbformat.validate(node)
        unchanged = node == doc
    except Exception:
        raise LessonWriteError("not_nbformat") from None
    if not unchanged:
        raise LessonWriteError("not_nbformat")
    return node


def _reader(meta: object) -> dict[str, Any] | None:
    if not isinstance(meta, dict):
        return None
    value = meta.get("reader")
    return value if isinstance(value, dict) else None


def _schema_pass(validator: Any, instance: object) -> None:
    try:
        valid = validator.is_valid(instance)
    except RecursionError:
        raise LessonWriteError("not_nbformat") from None
    if not valid:
        raise LessonWriteError("cell_schema")


def _graded_entries(meta: dict[str, Any]) -> list[tuple[int, dict[str, Any]]]:
    """(index in its list, entry) of a schema-valid `metadata.reader`'s graded items; the cell itself for
    a kind mapped to CELL_ITEM. An entry is graded when it carries `concepts` (FR-LESSON-33)."""
    where = GRADED_ITEMS.get(meta["kind"])
    if where is None:
        return []
    if where == CELL_ITEM:
        return [(0, meta)] if "concepts" in meta else []
    return [(i, e) for i, e in enumerate(_list(meta.get(where))) if isinstance(e, dict) and "concepts" in e]


def _check_graded(meta: dict[str, Any]) -> None:
    """Step 7c: a list that holds a graded item has distinct ids; a choice key is a JSON integer naming an
    option."""
    entries = [entry for _, entry in _graded_entries(meta) if entry is not meta]
    if entries:
        ids = [entry.get("id") for entry in _list(meta.get(GRADED_ITEMS[meta["kind"]]))]
        if len(set(ids)) != len(ids):
            raise LessonWriteError("cell_schema")
    for entry in entries:
        answer = entry["answer"]
        if answer["type"] == "choice" and not (
            _is_int(answer["correct"]) and answer["correct"] < len(answer["options"])
        ):
            raise LessonWriteError("cell_schema")


def _check_cells(doc: dict[str, Any]) -> None:
    notebook_reader = _reader(doc.get("metadata"))
    lesson_format = None if notebook_reader is None else notebook_reader.get("lesson_format")
    if not (_is_int(lesson_format) and lesson_format == LESSON_FORMAT):
        raise LessonWriteError("missing_reader_metadata")
    found = [_reader(cell.get("metadata")) for cell in doc["cells"]]
    metas = [meta for meta in found if meta is not None]
    if len(metas) != len(found):
        raise LessonWriteError("missing_reader_metadata")
    _schema_pass(_NOTEBOOK_VALIDATOR, notebook_reader)  # step 6b
    for meta in metas:
        _schema_pass(_VALIDATOR, meta)
        _check_graded(meta)  # step 7c
        # Step 7b: what the pattern cannot check (start <= end; `#n` present iff the span is empty).
        for span, _ in _span_refs(meta):
            if span.startswith("spn:"):
                try:
                    locator.parse(span)
                except locator.LocatorError:
                    raise LessonWriteError("cell_schema") from None
    for cell, meta in zip(doc["cells"], metas, strict=True):
        if CELL_TYPES[meta["kind"]] != cell.get("cell_type"):
            raise LessonWriteError("cell_type_mismatch")


def validate(data: bytes) -> Validated:
    """FR-LESSON-1 in order, then the canonical bytes and their sha256 (FR-LESSON-2)."""
    doc = _parse(data)
    _check_ids(doc["cells"])
    node = _nbformat_valid(doc)
    _check_cells(doc)
    try:
        written: str = nbformat.writes(node)  # type: ignore[no-untyped-call]
    except RecursionError:
        raise LessonWriteError("not_nbformat") from None
    try:
        canonical = written.encode("utf-8")
    except UnicodeEncodeError:
        raise LessonWriteError("not_utf8") from None
    if len(canonical) > NOTEBOOK_MAX_BYTES:
        raise LessonWriteError("too_large")
    if len(doc["cells"]) > CELLS_MAX:
        raise LessonWriteError("too_many_cells")
    # The notebook as stored: parsed from the canonical bytes, so keys nbformat drops on write are gone too.
    stored: dict[str, Any] = json.loads(canonical)
    return Validated(stored, canonical, hashlib.sha256(canonical).hexdigest(), len(doc["cells"]))


def _list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


def _span_refs(reader: dict[str, Any] | None) -> Iterator[tuple[str, str | None]]:
    """(span, quote_sha256 or None) of the schema's span holders in a validated `metadata.reader`: claim
    citations, cell citations, `source_ref`, `source_refs` and the lab `reference`; never a free-key map
    such as a tradeoff's `rejected_because`."""
    if reader is None:
        return
    holders: list[Any] = [c for claim in _list(reader.get("claims")) if isinstance(claim, dict)
                          for c in _list(claim.get("citations"))]
    holders += _list(reader.get("citations")) + _list(reader.get("source_refs"))
    holders += [reader.get("source_ref"), reader.get("reference")]
    for holder in holders:
        if isinstance(holder, dict) and isinstance(holder.get("span"), str):
            quote = holder.get("quote_sha256")
            yield holder["span"], quote if isinstance(quote, str) else None


def span_refs(notebook: dict[str, Any]) -> list[tuple[str, str | None]]:
    """The notebook's distinct span references in order: citations, source refs, lab refs (FR-LESSON-32)."""
    found = (ref for cell in notebook["cells"] for ref in _span_refs(_reader(cell.get("metadata"))))
    return list(dict.fromkeys(found))


def graded_items(notebook: dict[str, Any]) -> list[Item]:
    """FR-LESSON-34: the graded items of a validated notebook in (cell index, item index) order."""
    items: list[Item] = []
    for cell_index, cell in enumerate(notebook["cells"]):
        meta = _reader(cell.get("metadata"))
        if meta is None:
            continue
        for item_index, entry in _graded_entries(meta):
            answer = entry.get("answer") if entry is not meta else None
            items.append(Item(
                cell_id=cell["id"],
                cell_index=cell_index,
                item_id=cell["id"] if entry is meta else entry["id"],
                item_index=item_index,
                cell_kind=meta["kind"],
                answer_type=None if answer is None else answer["type"],
                concepts=tuple(entry["concepts"]),
                answer=answer,
            ))
    return items


def lesson_meta(notebook: dict[str, Any]) -> tuple[tuple[str, ...], str | None]:
    """FR-LESSON-34: the notebook's `teaches` (empty when absent) and `language` (None when absent)."""
    reader = _reader(notebook.get("metadata")) or {}
    return tuple(reader.get("teaches", ())), reader.get("language")


def notes_ids(notebook: dict[str, Any]) -> set[str]:
    """Ids of the cells whose kind is `notes` (learner-owned, INV-LESSON-3)."""
    return {
        cell["id"]
        for cell in notebook["cells"]
        if (_reader(cell.get("metadata")) or {}).get("kind") == "notes"
    }
