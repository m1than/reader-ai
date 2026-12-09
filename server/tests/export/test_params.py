"""SRV-EXPORT bounds: `reader.export.params` equals the spec's `bounds`, and the spec loads with the
project's YAML parser (no raw line-separator character in it). [unit]

@trace FR-EXPORT-3 FR-EXPORT-7
"""

from __future__ import annotations

from ruamel.yaml import YAML

from .conftest import REPO, need

SPEC = REPO / "spec" / "modules" / "SRV-EXPORT.yaml"


def test_params_match_the_spec_bounds() -> None:
    params = need("reader.export.params")
    text = SPEC.read_text(encoding="utf-8")
    assert not any(ch in text for ch in (chr(0x85), chr(0x2028), chr(0x2029)))
    bounds = YAML(typ="safe", pure=True).load(text)["bounds"]
    assert bounds, "the spec declares its bounds"
    for name, value in bounds.items():
        assert getattr(params, name.upper()) == value, name
