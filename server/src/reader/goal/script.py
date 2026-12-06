"""The intake script as data (SRV-GOAL FR-GOAL-1): intake.yaml parsed into frozen dataclasses, refused on
any key, slot, kind, text or placeholder outside its closed sets. Every policy value the module uses is read
from `Script`."""

from __future__ import annotations

import functools
import string
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from ruamel.yaml import YAML

SCRIPT_FILE: Final = Path(__file__).resolve().parent / "intake.yaml"
SLOT_IDS: Final = tuple(f"Q{i}" for i in range(9))
KINDS: Final = {
    "Q0": "frame", "Q1": "text", "Q2": "text", "Q3": "text", "Q4": "text",
    "Q5": "form", "Q6": "pick", "Q7": "text", "Q8": "confirm",
}
FILL_TARGETS: Final = frozenset(
    {"outcome", "why", "evidence", "experience", "obstacle", "if_then", "use_how"}
)
CHIPS: Final = frozenset({"goal_kind", "self_level"})
TOP_KEYS: Final = frozenset({
    "version", "prompt", "languages", "caps", "fields", "slots", "summary_template", "consent_texts",
    "notices",
})
CAP_KEYS: Final = ("learner_turns", "active_seconds", "deadline_s", "probe_chars", "statement_chars",
                   "answer_chars", "redo_max")
FIELD_INT_KEYS: Final = ("text_chars", "use_contexts_max", "where_chars", "how_chars", "focus_lessons_max",
                         "skip_lessons_max")
SLOT_KEYS: Final = {
    "frame": (frozenset({"id", "name", "kind", "text"}), frozenset()),
    "text": (
        frozenset({"id", "name", "kind", "skippable", "probe_cap", "question", "scripted_probes", "fills"}),
        frozenset({"chips"}),
    ),
    "form": (frozenset({"id", "name", "kind", "skippable"}), frozenset()),
    "pick": (frozenset({"id", "name", "kind", "skippable", "question"}), frozenset()),
    "confirm": (frozenset({"id", "name", "kind"}), frozenset()),
}
CONSENT_KEYS: Final = ("intake", "tutor", "compile")
NOTICE_KEYS: Final = ("withdraw", "delete", "course_delete")


class ScriptError(ValueError):
    """intake.yaml does not match FR-GOAL-1's closed shape."""


@dataclass(frozen=True)
class Caps:
    learner_turns: int
    active_seconds: int
    deadline_s: int
    probe_chars: int
    statement_chars: int
    answer_chars: int
    redo_max: int


@dataclass(frozen=True)
class Fields:
    text_chars: int
    use_contexts_max: int
    where_chars: int
    how_chars: int
    focus_lessons_max: int
    skip_lessons_max: int
    goal_kind: tuple[str, ...]
    self_level: tuple[str, ...]


@dataclass(frozen=True)
class Slot:
    id: str
    name: str
    kind: str
    skippable: bool
    probe_cap: int
    question: Mapping[str, str]
    scripted_probes: Mapping[str, tuple[str, ...]]
    fills: Mapping[str, str]  # "question" | "probes" -> field
    chips: str | None
    text: Mapping[str, str]


@dataclass(frozen=True)
class TemplatePart:
    slot: str
    texts: Mapping[str, str]


@dataclass(frozen=True)
class Script:
    version: str
    prompt: str
    languages: tuple[str, ...]
    caps: Caps
    fields: Fields
    slots: tuple[Slot, ...]
    summary_template: tuple[TemplatePart, ...]
    consent_texts: Mapping[str, Mapping[str, str]]
    notices: Mapping[str, Mapping[str, str]]

    def slot(self, slot_id: str) -> Slot:
        for s in self.slots:
            if s.id == slot_id:
                return s
        raise KeyError(slot_id)

    def enum(self, chip: str) -> tuple[str, ...]:
        return self.fields.goal_kind if chip == "goal_kind" else self.fields.self_level


def probe_ok(text: str) -> bool:
    """FR-GOAL-8's question rule: right-stripped, it ends with its only "?"."""
    return text.rstrip().endswith("?") and text.count("?") == 1


def _fail(why: str) -> ScriptError:
    return ScriptError(f"intake script: {why}")


