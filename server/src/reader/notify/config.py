"""The `notifications` section of reader.yaml (SRV-NOTIFY FR-NOTIFY-1, FR-NOTIFY-17): the declared
channels, their secret references and the secrets of the serving process.

SRV-CONFIG keeps `notifications` as an opaque mapping; this module owns its schema. Errors carry a code
and the key path, never a value.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from pydantic import BaseModel, ValidationError
from ruamel.yaml import YAML

from reader.config import Secret, SecretRef
from reader.config.secrets import ResolverRegistry, container_registry
from reader.config.secrets import resolve as resolve_reference
from reader.events import registry as event_registry
from reader.notify.adapters import ADAPTERS
from reader.notify.port import RESERVED_KINDS, Adapter
from reader.notify.telegram import guard_tokens

ROOT: Final = "notifications"


class NotifyConfigError(Exception):
    """A refused `notifications` section: `code` is fixed text, `path` the key path (never a value)."""

    def __init__(self, code: str, path: str) -> None:
        super().__init__(f"{code} at {path}")
        self.code = code
        self.path = path


@dataclass(frozen=True)
class Channel:
    kind: str
    events: tuple[str, ...]  # the notifiable event kinds this channel delivers
    config: BaseModel  # the adapter's config model, validated


Channels = tuple[Channel, ...]


@dataclass(frozen=True)
class _Served:
    channels: Channels
    secrets: dict[SecretRef, Secret]


_served: _Served | None = None


def notifiable_kinds() -> tuple[str, ...]:
    """The registry's kinds with `notify: true`, in registry order."""
    return tuple(name for name, kind in event_registry().items() if kind.notify)


def _events_of(value: Any, base: str) -> tuple[str, ...]:
    if value is None:
        return notifiable_kinds()
    kinds = notifiable_kinds()
    if not isinstance(value, list | tuple) or any(not isinstance(n, str) or n not in kinds for n in value):
        raise NotifyConfigError("channel_event_unknown", f"{base}.events")
    return tuple(value)


def parse_channels(
    notifications: Mapping[str, Any], *, adapters: Sequence[Adapter] | None = None
) -> Channels:
    """The declared channels of a `notifications` mapping (FR-NOTIFY-1); `adapters` defaults to ADAPTERS."""
    declared = tuple(ADAPTERS if adapters is None else adapters)
    for adapter in declared:
        if adapter.kind in RESERVED_KINDS:
            raise NotifyConfigError("channel_kind_reserved", ROOT)
    by_kind = {adapter.kind: adapter for adapter in declared}
    if not isinstance(notifications, Mapping) or set(notifications) - {"channels"}:
        raise NotifyConfigError("notifications_invalid", ROOT)
    entries = notifications.get("channels", [])
    if not isinstance(entries, list | tuple):
        raise NotifyConfigError("notifications_invalid", f"{ROOT}.channels")
    channels: list[Channel] = []
    seen: set[str] = set()
    for index, entry in enumerate(entries):
        base = f"{ROOT}.channels.{index}"
        if not isinstance(entry, Mapping):
            raise NotifyConfigError("notifications_invalid", base)
        kind = entry.get("kind")
        if not isinstance(kind, str) or kind not in by_kind:
            raise NotifyConfigError("channel_kind_unknown", f"{base}.kind")
        if kind in seen:
            raise NotifyConfigError("channel_duplicate", base)
        seen.add(kind)
        events = _events_of(entry.get("events"), base)
        rest = {key: value for key, value in entry.items() if key not in ("kind", "events")}
        try:
            config = by_kind[kind].config.model_validate(rest)
        except ValidationError as error:
            loc = error.errors()[0]["loc"]
            field = str(loc[0]) if loc else ""
            raise NotifyConfigError("channel_config_invalid", f"{base}.{field}" if field else base) from None
        channels.append(Channel(kind=kind, events=events, config=config))
    return tuple(channels)


def _refs(channels: Channels) -> list[tuple[str, SecretRef]]:
    """Every secret reference of the channels, with its key path (the list index is the channel's index)."""
    found: list[tuple[str, SecretRef]] = []
    for index, channel in enumerate(channels):
        for name in type(channel.config).model_fields:
            value = getattr(channel.config, name)
            if isinstance(value, SecretRef):
                found.append((f"{ROOT}.channels.{index}.{name}", value))
    return found


def secret_refs(config: Mapping[str, Any]) -> list[SecretRef]:
    """Every `SecretRef` of every declared channel (OPS-CLI delivers them to the notify process)."""
    return [ref for _, ref in _refs(parse_channels(config))]


def resolve_secrets(config: Mapping[str, Any], registry: ResolverRegistry) -> dict[SecretRef, Secret]:
    """Resolve every reference; any failure is `secret_missing` at its key path (FR-NOTIFY-17)."""
    resolved: dict[SecretRef, Secret] = {}
    for path, ref in _refs(parse_channels(config)):
        try:
            resolved[ref] = resolve_reference(ref, registry)
        except Exception:  # the resolver's own text may name the reference, never a value: it is not kept
            raise NotifyConfigError("secret_missing", path) from None
    return resolved


def _notifications_of(config_path: Path) -> Mapping[str, Any]:
    try:
        document = YAML(typ="safe").load(config_path.read_text(encoding="utf-8"))
    except Exception:  # an unreadable file: the code only, no path text beyond the key
        raise NotifyConfigError("config_unreadable", ROOT) from None
    if document is None:
        return {}
    if not isinstance(document, Mapping):
        raise NotifyConfigError("config_unreadable", ROOT)
    return document.get(ROOT) or {}


def serving_secrets(config_path: Path, root: Path) -> dict[SecretRef, Secret]:
    """The notify process's start (FR-NOTIFY-17): parse the channels, resolve them from `root`, keep the
    result for `default_deps()`, and return the secret values for SRV-EVENTS' payload checks."""
    global _served
    notifications = _notifications_of(config_path)
    channels = parse_channels(notifications)
    secrets = resolve_secrets(notifications, container_registry(root))
    guard_tokens(secret.reveal() for secret in secrets.values())  # FR-NOTIFY-3: masked before any request
    _served = _Served(channels=channels, secrets=secrets)
    return secrets


def served() -> tuple[Channels, dict[SecretRef, Secret]]:
    """What `serving_secrets` kept for this process; nothing when it was never called."""
    if _served is None:
        return (), {}
    return _served.channels, _served.secrets
