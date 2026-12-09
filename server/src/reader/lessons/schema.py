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
    graph: GraphKey | None = None  # FR-LESSON-34: (nodes, key) of a graph item; None for every other item


GraphKey = tuple[tuple[str, ...], tuple[tuple[str, str], ...]]


@dataclass(frozen=True)
class CellDiagram:
    """FR-LESSON-34: a diagram a cell shows; its edges and blank ids are the parts the reads carry."""

    diagram_id: str
    cell_id: str
    concept: str | None
    nodes: tuple[str, ...]
    edges: tuple[tuple[str, str, str, str], ...]  # (edge id, from, to, rel) in spec order
    blank: tuple[str, ...]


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


def _diagrams(doc: dict[str, Any]) -> list[dict[str, Any]]:
    meta = _reader(doc.get("metadata"))
    return [d for d in _list(meta.get("diagrams")) if isinstance(d, dict)] if meta is not None else []


def _shown(cell: dict[str, Any]) -> str | None:
    """The diagram a cell shows (`metadata.reader.diagram`), or None."""
    meta = _reader(cell.get("metadata"))
    value = None if meta is None else meta.get("diagram")
    return value if isinstance(value, str) else None


def _graph_answers(doc: dict[str, Any]) -> list[dict[str, Any]]:
    """The graph answers of the notebook's check items (FR-LESSON-33)."""
    found: list[dict[str, Any]] = []
    for cell in doc["cells"]:
        meta = _reader(cell.get("metadata"))
        if meta is None:
            continue
        for _, entry in _graded_entries(meta):
            answer = entry.get("answer") if entry is not meta else None
            if isinstance(answer, dict) and answer.get("type") == "graph":
                found.append(answer)
    return found


def _cite_ok(cite: str) -> None:
    """Step 7b for a diagram cite: the locator parses (start <= end, `#n` as the locator allows)."""
    try:
        locator.parse(cite)
    except locator.LocatorError:
        raise LessonWriteError("cell_schema") from None


def _check_one_diagram(d: dict[str, Any]) -> None:
    """Step 7d within one diagram: distinct element ids, edges join two different nodes, no repeated
    (from, to, rel), no two contrasts edges on one pair, blank entries name an element, cites parse."""
    nodes = [n["id"] for n in d["nodes"]]
    edges = d["edges"]
    elements = nodes + [e["id"] for e in edges]
    if len(set(elements)) != len(elements):
        raise LessonWriteError("cell_schema")
    node_set = set(nodes)
    directed: set[tuple[str, str, str]] = set()
    contrasts: set[frozenset[str]] = set()
    for e in edges:
        if e["from"] not in node_set or e["to"] not in node_set or e["from"] == e["to"]:
            raise LessonWriteError("cell_schema")
        if (e["from"], e["to"], e["rel"]) in directed:
            raise LessonWriteError("cell_schema")
        directed.add((e["from"], e["to"], e["rel"]))
        if e["rel"] == "contrasts":
            pair = frozenset((e["from"], e["to"]))
            if pair in contrasts:
                raise LessonWriteError("cell_schema")
            contrasts.add(pair)
    if not set(d.get("blank", [])) <= set(elements):
        raise LessonWriteError("cell_schema")
    for cite in [n["cite"] for n in d["nodes"] if "cite" in n] + [e["cite"] for e in edges]:
        _cite_ok(cite)


def _check_diagrams(doc: dict[str, Any]) -> None:
    """Step 7d (FR-LESSON-1): the diagrams, the cells that show them and the graph items that name them."""
    diagrams = _diagrams(doc)
    by_id = {d["id"]: d for d in diagrams}
    if len(by_id) != len(diagrams):
        raise LessonWriteError("cell_schema")
    for d in diagrams:
        _check_one_diagram(d)
    shown = [name for cell in doc["cells"] if (name := _shown(cell)) is not None]
    graphs = _graph_answers(doc)
    named = [g["diagram"] for g in graphs]
    if len(set(shown)) != len(shown) or len(set(named)) != len(named):
        raise LessonWriteError("cell_schema")  # no two cells, and no two graph items, name one diagram
    if not set(shown) <= set(by_id) or not set(named) <= set(by_id) or set(shown) & set(named):
        # a named diagram exists, and a graph item's diagram is shown by no cell
        raise LessonWriteError("cell_schema")
    for g in graphs:
        if not any(e["rel"] == g["rel"] for e in by_id[g["diagram"]]["edges"]):
            raise LessonWriteError("cell_schema")


