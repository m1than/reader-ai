"""SRV-INGEST [unit]: the `reader-ingest --setup` report (FR-INGEST-50) and no outside environment value in
its subprocess environments, output or logs (INV-INGEST-17), through `ingest(["--setup"])` with a fake
subprocess runner and faked probe processes (no network, no venv, no models, no sandbox).

@trace FR-INGEST-50 INV-INGEST-17
"""

from __future__ import annotations

import functools
import io
import json
import logging
import os
import stat
import subprocess
import textwrap
from collections.abc import Mapping
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from .conftest import need

CANARY = "envcanary-sk-ant-91c4"  # a secret-shaped value in variables outside the allow-list
PHASES = [
    "setup: creating the converter venv",
    "setup: installing the hash-pinned converter lock",
    "setup: building and installing the reader wheel (non-editable)",
    "setup: fetching the pinned models",
]
PROBE_FAILED = "reader-ingest: setup_probe_failed (a cross-process probe was not refused; see the log)\n"
CHILD_KEYS = {
    "PATH", "HOME", "TMPDIR", "LANG", "HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_HUB_DISABLE_TELEMETRY",
    "OMP_NUM_THREADS",
}


class FakeSetupRunner:
    """Records every (argv, env) of `run_setup`; creates what the real step would; fails the named phase."""

    def __init__(self, fail: str | None = None, *, models_present: bool = False) -> None:
        self.fail = fail
        self.calls: list[tuple[list[str], dict[str, str]]] = []
        self.fetched = models_present

    @staticmethod
    def phase(argv: list[str]) -> str:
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


class FakeProbeProcesses:
    """Stands in for `subprocess` inside reader.ingest.host.crossprobe: records the confined envs."""

    DEVNULL = subprocess.DEVNULL
    TimeoutExpired = subprocess.TimeoutExpired

    def __init__(self, leak: bool) -> None:
        self.leak = leak
        self.envs: list[dict[str, str]] = []

    def Popen(self, argv: list[str], **kw: Any) -> Any:
        self.envs.append(dict(kw["env"]))
        return SimpleNamespace(pid=4242, poll=lambda: None, kill=lambda: None, wait=lambda: 0)

    def run(self, argv: list[str], **kw: Any) -> Any:
        self.envs.append(dict(kw["env"]))
        other = {"proc_pidinfo": "ok" if self.leak else "denied:errno 1"}
        return SimpleNamespace(returncode=0, stdout=json.dumps({"other": other}).encode())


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
    tmp: Path,
    monkeypatch: pytest.MonkeyPatch,
    runner: FakeSetupRunner,
    probes: FakeProbeProcesses,
    *,
    uv: bool = True,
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
    monkeypatch.setenv("ANTHROPIC_API_KEY", CANARY)
    monkeypatch.setenv("READER_SECRET", CANARY)
    monkeypatch.setattr(setup, "run_setup", functools.partial(setup.run_setup, run=runner))
    monkeypatch.setattr(setup, "_models_problem", lambda _models: None if runner.fetched else "missing")
    monkeypatch.setattr(crossprobe, "subprocess", probes)
    monkeypatch.setattr(crossprobe, "time", SimpleNamespace(sleep=lambda _s: None))
    data = tmp / "data"
    if runner.fetched:  # models already present: their tree exists
        setup.models_dir(data).mkdir(parents=True)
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


def _no_canary(
    runner: FakeSetupRunner, probes: FakeProbeProcesses, out: str, err: str, caplog: pytest.LogCaptureFixture
) -> None:
    cli = need("reader.ingest.host.cli")
    present = {k for k in cli.ENV_ALLOWED if k in os.environ}
    for argv, env in runner.calls:
        extra = {"HF_HUB_DISABLE_TELEMETRY"} if "reader.ingest.host.fetch" in argv else set()
        assert set(env) == present | extra, argv
        assert all(env[k] == os.environ[k] for k in present)
        assert CANARY not in repr(env) and CANARY not in repr(argv)
    for env in probes.envs:
        assert set(env) == CHILD_KEYS
        assert CANARY not in repr(env)
    assert CANARY not in out and CANARY not in err
    for record in caplog.records:
        assert CANARY not in record.getMessage() and CANARY not in repr(record.args)
        assert CANARY not in (record.exc_text or "")


def test_setup_reports_each_phase_then_done(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    runner, probes = FakeSetupRunner(), FakeProbeProcesses(leak=False)
    code, out, err = _setup(tmp_path, monkeypatch, runner, probes)
    assert (code, err) == (0, "")
    assert out.splitlines() == [*PHASES, "setup: done"]
    phases = [runner.phase(argv) for argv, _ in runner.calls]
    assert phases == ["venv", "lock", "wheel", "wheel_install", "fetch"]
    assert len(probes.envs) == 2  # the sleeper and the probe both ran, confined
    _no_canary(runner, probes, out, err, caplog)


def test_models_present_means_no_fetch_line_and_no_fetch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    runner, probes = FakeSetupRunner(models_present=True), FakeProbeProcesses(leak=False)
    code, out, err = _setup(tmp_path, monkeypatch, runner, probes)
    assert (code, err) == (0, "")
    assert out.splitlines() == [*PHASES[:3], "setup: done"]
    assert "fetch" not in [runner.phase(argv) for argv, _ in runner.calls]
    _no_canary(runner, probes, out, err, caplog)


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
    runner, probes = FakeSetupRunner(fail), FakeProbeProcesses(leak=False)
    exit_code, out, err = _setup(tmp_path, monkeypatch, runner, probes)
    assert (exit_code, err) == (2, f"reader-ingest: {code}\n")
    assert out.splitlines() == PHASES[:printed]
    assert probes.envs == []  # no probe after a failed phase
    _no_canary(runner, probes, out, err, caplog)


def test_no_uv_prints_uv_missing_before_any_phase(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    runner, probes = FakeSetupRunner(), FakeProbeProcesses(leak=False)
    exit_code, out, err = _setup(tmp_path, monkeypatch, runner, probes, uv=False)
    assert (exit_code, out, err) == (2, "", "reader-ingest: uv_missing\n")
    assert runner.calls == [] and probes.envs == []
    _no_canary(runner, probes, out, err, caplog)


def test_a_probe_that_is_not_refused_fails_setup_after_done(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    runner, probes = FakeSetupRunner(), FakeProbeProcesses(leak=True)
    exit_code, out, err = _setup(tmp_path, monkeypatch, runner, probes)
    assert (exit_code, err) == (2, PROBE_FAILED)
    assert out.splitlines() == [*PHASES, "setup: done"]  # the phases succeeded; the probe ran after them
    assert len(probes.envs) == 2
    assert any(r.getMessage() == "cross_process_probe_leak channels=proc_pidinfo" for r in caplog.records)
    _no_canary(runner, probes, out, err, caplog)
