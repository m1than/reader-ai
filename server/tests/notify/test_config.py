"""SRV-NOTIFY [unit]: the channel declarations of reader.yaml (FR-NOTIFY-1), the port's adapter registry
refusals (FR-NOTIFY-2) and the secrets of the serving process (FR-NOTIFY-17).

@trace FR-NOTIFY-1 FR-NOTIFY-2 FR-NOTIFY-17
"""

from __future__ import annotations

import copy
import inspect
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

from .conftest import BOT_TOKEN, CHANNEL_REF, CHANNELS_DICT, adapters, need


def parse(config: Any, adapters_arg: Any = None) -> Any:
    cfg = need("reader.notify.config")
    return cfg.parse_channels(config, adapters=adapters() if adapters_arg is None else adapters_arg)


def refusal(config: Any, adapters_arg: Any = None) -> Any:
    cfg = need("reader.notify.config")
    with pytest.raises(cfg.NotifyConfigError) as info:
        cfg.parse_channels(config, adapters=adapters() if adapters_arg is None else adapters_arg)
    return info.value


def with_channel(**changes: Any) -> dict[str, Any]:
    config = copy.deepcopy(CHANNELS_DICT)
    config["channels"][0].update(changes)
    return config


def registry_holding(values: dict[str, str]) -> Any:
    """SRV-CONFIG's real ResolverRegistry with one `hostfile` resolver that holds `values` and fails
    otherwise."""
    from reader.config.secrets import ResolverRegistry, Secret, SecretResolutionError

    def hostfile(ref: Any) -> Any:
        if str(ref) not in values:
            raise SecretResolutionError(ref, "missing")
        return Secret(values[str(ref)])

    return ResolverRegistry([("hostfile", hostfile)])


def test_no_notifications_section_means_no_channels() -> None:
    assert len(parse({})) == 0


def test_a_declared_telegram_channel_parses_with_its_events_defaulting_to_every_notifiable_kind() -> None:
    channels = parse(CHANNELS_DICT)
    assert [channel.kind for channel in channels] == ["telegram"]
    assert tuple(channels[0].events) == (
        "notify.test", "pipeline.g1_waiting", "pipeline.g2_waiting", "habit.daily_cue", "habit.missed_day",
    )  # FR-NOTIFY-1 (B4 wiring): every notifiable kind, in registry order
    assert channels[0].config.bot_username == "reader_test_bot"


def test_an_empty_events_list_narrows_the_channel_to_nothing() -> None:
    channels = parse(with_channel(events=[]))
    assert tuple(channels[0].events) == ()


@pytest.mark.parametrize(
    ("config", "code"),
    [
        (with_channel(kind="sms"), "channel_kind_unknown"),
        ({"channels": [CHANNELS_DICT["channels"][0], CHANNELS_DICT["channels"][0]]}, "channel_duplicate"),
        (with_channel(events=["dev.ping"]), "channel_event_unknown"),
        (with_channel(unexpected="x"), "channel_config_invalid"),
        ({"channels": CHANNELS_DICT["channels"], "other": 1}, "notifications_invalid"),
        ({"channels": "telegram"}, "notifications_invalid"),
        ({"channels": ["telegram"]}, "notifications_invalid"),
    ],
)
def test_each_refusal_carries_its_code(config: Any, code: str) -> None:
    assert refusal(config).code == code


def test_a_reserved_kind_is_refused_as_an_adapter() -> None:
    # FR-NOTIFY-2: `test` and `prefs` share the path level of /api/notifications/{channel}.
    port = need("reader.notify.port")

    class NoConfig(BaseModel):
        pass

    reserved = port.Adapter(kind="test", config=NoConfig, build=lambda _config, _resolve: None, link_url=None)
    assert refusal(CHANNELS_DICT, (reserved,)).code == "channel_kind_reserved"


def test_a_bad_config_key_is_named_by_its_path_and_never_by_its_value() -> None:
    error = refusal(with_channel(unexpected="a-leaked-value"))
    assert error.path == "notifications.channels.0.unexpected"
    assert "a-leaked-value" not in str(error)


def test_a_plain_token_string_is_refused_and_not_echoed() -> None:
    error = refusal(with_channel(bot_token=BOT_TOKEN))
    assert error.code == "channel_config_invalid"
    assert error.path == "notifications.channels.0.bot_token"
    assert BOT_TOKEN not in str(error)


def test_secret_refs_lists_every_reference_of_every_declared_channel() -> None:
    cfg = need("reader.notify.config")
    assert [str(ref) for ref in cfg.secret_refs(CHANNELS_DICT)] == [CHANNEL_REF]
    assert list(cfg.secret_refs({})) == []


