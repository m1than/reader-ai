"""The event contract as data (SRV-LEARNER `event_contract`, FR-LEARNER-5): the shape of one posted item,
checked before any database read, and the canonical `detail` the server stores. The writer of `detail`."""

from __future__ import annotations

import json
import math
import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Final

from reader.learner.ids import canonical_uuid, client_id, hex64

DETAIL_BYTES: Final = 4096
EXACT_CHARS: Final = 200
NUMBER_ABS_MAX: Final = 1e15
ID_CHARS: Final = 64
CLIENT_TIME_CHARS: Final = 64
CLIENT_REVISIONS_MAX: Final = 10_000
REASON_CHARS: Final = 500
CELL_ID: Final = re.compile(r"[A-Za-z0-9_-]{1,64}")
RATINGS: Final = frozenset({"again", "hard", "good", "easy"})
VERDICTS: Final = frozenset({"correct", "wrong"})

COMMON_REQUIRED: Final = ("id", "kind", "session_id")
COMMON_OPTIONAL: Final = ("client",)
FORBIDDEN: Final = frozenset(
    {
        "seq",
        "recorded_at",
        "attempt",
        "outcome",
        "served_as",
        "session_kind",
        "concepts",
        "lesson_id",
        "revision_sha256",
        "course_id",
        "cell_kind",
        "answer_type",
        "skill",
        "skills_version",
        "facet",
        "far_label",
        "diagram_role",  # the server copies the role and the versions from the session (FR-LEARNER-26)
        "rules_version",
        "registry_version",
    }
)
DIAGRAM_KINDS: Final = frozenset({"diagram_shown", "diagram_drawn"})  # ADR-0047 D6: the server derives ids
SCENE_ELEMENTS_MAX: Final = 500  # ADR-0047 D6: bounds.scene_elements_max, each drawn client count
RESPONSE_PAIRS_MAX: Final = 32  # ADR-0047 D3: bounds.response_pairs_max
NODE_ID_CHARS: Final = 32  # ADR-0047 D2: bounds.node_id_chars
DRAWN_COUNTS: Final = ("unbound_arrows", "undirected_arrows", "free_texts")
DIAGRAM_ID_CHARS: Final = 64
KINDS: Final[Mapping[str, tuple[tuple[str, ...], tuple[str, ...]]]] = {
    "answer": (("cell_id", "item_id"), ("serve_id", "response", "self_verdict")),
    "recall_rating": (("cell_id", "rating"), ("serve_id", "item_id")),
    "lab_run": (("cell_id",), ("passed",)),
    "dispute": (("statement_id",), ("reason",)),
    "decline": (("route_id",), ()),
    "diagram_shown": (("cell_id", "diagram_id"), ()),
    "diagram_drawn": (("cell_id", "diagram_id", "pairs"), ()),
}
ABSENT: Final = object()


