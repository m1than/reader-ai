"""SRV-CONFIG FR-CONFIG-29: the optional `budgets.index_usd_per_pack`, a file setting (paired SRV-INGEST
kl_prefixes_revision).

@trace FR-CONFIG-29
"""

import json
from decimal import Decimal
from pathlib import Path

import pytest
from conftest import write_config

HEAD = "version: 1\ninstance: { url: https://reader.local, data_dir: ./data }\n"
COMMITTED = Path(__file__).resolve().parents[2] / "src" / "reader" / "config" / "reader.schema.json"


def _load(tmp: Path, tail: str) -> object:
    from reader.config import load_config

    return load_config(write_config(tmp, HEAD + tail))


def test_absent_is_none(tmp_path: Path) -> None:
    assert _load(tmp_path, "").budgets is None  # type: ignore[attr-defined]
    config = _load(tmp_path, "budgets: { monthly_usd: 200 }\n")
    assert config.budgets.index_usd_per_pack is None  # type: ignore[attr-defined]


def test_value_loads_as_decimal(tmp_path: Path) -> None:
    config = _load(tmp_path, "budgets: { monthly_usd: 200, index_usd_per_pack: 5.75 }\n")
    assert config.budgets.index_usd_per_pack == Decimal("5.75")  # type: ignore[attr-defined]


@pytest.mark.parametrize("value", ["0", "-1", '"5"', ".inf", "true"])
def test_invalid_values_are_refused(tmp_path: Path, value: str) -> None:
    from reader.config import ConfigError

    with pytest.raises(ConfigError):
        _load(tmp_path, f"budgets: {{ monthly_usd: 200, index_usd_per_pack: {value} }}\n")


def test_schema_lists_it_and_it_is_not_overridable() -> None:
    from reader.config import effective

    schema = json.loads(COMMITTED.read_text(encoding="utf-8"))
    assert "index_usd_per_pack" in schema["$defs"]["Budgets"]["properties"]
    assert "budgets.index_usd_per_pack" not in effective.FIXED_KEYS
    assert effective.TASK_KEY.fullmatch("budgets.index_usd_per_pack") is None
