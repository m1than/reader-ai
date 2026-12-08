"""The prompt, the answer check and the reserve floor (SRV-TUTOR FR-TUTOR-6, -7, -8; INV-TUTOR-2, -3).

Pure functions over data. The model sees source aliases s1…sk, never a span id; the alias → span map stays
here. A block is supported only when its quote, after collapsing whitespace and NFC, occurs in the first
source it names. Nothing here logs.
"""

from __future__ import annotations

import functools
import hashlib
import json
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, Final, Protocol

from reader.agent.pricing import micro, rates
from reader.tutor import params
from reader.tutor.errors import TutorError, TutorTransient

# The prompt in force (tutor_partial_v2; v3 rejected on P5), chosen here only; SRV-OBS's registry names it.
SYSTEM_PROMPT: Final = Path(__file__).resolve().parent / "prompts" / "answer-v2.md"
# The prompt without sources gets what the bounds give question, cell and JSON overhead: 3000 + 4000 + 1000.
_QUESTION_CELL_BYTES: Final = params.QUESTION_CELL_BYTES_MAX
_FENCE: Final = re.compile(r"\A```(?:json)?[ \t]*\n(.*)\n```\Z", re.DOTALL)
_BLOCK_KEYS: Final = frozenset({"text", "spans", "quote"})
_TOP_KEYS: Final = frozenset({"blocks", "insufficient"})
_GAPS_KEY: Final = "gaps"  # tutor_partial_v2: optional, so an answer-v1 reply (no gaps) still parses
# A gap names a missing topic only (tutor_partial_v2, round 2): an alias token as sent (case-sensitive) or a
# span locator in it is a citation; a sentence terminator followed by whitespace makes it more than a topic.
_ALIAS_TOKEN: Final = re.compile(r"(?<!\w)s[0-9]+(?!\w)")
ALIAS_TOKEN: Final = _ALIAS_TOKEN  # shared with the closing question's citation test (FR-TUTOR-24)
_CLOSING_KEY: Final = "closing_question"  # goal_tutor_revision: allowed only for a question sent with a goal
_TERMINATOR: Final = re.compile(r"[.!?…]\s")
GROUNDED: Final = "grounded"
GROUNDED_PARTIAL: Final = "grounded_partial"
UNGROUNDED: Final = "ungrounded"
LOCATOR_PREFIX: Final = "spn:"  # SRV-INGEST FR-INGEST-33's span locators; a legacy `<sha>:<seq>` id has none


@dataclass(frozen=True)
class Span:
    """A retrieved span, in rank order: its locator, page, text and stored quote hash (FR-INGEST-34)."""

    span_id: str
    page: int
    text: str
    quote_sha256: str | None = None
    rank: int | None = None  # the find card's rank when the span is that card's own span (a primary)


@dataclass(frozen=True)
class Part:
    """A span inside a sent passage: its id, page, stored hash and range in the passage's normalised text."""

    span_id: str
    page: int
    quote_sha256: str | None
    start: int
    stop: int


@dataclass(frozen=True)
class Source:
    """A passage as sent (FR-TUTOR-6, kl_revision_wide): its alias, page and text (the spans' texts, each
    cut, joined by a newline); `span_id` / `quote_sha256` name its representative span (its first find
    primary in rank order, else its first span); `parts` map ranges of the normalised text back to spans."""

    alias: str
    span_id: str
    page: int
    text: str
    quote_sha256: str | None = None
    parts: tuple[Part, ...] = ()
    norm: str = ""

    def spans(self) -> tuple[Part, ...]:
        if self.parts:
            return self.parts
        return (Part(self.span_id, self.page, self.quote_sha256, 0, len(normalize(self.text))),)

    def normalised(self) -> str:
        return self.norm if self.parts else normalize(self.text)


@dataclass(frozen=True)
class Cell:
    id: str
    kind: str
    text: str


@dataclass(frozen=True)
class Prompt:
    text: str
    sources: tuple[Source, ...]
    goal_sent: bool = False  # FR-TUTOR-23: the document carries the `goal` key


class GoalText(Protocol):
    """The goal text a prompt may carry (reader.tutor.goal.GoalKey)."""

    @property
    def statement(self) -> str: ...
    @property
    def use_where(self) -> str: ...
    @property
    def use_how(self) -> str: ...


@dataclass(frozen=True)
class Block:
    text: str
    kept: tuple[str, ...]  # aliases of the sent set, deduplicated, in the model's order
    quote: str
    supported: bool
    cited: tuple[Part, ...] = ()  # a supported block: the spans its quote covers, in reading order


