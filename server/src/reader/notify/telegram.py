"""The Telegram adapter (SRV-NOTIFY FR-NOTIFY-3): the Bot API over HTTPS, one call per request, the
answer classified by VEC-NOTIFY-2, the deep link for linking (FR-NOTIFY-5), and the token masking
filter (INV-NOTIFY-2).

The token is in the request path (REF-NOTIFY-2), so httpx logs it at INFO; the filter replaces every bot token
value in a record before any handler writes it, and no error this module raises carries the token.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable, Mapping
from typing import Annotated, Any, Final

import httpx
from pydantic import BaseModel, ConfigDict, StringConstraints

from reader.config import Secret, SecretRef
from reader.notify.port import Adapter, DeliveryError, Resolve

API: Final = "https://api.telegram.org"
# structural: below the notify.deliver job's 30 s timeout (FR-NOTIFY-3)
DEADLINE_S: Final = 20.0
TIMEOUT_S: Final = 10.0  # structural: httpx connect and read timeouts
PERMANENT_CODES: Final = frozenset({400, 403, 404})  # FR-NOTIFY-3: a refusal the next attempt cannot change
MASK: Final = "<token>"

_TOKENS: set[str] = set()
log = logging.getLogger("reader.notify.telegram")


class _MaskTokens(logging.Filter):
    """Replaces every bot token value in a record's rendered message by `<token>` (INV-NOTIFY-2).

    A record whose message cannot be rendered is dropped: a masked record is never guessed at.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if not _TOKENS:
            return True
        try:
            message = record.getMessage()
        except Exception:
            return False
        masked = message
        for token in _TOKENS:
            masked = masked.replace(token, MASK)
        if masked != message:
            record.msg = masked
            record.args = ()
        return True


_MASK_FILTER: Final = _MaskTokens()


def _http_loggers() -> list[logging.Logger]:
    """The httpx and httpcore loggers that exist now, with their children (httpcore logs from
    `httpcore.http11` and the like, which a filter on `httpcore` alone does not see). The mask covers only
    the loggers that exist when `guard_tokens` runs (notify start-up, via `serving_secrets`); a logger created
    later is not walked and needs its own call."""
    import httpcore  # noqa: F401 (imported so its modules create their loggers before the walk below)

    loggers = [logging.getLogger(name) for name in ("httpx", "httpcore")]
    for name, logger in list(logging.Logger.manager.loggerDict.items()):
        if isinstance(logger, logging.Logger) and name.split(".", 1)[0] in {"httpx", "httpcore"}:
            loggers.append(logger)
    return loggers


def _install_filter() -> None:
    """Idempotent: on every root handler present now, and on the HTTP logger trees (they log the URL)."""
    for handler in logging.getLogger().handlers:
        if _MASK_FILTER not in handler.filters:
            handler.addFilter(_MASK_FILTER)
    for logger in _http_loggers():
        if _MASK_FILTER not in logger.filters:
            logger.addFilter(_MASK_FILTER)


def guard_tokens(values: Iterable[str]) -> None:
    """Adds the resolved bot tokens to the masked set and installs the filter (FR-NOTIFY-3, INV-NOTIFY-2).
    `serving_secrets` calls it at the start of the notify process, before any request is made."""
    _TOKENS.update(v for v in values if v)
    _install_filter()


class TelegramConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    bot_token: SecretRef
    bot_username: Annotated[str, StringConstraints(pattern=r"^[A-Za-z][A-Za-z0-9_]{4,31}$")]


def _answer(response: httpx.Response) -> Any:
    """The `result` of an answer, or the classified DeliveryError (VEC-NOTIFY-2; the JSON body decides)."""
    try:
        payload = response.json()
    except ValueError:
        raise DeliveryError("bad_response", True) from None
    if not isinstance(payload, dict) or not isinstance(payload.get("ok"), bool):
        raise DeliveryError("bad_response", True)
    if payload["ok"]:
        if "result" not in payload:
            raise DeliveryError("bad_response", True)
        return payload["result"]
    code = payload.get("error_code")
    if not isinstance(code, int) or isinstance(code, bool):
        raise DeliveryError("bad_response", True)
    if code == 401:
        raise DeliveryError("telegram_unauthorized", False)
    if code in PERMANENT_CODES:
        raise DeliveryError(f"telegram_{code}", False)
    raise DeliveryError(f"telegram_{code}", True)


class TelegramNotifier:
    """A Notifier over the Bot API. An async context manager: whoever builds it closes it."""

    def __init__(
        self,
        token: Secret,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        deadline_s: float = DEADLINE_S,
        proxy: str | None = None,
    ) -> None:
        self._secret = token
        _TOKENS.add(token.reveal())
        _install_filter()
        self._deadline_s = deadline_s
        self._client = httpx.AsyncClient(
            transport=transport,
            proxy=proxy,
            timeout=httpx.Timeout(TIMEOUT_S),
            follow_redirects=False,
            trust_env=False,
        )

    async def __aenter__(self) -> TelegramNotifier:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self._client.aclose()

    async def call(self, method: str, body: Mapping[str, Any]) -> Any:
        """One Bot API method: the answer's `result`, or a DeliveryError with its fixed code."""
        url = f"{API}/bot{self._secret.reveal()}/{method}"
        try:
            async with asyncio.timeout(self._deadline_s):
                response = await self._client.post(url, json=dict(body))
        except (TimeoutError, httpx.HTTPError):
            raise DeliveryError("network", True) from None
        return _answer(response)

    async def send(self, address: str, text: str) -> None:
        try:
            chat_id = int(address)
        except ValueError:
            raise DeliveryError("address_invalid", False) from None
        await self.call(
            "sendMessage",
            {"chat_id": chat_id, "text": text, "link_preview_options": {"is_disabled": True}},
        )


def _link_url(config: TelegramConfig, token: str) -> str:
    return f"https://t.me/{config.bot_username}?start={token}"


def _build(
    config: TelegramConfig, resolve: Resolve, transport: httpx.AsyncBaseTransport | None = None
) -> TelegramNotifier:
    try:
        secret = resolve(config.bot_token)
    except Exception:  # the reference is absent or unreadable; the resolver's own text is never kept
        raise DeliveryError("channel_unavailable", False) from None
    return TelegramNotifier(secret, transport=transport)


ADAPTER: Final = Adapter(kind="telegram", config=TelegramConfig, build=_build, link_url=_link_url)