def _keys(value: Any, required: frozenset[str] | set[str], optional: frozenset[str] = frozenset(), *,
          where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _fail(f"{where} is not a mapping")
    keys = set(value)
    if not required <= keys or not keys <= required | optional:
        raise _fail(f"{where} keys {sorted(keys)}")
    return value


def _int(value: Any, where: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise _fail(f"{where} is not a non-negative integer")
    return value


def _texts(
    value: Any, languages: tuple[str, ...], where: str, max_chars: int | None = None
) -> dict[str, str]:
    data = _keys(value, set(languages), where=where)
    out: dict[str, str] = {}
    for lang in languages:
        text = data[lang]
        if not isinstance(text, str) or not text.strip():
            raise _fail(f"{where}.{lang} is not a text")
        if max_chars is not None and len(text) > max_chars:
            raise _fail(f"{where}.{lang} is longer than {max_chars}")
        out[lang] = text
    return out


def _slot(raw: Any, sid: str, languages: tuple[str, ...], caps: Caps) -> Slot:
    if not isinstance(raw, dict) or raw.get("id") != sid:
        raise _fail(f"slot order: expected {sid}")
    kind = raw.get("kind")
    if kind != KINDS[sid]:
        raise _fail(f"{sid} kind {kind!r}")
    required, optional = SLOT_KEYS[kind]
    data = _keys(raw, required, optional, where=sid)
    if not isinstance(data["name"], str) or not data["name"]:
        raise _fail(f"{sid} name")
    skippable = data.get("skippable", False)
    if not isinstance(skippable, bool):
        raise _fail(f"{sid} skippable")
    question = (
        _texts(data["question"], languages, f"{sid}.question", caps.probe_chars) if "question" in data else {}
    )
    text = _texts(data["text"], languages, f"{sid}.text") if "text" in data else {}
    probe_cap = 0
    probes: dict[str, tuple[str, ...]] = {}
    fills: dict[str, str] = {}
    chips: str | None = None
    if kind == "text":
        probe_cap = _int(data["probe_cap"], f"{sid}.probe_cap")
        raw_probes = _keys(data["scripted_probes"], set(languages), where=f"{sid}.scripted_probes")
        for lang in languages:
            items = raw_probes[lang]
            if not isinstance(items, list) or len(items) != probe_cap:
                raise _fail(f"{sid}.scripted_probes.{lang} must hold {probe_cap}")
            for p in items:
                if not isinstance(p, str) or len(p) > caps.probe_chars or not probe_ok(p):
                    raise _fail(f"{sid}.scripted_probes.{lang}: {p!r}")
            probes[lang] = tuple(items)
        raw_fills = _keys(data["fills"], {"question", "probes"}, where=f"{sid}.fills")
        for part, target in raw_fills.items():
            if target not in FILL_TARGETS:
                raise _fail(f"{sid}.fills.{part} {target!r}")
            fills[str(part)] = str(target)
        if "chips" in data:
            if data["chips"] not in CHIPS:
                raise _fail(f"{sid}.chips {data['chips']!r}")
            chips = str(data["chips"])
    return Slot(sid, data["name"], kind, skippable, probe_cap, question, probes, fills, chips, text)


def _template(raw: Any, languages: tuple[str, ...]) -> tuple[TemplatePart, ...]:
    if not isinstance(raw, list) or not raw:
        raise _fail("summary_template")
    parts: list[TemplatePart] = []
    for item in raw:
        data = _keys(item, {"slot", *languages}, where="summary_template")
        if KINDS.get(data["slot"]) != "text":
            raise _fail(f"summary_template slot {data['slot']!r}")
        texts = _texts({k: data[k] for k in languages}, languages, "summary_template")
        for lang, text in texts.items():
            names = [f for _lit, f, _spec, _conv in string.Formatter().parse(text) if f is not None]
            if names != ["answer"]:
                raise _fail(f"summary_template {data['slot']}.{lang} placeholders {names}")
        parts.append(TemplatePart(data["slot"], texts))
    return tuple(parts)


def _named(
    raw: Any, keys: tuple[str, ...], languages: tuple[str, ...], where: str
) -> dict[str, dict[str, str]]:
    data = _keys(raw, set(keys), where=where)
    return {k: _texts(data[k], languages, f"{where}.{k}") for k in keys}


def parse(data: Any) -> Script:
    top = _keys(data, TOP_KEYS, where="top level")
    languages = top["languages"]
    if languages != ["ru", "en"]:
        raise _fail(f"languages {languages!r}")
    langs = ("ru", "en")
    raw_caps = _keys(top["caps"], set(CAP_KEYS), where="caps")
    caps = Caps(**{k: _int(raw_caps[k], f"caps.{k}") for k in CAP_KEYS})
    raw_fields = _keys(top["fields"], {*FIELD_INT_KEYS, "goal_kind", "self_level"}, where="fields")
    enums: dict[str, tuple[str, ...]] = {}
    for chip in ("goal_kind", "self_level"):
        values = raw_fields[chip]
        if not isinstance(values, list) or not values or not all(isinstance(v, str) and v for v in values) \
                or len(set(values)) != len(values):
            raise _fail(f"fields.{chip}")
        enums[chip] = tuple(values)
    size = {k: _int(raw_fields[k], f"fields.{k}") for k in FIELD_INT_KEYS}
    fields = Fields(
        size["text_chars"], size["use_contexts_max"], size["where_chars"], size["how_chars"],
        size["focus_lessons_max"], size["skip_lessons_max"], enums["goal_kind"], enums["self_level"],
    )
    raw_slots = top["slots"]
    if not isinstance(raw_slots, list) or len(raw_slots) != len(SLOT_IDS):
        raise _fail("slots must be Q0-Q8")
    slots = tuple(_slot(raw, sid, langs, caps) for raw, sid in zip(raw_slots, SLOT_IDS, strict=True))
    for key in ("version", "prompt"):
        if not isinstance(top[key], str) or not top[key]:
            raise _fail(key)
    return Script(
        top["version"], top["prompt"], langs, caps, fields, slots, _template(top["summary_template"], langs),
        _named(top["consent_texts"], CONSENT_KEYS, langs, "consent_texts"),
        _named(top["notices"], NOTICE_KEYS, langs, "notices"),
    )


@functools.cache
def _default() -> Script:
    return parse(YAML(typ="safe", pure=True).load(SCRIPT_FILE.read_text(encoding="utf-8")))


def load(path: Path | None = None) -> Script:
    """The runtime script, or the file at `path` (tests load mutated copies)."""
    if path is None:
        return _default()
    return parse(YAML(typ="safe", pure=True).load(path.read_text(encoding="utf-8")))
