"""SRV-LEARNER statement text from rules.yaml templates (FR-LEARNER-12, VEC-LEARNER-3). [unit]

@trace FR-LEARNER-12 VEC-LEARNER-3
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from .conftest import FIXTURES, fixture, need, rules

VECTOR = fixture("statements.yaml")


@pytest.mark.parametrize("case", VECTOR["cases"], ids=[c["rule"] for c in VECTOR["cases"]])
@pytest.mark.parametrize("language", ["en", "ru"])
def test_vector_renders(case: dict[str, Any], language: str) -> None:
    mod = need("reader.learner.rules")
    assert mod.render(rules(), case["rule"], language, case["values"]) == case[language]


def test_item_labels_for_two_lessons_and_a_repeat() -> None:
    mod = need("reader.learner.rules")
    labels = [mod.item_label(3, 4), mod.item_label(3, 5), mod.item_label(2, 1), mod.item_label(3, 4)]
    assert ", ".join(labels) == "L3.4, L3.5, L2.1, L3.4"


def test_placeholders_are_closed() -> None:
    mod = need("reader.learner.rules")
    r = rules()
    with pytest.raises((KeyError, mod.RulesError)):
        mod.render(r, "gap.attempts", "en", {"label": "x", "count": 1, "items": "L1.1"})
    with pytest.raises((KeyError, mod.RulesError)):
        mod.render(r, "gap.attempts", "en", {"label": "x"})


def _with_template(tmp_path: Path, old: str, new: str) -> Path:
    text = (FIXTURES / "rules.yaml").read_text(encoding="utf-8")
    assert old in text
    path = tmp_path / "rules.yaml"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("old", "new", "refused"),
    [
        ("The concept is back in learning.", "You are back in learning.", True),
        ("The concept is back in learning.", "Вы снова в изучении.", True),
        ("The concept is back in learning.", "The concept looks lazy.", True),  # stem
        ("The concept is back in learning.", "The concept is невнимательно read.", True),  # ru stem
        ("The concept is back in learning.", "The layout and its ответы show a вывод.", False),
        ("The concept is back in learning.", "The concept is back in {count} learning.", True),  # undeclared
    ],
)
def test_word_check(tmp_path: Path, old: str, new: str, refused: bool) -> None:
    mod = need("reader.learner.rules")
    path = _with_template(tmp_path, old, new)
    if refused:
        with pytest.raises(mod.RulesError):
            mod.load(path)
    else:
        assert mod.load(path).rules_version == 2


def test_shipped_templates_pass_their_word_check() -> None:
    mod = need("reader.learner.rules")
    r = rules()
    for rule, template in r.templates.items():
        for language in ("en", "ru"):
            assert mod.forbidden_hits(r, template.texts[language], language) == [], (rule, language)
