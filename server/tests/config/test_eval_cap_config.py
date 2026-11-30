"""SRV-CONFIG FR-CONFIG-27: the optional `budgets.eval_usd_per_run` (paired SRV-AGENT FR-AGENT-24).

@trace FR-CONFIG-27
"""

from decimal import Decimal
from pathlib import Path

import pytest
from conftest import write_config

HEAD = "version: 1\ninstance: { url: https://reader.local, data_dir: ./data }\n"


def _load(tmp: Path, tail: str) -> object:
    from reader.config import load_config

    return load_config(write_config(tmp, HEAD + tail))


def test_absent_and_set(tmp_path: Path) -> None:
    assert _load(tmp_path, "budgets: { monthly_usd: 200 }\n").budgets.eval_usd_per_run is None  # type: ignore[attr-defined]
    config = _load(tmp_path, "budgets: { monthly_usd: 200, eval_usd_per_run: 1.50 }\n")
    assert config.budgets.eval_usd_per_run == Decimal("1.50")  # type: ignore[attr-defined]
    assert _load(tmp_path, "").budgets is None  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    ("value", "code"),
    [('"1.50"', "wrong_type"), ("true", "wrong_type"), ("0", "out_of_range"), ("-1", "out_of_range"),
     (".nan", "not_finite")],
)
def test_refusals(tmp_path: Path, value: str, code: str) -> None:
    from reader.config import ConfigError

    with pytest.raises(ConfigError) as caught:
        _load(tmp_path, f"budgets: {{ monthly_usd: 200, eval_usd_per_run: {value} }}\n")
    problem = caught.value.problems[0]
    assert (problem.code, problem.path) == (code, "budgets.eval_usd_per_run")


def test_index_caps_stay_unknown(tmp_path: Path) -> None:
    from reader.config import ConfigError

    # index_usd_per_pack is FR-CONFIG-29's (kl_prefixes_revision); the pair-run cap is still unknown.
    with pytest.raises(ConfigError) as caught:
        _load(tmp_path, "budgets: { monthly_usd: 200, index_usd_per_pair_run: 5 }\n")
    assert caught.value.problems[0].code == "unknown_key"


def test_model_and_schema_agree() -> None:
    from reader.config.model import export_json_schema

    budgets = export_json_schema()["$defs"]["Budgets"]["properties"]
    assert "eval_usd_per_run" in budgets


def test_not_overridable(tmp_path: Path) -> None:
    from reader.config.effective import Refused, check, file_settings

    file = file_settings(_load(tmp_path, "budgets: { monthly_usd: 200, eval_usd_per_run: 1.50 }\n"))  # type: ignore[arg-type]
    with pytest.raises(Refused) as caught:
        check(file, "budgets.eval_usd_per_run", 1)
    assert caught.value.code == "not_overridable"