def _graph_of(by_id: dict[str, dict[str, Any]], answer: dict[str, Any] | None) -> GraphKey | None:
    """FR-LESSON-34: (nodes in spec order, the sorted distinct (from, to) pairs of the answer's rel)."""
    if answer is None or answer.get("type") != "graph":
        return None
    diagram = by_id[answer["diagram"]]
    nodes = tuple(n["id"] for n in diagram["nodes"])
    key = tuple(sorted({(e["from"], e["to"]) for e in diagram["edges"] if e["rel"] == answer["rel"]}))
    return nodes, key


def cell_diagrams(notebook: dict[str, Any]) -> list[CellDiagram]:
    """FR-LESSON-34: the diagrams the cells show, in cell order (a graph item's diagram is in none)."""
    by_id = {d["id"]: d for d in _diagrams(notebook)}
    found: list[CellDiagram] = []
    for cell in notebook["cells"]:
        name = _shown(cell)
        if name is None:
            continue
        d = by_id[name]
        found.append(
            CellDiagram(
                diagram_id=name,
                cell_id=cell["id"],
                concept=d.get("concept"),
                nodes=tuple(n["id"] for n in d["nodes"]),
                edges=tuple((e["id"], e["from"], e["to"], e["rel"]) for e in d["edges"]),
                blank=tuple(d.get("blank", ())),
            )
        )
    return found


# ---- FR-LESSON-36: the Mermaid fallback -------------------------------------------------------------------

FENCE_INFO: Final = "mermaid reader-diagram"
_OPEN_RE: Final = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_CLOSE_RE: Final = re.compile(r"^ {0,3}(`{3,}|~{3,})[ \t]*$")
_ESCAPES: Final = (
    ("#", "#35;"),
    ('"', "#quot;"),
    ("<", "#lt;"),
    (">", "#gt;"),
    ("&", "#amp;"),
    (":", "#58;"),
)
_UNESCAPE: Final = {"35": "#", "quot": '"', "lt": "<", "gt": ">", "amp": "&", "58": ":"}
_DECODE_RE: Final = re.compile(r"#(35|quot|lt|gt|amp|58);")
_NODE_LINE: Final = re.compile(r'^  n(\d+)\["(.*)"\]$')
_EDGE_LINE: Final = re.compile(r'^  n(\d+) (-->|---)\|"(.*)"\| n(\d+)$')


def _split_lines(source: str) -> list[str]:
    """Lines after each newline; a line keeps its terminator."""
    parts = source.split("\n")
    lines = [part + "\n" for part in parts[:-1]]
    return lines + ([parts[-1]] if parts[-1] else [])


def _content(line: str) -> str:
    """The line without its newline and without one trailing carriage return."""
    text = line[:-1] if line.endswith("\n") else line
    return text[:-1] if text.endswith("\r") else text


def _opener(text: str) -> str | None:
    """The fence run of an opening line of a diagram block, or None."""
    match = _OPEN_RE.match(text)
    if match is None or match.group(2).strip(" \t") != FENCE_INFO:
        return None
    return match.group(1)


def fallback_spans(source: str) -> list[tuple[int, int]]:
    """FR-LESSON-36: the character spans [start, end) of the diagram blocks in a source, each with its
    terminator; an unterminated block runs to the end. Exported for SRV-PIPELINE's `to_compact`."""
    lines = _split_lines(source)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))
    spans: list[tuple[int, int]] = []
    index = 0
    while index < len(lines):
        fence = _opener(_content(lines[index]))
        if fence is None:
            index += 1
            continue
        close = index + 1
        while close < len(lines):
            match = _CLOSE_RE.match(_content(lines[close]))
            if match is not None and match.group(1)[0] == fence[0] and len(match.group(1)) >= len(fence):
                break
            close += 1
        last = min(close, len(lines) - 1)
        spans.append((offsets[index], offsets[last + 1]))
        index = last + 1
    return spans


