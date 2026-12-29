"""On product pages only the main product's gallery is attached, and no popup is printed."""
from tests.conftest import pdf_text
from tests.helpers import convert
from tests.test_images import _image

from proshowpdf.core.images import collect_image_urls


async def test_only_the_product_gallery_is_attached(site, tmp_path):
    for i, color in enumerate(["red", "green", "blue", "yellow"]):
        site.routes[f"/i{i}.png"] = (200, {"Content-Type": "image/png"}, _image(600, 600, color))
    site.routes["/p"] = """<body><main><h1>Telecamera</h1><p>Prezzo 59,99 €</p>
        <div class="product-gallery"><img src="/i0.png" width=400 height=400>
            <a href="/i1.png"><img src="/i1.png" width=60 height=60></a></div>
        <button>Aggiungi al carrello</button>
        <h2>Descrizione prodotto</h2><img src="/i2.png" width=600>
        <div class="brand-carousel"><img src="/i3.png" width=300></div></main></body>"""
    _, report = await convert(site.url("/p"), tmp_path, attach_images=True)
    assert (report.images_gallery, report.images_attached) == (2, 2)


async def test_amazon_gallery_is_the_variant_image_list(page):
    host = "https://m.media-amazon.com/images/I"
    await page.set_content(f"""<span id=productTitle>Telecamera</span>
        <div id=altImages><ul><li class="imageThumbnail"><img src="{host}/a._AC_US40_.jpg"></li></ul></div>
        <div class=aplus><img src="{host}/brand.jpg"></div>
        <script type="text/x-test">
          var data = {{'colorImages': {{ 'initial': [
            {{"hiRes":"{host}/a._AC_SL1500_.jpg","large":"{host}/a._AC_.jpg","main":{{"{host}/x.jpg":[1,1]}}}},
            {{"hiRes":null,"large":"{host}/b._AC_.jpg"}}]}}, 'other': []}};
        </script>""")
    urls, count = await collect_image_urls(page, "https://www.amazon.it/dp/B07SV5NQNB")
    assert (urls, count) == ([f"{host}/a.jpg", f"{host}/b.jpg"], 2)


async def test_amazon_gallery_falls_back_to_the_thumbnails(page):
    host = "https://m.media-amazon.com/images/I"
    await page.set_content(f"""<span id=productTitle>T</span><div id=altImages><ul>
        <li class="imageThumbnail"><img src="{host}/a._AC_US40_.jpg"></li>
        <li class="videoThumbnail"><img src="{host}/video._AC_US40_.jpg"></li></ul></div>
        <img src="{host}/other.jpg">""")
    urls, count = await collect_image_urls(page, "https://www.amazon.it/dp/B07SV5NQNB")
    assert (urls, count) == ([f"{host}/a.jpg"], 1)


async def test_a_popup_opened_while_expanding_is_not_printed(site, tmp_path):
    site.routes["/p"] = """<body><p>Pagina</p>
        <button aria-expanded="false" onclick="
          const d = document.createElement('div');
          d.style = 'position:absolute;top:0;left:0;width:600px;height:500px;background:#fff';
          d.textContent = 'FOTO DEI CLIENTI'; document.body.append(d);">Altro</button></body>"""
    path, _ = await convert(site.url("/p"), tmp_path, expand_hidden=True)
    assert "FOTO DEI CLIENTI" not in pdf_text(path)


async def test_more_unrelated_headings_are_removed(site, tmp_path):
    site.routes["/p"] = """<meta property="og:type" content="product"><body><main><h1>Telecamera</h1><p>Prezzo 59,99 €</p>
        <button>Aggiungi al carrello</button>
        <div><h2>I clienti hanno acquistato anche</h2><p>SCHEDA SD</p></div>
        <div><h2>Marchi simili su Amazon</h2><p>BLURAMS</p></div>
        <div><h2>Specifiche</h2><p>CMOS</p></div></main></body>"""
    path, _ = await convert(site.url("/p"), tmp_path, product_only=True)
    text = pdf_text(path)
    assert "CMOS" in text and "SCHEDA SD" not in text and "BLURAMS" not in text
