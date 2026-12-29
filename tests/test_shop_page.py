"""Defects seen on a manufacturer's product page: a late chat box and a closed FAQ."""
from proshowpdf.core.cookie_banner import remove_floating_widgets
from proshowpdf.core.expander import expand_hidden_content
from proshowpdf.core.images import collect_image_urls
from proshowpdf.core.product_filter import keep_only_product
from proshowpdf.core.report import PageReport


async def test_a_docked_widget_still_fading_in_is_removed(page):
    await page.set_content("""<div id=chat style="position:fixed;right:20px;top:1500px;
        width:400px;height:590px;opacity:0">CHAT</div><p>Testo</p>""")

    await remove_floating_widgets(page)

    assert await page.eval_on_selector("#chat", "e => getComputedStyle(e).display") == "none"


def _faq(answer_style_of_first: str) -> str:
    items = "".join(f"""<li class=item><div class=q>Domanda {n}</div>
        <div class="a {state}" style="{style}">Risposta {n}</div></li>"""
                    for n, style, state in ((1, answer_style_of_first, "active"),
                                            (2, "display:none", ""), (3, "display:none", "")))
    return f"<main><ul>{items}</ul></main>"


async def test_a_script_accordion_with_one_item_open_is_opened_entirely(page):
    await page.set_content(_faq(""))

    await expand_hidden_content(page, PageReport())

    for n in (1, 2, 3):
        assert await page.get_by_text(f"Risposta {n}").is_visible(), n


async def test_hidden_parts_that_no_item_shows_stay_hidden(page):
    """Hover overlays repeat the same shape but none of them is open."""
    await page.set_content(_faq("display:none"))

    await expand_hidden_content(page, PageReport())

    assert not await page.get_by_text("Risposta 2").is_visible()


async def test_both_buttons_of_the_okki_chat_are_removed(page):
    """One is invisible at sweep time and would show up in the print."""
    await page.set_content("""<button class=okki-chat-widget-bubble
        style="position:fixed;left:600px;top:2000px;visibility:hidden">X</button><p>Testo</p>""")

    await remove_floating_widgets(page)

    assert await page.eval_on_selector("button", "e => getComputedStyle(e).display") == "none"


_PIXEL = ("data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' width='10' height='10'>"
          "<rect width='10' height='10'/></svg>")


def _catalogue(name: str = "Encoder HD 100", extra: str = "") -> str:
    """A maker's product page: no price, no cart, nothing but plain divs."""
    return f"""<body style="margin:0;width:1200px">
    <script type="application/ld+json">{{"@context":"https://schema.org","@graph":[
      {{"@type":"Product","name":"{name}"}}]}}</script>
    <div id=headArea style="background:#000;height:70px">
      <a href="/index.html"><img id=logo alt="ACME logo" src="{_PIXEL}" width=130 height=18></a>
      <ul id=menu><li>Voce di menu</li></ul></div>
    <div id=bodyArea>
      <div id=banner style="height:300px">PRODUCTIONS</div>
      <div id=crumbs>You are here: Home</div>
      <div id=product><div style="width:300px"><p id=brand>Marca ACME</p></div>
        <img src="{_PIXEL}" width=350 height=300><h1>Encoder HD 100</h1><p>Scheda tecnica</p></div>
      <div id=tabs><h2>Specification</h2><p>Ingresso HDMI. {'Dettaglio. ' * 60}</p>{extra}</div>
      <div id=contact><div>Need More Info?</div><form><input placeholder="*Email">
        <textarea></textarea><button>Submit</button></form></div>
      <div id=reltitle><div><div>Related Products</div></div></div>
      <div id=relcards><a href="/a"><img src="{_PIXEL}" width=120 height=120>Altro modello</a></div>
    </div>
    <div id=footArea><a href=/1>Uno</a><a href=/2>Due</a><a href=/3>Tre</a><a href=/4>Quattro</a>
      <a href=/5>Cinque</a><p>Copyright © 2026 ACME. All Rights Reserved. <a href=/s>Sitemap</a></p></div>"""


async def _visible(page, *selectors):
    return [await page.locator(s).is_visible() for s in selectors]


async def test_a_catalogue_page_without_price_keeps_the_product_and_the_logo(page):
    await page.set_content(_catalogue())
    report = PageReport()

    await keep_only_product(page, "https://acme.example/encoder", report)

    assert report.warnings == []
    assert await _visible(page, "#logo", "#product", "#brand", "#tabs") == [True] * 4
    assert await _visible(page, "#menu", "#banner", "#crumbs", "#contact", "#reltitle",
                          "#relcards", "#footArea") == [False] * 7
    background = await page.eval_on_selector("#headArea", "e => getComputedStyle(e).backgroundColor")
    assert background == "rgb(0, 0, 0)", "a white logo needs its own bar"
    bar = await page.locator("#headArea").bounding_box()
    product = await page.locator("#product").bounding_box()
    assert product["y"] - (bar["y"] + bar["height"]) >= 20, "the title must not touch the bar"


async def test_structured_data_about_something_else_is_not_enough(page):
    await page.set_content(_catalogue(name="Un altro articolo"))
    report = PageReport()

    await keep_only_product(page, "https://acme.example/encoder", report)

    assert report.warnings
    assert await _visible(page, "#menu", "#footArea") == [True, True]


async def test_a_form_inside_the_description_does_not_take_the_description_away(page):
    await page.set_content(_catalogue(
        extra="<form id=ask><input type=email><textarea></textarea></form>"))

    await keep_only_product(page, "https://acme.example/encoder", PageReport())

    assert await _visible(page, "#tabs h2", "#tabs p") == [True, True]


# "history" means browsing history, not a viewer that records its pictures.
_GALLERY = f"""<body style="margin:0;width:1200px"><img src="{_PIXEL}" width=1200 height=400>
    <main><div id=gallery class=gallery>
      <img class=history-point-image src="https://cdn.example/a.jpg" width=400 height=400>
      <img class=history-point-image src="https://cdn.example/b.jpg" width=400 height=400></div>
    <h1>Encoder HD 100</h1><p>9 EUR</p><button>Buy now</button></main>"""


async def test_pictures_of_a_viewer_with_history_in_its_class_stay(page):
    await page.set_content(_GALLERY)

    await keep_only_product(page, "https://acme.example/encoder", PageReport())

    assert await page.locator("#gallery img").first.is_visible()
    assert await page.locator("#gallery img").last.is_visible()


async def test_pictures_of_a_viewer_with_history_in_its_class_are_attached(page):
    await page.set_content(_GALLERY)

    urls, _ = await collect_image_urls(page, "https://acme.example/encoder", PageReport())

    assert urls == ["https://cdn.example/a.jpg", "https://cdn.example/b.jpg"]


async def test_share_buttons_are_not_part_of_the_product(page):
    await page.set_content(_catalogue(
        extra="<div id=share><span class=st-custom-button>f</span></div>"))

    await keep_only_product(page, "https://acme.example/encoder", PageReport())

    assert not await page.locator(".st-custom-button").is_visible()