class Refused(Exception):
    """A per-item refusal; `code` is one of event_contract's refusal codes."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Event:
    id: uuid.UUID | None  # None for a diagram kind: the store derives it (FR-LEARNER-26)
    kind: str
    session_id: uuid.UUID
    fields: Mapping[str, Any] = field(default_factory=dict)

    @property
    def response(self) -> Any:
        return self.fields.get("response")

    def get(self, name: str) -> Any:
        return self.fields.get(name)


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def response_shape_ok(value: object) -> bool:
    """The type-independent response checks: null, a finite bounded number, or a bounded string."""
    if value is None:
        return True
    if isinstance(value, bool):
        return False
    if isinstance(value, int | float):
        return abs(value) <= NUMBER_ABS_MAX and math.isfinite(
            value
        )  # the bound first: a huge int overflows isfinite
    return isinstance(value, str) and len(value) <= EXACT_CHARS


def storable(value: object) -> bool:
    """No string in `value` (keys included) holds U+0000 or a lone surrogate (Postgres, UTF-8 refuse them)."""
    if isinstance(value, str):
        if "\x00" in value:
            return False
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            return False
        return True
    if isinstance(value, dict):
        return all(storable(k) and storable(v) for k, v in value.items())
    if isinstance(value, list):
        return all(storable(v) for v in value)
    return True


def _member(value: object, allowed: frozenset[str]) -> bool:
    return isinstance(value, str) and value in allowed


def _rfc3339(value: object) -> bool:
    if not isinstance(value, str) or len(value) > CLIENT_TIME_CHARS or "T" not in value.upper():
        return False
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return False
    return parsed.tzinfo is not None


def _client_ok(value: object, kind: str) -> bool:
    """The client object; `diagram_drawn` also takes the three scene counts (ADR-0047 D6)."""
    extra = set(DRAWN_COUNTS) if kind == "diagram_drawn" else set()
    if not isinstance(value, dict) or not set(value) <= {"started_at", "ended_at", "revisions"} | extra:
        return False
    if any(not _rfc3339(value[k]) for k in ("started_at", "ended_at") if k in value):
        return False
    counts_ok = all(
        _is_int(value[k]) and 0 <= value[k] <= SCENE_ELEMENTS_MAX for k in DRAWN_COUNTS if k in value
    )
    revisions = value.get("revisions", 0)
    return counts_ok and _is_int(revisions) and 0 <= revisions <= CLIENT_REVISIONS_MAX


def _diagram_id(value: object) -> bool:
    return isinstance(value, str) and 1 <= len(value) <= DIAGRAM_ID_CHARS


def _pairs_ok(value: object) -> bool:
    """0..RESPONSE_PAIRS_MAX pairs, each a list of exactly two node-id strings (ADR-0047 D3)."""
    if not isinstance(value, list) or len(value) > RESPONSE_PAIRS_MAX:
        return False
    return all(
        isinstance(pair, list)
        and len(pair) == 2
        and all(isinstance(node, str) and 1 <= len(node) <= NODE_ID_CHARS for node in pair)
        for pair in value
    )


def _short(value: object) -> bool:
    return isinstance(value, str) and 1 <= len(value) <= ID_CHARS


def _cell(value: object) -> bool:
    return isinstance(value, str) and CELL_ID.fullmatch(value) is not None


def _kind_ok(kind: str, raw: Mapping[str, Any]) -> bool:
    if kind == "answer":
        # a list of pairs is admitted before addressing; the item's type decides it (FR-LEARNER-6)
        response = raw.get("response")
        return (
            _cell(raw["cell_id"])
            and _short(raw["item_id"])
            and ("serve_id" not in raw or canonical_uuid(raw["serve_id"]) is not None)
            and (response_shape_ok(response) or _pairs_ok(response))
            and ("self_verdict" not in raw or _member(raw["self_verdict"], VERDICTS))
        )
    if kind == "diagram_shown":
        return _cell(raw["cell_id"]) and _diagram_id(raw["diagram_id"])
    if kind == "diagram_drawn":
        return _cell(raw["cell_id"]) and _diagram_id(raw["diagram_id"]) and _pairs_ok(raw["pairs"])
    if kind == "recall_rating":
        return (
            _cell(raw["cell_id"])
            and _member(raw["rating"], RATINGS)
            and ("serve_id" not in raw or canonical_uuid(raw["serve_id"]) is not None)
            and raw.get("item_id", raw["cell_id"]) == raw["cell_id"]
        )
    if kind == "lab_run":
        return _cell(raw["cell_id"]) and ("passed" not in raw or isinstance(raw["passed"], bool))
    if kind == "dispute":
        reason = raw.get("reason", "")
        return (
            hex64(raw["statement_id"]) is not None and isinstance(reason, str) and len(reason) <= REASON_CHARS
        )
    return hex64(raw["route_id"]) is not None


def parse(raw: object) -> Event:
    """The checked event, or Refused('event_invalid')."""
    if not isinstance(raw, dict):
        raise Refused("event_invalid")
    kind = raw.get("kind")
    if not isinstance(kind, str) or kind not in KINDS:
        raise Refused("event_invalid")
    required, optional = KINDS[kind]
    keys = set(raw)
    diagram = kind in DIAGRAM_KINDS
    common = ("kind", "session_id") if diagram else COMMON_REQUIRED  # a diagram kind has no client id
    if keys & FORBIDDEN or not set(common + required) <= keys:
        raise Refused("event_invalid")
    if diagram and "id" in keys:
        raise Refused("event_invalid")
    if not keys <= set(COMMON_REQUIRED + COMMON_OPTIONAL + required + optional):
        raise Refused("event_invalid")
    session_id = canonical_uuid(raw["session_id"])
    event_id = None if diagram else client_id(raw["id"])
    if session_id is None or (not diagram and event_id is None):
        raise Refused("event_invalid")
    if "client" in raw and not _client_ok(raw["client"], kind):
        raise Refused("event_invalid")
    if not _kind_ok(kind, raw):
        raise Refused("event_invalid")
    # Only now, with every value a scalar or the flat client object (depth <= 2), walk the strings: a client
    # may nest a value arbitrarily deep, and the shape checks above refuse that without recursion.
    if not storable(raw):
        raise Refused("event_invalid")
    fields = {k: v for k, v in raw.items() if k not in COMMON_REQUIRED}
    return Event(event_id, kind, session_id, fields)


def detail_of(event: Event) -> dict[str, Any]:
    """The kind-specific free data: response, self verdict, rating, passed, client object, reason."""
    names = ("response", "self_verdict", "rating", "passed", "client", "reason", "pairs")
    return {k: event.fields[k] for k in names if event.fields.get(k) is not None}


def detail_bytes(event: Event) -> bytes:
    return json.dumps(detail_of(event), sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )
