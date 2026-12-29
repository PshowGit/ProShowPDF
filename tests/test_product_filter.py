"""Requirement 3: on product pages only the product stays."""
import fitz
import pytest

from proshowpdf.core.product_filter import is_product_page, keep_only_product
from proshowpdf.core.report import PageReport
from tests.conftest import pdf_text
from tests.helpers import convert

_LD = '<script type="application/ld+json">{"@type": "Product", "name": "Telecamera"}</script>'
_BUY_BOX = "<h1>TITLE</h1><div class=price>59,99 €</div><button type=button>Aggiungi al carrello</button>"

_KEEP = ["TITLE", "BRAND", "59,99", "AVAILABILITY", "VARIANT", "BULLETS", "DESCRIPTION",
         "MANUFACTURER", "SPECS", "BOXCONTENT", "WARRANTY", "DOCUMENTS", "PREVIEWTEXT"]
_DROP = ["SITEHEADER", "SITEMENU", "CRUMBS", "SITEFOOTER", "ADVERT", "RELATED", "SPONSORED",
         "BOUGHTTOGETHER", "COMPARISON", "OPINIONTEXT", "QUESTIONTEXT", "HISTORY", "NEWSLETTERTEXT"]

_PAGE = "<!doctype html><head>" + _LD + """</head><body>
<header>SITEHEADER</header>
<nav>SITEMENU</nav>
<div class="breadcrumbs">CRUMBS</div>
<main>
  <h1>TITLE</h1><div>BRAND</div>
  <div class=price>59,99 €</div><button type=button>Aggiungi al carrello</button>
  <div>AVAILABILITY</div><div>VARIANT</div><ul><li>BULLETS</li></ul>
  <section><h2>Descrizione</h2><p>DESCRIPTION</p></section>
  <div class="ad-slot ads">ADVERT</div>
  <section><h2>Dal produttore</h2><p>MANUFACTURER</p></section>
  <section><h2>Specifiche tecniche</h2><p>SPECS</p></section>
  <h2>Contenuto della confezione</h2><p>BOXCONTENT</p>
  <h2>Spesso comprati insieme</h2><p>BOUGHTTOGETHER</p>
  <h2>Garanzia</h2><p>WARRANTY</p><p>DOCUMENTS</p>
  <div class="media-preview">PREVIEWTEXT</div>
  <div class="related-products">RELATED</div>
  <div id="sponsoredProducts">SPONSORED</div>
  <section><h2>Confronta con articoli simili</h2><table><tr><td>COMPARISON</td></tr></table></section>
  <div id="customer_reviews"><h2>Recensioni clienti</h2>OPINIONTEXT</div>
  <section><h2>Domande e risposte</h2>QUESTIONTEXT</section>
  <section><h3>Prodotti visti di recente</h3>HISTORY</section>
  <div class="newsletter-box">NEWSLETTERTEXT</div>
</main>
<footer>SITEFOOTER</footer>"""


async def _load(page, html):
    await page.set_content(html)


@pytest.mark.parametrize("html,expected", [
    (_LD + _BUY_BOX, True),
    (_BUY_BOX + "<img style='width:400px;height:400px' src='data:image/gif;base64,R0lGODlhAQABAAAAACw='>", True),
    ("<h1>Guida</h1><p>Un articolo che parla di prezzi: 10 €</p>", False),
    (_LD + _LD.replace("Telecamera", "Altra") + _BUY_BOX, False),
    ("<h1>Catalogo</h1>" + "<div class=price>1 €</div><button>Aggiungi al carrello</button>" * 8, False),
    (_LD + "<p>no title, no price</p>", False),
])
async def test_product_pages_are_recognised_only_on_solid_signals(page, html, expected):
    await _load(page, html)
    assert await is_product_page(page, "https://shop.example/x") is expected


async def test_only_product_sections_remain(page):
    await _load(page, _PAGE)

    await keep_only_product(page, "https://shop.example/x", PageReport())

    text = await page.inner_text("body")
    assert [word for word in _KEEP if word not in text] == []
    assert [word for word in _DROP if word in text] == []


async def test_a_wrapper_holding_the_product_is_never_removed(page):
    await _load(page, _LD + "<div class='related reviews'>" + _BUY_BOX + "<p>STAYS</p></div>")

    await keep_only_product(page, "https://shop.example/x", PageReport())

    assert "STAYS" in await page.inner_text("body")


async def test_heading_rule_does_not_swallow_what_comes_before(page):
    await _load(page, _LD + _BUY_BOX + "<div><p>EARLIERTEXT</p><h3>Recensioni</h3><p>GONE</p></div>")

    await keep_only_product(page, "https://shop.example/x", PageReport())

    text = await page.inner_text("body")
    assert "EARLIERTEXT" in text and "GONE" not in text


async def test_removal_leaves_no_blank_space(page):
    await _load(page, "<!doctype html>" + _LD + _BUY_BOX
                + "<div style='padding:400px 0'><div class=related-products>RELATED</div></div><p>END</p>")

    await keep_only_product(page, "https://shop.example/x", PageReport())

    assert await page.evaluate("document.body.getBoundingClientRect().height") < 400


async def test_uncertain_page_is_left_whole_and_reported(page):
    await _load(page, "<header>SITEHEADER</header><h1>Notizia</h1><p>testo</p>")
    report = PageReport()

    await keep_only_product(page, "https://news.example/x", report)

    assert "SITEHEADER" in await page.inner_text("body")
    assert any("pagina intera" in w for w in report.warnings)


async def test_amazon_specific_sections_are_removed(page):
    await _load(page, """<div id=navbar>NAVBAR</div><span id=productTitle>TITLE</span>
      <div id=feature-bullets>BULLETS</div><div id=sims-consolidated-2_feature_div>SIMS</div>
      <div id=reviewsMedley>MEDLEY</div><div id=rhf>RHF</div><div id=navFooter>NAVFOOT</div>
      <div id=aplus>APLUS</div>""")

    await keep_only_product(page, "https://www.amazon.it/dp/B07SV5NQNB", PageReport())

    text = await page.inner_text("body")
    assert text.split() == ["TITLE", "BULLETS", "APLUS"]


@pytest.mark.parametrize("enabled", [True, False])
async def test_pdf_follows_the_option(site, tmp_path, enabled):
    site.routes["/p"] = _PAGE

    path, _ = await convert(site.url("/p"), tmp_path, product_only=enabled)

    text = pdf_text(path)
    assert "DESCRIPTION" in text and "SPECS" in text
    assert ("OPINIONTEXT" in text) is not enabled
    with fitz.open(path) as doc:
        assert doc.page_count == 1


async def test_related_items_with_structured_data_do_not_hide_the_main_product(page):
    item = "<li itemscope itemtype='http://schema.org/Product'>x <span class=price>1 €</span></li>"
    await _load(page, _BUY_BOX
                + "<img style='width:400px;height:400px' src='data:image/gif;base64,R0lGODlhAQABAAAAACw='>"
                + f"<section class='related products'><ul>{item * 3}</ul></section>"
                + "<div role=complementary>SIDEBAR</div>")

    assert await is_product_page(page, "https://shop.example/x") is True
    await keep_only_product(page, "https://shop.example/x", PageReport())
    assert "SIDEBAR" not in await page.inner_text("body")
