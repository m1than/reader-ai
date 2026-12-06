"""SRV-CONFIG FR-CONFIG-31: task model defaults (ADR-0046 Rework row 4, paired SRV-AGENT goal_line_amendment).
`intake` defaults to `sonnet`; a file binding wins; loading never writes a default into `tasks`.

@trace FR-CONFIG-31
"""

import re
from pathlib import Path

from conftest import write_config

HEAD = "version: 1\ninstance: { url: https://reader.local, data_dir: ./data }\n"
REPO = Path(__file__).resolve().parents[3]
PLAIN = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")  # FR-CONFIG-25's plain-name pattern


def _load(tmp: Path, tail: str) -> object:
    from reader.config import load_config

    return load_config(write_config(tmp, HEAD + tail))


def _model(config: object, name: str) -> str | None:
    from reader.config.effective import task_model

    return task_model(config, name)  # type: ignore[arg-type]


def test_the_table() -> None:
    from reader.config.effective import TASK_MODEL_DEFAULTS

    assert dict(TASK_MODEL_DEFAULTS) == {"intake": "sonnet"}


def test_defaults_and_file_bindings(tmp_path: Path) -> None:
    bare = _load(tmp_path, "")
    assert _model(bare, "intake") == "sonnet"
    assert _model(bare, "tutor") is None
    assert _model(bare, "no-such-task") is None
    others = _load(tmp_path, "tasks:\n  tutor: { model: opus }\n")
    assert _model(others, "intake") == "sonnet"
    assert _model(others, "tutor") == "opus"
    bound = _load(tmp_path, "tasks:\n  intake: { model: opus }\n")
    assert _model(bound, "intake") == "opus"


def test_loading_writes_no_default(tmp_path: Path) -> None:
    config = _load(tmp_path, "tasks:\n  tutor: { model: sonnet }\n")
    assert set(config.tasks) == {"tutor"}  # type: ignore[attr-defined]
    assert "intake" not in _load(tmp_path, "").tasks  # type: ignore[attr-defined]


def test_defaults_are_plain_names_and_priced() -> None:
    from reader.agent.pricing import load_pricing, resolve_model
    from reader.config.effective import TASK_MODEL_DEFAULTS

    models = load_pricing().models
    for name, model in TASK_MODEL_DEFAULTS.items():
        assert PLAIN.fullmatch(name)
        assert PLAIN.fullmatch(model)
        assert resolve_model(model) in models
    assert resolve_model(TASK_MODEL_DEFAULTS["intake"]) == "claude-sonnet-5-5"  # spikes/intake-cost's model


def test_the_example_binds_the_intake() -> None:
    from reader.config import load_config

    example = load_config(REPO / "deploy" / "reader.example.yaml")
    assert example.tasks["intake"].model == "sonnet"
    assert _model(example, "intake") == "sonnet"
