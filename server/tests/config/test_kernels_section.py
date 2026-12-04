"""SRV-CONFIG FR-CONFIG-30: the `kernels` section in list form or mapping form (`languages`, `runtime`,
`host_port_base`), paired with OPS-CLI FR-CLI-26 (kernel_runtime_b_revision, ADR-0042).

@trace FR-CONFIG-30
"""

import json
from pathlib import Path

import pytest
from conftest import write_config

HEAD = "version: 1\ninstance: { url: https://reader.local, data_dir: ./data }\n"
COMMITTED = Path(__file__).resolve().parents[2] / "src" / "reader" / "config" / "reader.schema.json"


def _load(tmp: Path, tail: str) -> object:
    from reader.config import load_config

    return load_config(write_config(tmp, HEAD + tail))


def _problems(tmp: Path, tail: str) -> list[tuple[str, str]]:
    from reader.config import ConfigError

    with pytest.raises(ConfigError) as caught:
        _load(tmp, tail)
    return [(p.path, p.code) for p in caught.value.problems]


def test_list_form_loads_as_languages_with_runtime_docker(tmp_path: Path) -> None:
    from reader.config import Kernels

    config = _load(tmp_path, "kernels: [python3, rust]\n")
    assert config.kernels == Kernels(languages=("python3", "rust"))  # type: ignore[attr-defined]
    assert config.kernels.runtime == "docker"  # type: ignore[attr-defined]
    assert config.kernels.host_port_base == 18800  # type: ignore[attr-defined]


def test_mapping_form(tmp_path: Path) -> None:
    from reader.config import Kernels

    config = _load(
        tmp_path, "kernels: { languages: [python3], runtime: apple-container, host_port_base: 20000 }\n"
    )
    assert config.kernels == Kernels(  # type: ignore[attr-defined]
        languages=("python3",), runtime="apple-container", host_port_base=20000
    )
    assert _load(tmp_path, "kernels: {}\n").kernels == Kernels()  # type: ignore[attr-defined]
    assert _load(tmp_path, "kernels: { runtime: docker }\n").kernels == Kernels()  # type: ignore[attr-defined]


def test_absent_section_is_the_default(tmp_path: Path) -> None:
    from reader.config import Kernels

    kernels = _load(tmp_path, "").kernels  # type: ignore[attr-defined]
    assert kernels == Kernels()
    assert (kernels.languages, kernels.runtime, kernels.host_port_base) == ((), "docker", 18800)


@pytest.mark.parametrize(("value", "code"), [
    ("lima", "out_of_range"), ("Docker", "out_of_range"), ("1", "wrong_type"), ('""', "out_of_range"),
])
def test_runtime_values_refused(tmp_path: Path, value: str, code: str) -> None:
    assert _problems(tmp_path, f"kernels: {{ runtime: {value} }}\n") == [("kernels.runtime", code)]


@pytest.mark.parametrize(("value", "code"), [
    ("1023", "out_of_range"), ("65521", "out_of_range"), ("18800.0", "wrong_type"),
    ('"18800"', "wrong_type"), ("true", "wrong_type"),
])
def test_host_port_base_values_refused(tmp_path: Path, value: str, code: str) -> None:
    problems = _problems(tmp_path, f"kernels: {{ host_port_base: {value} }}\n")
    assert problems == [("kernels.host_port_base", code)]


@pytest.mark.parametrize("value", ["1024", "65520"])
def test_host_port_base_bounds_accepted(tmp_path: Path, value: str) -> None:
    assert _load(tmp_path, f"kernels: {{ host_port_base: {value} }}\n").kernels.host_port_base == int(value)  # type: ignore[attr-defined]


def test_unknown_key_refused(tmp_path: Path) -> None:
    assert _problems(tmp_path, "kernels: { runtime: docker, address: x }\n") == [
        ("kernels.<unknown key #2>", "unknown_key")
    ]


def test_repeated_language_is_not_unique(tmp_path: Path) -> None:
    assert _problems(tmp_path, "kernels: { languages: [python3, python3] }\n") == [
        ("kernels.languages.1", "not_unique")
    ]
    assert _problems(tmp_path, "kernels: [python3, python3]\n") == [("kernels.1", "not_unique")]


def test_scalar_section_is_wrong_type(tmp_path: Path) -> None:
    assert _problems(tmp_path, "kernels: python3\n") == [("kernels", "wrong_type")]


def test_model_refuses_what_the_loader_refuses() -> None:
    from pydantic import ValidationError

    from reader.config import Kernels, ReaderConfig

    base = {"version": 1, "instance": {"url": "https://reader.local", "data_dir": "/d"}}
    for bad in (
        {"runtime": "lima"}, {"host_port_base": 1023}, {"host_port_base": 65521}, {"host_port_base": True},
        {"languages": ("a", "a")}, {"other": 1},
    ):
        with pytest.raises(ValidationError):
            ReaderConfig.model_validate({**base, "kernels": bad})
    assert ReaderConfig.model_validate({**base, "kernels": ("a",)}).kernels == Kernels(languages=("a",))


def test_committed_schema_equals_the_export() -> None:
    from reader.config import export_json_schema

    schema = export_json_schema()
    assert json.loads(COMMITTED.read_text(encoding="utf-8")) == schema
    assert "Kernels" in json.dumps(schema)
