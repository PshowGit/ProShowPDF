"""Amazon-specific rules, on synthetic pages."""
import pytest

from proshowpdf.core.sites import amazon


@pytest.mark.parametrize("url,expected", [
    ("https://www.amazon.it/dp/B07SV5NQNB?th=1", True),
    ("https://www.amazon.co.uk/Some-Name/dp/B07SV5NQNB/ref=x", True),
    ("https://www.amazon.it/gp/help/customer/display.html", False),
    ("https://notamazon.it/dp/B07SV5NQNB", False),
    ("https://www.amazon.it.evil.example/dp/B07SV5NQNB", False),
])
def test_is_product_url(url, expected):
    assert amazon.is_product_url(url) is expected


async def test_product_url_without_product_is_a_problem(page):
    await page.set_content("<div id=dp></div><div>altri prodotti</div>")
    assert await amazon.page_problem(page, "https://www.amazon.it/dp/B07SV5NQNB")


async def test_product_url_with_product_is_fine(page):
    await page.set_content("<span id=productTitle>Telecamera</span>")
    assert await amazon.page_problem(page, "https://www.amazon.it/dp/B07SV5NQNB") is None
