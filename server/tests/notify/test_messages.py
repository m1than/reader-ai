"""SRV-NOTIFY [unit]: the Russian messages as data (FR-NOTIFY-14), the notifiable event kinds (FR-NOTIFY-16)
and the UTF-16 length cut of a Telegram message (REF-NOTIFY-2's 4,096 limit, counted as Telegram counts).

@trace FR-NOTIFY-14 FR-NOTIFY-16 FR-NOTIFY-18
"""

from __future__ import annotations

import string

from .conftest import need


def utf16_units(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def test_messages_cover_exactly_the_notifiable_kinds_of_the_registry() -> None:
    messages = need("reader.notify.messages").MESSAGES
    registry = need("reader.events.registry").load_registry()
    assert set(messages) == {name for name, kind in registry.items() if kind.notify}


def test_the_four_b4_templates_are_the_declared_russian_texts() -> None:
    """FR-NOTIFY-18: the texts of the gate and cue kinds, verbatim; no id, title or figure in them."""
    messages = need("reader.notify.messages").MESSAGES
    assert messages["habit.daily_cue"] == "reader-ai: пора заниматься. Место: {place}, время: {cue_time}."
    assert messages["habit.missed_day"] == (
        "reader-ai: прошлый день прошёл без занятий. Хватит двух минут: одна карточка. Место: {place}."
    )
    assert messages["pipeline.g1_waiting"] == (
        "reader-ai: разделы курса ждут вашего решения. Откройте курс, чтобы подтвердить или отклонить."
    )
    assert messages["pipeline.g2_waiting"] == (
        "reader-ai: урок готов к проверке. Откройте отчёт, чтобы решить, публиковать ли его."  # noqa: RUF001
    )
    for kind in ("habit.daily_cue", "habit.missed_day"):
        assert "вчера" not in messages[kind], kind
        assert "сегодня" not in messages[kind], kind


def test_deadline_fields_name_a_str_field_of_each_cue_kind() -> None:
    """FR-NOTIFY-11 (B4 wiring): the cue kinds' window end is the `until` field, an ISO instant string."""
    deadlines = need("reader.notify.messages").DEADLINE_FIELDS
    registry = need("reader.events.registry").load_registry()
    assert deadlines == {"habit.daily_cue": "until", "habit.missed_day": "until"}
    for kind, field in deadlines.items():
        assert registry[kind].payload.model_fields[field].annotation is str, kind


def test_every_template_field_is_a_field_of_its_kinds_payload() -> None:
    messages = need("reader.notify.messages").MESSAGES
    registry = need("reader.events.registry").load_registry()
    for name, template in messages.items():
        fields = {field for _, field, _, _ in string.Formatter().parse(template) if field}
        assert fields <= set(registry[name].payload.model_fields), name


def test_the_test_message_is_the_one_the_settings_page_shows() -> None:
    messages = need("reader.notify.messages").MESSAGES
    assert messages["notify.test"] == "reader-ai: тестовое уведомление. Канал работает."


def test_a_short_message_is_returned_unchanged() -> None:
    fit = need("reader.notify.messages").fit_length
    assert fit("привет") == "привет"


def test_a_long_message_is_cut_to_at_most_4095_units_and_an_ellipsis() -> None:
    fit = need("reader.notify.messages").fit_length
    out = fit("a" * 5000)
    assert out == "a" * 4095 + "…"
    assert utf16_units(out) == 4096


def test_the_cut_never_splits_a_surrogate_pair() -> None:
    fit = need("reader.notify.messages").fit_length
    # 4095 units fit "a" * 4095 exactly; the astral character at the boundary would make 4097 units.
    assert fit("a" * 4095 + "😀") == "a" * 4095 + "…"
    # the first astral character would end at unit 4096, past the cut: only 4094 units are kept.
    assert fit("a" * 4094 + "😀😀") == "a" * 4094 + "…"
    out = fit("😀" * 3000)
    out.encode("utf-16")  # raises on a lone surrogate
    assert utf16_units(out) <= 4096


def test_a_message_of_exactly_4096_units_is_kept() -> None:
    fit = need("reader.notify.messages").fit_length
    assert fit("a" * 4096) == "a" * 4096


def test_event_kinds_are_the_two_notify_kinds_in_order() -> None:
    kinds = need("reader.notify.events").EVENT_KINDS
    assert [kind.name for kind in kinds] == ["notify.test", "notify.linked"]
    test_kind, linked = kinds
    assert test_kind.notify is True
    assert list(test_kind.payload.model_fields) == []
    assert linked.notify is False
    assert {name: field.annotation for name, field in linked.payload.model_fields.items()} == {"channel": str}
