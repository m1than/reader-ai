"""SRV-INGEST [unit]: the `reader-ingest --setup` report (FR-INGEST-50) and no outside environment value in its
subprocess environments, output or logs (INV-INGEST-17), through `ingest(["--setup"])` with a fake subprocess
runner (no network, no venv, no models).

@trace FR-INGEST-50 INV-INGEST-17
"""

from __future__ import annotations

import functools
import io
import logging
import os
import stat
import textwrap
from collections.abc import Mapping
from pathlib import Path

import pytest

from .conftest import need

SECRET = "envcanary-sk-ant-91c4"
PHASES = [
    "setup: creating the converter venv",
    "setup: installing the hash-pinned converter lock",
    "setup: building and installing the reader wheel (non-editable)",
    "setup: fetching the pinned models",
]


class FakeSetupRunner:
    """Records every (argv, env); creates what the real step would; fails the named phase."""

    def __init__(self, fail: str | None = None) -> None:
        self.fail = fail
        self.calls: list[tuple[list[str], dict[str, str]]] = []
        self.fetched = False

    def phase(self, argv: list[str]) -> str:
        if argv[1:2] == ["venv"]:
            return "venv"
        if argv[1:2] == ["build"]:
            return "wheel"
        if "-r" in argv:
            return "lock"
        if "reader.ingest.host.fetch" in argv:
            return "fetch"
        return "wheel_install"

    def __call__(self, argv: list[str], env: Mapping[str, str]) -> int:
        self.calls.append((list(argv), dict(env)))
        phase = self.phase(argv)
        if phase == self.fail:
            return 1
        if phase == "venv":
            Path(argv[-1]).mkdir(parents=True)
        elif phase == "wheel":
            out = Path(argv[argv.index("--out-dir") + 1])
            (out / "reader-0.0.0-py3-none-any.whl").write_bytes(b"wheel")
        elif phase == "fetch":
            self.fetched = self.fail != "models"
        return 0


def _config(tmp: Path) -> Path:
    path = tmp / "reader.yaml"
    path.write_text(
        textwrap.dedent(
            """\
            version: 1
            instance: { url: "https://localhost", data_dir: ./data }
            users:
              - { handle: ivan, role: owner }
            sharing: {}
            """
        ),
        encoding="utf-8",
    )
    return path


def _setup(
    tmp: Path, monkeypatch: pytest.MonkeyPatch, runner: FakeSetupRunner, *, uv: bool = True
) -> tuple[int, str, str]:
    cli = need("reader.ingest.host.cli")
    setup = need("reader.ingest.host.setup")
    crossprobe = need("reader.ingest.host.crossprobe")
    bin_dir = tmp / "bin"
    bin_dir.mkdir()
    if uv:
        (bin_dir / "uv").write_text("#!/bin/sh\nexit 1\n")
        (bin_dir / "uv").chmod(stat.S_IRWXU)
    monkeypatch.setenv("PATH", str(bin_dir))
    monkeypatch.setenv("ANTHROPIC_API_KEY", SECRET)
    monkeypatch.setenv("READER_SECRET", SECRET)
    monkeypatch.setattr(setup, "run_setup", functools.partial(setup.run_setup, run=runner))
    monkeypatch.setattr(setup, "_models_problem", lambda _models: None if runner.fetched else "missing")
    monkeypatch.setattr(crossprobe, "run", lambda *_args: "ready")
    data = tmp / "data"
    deps = cli.Deps(
        runner=None,
        spawn=None,
        probe=None,
        venv=setup.venv_dir(data),
        pyroot=tmp / "pyroot",
        models=setup.models_dir(data),
        start_time=lambda _pid: None,
    )
    out, err = io.StringIO(), io.StringIO()
    try:
        code = cli.ingest(["--setup", "--config", str(_config(tmp))], deps, out, err)
    finally:
        models = setup.models_dir(data)
        if models.exists():  # setup made the tree read-only; let pytest remove it
            for root, dirs, _files in os.walk(models):
                for name in dirs:
                    Path(root, name).chmod(stat.S_IRWXU)
            models.chmod(stat.S_IRWXU)
    return code, out.getvalue(), err.getvalue()


def _no_secret(runner: FakeSetupRunner, out: str, err: str, caplog: pytest.LogCaptureFixture) -> None:
    cli = need("reader.ingest.host.cli")
    allowed = set(cli.ENV_ALLOWED)
    for argv, env in runner.calls:
        extra = {"HF_HUB_DISABLE_TELEMETRY"} if "reader.ingest.host.fetch" in argv else set()
        assert set(env) <= allowed | extra and extra <= set(env), argv
        assert env["PATH"] == os.environ["PATH"]
        assert SECRET not in repr(env) and SECRET not in repr(argv)
    assert SECRET not in out and SECRET not in err
    for record in caplog.records:
        assert SECRET not in record.getMessage() and SECRET not in repr(record.args)
        assert SECRET not in (record.exc_text or "")


def test_setup_reports_each_phase_then_done(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    runner = FakeSetupRunner()
    code, out, err = _setup(tmp_path, monkeypatch, runner)
    assert (code, err) == (0, "")
    assert out.splitlines() == [*PHASES, "setup: done"]
    assert [FakeSetupRunner().phase(argv) for argv, _ in runner.calls] == [
        "venv", "lock", "wheel", "wheel_install", "fetch"
    ]
    _no_secret(runner, out, err, caplog)


@pytest.mark.parametrize(
    ("fail", "code", "printed"),
    [
        ("venv", "setup_venv_failed", 1),
        ("lock", "setup_install_failed", 2),
        ("wheel", "setup_wheel_failed", 3),
        ("wheel_install", "setup_wheel_failed", 3),
        ("fetch", "setup_fetch_failed", 4),
        ("models", "setup_models_mismatch", 4),
    ],
)
def test_a_failed_phase_prints_its_code_and_no_done(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    fail: str,
    code: str,
    printed: int,
) -> None:
    caplog.set_level(logging.DEBUG)
    runner = FakeSetupRunner(fail)
    exit_code, out, err = _setup(tmp_path, monkeypatch, runner)
    assert (exit_code, err) == (2, f"reader-ingest: {code}\n")
    assert out.splitlines() == PHASES[:printed]
    _no_secret(runner, out, err, caplog)


def test_no_uv_prints_uv_missing_before_any_phase(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    runner = FakeSetupRunner()
    exit_code, out, err = _setup(tmp_path, monkeypatch, runner, uv=False)
    assert (exit_code, out, err) == (2, "", "reader-ingest: uv_missing\n")
    assert runner.calls == []
    _no_secret(runner, out, err, caplog)
