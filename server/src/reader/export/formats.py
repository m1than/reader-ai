"""The parts' file formats (SRV-EXPORT FR-EXPORT-10, FR-EXPORT-11; VEC-EXPORT-1): findings as Markdown with
YAML front matter, typed links and [[wikilinks]] (ADR-0015, Obsidian), and recall as RFC 4180 CSV. Each check
returns `(code, path)` problems, empty when the files are valid."""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Mapping
from datetime import datetime
from pathlib import PurePosixPath
from typing import Any, Final

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from .paths import valid_name

Problem = tuple[str, str]

KINDS: Final = frozenset(
    {"conclusion", "tradeoff", "decision", "measurement", "definition", "erratum", "open_question"}
)
LINK_TYPES: Final = frozenset({"supports", "contradicts", "supersedes", "depends_on"})
_WIKILINK: Final = re.compile(r"\[\[([^\]|]+)(?:\|[^\]]*)?\]\]")
_CARDS: Final = "recall/cards.csv"
_REVIEWS: Final = "recall/reviews.csv"
_REQUIRED: Final = {_CARDS: ("card_id",), _REVIEWS: ("card_id", "reviewed_at", "rating")}


def _text(data: bytes) -> str | None:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _time(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        return datetime.fromisoformat(value).tzinfo is not None
    except ValueError:
        return False


def _front_matter(text: str) -> tuple[dict[str, Any], str] | None:
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---\n", 3)
    if end == -1:
        return None
    try:
        loaded = YAML(typ="safe", pure=True).load(text[4 : end + 1])
    except YAMLError:
        return None
    if not isinstance(loaded, dict):
        return None
    return loaded, text[end + 5 :]


def _string_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _fields(meta: dict[str, Any]) -> bool:
    return (
        isinstance(meta.get("id"), str)
        and _string_list(meta.get("sectors"))
        and isinstance(meta.get("citations"), list)
        and _time(meta.get("created_at"))
        and _time(meta.get("updated_at"))
        and isinstance(meta.get("links"), list)
        and all(isinstance(link, dict) for link in meta["links"])
    )


def check_kb(files: Mapping[str, bytes]) -> list[Problem]:
    problems: list[Problem] = []
    findings: dict[str, tuple[dict[str, Any], str]] = {}
    stems: dict[str, str] = {}
    for path, data in sorted(files.items()):
        if path == "sectors.json" or path.startswith("kb/"):
            if _text(data) is None:
                problems.append(("encoding", path))
            continue
        parts = path.split("/")
        if (
            not path.startswith("knowledge/")
            or not path.endswith(".md")
            or len(parts) < 3
            or not valid_name(path)
        ):
            problems.append(("path", path))
            continue
        text = _text(data)
        if text is None:
            problems.append(("encoding", path))
            continue
        parsed = _front_matter(text)
        if parsed is None:
            problems.append(("front_matter", path))
            continue
        stem = PurePosixPath(path).stem
        if stem in stems:
            problems.append(("stem", path))
            continue
        stems[stem] = path
        findings[path] = parsed
    for path, (meta, body) in findings.items():
        if not _fields(meta):
            problems.append(("field", path))
            continue
        kind = meta.get("kind")
        if not isinstance(kind, str) or kind not in KINDS:
            problems.append(("kind", path))
        if not isinstance(meta.get("verified"), bool):
            problems.append(("verified", path))
        for link in meta["links"]:
            if (
                set(link) != {"type", "target"}
                or not isinstance(link["type"], str)
                or not isinstance(link["target"], str)
                or link["type"] not in LINK_TYPES
                or link["target"] not in stems
            ):
                problems.append(("link", path))
                break
        if any(target.strip() not in stems for target in _WIKILINK.findall(body)):
            problems.append(("wikilink", path))
    if stems and not _json(files.get("sectors.json")):
        problems.append(("sectors_json", "sectors.json"))
    return problems


def _json(data: bytes | None) -> bool:
    text = None if data is None else _text(data)
    if text is None:
        return False
    try:
        json.loads(text)
    except ValueError:
        return False
    return True


def check_recall(files: Mapping[str, bytes]) -> list[Problem]:
    problems: list[Problem] = [("path", p) for p in sorted(files) if p not in _REQUIRED]
    for path, required in _REQUIRED.items():
        data = files.get(path)
        if data is None:
            problems.append(("missing", path))
            continue
        text = _text(data)
        if text is None:
            problems.append(("encoding", path))
            continue
        try:
            records = list(csv.reader(io.StringIO(text, newline=""), strict=True))
        except csv.Error:
            problems.append(("record", path))
            continue
        if not records or not set(required) <= set(records[0]):
            problems.append(("header", path))
            continue
        if any(len(record) != len(records[0]) for record in records[1:]):
            problems.append(("record", path))
    return problems