def _cut(text: str, spans: list[tuple[int, int]]) -> str:
    kept: list[str] = []
    position = 0
    for start, end in spans:
        kept.append(text[position:start])
        position = end
    kept.append(text[position:])
    return "".join(kept)


def _remainder(source: str, shows: bool) -> str:
    """Removal to a fixed point: blocks out; after a removal or in a cell that shows a diagram, trailing
    CR and LF are trimmed; repeated until neither changes the text."""
    text = source
    while True:
        spans = fallback_spans(text)
        if spans:
            text = _cut(text, spans)
        trimmed = text.rstrip("\r\n") if (spans or shows) else text
        if not spans and trimmed == text:
            return text
        text = trimmed


def _escape(text: str) -> str:
    for char, written in _ESCAPES:
        text = text.replace(char, written)
    return text


def _block(diagram: dict[str, Any]) -> str:
    """The block written from a spec (FR-LESSON-36): generated node ids n1, n2, ... in spec order."""
    ids = {node["id"]: f"n{index + 1}" for index, node in enumerate(diagram["nodes"])}
    lines = ["```mermaid reader-diagram", "flowchart LR"]
    for index, node in enumerate(diagram["nodes"]):
        lines.append(f'  n{index + 1}["{_escape(node["label"])}"]')
    for edge in diagram["edges"]:
        text = edge["rel"] + (f": {_escape(edge['label'])}" if "label" in edge else "")
        arrow = "---" if edge["rel"] == "contrasts" else "-->"
        lines.append(f'  {ids[edge["from"]]} {arrow}|"{text}"| {ids[edge["to"]]}')
    lines.append("```")
    return "\n".join(lines)


def with_fallbacks(notebook: dict[str, Any]) -> dict[str, Any]:
    """FR-LESSON-36 (pure, idempotent): every markdown cell loses its diagram blocks; a cell that shows
    a diagram ends with one block written from the spec. Code cells are not touched."""
    out: dict[str, Any] = copy.deepcopy(notebook)
    by_id = {d["id"]: d for d in _diagrams(out)}
    for cell in out["cells"]:
        if cell.get("cell_type") != "markdown":
            continue
        source = cell.get("source", "")
        text = "".join(source) if isinstance(source, list) else str(source)
        name = _shown(cell)
        text = _remainder(text, name is not None)
        if name is not None:
            if text:
                text += "\n\n"
            text += _block(by_id[name])
        cell["source"] = text
    return out


def parse_fallback(block: str) -> tuple[tuple[str, ...], tuple[tuple[int, int, str, str | None], ...]]:
    """FR-LESSON-36: a block read back as its node labels (node order) and its edges (from index,
    to index, rel, label or None), decoding the escapes in one left-to-right pass."""

    def decode(text: str) -> str:
        return _DECODE_RE.sub(lambda m: _UNESCAPE[m.group(1)], text)

    labels: list[str] = []
    edges: list[tuple[int, int, str, str | None]] = []
    for line in block.split("\n"):
        node = _NODE_LINE.match(line)
        if node is not None:
            labels.append(decode(node.group(2)))
            continue
        edge = _EDGE_LINE.match(line)
        if edge is not None:
            rel, separator, label = edge.group(3).partition(": ")
            text = decode(label) if separator else None
            edges.append((int(edge.group(1)) - 1, int(edge.group(4)) - 1, rel, text))
    return tuple(labels), tuple(edges)


def validate(data: bytes) -> Validated:
    """FR-LESSON-1 in order, then the canonical bytes and their sha256 (FR-LESSON-2)."""
    doc = _parse(data)
    _check_ids(doc["cells"])
    node = _nbformat_valid(doc)
    _check_cells(doc)
    _check_diagrams(doc)  # step 7d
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
    by_id = {d["id"]: d for d in _diagrams(notebook)}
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
                graph=_graph_of(by_id, answer),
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
