"""Rules as data (SRV-LEARNER FR-LEARNER-1, FR-LEARNER-12): rules.yaml parsed into a frozen `Rules`,
refused on any key, value, row or template outside its closed sets; templates rendered from closed
placeholders."""

from __future__ import annotations

import re
import string
import unicodedata
import zoneinfo
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from ruamel.yaml import YAML

RULES_FILE: Final = Path(__file__).resolve().parent / "rules.yaml"
STATES: Final = ("new", "learning", "mastered", "gap")
RULE_STATES: Final = ("learning", "mastered", "gap")
OUTCOMES: Final = ("correct", "wrong")
OPS: Final = frozenset(
    {
        "streak_inc",
        "streak_zero",
        "error_inc",
        "error_zero",
        "error_set_1",
        "attempts_set_1",
        "to_mastered_if_streak",
        "to_gap_if_error_run",
        "to_gap_if_attempts",
        "to_learning",
    }
)
RULES: Final = ("gap.error_run", "gap.attempts", "mastered.streak", "mastered.revoked")
LANGUAGES: Final = ("ru", "en")
TOP_KEYS: Final = frozenset(
    {
        "rules_version",
        "day_zone",
        "default_language",
        "idle_end_hours",
        "idle_sweep_minutes",
        "mastery_streak",
        "gap_error_run",
        "gap_attempts",
        "counted",
        "pretest",
        "recheck",
        "dispute",
        "review",
        "diagram_roles",
        "state_alias",
        "transitions",
        "forbidden_words",
        "forbidden_stems",
        "templates",
    }
)


class RulesError(Exception):
    """rules.yaml is refused; the message names the offending key, never a value."""


@dataclass(frozen=True)
class Counted:
    kind: str
    cell_kind: str
    answer_types: tuple[str, ...]
    outcomes: tuple[str, ...]
    attempt: int
    day_rule_for_served_as: tuple[str, ...]


@dataclass(frozen=True)
class Pretest:
    cell_kind: str
    answer_types: tuple[str, ...]
    from_state: str
    to_state: str


@dataclass(frozen=True)
class Recheck:
    min_days: int
    cap: int
    order: tuple[str, ...]
    reserved_mastered_slots: int
    mastered_interval_start_days: int
    mastered_interval_factor: int
    mastered_interval_max_days: int


@dataclass(frozen=True)
class Dispute:
    revert_after_sessions: int


@dataclass(frozen=True)
class Review:
    max_items: int
    minutes_per_item: int
    no_free_days: int
    minutes_by_type: Mapping[str, int]  # ADR-0047 D4: a type's weight; absent types weigh minutes_per_item


@dataclass(frozen=True)
class Template:
    placeholders: tuple[str, ...]
    texts: Mapping[str, str]


@dataclass(frozen=True)
class Rules:
    rules_version: int
    day_zone: str
    default_language: str
    idle_end_hours: int
    idle_sweep_minutes: int
    mastery_streak: int
    gap_error_run: int
    gap_attempts: int
    counted: Counted
    pretest: Pretest
    recheck: Recheck
    dispute: Dispute
    review: Review
    diagram_roles: Mapping[str, str]  # ADR-0047 D5: concept state (and "disputed") to the diagram role
    state_alias: Mapping[str, str]
    transitions: Mapping[tuple[str, str], tuple[str, ...]]
    forbidden_words: Mapping[str, tuple[str, ...]]
    forbidden_stems: Mapping[str, tuple[str, ...]]
    templates: Mapping[str, Template]


def _map(value: Any, keys: set[str] | frozenset[str], where: str) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != set(keys):
        raise RulesError(f"{where}: keys")
    return value


def _int(value: Any, where: str, low: int = 1) -> int:
    if type(value) is not int or value < low:
        raise RulesError(f"{where}: not an integer >= {low}")
    return value


