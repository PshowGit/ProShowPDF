"""Run the real conversion pipeline against a local URL."""
from __future__ import annotations

from proshowpdf.core.browser_pool import BrowserPool
from proshowpdf.core.models import ConflictPolicy, ConversionSettings
from proshowpdf.core.page_converter import convert_page
from proshowpdf.core.report import PageReport


async def convert(url: str, out_dir, **overrides) -> tuple[str, PageReport]:
    defaults = dict(
        output_dir=str(out_dir), conflict_policy=ConflictPolicy.OVERWRITE,
        expand_hidden=False, product_only=False, timeout_ms=15_000,
    )
    settings = ConversionSettings(**{**defaults, **overrides})
    report = PageReport()
    pool = BrowserPool(settings)
    await pool.start()
    try:
        async with pool.new_page() as page:
            path = await convert_page(page, url, settings, "out", report)
    finally:
        await pool.close()
    return path, report
