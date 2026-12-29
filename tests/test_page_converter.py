from unittest.mock import AsyncMock

import pytest

from proshowpdf.core.models import ConversionSettings
from proshowpdf.core.page_layout import HEIGHT_JS, rewrite_viewport_units
from proshowpdf.core.page_converter import (
    _navigated_away,
    compute_pdf_height,
    convert_page,
)


def test_navigated_away_detects_different_path():
    assert _navigated_away(
        "https://www.amazon.it/gp/help/customer/display.html",
        "https://www.amazon.it/DJI-drone/dp/B0CXJ9GM3G",
    )


def test_navigated_away_ignores_query_and_fragment_changes():
    base = "https://www.amazon.it/DJI-drone/dp/B0CXJ9GM3G"
    assert not _navigated_away(base + "?th=1#reviews", base)


def test_navigated_away_detects_host_change():
    assert _navigated_away("https://other.example/x", "https://www.amazon.it/x")


def test_compute_pdf_height_uses_measured_value():
    assert compute_pdf_height(2400, min_height=100) == 2400


def test_compute_pdf_height_enforces_minimum():
    assert compute_pdf_height(0, min_height=100) == 100
    assert compute_pdf_height(-5, min_height=100) == 100


@pytest.mark.asyncio
async def test_convert_page_prints_at_screen_width_and_measured_height(tmp_path):
    page = AsyncMock()
    page.goto = AsyncMock(return_value=None)
    page.url = "https://x.com"
    page.title = AsyncMock(return_value="Hello")

    async def fake_evaluate(script, *args, **kwargs):
        return 1500 if script == HEIGHT_JS else None

    page.evaluate = AsyncMock(side_effect=fake_evaluate)
    # The click-based paths are covered separately; a blanket AsyncMock page
    # would otherwise leave unawaited locator coroutines.
    settings = ConversionSettings(
        output_dir=str(tmp_path), width_px=1280, handle_cookie_banners=False,
        remove_widgets=False, expand_hidden=False, product_only=False,
    )

    out_path = await convert_page(page, "https://x.com", settings)

    page.goto.assert_awaited()
    kwargs = page.pdf.await_args.kwargs
    assert kwargs["print_background"] is True
    assert kwargs["width"] == "1280px"
    assert kwargs["height"] == "1500px"
    assert kwargs["margin"] == {"top": "0", "right": "0", "bottom": "0", "left": "0"}
    # No page range: overflow pages are stacked afterwards, never dropped.
    assert "page_ranges" not in kwargs
    assert out_path.endswith(".pdf")


def test_rewrite_viewport_units_converts_to_pixels_and_keeps_urls_working():
    css = ".a{height:calc(100vh - 8px);width:50vmin;background:url(../i/a.png)} .h-100vh{top:-10dvh}"

    out = rewrite_viewport_units(css, 1280, 1000, "https://cdn.example/css/s.css")

    assert "calc(1000.00px - 8px)" in out
    assert "width:500.00px" in out
    assert 'url("https://cdn.example/i/a.png")' in out
    assert ".h-100vh{top:-100.00px}" in out