@dataclass(frozen=True)
class Checked:
    """FR-TUTOR-8 (tutor_partial_v2): `outcome` is grounded (every block supported, no gaps, not
    insufficient), grounded_partial (the same with valid gaps) or ungrounded; `grounded`: the first only."""

    blocks: tuple[Block, ...]
    insufficient: bool
    grounded: bool
    gaps: tuple[str, ...] = ()
    gaps_valid: bool = True
    outcome: str = UNGROUNDED
    gaps_in_sources: int = 0  # reported only, never a validity test


@functools.cache
def system_prompt() -> tuple[str, str]:
    """The versioned system prompt and the sha256 of its bytes (FR-TUTOR-6)."""
    data = SYSTEM_PROMPT.read_bytes()
    return data.decode("utf-8"), hashlib.sha256(data).hexdigest()


def cut_bytes(text: str, limit: int) -> str:
    """`text` cut to at most `limit` UTF-8 bytes: at the last whitespace within the limit, else a hard cut on
    a character boundary."""
    data = text.encode("utf-8")
    if len(data) <= limit:
        return text
    head = data[: max(limit, 0)].decode("utf-8", errors="ignore")
    if text[len(head) : len(head) + 1].isspace():
        return head.rstrip()
    space = max((i for i, ch in enumerate(head) if ch.isspace()), default=-1)
    return head[:space].rstrip() if space > 0 else head


def _size(doc: Mapping[str, Any]) -> int:
    return len(json.dumps(doc, ensure_ascii=False).encode("utf-8"))


def _doc(
    question: str, cell: Cell | None, sources: Sequence[Source], goal: list[str] | None = None
) -> dict[str, Any]:
    doc: dict[str, Any] = {
        "question": question,
        "cell": None if cell is None else {"id": cell.id, "kind": cell.kind, "text": cell.text},
    }
    if goal is not None:  # FR-TUTOR-23 (c): [statement, where, how]; `use` null when both are empty
        statement, where, how = goal
        doc["goal"] = {"statement": statement, "use": {"where": where, "how": how} if where or how else None}
    doc["sources"] = [{"id": s.alias, "page": s.page, "text": s.text} for s in sources]
    return doc


def _fit(parts: list[str], field: int, question: str, cell: Cell | None) -> str:
    """FR-TUTOR-23 (d): the longest prefix of one goal field with which the document fits (escaped bytes);
    empty when none does. A binary search, since escaping makes bytes per character uneven."""
    text, low, high = parts[field], 0, len(parts[field])
    while low < high:
        mid = (low + high + 1) // 2
        trial = [*parts[:field], text[:mid], *parts[field + 1 :]]
        if _size(_doc(question, cell, [], trial)) <= _QUESTION_CELL_BYTES:
            low = mid
        else:
            high = mid - 1
    return text[:low].rstrip() if low < len(text) else text[:low]


def _shrink(text: str, excess: int) -> str:
    return cut_bytes(text, max(len(text.encode("utf-8")) - max(excess, 1), 0))


def source(alias: str, item: Span | Sequence[Span]) -> Source:
    """FR-TUTOR-6 (kl_revision_wide): one passage (or one span) as sent. Each span is cut to span_bytes_max;
    the normalised text is the join, with one space, of the spans' normalised texts, empty ones skipped: it
    equals normalize() of the sent text: the newline separator is whitespace and composes with nothing."""
    spans = [item] if isinstance(item, Span) else list(item)
    cut = [cut_bytes(s.text, params.SPAN_BYTES_MAX) for s in spans]
    parts: list[Part] = []
    norms: list[str] = []
    at = 0
    for span, body in zip(spans, cut, strict=True):
        if norm := normalize(body):
            parts.append(Part(span.span_id, span.page, span.quote_sha256, at, at + len(norm)))
            norms.append(norm)
            at += len(norm) + 1
    primaries = [s for s in spans if s.rank is not None]
    rep = min(primaries, key=lambda s: s.rank or 0) if primaries else spans[0]
    return Source(alias, rep.span_id, spans[0].page, "\n".join(cut), rep.quote_sha256, tuple(parts),
                  " ".join(norms))


def sources_bytes(items: Sequence[Span | Sequence[Span]]) -> int:
    """The JSON size of the sources array these passages make (FR-TUTOR-5's selection budget)."""
    sent = [source(f"s{i + 1}", item) for i, item in enumerate(items)]
    return len(json.dumps(_doc("", None, sent)["sources"], ensure_ascii=False).encode("utf-8"))


