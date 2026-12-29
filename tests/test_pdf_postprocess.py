import fitz
import pytest

from proshowpdf.core.pdf_postprocess import (
    _bottom_row,
    finalize_pdf,
    trim_trailing_whitespace,
)


def test_bottom_row_does_not_stop_at_a_large_gap():
    rows = [True] * 5 + [False] * 100 + [True, False]
    assert _bottom_row(rows) == 105


def test_bottom_row_all_blank_returns_negative():
    assert _bottom_row([False, False, False]) == -1


def _make_pdf(path, page_h_pt, content_h_pt):
    """A page with a black bar at the top and blank space below it."""
    doc = fitz.open()
    page = doc.new_page(width=600, height=page_h_pt)
    page.draw_rect(fitz.Rect(0, 0, 600, content_h_pt), color=(0, 0, 0), fill=(0, 0, 0))
    doc.save(str(path))
    doc.close()


def test_trim_removes_trailing_whitespace(tmp_path):
    pdf = tmp_path / "tall.pdf"
    _make_pdf(pdf, page_h_pt=4000, content_h_pt=800)

    trim_trailing_whitespace(str(pdf))

    doc = fitz.open(str(pdf))
    # Cropped close to the content bottom (800pt) plus a little padding/raster slack.
    assert 800 <= doc[0].rect.height <= 900
    doc.close()


def test_trim_leaves_full_pages_untouched(tmp_path):
    pdf = tmp_path / "full.pdf"
    _make_pdf(pdf, page_h_pt=1000, content_h_pt=990)

    trim_trailing_whitespace(str(pdf))

    doc = fitz.open(str(pdf))
    assert doc[0].rect.height == pytest.approx(1000, abs=1)
    doc.close()


def test_trim_missing_file_is_silent():
    # Best-effort: a bad path must never raise.
    trim_trailing_whitespace("does-not-exist.pdf")


def test_finalize_stacks_overflow_pages_instead_of_dropping_them(tmp_path):
    pdf = tmp_path / "two.pdf"
    doc = fitz.open()
    for label in ("FIRST", "SECOND"):
        doc.new_page(width=600, height=800).insert_text((20, 780), label)
    doc.save(str(pdf))
    doc.close()

    assert finalize_pdf(str(pdf)) == 1.0

    with fitz.open(str(pdf)) as doc:
        assert doc.page_count == 1
        assert "FIRST" in doc[0].get_text() and "SECOND" in doc[0].get_text()


def test_finalize_shrinks_pages_over_the_reader_limit(tmp_path):
    pdf = tmp_path / "huge.pdf"
    _make_pdf(pdf, page_h_pt=28800, content_h_pt=28800)

    assert finalize_pdf(str(pdf)) == pytest.approx(0.5, abs=0.01)

    with fitz.open(str(pdf)) as doc:
        assert doc[0].rect.height <= 14400
