"""Empty side panels, widgets above an Amazon product, and the full image viewer."""
import base64
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import fitz
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QSettings, Qt
from PySide6.QtGui import QColor, QImage, QPainter

from proshowpdf.core import images
from proshowpdf.core.page_layout import hide_empty_layers
from proshowpdf.core.product_filter import keep_only_product
from proshowpdf.core.report import PageReport
from proshowpdf.core.sites import amazon
from tests.conftest import pdf_size, pdf_text
from tests.helpers import convert
from tests.test_images import _image

_HOST = "https://m.media-amazon.com/images/I"
_URL = "https://www.amazon.it/dp/B0H8SLF5NK"


async def _shown(page, selector):
    return await page.locator(selector).is_visible()


async def test_an_empty_shadowed_panel_is_hidden(page):
    await page.set_content("""<style>div{width:400px;height:600px;background:#f9fbfb}</style>
        <div id=sheet style="position:absolute;top:0;right:0;box-shadow:0 0 9px #000"></div>
        <div id=fixed style="position:fixed;top:0;left:0"><span style="display:none">x</span></div>
        <div id=art style="position:absolute;top:700px"></div>
        <div id=full style="position:fixed;top:0;left:500px">Testo</div>""")
    await hide_empty_layers(page)
    assert [await _shown(page, s) for s in ("#sheet", "#fixed", "#art", "#full")] == [
        False, False, True, True]


async def test_nothing_above_the_amazon_product_is_kept(page):
    await page.set_content("""<div id=dp><div id=ad>BANNER</div>
        <div id=dp-container><div id=alt>Prendi in considerazione</div>
        <div id=ppd><span id=productTitle>Televisore</span></div>
        <div id=specs>SPECIFICHE</div></div></div>""")
    await keep_only_product(page, _URL, PageReport())
    assert [await _shown(page, s) for s in ("#ad", "#alt", "#ppd", "#specs")] == [
        False, False, True, True]


async def test_the_amazon_viewer_gives_the_pictures_behind_the_thumbnails(page):
    await page.set_content(f"""<div id=imgTagWrapperId><img id=landingImage width=300 height=300></div>
        <script>document.querySelector('#landingImage').onclick = () => setTimeout(() => {{
          document.body.insertAdjacentHTML('beforeend', `<div id=ivThumbs>
            <div class=ivThumb><div class=ivThumbImage style="background:url({_HOST}/a._SS40_.jpg)"></div></div>
            <div class=ivThumb><div class=ivThumbImage style="background:url({_HOST}/z._SS40_.jpg)"></div></div>
            <div class="ivThumb ivVideoThumb"><div class=ivThumbImage style="background:url({_HOST}/v.jpg)"></div></div>
          </div>`); }}, 200);</script>""")
    assert await amazon.viewer_images(page) == [f"{_HOST}/a.jpg", f"{_HOST}/z.jpg"]


async def test_pictures_found_in_the_viewer_are_attached(site, tmp_path, monkeypatch):
    for name, color in (("a", "red"), ("b", "blue")):
        site.routes[f"/{name}.png"] = (200, {"Content-Type": "image/png"}, _image(600, 600, color))
    monkeypatch.setattr(amazon, "is_amazon", lambda url: True)
    monkeypatch.setattr(amazon, "is_product_url", lambda url: True)

    async def viewer(page):
        return [site.url("/a.png"), site.url("/b.png")]

    monkeypatch.setattr(amazon, "viewer_images", viewer)
    site.routes["/p"] = """<div id=ppd><span id=productTitle>TV</span>
        <div id=altImages><ul><li class=imageThumbnail><img src="/a.png" width=40></li></ul></div></div>"""
    path, report = await convert(site.url("/p"), tmp_path, attach_images=True)
    assert (report.images_gallery, report.images_attached, pdf_size(path)[0]) == (2, 2, 3)


def test_there_is_no_visible_window_option_even_if_one_was_saved(tmp_path):
    from proshowpdf.persistence.settings_store import SettingsStore
    from proshowpdf.ui.widgets.options_panel import TOGGLES

    assert "visible_browser" not in [name for name, _, _ in TOGGLES]
    saved = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    saved.setValue("visible_browser", True)
    store = SettingsStore(saved)
    assert not hasattr(store.load_settings(str(tmp_path)), "visible_browser")


async def test_the_amazon_video_section_is_removed_and_kept_elsewhere(page, site):
    html = """<div id=ppd><span id=productTitle>Televisore</span></div>
        <div id=a><h2>Video dei prodotti</h2><div>RECENSIONE VIDEO</div></div>
        <div id=b><h2>Specifiche del prodotto</h2><p>QLED</p></div>"""
    await page.set_content(html)
    await keep_only_product(page, _URL, PageReport())
    assert [await _shown(page, s) for s in ("#a", "#b")] == [False, True]

    site.routes["/shop"] = f"""<meta property="og:type" content="product">
        <h1>Televisore</h1><p>Prezzo 383,68 €</p>{html}"""
    await page.goto(site.url("/shop"))
    await keep_only_product(page, site.url("/shop"), PageReport())
    assert await _shown(page, "#a")