def build_prompt(
    question: str, cell: Cell | None, spans: Sequence[Span | Sequence[Span]], goal: GoalText | None = None
) -> Prompt:
    """FR-TUTOR-6: the user prompt as one JSON document, sized after escaping, lowest ranks dropped first.
    Each item is one source: a span, or a passage of spans (kl_revision_wide). With a goal (FR-TUTOR-23),
    the goal's how, where and statement are cut first, then the cell, then the question; a statement cut to
    nothing sends no goal, and the prompt is built again from the uncut question and cell."""
    sources = [source(f"s{i + 1}", item) for i, item in enumerate(spans[: params.SOURCES_MAX])]
    if not sources:
        raise TutorError("sources_unavailable")
    original_question, original_cell = question, cell
    question = cut_bytes(question, params.QUESTION_BYTES_MAX)
    if cell is not None:
        cell = Cell(cell.id, cell.kind, cut_bytes(cell.text, params.CELL_BYTES_MAX))
    parts = None if goal is None else [goal.statement, goal.use_where, goal.use_how]
    while (excess := _size(_doc(question, cell, [], parts)) - _QUESTION_CELL_BYTES) > 0:
        if parts is not None and (field := next((i for i in (2, 1, 0) if parts[i]), None)) is not None:
            parts[field] = _fit(parts, field, question, cell)
        elif cell is not None and cell.text:
            cell = Cell(cell.id, cell.kind, _shrink(cell.text, excess))
        elif question:
            question = _shrink(question, excess)
        else:  # only the cell id and kind are left; they are short structural strings
            break
    if parts is not None and not parts[0]:  # a statement cut to nothing: no goal is sent
        return build_prompt(original_question, original_cell, spans)
    while sources and _size(_doc(question, cell, sources, parts)) > params.PROMPT_BYTES_MAX:
        sources.pop()
    if not sources:
        raise TutorError("sources_unavailable")
    text = json.dumps(_doc(question, cell, sources, parts), ensure_ascii=False)
    return Prompt(text, tuple(sources), parts is not None)


def _invalid() -> TutorTransient:
    return TutorTransient("output_invalid")


def _block(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict) or set(raw) != _BLOCK_KEYS:
        raise _invalid()
    text, spans, quote = raw["text"], raw["spans"], raw["quote"]
    if not isinstance(text, str) or not 1 <= len(text) <= params.BLOCK_CHARS_MAX:
        raise _invalid()
    if not isinstance(spans, list) or len(spans) > params.SPANS_PER_BLOCK_MAX:
        raise _invalid()
    if not all(isinstance(s, str) for s in spans) or not isinstance(quote, str):
        raise _invalid()
    return {"text": text, "spans": list(spans), "quote": quote}


def parse(text: str, allow_closing: bool = False) -> dict[str, Any]:
    """FR-TUTOR-8: one JSON object of the answer shape, maybe in one ```json fence; else `output_invalid`.
    With `allow_closing` (a question sent with a goal, FR-TUTOR-24) the object may also carry
    `closing_question`, returned as found (any JSON value; FR-TUTOR-24's check keeps or drops it)."""
    body = text.strip()
    fenced = _FENCE.match(body)
    if fenced:
        body = fenced.group(1)
    try:
        raw = json.loads(body)
    except ValueError, RecursionError:
        raise _invalid() from None
    optional = {_GAPS_KEY, _CLOSING_KEY} if allow_closing else {_GAPS_KEY}
    if not isinstance(raw, dict) or set(raw) - optional != _TOP_KEYS:
        raise _invalid()
    if type(raw["insufficient"]) is not bool:
        raise _invalid()
    blocks = raw["blocks"]
    if not isinstance(blocks, list) or not 1 <= len(blocks) <= params.BLOCKS_MAX:
        raise _invalid()
    gaps = raw.get(_GAPS_KEY, [])
    if not isinstance(gaps, list) or len(gaps) > params.GAPS_MAX:
        raise _invalid()
    if not all(isinstance(g, str) and len(g) <= params.GAP_RAW_CHARS_MAX for g in gaps):
        raise _invalid()
    parsed = {"blocks": [_block(b) for b in blocks], "gaps": list(gaps), "insufficient": raw["insufficient"]}
    if allow_closing:
        parsed[_CLOSING_KEY] = raw.get(_CLOSING_KEY)
    return parsed


def normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def _covered(quote: str, source: Source) -> tuple[Part, ...] | None:
    """FR-TUTOR-8: the spans a quote of quote_words words covers at its first occurrence in the source's
    normalised text, or None (not found, outside the word bounds, or more than spans_per_block_max spans)."""
    words = normalize(quote).split()
    low, high = params.QUOTE_WORDS
    if not low <= len(words) <= high:
        return None
    needle = " ".join(words)
    at = source.normalised().find(needle)
    if at < 0:
        return None
    stop = at + len(needle)
    covered = tuple(p for p in source.spans() if p.start < stop and p.stop > at)
    return covered if 0 < len(covered) <= params.SPANS_PER_BLOCK_MAX else None


