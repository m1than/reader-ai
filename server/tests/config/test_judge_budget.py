"""SRV-CONFIG FR-CONFIG-27: `budgets.owner_judge_daily_usd`, the owner channel's daily judge budget (paired
SRV-SEARCH FR-SEARCH-28). Optional, no default, a file setting only.

@trace FR-CONFIG-27
"""

from decimal import Decimal
from pathlib import Path

import pytest
from conftest import write_config

HEAD = "version: 1\ninstance: { url: https://reader.local, data_dir: ./data }\n"
KEY = "budgets.owner_judge_daily_usd"
REPO = Path(__file__).resolve().parents[3]


def _load(tmp: Path, tail: str) -> object:
    from reader.config import load_config

    return load_config(write_config(tmp, HEAD + tail))


def _budget(config: object) -> Decimal | None:
    from reader.config.effective import owner_judge_daily_usd

    return owner_judge_daily_usd(config)  # type: ignore[arg-type]


def test_absent_means_none(tmp_path: Path) -> None:
    assert _budget(_load(tmp_path, "")) is None
    assert _budget(_load(tmp_path, "budgets: { monthly_usd: 200 }\n")) is None


@pytest.mark.parametrize(("value", "expected"), [
    ("3.00", Decimal(3)), ("3", Decimal(3)), ("999999", Decimal(999999)), ("0.000001", Decimal("0.000001")),
])
def test_values(tmp_path: Path, value: str, expected: Decimal) -> None:
    config = _load(tmp_path, f"budgets: {{ monthly_usd: 200, owner_judge_daily_usd: {value} }}\n")
    assert _budget(config) == expected
    assert isinstance(_budget(config), Decimal)


@pytest.mark.parametrize(
    ("value", "code"),
    [('"3"', "wrong_type"), ("true", "wrong_type"), ("0", "out_of_range"), ("-1", "out_of_range"),
     ("1000000", "out_of_range"), (".nan", "not_finite"), (".inf", "not_finite")],
)
def test_refusals(tmp_path: Path, value: str, code: str) -> None:
    from reader.config import ConfigError

    with pytest.raises(ConfigError) as caught:
        _load(tmp_path, f"budgets: {{ monthly_usd: 200, owner_judge_daily_usd: {value} }}\n")
    problem = caught.value.problems[0]
    assert (problem.code, problem.path) == (code, KEY)


def test_monthly_stays_required(tmp_path: Path) -> None:
    from reader.config import ConfigError

    with pytest.raises(ConfigError) as caught:
        _load(tmp_path, "budgets: { owner_judge_daily_usd: 3 }\n")
    assert [(p.code, p.path) for p in caught.value.problems] == [("missing_key", "budgets.monthly_usd")]


def test_model_refuses_what_the_loader_refuses() -> None:
    from reader.config import ReaderConfig
    from reader.config.model import Budgets

    assert Budgets.model_validate({"monthly_usd": Decimal(200)}).owner_judge_daily_usd is None
    ok = Budgets.model_validate({"monthly_usd": Decimal(200), "owner_judge_daily_usd": Decimal("3.00")})
    assert ok.owner_judge_daily_usd == Decimal(3)
    for bad in (Decimal(0), Decimal(-1), Decimal(1000000), Decimal("NaN")):
        with pytest.raises(ValueError):
            Budgets.model_validate({"monthly_usd": Decimal(200), "owner_judge_daily_usd": bad})
    with pytest.raises(ValueError):
        ReaderConfig.model_validate({"version": 1, "instance": {"url": "https://x", "data_dir": "/d"},
                                     "budgets": {"monthly_usd": Decimal(200), "owner_judge_daily_usd": "3"}})


def test_schema_lists_the_key_and_matches_the_committed_file() -> None:
    from reader.config.schema import SCHEMA_FILE, render

    assert render() == SCHEMA_FILE.read_text(encoding="utf-8")
    import json

    budgets = json.loads(render())["$defs"]["Budgets"]
    assert "owner_judge_daily_usd" in budgets["properties"]
    assert "owner_judge_daily_usd" not in budgets.get("required", [])


def test_not_overridable(tmp_path: Path) -> None:
    from reader.config.effective import Refused, check, file_settings

    file = file_settings(_load(tmp_path, "budgets: { monthly_usd: 200, owner_judge_daily_usd: 3 }\n"))  # type: ignore[arg-type]
    with pytest.raises(Refused) as caught:
        check(file, KEY, 5)
    assert caught.value.code == "not_overridable"


def test_the_example_documents_the_key_without_a_value() -> None:
    from reader.config import load_config

    example = REPO / "deploy" / "reader.example.yaml"
    assert _budget(load_config(example)) is None
    comments = [line for line in example.read_text(encoding="utf-8").splitlines()
                if "owner_judge_daily_usd" in line]
    assert comments
    assert all(line.lstrip().startswith("#") for line in comments)
