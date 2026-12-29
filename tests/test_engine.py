"""Batch behaviour: retries, non-retryable errors, warnings, cancellation."""
import asyncio

from proshowpdf.core.converter_engine import ConverterEngine
from proshowpdf.core.models import ConversionSettings, JobStatus


def _settings(tmp_path, **extra):
    base = dict(output_dir=str(tmp_path), retries=2, timeout_ms=10_000,
                expand_hidden=False, product_only=False)
    return ConversionSettings(**{**base, **extra})


async def _run(settings, urls):
    return await ConverterEngine(settings).run(urls, lambda *a: None)


async def test_blocked_page_is_not_retried(site, tmp_path):
    site.routes["/p"] = (403, {}, "<body>no")

    [result] = await _run(_settings(tmp_path), [site.url("/p")])

    assert result.status is JobStatus.ERROR and result.error_type == "blocked"
    assert [h[1] for h in site.hits if h[1] == "/p"] == ["/p"]


async def test_warnings_reach_the_result(site, tmp_path):
    [result] = await _run(_settings(tmp_path), [site.url("/missing")])

    assert result.status is JobStatus.DONE
    assert any("404" in w for w in result.warnings)


async def test_concurrent_conversions_and_cancellation_leave_no_hang(site, tmp_path):
    site.routes["/p"] = "<body>hello"
    results = await _run(_settings(tmp_path), [site.url("/p")] * 3)
    assert [r.status for r in results] == [JobStatus.DONE] * 3

    site.routes["/slow"] = "<body>checking your browser"
    task = asyncio.create_task(_run(_settings(tmp_path), [site.url("/slow")] * 3))
    await asyncio.sleep(3)
    task.cancel()
    done, _ = await asyncio.wait({task}, timeout=15)
    assert task in done and task.cancelled()
