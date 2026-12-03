"""pdfium's line-end hyphen in code, on a generated PDF (SRV-INGEST FR-INGEST-7, code_hyphen_revision).

@trace FR-INGEST-7 FR-INGEST-6

[unit] with pypdfium2 and reportlab from the dev dependencies (the same pypdfium2 as the converter's lock);
test_ingest_hostlevel.py repeats the read inside the converter venv ([host]).
"""

from __future__ import annotations

import io
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from .conftest import need

SIZE, LEADING, LEFT, TOP = 10, 12.0, 72.0, 700.0
LINES = ("x = alpha-", "    beta + 1", "y = 2")
SPLIT = "x = alpha-\n    beta + 1\ny = 2"


def build_pdf(lines: tuple[str, ...] = LINES) -> bytes:
    """DejaVu Sans Mono 10 pt, a line every 12 pt, leading spaces drawn as x offsets (as typeset PDFs do)."""
    import matplotlib
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen.canvas import Canvas

    font = "DejaVuSansMono"
    ttf = Path(matplotlib.get_data_path()) / "fonts" / "ttf" / f"{font}.ttf"
    pdfmetrics.registerFont(TTFont(font, str(ttf)))
    cell = stringWidth(" ", font, SIZE)
    buffer = io.BytesIO()
    canvas = Canvas(buffer, invariant=1)
    canvas.setFont(font, SIZE)
    for row, line in enumerate(lines):
        body = line.lstrip(" ")
        canvas.drawString(LEFT + (len(line) - len(body)) * cell, TOP - row * LEADING, body)
    canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def boxes(pdf_bytes: bytes) -> dict[str, tuple[float, float, float, float]]:
    """Widened boxes (left, bottom, right, top; bottom-left origin): the whole block, and one whose bottom
    edge lies 3 pt above the tops of the second line's glyphs (so no glyph of it intersects the box)."""
    import pypdfium2

    pdf = pypdfium2.PdfDocument(pdf_bytes)
    text_page = pdf[0].get_textpage()
    second = [
        text_page.get_charbox(i)[3]
        for i in range(text_page.count_chars())
        if abs(text_page.get_charbox(i)[1] - (TOP - LEADING)) < 3
        and not text_page.get_text_range(i, 1).isspace()
    ]
    text_page.close()
    pdf.close()
    right = LEFT + 20 * SIZE
    return {
        "block": (LEFT - 1, TOP - 3 * LEADING, right, TOP + 2 * SIZE),
        "first_line": (LEFT - 1, max(second) + 3, right, TOP + 2 * SIZE),
    }


def read(pdf_bytes: bytes, box: tuple[float, float, float, float], hyphens: bool) -> tuple[str, str]:
    import pypdfium2

    convert = need("reader.ingest.host.convert")
    pdf = pypdfium2.PdfDocument(pdf_bytes)
    page = pdf[0]
    text_page = page.get_textpage()
    try:
        result: tuple[str, str] = convert.read_box(text_page, box, hyphens)
    finally:
        text_page.close()
        page.close()
        pdf.close()
    return result


def test_the_hyphenated_line_keeps_its_hyphen_break_and_indentation() -> None:
    data = build_pdf()
    assert read(data, boxes(data)["block"], hyphens=True) == (SPLIT, "exact")


def test_without_the_mapping_the_r3_read_joins_the_lines() -> None:
    data = build_pdf()
    text, how = read(data, boxes(data)["block"], hyphens=False)
    assert "alpha\x02beta" in text
    assert how == "fallback"


def test_a_box_ending_on_the_hyphenated_line_keeps_the_hyphen() -> None:
    data = build_pdf()
    box = boxes(data)["first_line"]
    assert read(data, box, hyphens=True) == ("x = alpha-", "exact")
    assert read(data, box, hyphens=False)[0] == "x = alpha\x02"


def test_a_line_final_soft_hyphen_becomes_a_hyphen() -> None:
    data = build_pdf(("x = alpha\N{SOFT HYPHEN}", "    beta + 1", "y = 2"))
    assert read(data, boxes(data)["block"], hyphens=True) == (SPLIT, "exact")


@pytest.mark.parametrize(
    ("version", "text", "fallbacks"),
    [
        ("docling-2.151.1+r3", None, 1),
        ("docling-2.151.1+r4", SPLIT, 0),
    ],
)
def test_the_converter_applies_the_mapping_by_its_version(
    monkeypatch: pytest.MonkeyPatch, version: str, text: str | None, fallbacks: int
) -> None:
    import pypdfium2

    ingest = need("reader.ingest")
    convert = need("reader.ingest.host.convert")
    monkeypatch.setattr(ingest, "CONVERTER_VERSION", version)
    data = build_pdf()
    pdf = pypdfium2.PdfDocument(data)
    height = pdf[0].get_height()
    left, bottom, right, top = boxes(data)["block"]
    margin = convert.CODE_MARGIN_PT
    edges = SimpleNamespace(l=left + margin, b=bottom + margin, r=right - margin, t=top - margin)
    bbox = SimpleNamespace(to_bottom_left_origin=lambda _height: edges)
    prov: list[Any] = [SimpleNamespace(page_no=1, bbox=bbox)]
    stats = {"code_boxes": 0, "indent_fallbacks": 0, "majority_cell": 0}
    try:
        got = convert._code_text(pdf, prov, {1: height}, stats)
    finally:
        pdf.close()
    if text is None:
        assert "alpha\x02beta" in got
    else:
        assert got == text
    assert stats == {"code_boxes": 1, "indent_fallbacks": fallbacks, "majority_cell": 0}