async def test_the_viewer_large_picture_wins_over_its_thumbnail(page):
    await page.set_content(f"""<div id=imgTagWrapperId><img id=landingImage></div>
        <div id=ivLargeImage><img src="{_HOST}/hi-a._AC_SL1500_.jpg"></div>
        <div id=ivThumbs>
          <div class=ivThumb><div class=ivThumbImage style="background:url({_HOST}/lo-a._SS40_.jpg)"></div></div>
          <div class=ivThumb onclick="setTimeout(() => document.querySelector('#ivLargeImage img').src =
               '{_HOST}/hi-b._AC_SL1500_.jpg', 300)">
            <div class=ivThumbImage style="background:url({_HOST}/lo-b._SS40_.jpg)"></div></div></div>""")
    assert await amazon.viewer_images(page) == [f"{_HOST}/hi-a.jpg", f"{_HOST}/hi-b.jpg"]


async def test_hi_res_addresses_are_read_even_if_the_list_is_not_json(page):
    await page.set_content(f"""<script type="text/x-test">
        var d = {{'colorImages': {{ 'initial': [{{"hiRes":"{_HOST}/a.jpg", broken,}},
                                              {{"hiRes":"{_HOST}/b.jpg"}}]}}}};</script>""")
    assert await amazon.gallery_images(page) == [f"{_HOST}/a.jpg", f"{_HOST}/b.jpg"]


async def test_related_carousels_and_players_go_but_product_content_stays(page):
    await page.set_content("""<div id=dp><div id=dp-container>
        <div id=ppd><span id=productTitle>Torcia</span></div>
        <div id=aplus_feature_div><div class=a-carousel-container><span class=a-price>1 €</span>MARCHIO</div></div>
        <div id=box><h2>Contenuto della scatola</h2><p>Cavo USB-C e manuale utente</p></div>
        <div id=player><div><div class=video-js><video></video></div><p>SmallRig Direct</p></div></div>
        <div id=others><div class=a-carousel-container><ol><li>Gabbia <span class=a-price>121 €</span>
          Caratteristiche di sostenibilità</li></ol></div></div></div></div>""")
    await keep_only_product(page, _URL, PageReport())
    shown = [await _shown(page, s) for s in ("#aplus_feature_div", "#box", "#player", "#others")]
    assert shown == [True, True, False, False]


async def test_each_product_video_gets_a_preview_with_its_link(site, tmp_path, monkeypatch):
    site.routes["/v.png"] = (200, {"Content-Type": "image/png"}, _image(640, 360, "green"))
    monkeypatch.setattr(amazon, "is_amazon", lambda url: True)
    monkeypatch.setattr(amazon, "is_product_url", lambda url: True)
    site.routes["/p"] = f"""<div id=ppd><span id=productTitle>TV</span></div>
        <script type="text/x-test">var x = {{"videos":[
          {{"url":"https://cdn.example/clip.mp4","slateUrl":"{site.url('/v.png')}","title":"Prova luce"}},
          {{"url":"https://cdn.example/live.m3u8","slateUrl":"{site.url('/v.png')}","title":"Unboxing"}}]}};</script>"""
    path, _ = await convert(site.url("/p"), tmp_path)
    with fitz.open(path) as doc:
        pages = [(p.get_text(), [l["uri"] for l in p.get_links()]) for p in doc][1:]
    assert len(pages) == 2
    assert "Prova luce" in pages[0][0] and pages[0][1] == ["https://cdn.example/clip.mp4"]
    # Browsers do not all play streaming playlists: link the product page instead.
    assert pages[1][1] == [site.url("/p")]


async def test_the_same_picture_in_two_sizes_is_one_even_with_fine_detail(page):
    big = QImage(2560, 2560, QImage.Format.Format_RGB32)
    big.fill(QColor("white"))
    painter = QPainter(big)
    # Thin lines: a thumbnail that samples single pixels hits or misses them.
    for x in range(0, 2560, 5):
        painter.fillRect(x, 0, 2, 2560, QColor("black"))
    painter.fillRect(0, 0, 900, 900, QColor("red"))
    painter.end()
    small = big.scaled(500, 500, Qt.AspectRatioMode.IgnoreAspectRatio,
                       Qt.TransformationMode.SmoothTransformation)
    found = []
    for picture in (big, small):
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        picture.save(buffer, "PNG")
        info = await page.evaluate(
            images._DECODE_JS, [base64.b64encode(bytes(data)).decode("ascii"), "image/png"])
        found.append(images.ContentImage(b"", info["width"], info["height"], info["thumb"]))
    assert images.same_picture(*found)


async def test_carousel_dots_do_not_become_headings(site, tmp_path):
    site.routes["/p"] = """<body><ul role=tablist>
        <li role=tab aria-controls=a aria-label="slide-1"></li>
        <li role=tab aria-controls=b><span style="position:absolute;left:-999px">slide-2</span></li></ul>
        <div id=a>PRIMA</div><div id=b style="display:none">SECONDA</div></body>"""
    path, _ = await convert(site.url("/p"), tmp_path, expand_hidden=True)
    text = pdf_text(path)
    assert "SECONDA" in text and "slide" not in text