def test_resolve_secrets_raises_secret_missing_with_the_key_path_and_no_value() -> None:
    cfg = need("reader.notify.config")
    with pytest.raises(cfg.NotifyConfigError) as info:
        cfg.resolve_secrets(CHANNELS_DICT, registry_holding({}))
    assert info.value.code == "secret_missing"
    assert info.value.path == "notifications.channels.0.bot_token"


def test_resolve_secrets_returns_the_value_of_every_reference() -> None:
    cfg = need("reader.notify.config")
    resolved = cfg.resolve_secrets(CHANNELS_DICT, registry_holding({CHANNEL_REF: BOT_TOKEN}))
    assert [(str(ref), secret.reveal()) for ref, secret in resolved.items()] == [(CHANNEL_REF, BOT_TOKEN)]


def test_serving_secrets_without_channels_resolves_nothing(tmp_path: Path) -> None:
    cfg = need("reader.notify.config")
    (tmp_path / "reader.yaml").write_text("version: 1\n", encoding="utf-8")
    assert cfg.serving_secrets(tmp_path / "reader.yaml", tmp_path) == {}


def test_serving_secrets_refuses_a_missing_secret_with_its_code_and_no_value(tmp_path: Path) -> None:
    cfg = need("reader.notify.config")
    (tmp_path / "reader.yaml").write_text(
        f"version: 1\nnotifications:\n  channels:\n    - {{ kind: telegram, bot_token: {CHANNEL_REF},"
        " bot_username: reader_test_bot }\n",
        encoding="utf-8",
    )
    with pytest.raises(cfg.NotifyConfigError) as info:
        cfg.serving_secrets(tmp_path / "reader.yaml", tmp_path)
    assert info.value.code == "secret_missing"
    assert BOT_TOKEN not in str(info.value)


@pytest.fixture
def _served_reset() -> Iterator[None]:
    """serving_secrets keeps its result in a module global, and installs the token mask and its token set;
    each test starts and ends without any of them."""
    cfg = need("reader.notify.config")
    telegram = need("reader.notify.telegram")
    cfg._served = None
    yield
    cfg._served = None
    telegram._TOKENS.clear()
    for handler in logging.getLogger().handlers:
        if telegram._MASK_FILTER in handler.filters:
            handler.removeFilter(telegram._MASK_FILTER)
    for logger in telegram._http_loggers():
        if telegram._MASK_FILTER in logger.filters:
            logger.removeFilter(telegram._MASK_FILTER)


@pytest.mark.usefixtures("_served_reset")
def test_serving_secrets_resolves_and_keeps_the_channels_for_default_deps(tmp_path: Path) -> None:
    from reader.config import SecretRef
    from reader.config.refs import secret_file_name

    cfg = need("reader.notify.config")
    jobs_mod = need("reader.notify.jobs")
    (tmp_path / "reader.yaml").write_text(
        f"version: 1\nnotifications:\n  channels:\n    - {{ kind: telegram, bot_token: {CHANNEL_REF},"
        " bot_username: reader_test_bot }\n",
        encoding="utf-8",
    )
    (tmp_path / secret_file_name(CHANNEL_REF)).write_text(BOT_TOKEN, encoding="utf-8")
    resolved = cfg.serving_secrets(tmp_path / "reader.yaml", tmp_path)
    ref = SecretRef.parse(CHANNEL_REF)
    assert {str(key): value.reveal() for key, value in resolved.items()} == {CHANNEL_REF: BOT_TOKEN}
    deps = jobs_mod.default_deps()
    assert [channel.kind for channel in deps.channels] == ["telegram"]
    assert deps.resolve(ref).reveal() == BOT_TOKEN
    # FR-NOTIFY-3: the token is masked from here on, in every logger of the HTTP trees (children too)
    # a handler on httpcore's child logger itself, not caplog: the mask must sit on that logger's tree
    seen: list[str] = []

    class Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            seen.append(record.getMessage())

    child = logging.getLogger("httpcore.http11")
    capture = Capture(level=logging.DEBUG)
    saved_level = child.level
    child.addHandler(capture)
    child.setLevel(logging.DEBUG)
    try:
        child.debug("request to /bot%s/getUpdates", BOT_TOKEN)
    finally:
        child.removeHandler(capture)
        child.setLevel(saved_level)
    assert seen == ["request to /bot<token>/getUpdates"]


def test_the_port_declares_the_error_and_the_adapter_record() -> None:
    port = need("reader.notify.port")
    assert list(inspect.signature(port.DeliveryError).parameters) == ["code", "transient"]
    assert list(port.Adapter.__dataclass_fields__) == ["kind", "config", "build", "link_url"]
    assert {adapter.kind for adapter in adapters()} == {"telegram"}
