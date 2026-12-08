"""SRV-EVENTS [unit]: the worker's start for the `notify` lane (FR-EVENTS-49; SRV-AUTH's paired line in
`_run_worker`, and SRV-NOTIFY FR-NOTIFY-17). The lane's serving secrets are resolved once, after
`serving_logs()`, and handed to `worker.run` with the database password; a `NotifyConfigError` fails the start
with one line that holds the code and no reference value; `main` and `judge` never resolve notification
secrets (ADR-0025 rule 4).

Interpretation: `_run_worker` calls `reader.notify.config.serving_secrets` through the module attribute (tests
monkeypatch it there), with the same arguments the lane has: the config path and root come from `_settings`.

@trace FR-EVENTS-49 FR-NOTIFY-17
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from .conftest import require_events


def _env(tmp_path: Path) -> Any:
    """A minimal serve Env, built as the serve tests build one (`Env.read` over the environment's paths). Its
    config is never read: `_settings` is patched in every test here."""
    from reader.serve import main

    environ = {"READER_CONFIG": str(tmp_path / "reader.yaml"), "READER_SECRETS_ROOT": str(tmp_path / "none")}
    return main.Env.read(environ)


def _patch_worker(monkeypatch: pytest.MonkeyPatch, order: list[str], received: dict[str, Any]) -> None:
    import reader.jobs.worker
    from reader.config import Secret
    from reader.db import DbTarget
    from reader.serve import main

    async def fake_run(*_a: Any, secret_values: Any = (), lane: str = "main", **_kw: Any) -> int:
        received["lane"] = lane
        received["secret_values"] = tuple(secret_values)
        order.append("run")
        return 0

    async def heads(*_a: Any, **_kw: Any) -> bool:
        return True

    class Engine:
        async def dispose(self) -> None:
            return None

    monkeypatch.setattr(reader.jobs.worker, "run", fake_run)
    monkeypatch.setattr(main, "wait_for_heads", heads)
    monkeypatch.setattr(main, "start_obs", lambda role, env: None)
    monkeypatch.setattr(main, "serving_logs", lambda: order.append("logs"))
    monkeypatch.setattr(main, "_settings", lambda env: None)
    target = DbTarget("h", 5432, "u", "d", Secret("db-password-canary"))
    monkeypatch.setattr(main, "_target", lambda env: target)
    monkeypatch.setattr(main, "make_engine", lambda target: Engine())


def test_the_notify_lane_resolves_its_secrets_once_after_the_logs_and_passes_them(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    require_events()
    from reader.notify import config as notify_config
    from reader.serve import main

    order: list[str] = []
    received: dict[str, Any] = {}
    _patch_worker(monkeypatch, order, received)

    def serving_secrets(*_a: Any, **_kw: Any) -> dict[str, Any]:
        """SRV-NOTIFY's `serving_secrets`: each reference maps to its resolved `Secret`."""
        from reader.config import Secret

        order.append("secrets")
        return {"secret://hostfile/telegram-bot-token": Secret("bot-token-canary")}

    monkeypatch.setattr(notify_config, "serving_secrets", serving_secrets)
    main._run_worker(_env(tmp_path), "notify")
    assert order.count("secrets") == 1
    assert order.index("logs") < order.index("secrets") < order.index("run")
    assert received["lane"] == "notify"
    assert "bot-token-canary" in received["secret_values"]
    assert "db-password-canary" in received["secret_values"]


def test_a_notify_config_error_exits_non_zero_with_one_line_and_no_value(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    require_events()
    from reader.notify import config as notify_config
    from reader.serve import main

    order: list[str] = []
    received: dict[str, Any] = {}
    _patch_worker(monkeypatch, order, received)

    def failing(*_a: Any, **_kw: Any) -> None:
        raise notify_config.NotifyConfigError("secret_missing", "notifications.channels.0.bot_token")

    monkeypatch.setattr(notify_config, "serving_secrets", failing)
    with pytest.raises(SystemExit) as caught:
        main._run_worker(_env(tmp_path), "notify")
    assert caught.value.code not in (0, None)
    assert "run" not in order
    captured = capsys.readouterr()
    lines = [line for line in (captured.out + captured.err).splitlines() if line.strip()]
    assert len(lines) == 1
    assert "secret_missing" in lines[0]
    assert "secret://" not in lines[0]


@pytest.mark.parametrize("lane", ["main", "judge"])
def test_the_main_and_judge_lanes_never_resolve_notification_secrets(
    monkeypatch: pytest.MonkeyPatch, lane: str, tmp_path: Path
) -> None:
    require_events()
    from reader.notify import config as notify_config
    from reader.serve import main

    order: list[str] = []
    received: dict[str, Any] = {}
    _patch_worker(monkeypatch, order, received)
    calls: list[str] = []
    monkeypatch.setattr(notify_config, "serving_secrets", lambda *a, **k: calls.append("called") or ())
    main._run_worker(_env(tmp_path), lane)
    assert calls == []
    assert received["lane"] == lane