def _strs(value: Any, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise RulesError(f"{where}: not a list of strings")
    return tuple(value)


def words_of(text: str) -> list[str]:
    return re.findall(r"\w+", unicodedata.normalize("NFC", text).casefold())


def forbidden_hits(rules: Rules, text: str, language: str) -> list[str]:
    """The words of `text` that FR-LEARNER-12's check refuses (every language's lists apply to every text)."""
    del language
    words = {w.casefold() for ws in rules.forbidden_words.values() for w in ws}
    stems = tuple(s.casefold() for ss in rules.forbidden_stems.values() for s in ss)
    return [w for w in words_of(text) if w in words or w.startswith(stems)]


def _placeholders(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name is not None}


def _templates(raw: Any) -> dict[str, Template]:
    out: dict[str, Template] = {}
    for rule, body in _map(raw, frozenset(RULES), "templates").items():
        body = _map(body, {"placeholders", *LANGUAGES}, f"templates.{rule}")
        names = _strs(body["placeholders"], f"templates.{rule}.placeholders")
        texts = {}
        for language in LANGUAGES:
            text = body[language]
            if not isinstance(text, str) or _placeholders(text) != set(names):
                raise RulesError(f"templates.{rule}.{language}: placeholders")
            texts[language] = text
        out[rule] = Template(names, texts)
    return out


def _transitions(raw: Any) -> dict[tuple[str, str], tuple[str, ...]]:
    if not isinstance(raw, list):
        raise RulesError("transitions: not a list")
    table: dict[tuple[str, str], tuple[str, ...]] = {}
    for row in raw:
        row = _map(row, {"state", "outcome", "ops"}, "transitions[]")
        if row["state"] not in RULE_STATES or row["outcome"] not in OUTCOMES:
            raise RulesError("transitions[]: state or outcome")
        ops = row["ops"]
        if not isinstance(ops, list) or any(op not in OPS for op in ops):
            raise RulesError("transitions[]: op")
        key = (row["state"], row["outcome"])
        if key in table:
            raise RulesError("transitions[]: duplicate row")
        table[key] = tuple(ops)
    if set(table) != {(s, o) for s in RULE_STATES for o in OUTCOMES}:
        raise RulesError("transitions: missing row")
    return table


ANSWER_TYPES_WEIGHTED: Final = frozenset({"choice", "number", "exact", "self", "graph"})
DIAGRAM_ROLES: Final = ("worked", "completion", "draw", "none")


def _minutes_by_type(raw: Any) -> dict[str, int]:
    if not isinstance(raw, dict) or not set(raw) <= ANSWER_TYPES_WEIGHTED:
        raise RulesError("review.minutes_by_type: keys")
    return {k: _int(v, f"review.minutes_by_type.{k}") for k, v in raw.items()}


def _diagram_roles(raw: Any) -> dict[str, str]:
    found = _map(raw, frozenset({*STATES, "disputed"}), "diagram_roles")
    for state, role in found.items():
        if role not in DIAGRAM_ROLES:
            raise RulesError(f"diagram_roles.{state}: not a role")
    return dict(found)


def load(path: Path | None = None) -> Rules:
    data = YAML(typ="safe", pure=True).load((path or RULES_FILE).read_text(encoding="utf-8"))
    data = _map(data, TOP_KEYS, "rules")
    zone = data["day_zone"]
    try:
        zoneinfo.ZoneInfo(zone)
    except zoneinfo.ZoneInfoNotFoundError, ValueError, TypeError:
        raise RulesError("day_zone") from None
    if data["default_language"] not in LANGUAGES:
        raise RulesError("default_language")
    sweep = _int(data["idle_sweep_minutes"], "idle_sweep_minutes")
    if 60 % sweep:
        raise RulesError("idle_sweep_minutes: does not divide 60")
    c = _map(
        data["counted"],
        {"kind", "cell_kind", "answer_types", "outcomes", "attempt", "day_rule_for_served_as"},
        "counted",
    )
    p = _map(data["pretest"], {"cell_kind", "answer_types", "from", "to"}, "pretest")
    r = _map(
        data["recheck"],
        {
            "min_days",
            "cap",
            "order",
            "reserved_mastered_slots",
            "mastered_interval_start_days",
            "mastered_interval_factor",
            "mastered_interval_max_days",
        },
        "recheck",
    )
    cap = _int(r["cap"], "recheck.cap")
    reserved = _int(r["reserved_mastered_slots"], "recheck.reserved_mastered_slots", 0)
    if reserved > cap:
        raise RulesError("recheck.reserved_mastered_slots: above cap")
    order = _strs(r["order"], "recheck.order")
    if sorted(order) != sorted(RULE_STATES):
        raise RulesError("recheck.order: not a permutation")
    alias = data["state_alias"]
    if alias != {"new": "learning"}:
        raise RulesError("state_alias")
    review = _map(
        data["review"], {"max_items", "minutes_per_item", "no_free_days", "minutes_by_type"}, "review"
    )
    words = _map(data["forbidden_words"], frozenset(LANGUAGES), "forbidden_words")
    stems = _map(data["forbidden_stems"], frozenset(LANGUAGES), "forbidden_stems")
    rules = Rules(
        rules_version=_int(data["rules_version"], "rules_version"),
        day_zone=zone,
        default_language=data["default_language"],
        idle_end_hours=_int(data["idle_end_hours"], "idle_end_hours"),
        idle_sweep_minutes=sweep,
        mastery_streak=_int(data["mastery_streak"], "mastery_streak"),
        gap_error_run=_int(data["gap_error_run"], "gap_error_run"),
        gap_attempts=_int(data["gap_attempts"], "gap_attempts"),
        counted=Counted(
            c["kind"],
            c["cell_kind"],
            _strs(c["answer_types"], "counted.answer_types"),
            _strs(c["outcomes"], "counted.outcomes"),
            _int(c["attempt"], "counted.attempt"),
            _strs(c["day_rule_for_served_as"], "counted.day_rule_for_served_as"),
        ),
        pretest=Pretest(p["cell_kind"], _strs(p["answer_types"], "pretest.answer_types"), p["from"], p["to"]),
        recheck=Recheck(
            min_days=_int(r["min_days"], "recheck.min_days"),
            cap=cap,
            order=order,
            reserved_mastered_slots=reserved,
            mastered_interval_start_days=_int(r["mastered_interval_start_days"], "recheck.interval_start"),
            mastered_interval_factor=_int(r["mastered_interval_factor"], "recheck.interval_factor"),
            mastered_interval_max_days=_int(r["mastered_interval_max_days"], "recheck.interval_max"),
        ),
        dispute=Dispute(
            _int(
                _map(data["dispute"], {"revert_after_sessions"}, "dispute")["revert_after_sessions"],
                "dispute.revert_after_sessions",
            )
        ),
        review=Review(
            max_items=_int(review["max_items"], "review.max_items"),
            minutes_per_item=_int(review["minutes_per_item"], "review.minutes_per_item"),
            no_free_days=_int(review["no_free_days"], "review.no_free_days"),
            minutes_by_type=_minutes_by_type(review["minutes_by_type"]),
        ),
        diagram_roles=_diagram_roles(data["diagram_roles"]),
        state_alias=dict(alias),
        transitions=_transitions(data["transitions"]),
        forbidden_words={k: _strs(v, "forbidden_words") for k, v in words.items()},
        forbidden_stems={k: _strs(v, "forbidden_stems") for k, v in stems.items()},
        templates=_templates(data["templates"]),
    )
    for rule, template in rules.templates.items():
        for language, text in template.texts.items():
            if forbidden_hits(rules, text, language):
                raise RulesError(f"templates.{rule}.{language}: a forbidden word")
    return rules


def item_label(ordinal: int, index: int) -> str:
    """`L<lesson ordinal>.<1-based index of the item among its revision's graded items>` (FR-LEARNER-12)."""
    return f"L{ordinal}.{index}"


def render(rules: Rules, rule: str, language: str, values: Mapping[str, Any]) -> str:
    template = rules.templates[rule]
    if set(values) != set(template.placeholders):
        raise RulesError(f"templates.{rule}: values")
    text = template.texts[language if language in template.texts else rules.default_language]
    return text.format(**{k: str(v) for k, v in values.items()})