def check(output: Mapping[str, Any], sent: Sequence[Source]) -> Checked:
    """FR-TUTOR-8 by code: aliases outside the sent set removed, duplicates collapsed, quotes verified."""
    by_alias = {s.alias: s for s in sent}
    blocks = []
    for raw in output["blocks"]:
        kept = tuple(dict.fromkeys(a for a in raw["spans"] if a in by_alias))
        covered = _covered(raw["quote"], by_alias[kept[0]]) if kept else None
        blocks.append(Block(raw["text"], kept, raw["quote"], covered is not None, covered or ()))
    insufficient = bool(output["insufficient"])
    gaps = tuple(output.get(_GAPS_KEY, ()))
    gaps_valid = all(gap_ok(g, sent) for g in gaps)
    if insufficient or not all(b.supported for b in blocks) or not gaps_valid:
        outcome = UNGROUNDED
    else:
        outcome = GROUNDED_PARTIAL if gaps else GROUNDED
    in_sources = sum(1 for g in gaps if gap_in_sources(g, sent))
    return Checked(tuple(blocks), insufficient, outcome == GROUNDED, gaps, gaps_valid, outcome, in_sources)


def gap_ok(gap: str, sent: Sequence[Source]) -> bool:
    """tutor_partial_v2 (round 2): a gap's shape (stripped, non-empty, one line, ≤ gap_chars_max characters
    and ≤ gap_words_max words, no sentence terminator then whitespace) and no citation (`spn:`, or an alias
    actually sent, as a case-sensitive token). Its content is not verified: a fact in topic shape passes."""
    text = gap.strip()
    if not text or len(text.splitlines()) > 1 or len(text) > params.GAP_CHARS_MAX:
        return False
    if len(text.split()) > params.GAP_WORDS_MAX or _TERMINATOR.search(text):
        return False
    aliases = {s.alias for s in sent}
    return "spn:" not in text and not any(m.group(0) in aliases for m in _ALIAS_TOKEN.finditer(text))


def gap_in_sources(gap: str, sent: Sequence[Source]) -> bool:
    """Reported only (`gaps_in_sources`): some run of quote_words' lower bound of consecutive normalised words
    of the gap occurs in a sent source's normalised text."""
    words = normalize(gap).split()
    low = params.QUOTE_WORDS[0]
    windows = {" ".join(words[i : i + low]) for i in range(len(words) - low + 1)}
    return any(w in s.normalised() for s in sent for w in windows)


def citations(
    kept: Sequence[str], sent: Sequence[Source], title: str, cited: Sequence[Part] = ()
) -> list[dict[str, Any]]:
    """FR-TUTOR-8: at most spans_per_block_max citations, from the sent spans only (never from model text):
    the spans a supported quote covers, then each other kept alias's representative span (for an unsupported
    block, each kept alias's). The stored quote hash goes only beside a locator: a legacy `<sha>:<seq>` id
    never carries one (fail-closed)."""
    by_alias = {s.alias: s for s in sent}
    refs = [(p.span_id, p.page, p.quote_sha256) for p in cited]
    for alias in kept[1:] if cited else kept:
        source = by_alias[alias]
        refs.append((source.span_id, source.page, source.quote_sha256))
    out: list[dict[str, Any]] = []
    for span_id, page, quote_sha256 in refs[: params.SPANS_PER_BLOCK_MAX]:
        entry: dict[str, Any] = {"span": span_id, "page": page, "material_title": title}
        if quote_sha256 is not None and span_id.startswith(LOCATOR_PREFIX):
            entry["quote_sha256"] = quote_sha256
        out.append(entry)
    return out


def floor_usd(model: str, system_bytes: int, prompt_bytes: int) -> Decimal:
    """The tutor's worst case for one attempt (VEC-TUTOR-3): every byte sent as one token written to the
    1-hour cache, plus the CLI's overhead, plus the output cap at the output rate."""
    table = rates(model)
    tokens = params.CLI_OVERHEAD_TOKENS + system_bytes + prompt_bytes
    total = Decimal(tokens) * table["cache_write_1h"] + Decimal(params.MAX_OUTPUT_TOKENS) * table["output"]
    return micro(total / Decimal(10**6))


def max_reserve_usd(model: str) -> Decimal:
    return floor_usd(model, params.SYSTEM_BYTES_MAX, params.PROMPT_BYTES_MAX)
