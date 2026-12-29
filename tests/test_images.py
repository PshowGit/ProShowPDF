"""Requirement 5: product images and galleries appended to the PDF."""
import os
import struct

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import fitz
import pytest
from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QColor, QImage

from proshowpdf.core.sites import amazon
from tests.conftest import pdf_text
from tests.helpers import convert


def _image(width: int, height: int, color: str, fmt: str = "PNG") -> bytes:
    img = QImage(width, height, QImage.Format.Format_RGB32)
    img.fill(QColor(color))
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert img.save(buffer, fmt)
    return bytes(data)


def _two_frame_gif(size: int) -> bytes:
    """Frame 1 red, frame 2 blue (literal-only LZW)."""
    def frame(index: int) -> bytes:
        codes = []
        for _ in range(size * size // 2):
            codes += [4, index, index]
        codes.append(5)
        bits = count = 0
        out = bytearray()
        for code in codes:
            bits |= code << count
            count += 3
            while count >= 8:
                out.append(bits & 255)
                bits >>= 8
                count -= 8
        if count:
            out.append(bits)
        blocks = b"".join(
            bytes([len(out[i:i + 255])]) + out[i:i + 255] for i in range(0, len(out), 255))
        return b"\x2c" + struct.pack("<HHHH", 0, 0, size, size) + b"\0\x02" + blocks + b"\0"

    header = b"GIF89a" + struct.pack("<HH", size, size) + b"\x81\0\0"
    palette = b"\xff\0\0" + b"\0\0\xff" + b"\0\0\0" * 2
    delay = b"\x21\xf9\x04\x00\x32\x00\x00\x00"
    return header + palette + delay + frame(0) + delay + frame(1) + b"\x3b"


def _serve_image(site, path: str, data: bytes, mime: str = "image/png") -> None:
    site.routes[path] = (200, {"Content-Type": mime}, data)


def _appended(path: str) -> list[tuple[int, int, tuple]]:
    """(width px, height px, centre colour) of each image page after the first."""
    found = []
    with fitz.open(path) as doc:
        for page in list(doc)[1:]:
            pix = page.get_pixmap()
            colour = pix.pixel(pix.width // 2, pix.height // 2)
            found.append((round(page.rect.width / 0.75), round(page.rect.height / 0.75), colour))
    return found


def _near(colour: tuple, expected: tuple) -> bool:
    return all(abs(a - b) <= 8 for a, b in zip(colour, expected))


async def test_images_of_the_main_content_are_appended_in_page_order(site, tmp_path):
    colours = {"plain": "#aa0000", "srcset": "#00aa00", "picture": "#0000aa", "css": "#aaaa00",
               "zoom": "#00aaaa", "lazy": "#aa00aa", "linked": "#555555", "poster": "#ff8800"}
    for name, colour in colours.items():
        _serve_image(site, f"/{name}.png", _image(600, 400, colour))
    _serve_image(site, "/small.png", _image(300, 200, "#00aa00"))
    _serve_image(site, "/thumb.png", _image(60, 40, "#00aaaa"))
    _serve_image(site, "/plain-800.png", _image(900, 600, "#aa0000"))
    _serve_image(site, "/icon.png", _image(64, 64, "#123456"))
    _serve_image(site, "/pixel.png", _image(1, 1, "#000000"))
    _serve_image(site, "/banner.png", _image(1600, 210, "#222222"))
    for name, colour in (("logo", "#101010"), ("related", "#202020"), ("review", "#303030"),
                         ("heading", "#404040")):
        _serve_image(site, f"/{name}.png", _image(600, 400, colour))
    site.routes["/p"] = """<body><header><img src=/logo.png></header><main>
      <img src=/plain.png>
      <img src=/small.png srcset="/small.png 300w, /srcset.png 600w" style="width:300px">
      <picture><source srcset="/small.png 1x, /picture.png 2x"><img src=/small.png></picture>
      <div style="width:300px;height:200px;background-image:url(/css.png)"></div>
      <img src=/thumb.png data-zoom=/zoom.png>
      <img loading=lazy data-src=/lazy.png src="data:image/gif;base64,R0lGODlhAQABAAAAACw=">
      <a href=/linked.png><img src=/thumb.png></a>
      <video poster=/poster.png></video>
      <img src=/plain-800.png>
      <img src=/icon.png><img src=/pixel.png><img src=/banner.png>
      <div class=related-products><img src=/related.png></div>
      <div id=customerReviews><img src=/review.png></div>
      <section><h2>Potrebbe piacerti</h2><img src=/heading.png></section>
    </main></body>"""

    path, report = await convert(site.url("/p"), tmp_path, attach_images=True)

    pages = _appended(path)
    expected = [(900, 600, (170, 0, 0)), (600, 400, (0, 170, 0)), (600, 400, (0, 0, 170)),
                (600, 400, (170, 170, 0)), (600, 400, (0, 170, 170)), (600, 400, (170, 0, 170)),
                (600, 400, (85, 85, 85)), (600, 400, (255, 136, 0))]
    assert [(w, h) for w, h, _ in pages] == [(w, h) for w, h, _ in expected]
    assert all(_near(got[2], want[2]) for got, want in zip(pages, expected))
    assert report.images_attached == 8 and report.images_failed == 0


@pytest.mark.parametrize("enabled", [True, False])
async def test_images_are_attached_only_when_asked(site, tmp_path, enabled):
    _serve_image(site, "/a.png", _image(500, 500, "#aa0000"))
    site.routes["/p"] = "<body><p>TEXT</p><img src=/a.png>"

    path, report = await convert(site.url("/p"), tmp_path, attach_images=enabled)

    with fitz.open(path) as doc:
        assert doc.page_count == (2 if enabled else 1)
    assert report.images_attached == int(enabled)
    assert "TEXT" in pdf_text(path)


async def test_every_supported_format_is_attached(site, tmp_path):
    _serve_image(site, "/a.jpg", _image(400, 300, "#aa0000", "JPEG"), "image/jpeg")
    _serve_image(site, "/b.webp", _image(400, 301, "#00aa00", "WEBP"), "image/webp")
    _serve_image(site, "/c.gif", _two_frame_gif(302), "image/gif")
    _serve_image(site, "/d.svg", b"<svg xmlns='http://www.w3.org/2000/svg' width='403' height='303'>"
                 b"<rect width='403' height='303' fill='#00aaaa'/></svg>", "image/svg+xml")
    site.routes["/p"] = "<body><img src=/a.jpg><img src=/b.webp><img src=/c.gif><img src=/d.svg>"

    path, _ = await convert(site.url("/p"), tmp_path, attach_images=True)

    pages = _appended(path)
    assert [(w, h) for w, h, _ in pages] == [(400, 300), (400, 301), (302, 302), (403, 303)]
    assert _near(pages[2][2], (255, 0, 0))  # first GIF frame
    assert _near(pages[3][2], (0, 170, 170))


async def test_a_missing_image_is_counted_and_the_conversion_goes_on(site, tmp_path):
    _serve_image(site, "/a.png", _image(500, 500, "#aa0000"))
    site.routes["/p"] = "<body><img src=/a.png><img src=/gone.png width=500 height=500>"

    path, report = await convert(site.url("/p"), tmp_path, attach_images=True)

    assert (report.images_attached, report.images_failed) == (1, 1)
    assert any("non scaricate: 1" in w for w in report.warnings)


async def test_images_are_downloaded_with_the_page_session(site, tmp_path):
    png = _image(500, 500, "#aa0000")

    def private_image(request):
        if "auth=1" in request.headers.get("Cookie", ""):
            return 200, {"Content-Type": "image/png"}, png
        return 403, {}, "no"

    site.routes["/a.png"] = private_image
    site.routes["/p"] = (200, {"Set-Cookie": "auth=1"}, "<body><img src=/a.png>")

    _, report = await convert(site.url("/p"), tmp_path, attach_images=True)

    assert report.images_attached == 1


async def test_gallery_size_is_reported_next_to_the_attached_count(site, tmp_path):
    for index, colour in enumerate(["#aa0000", "#00aa00"]):
        _serve_image(site, f"/big{index}.png", _image(500, 500, colour))
        _serve_image(site, f"/t{index}.png", _image(40, 40, colour))
    site.routes["/p"] = """<body><div class=product-gallery>
      <img src=/t0.png data-zoom=/big0.png><img src=/t1.png data-zoom=/big1.png></div>"""

    _, report = await convert(site.url("/p"), tmp_path, attach_images=True)

    assert (report.images_gallery, report.images_attached) == (2, 2)


@pytest.mark.parametrize("given,full", [
    ("https://m.media-amazon.com/images/I/71abc+Def._AC_SX342_.jpg",
     "https://m.media-amazon.com/images/I/71abc+Def.jpg"),
    ("https://m.media-amazon.com/images/I/61x._SS40_BG85,85,85_BR-120_PKdp-play-icon-overlay__.jpg",
     "https://m.media-amazon.com/images/I/61x.jpg"),
    ("https://m.media-amazon.com/images/S/aplus-media/a/b.__CR0,0,970,600_PT0_SX970_V1___.png",
     "https://m.media-amazon.com/images/S/aplus-media/a/b.png"),
    ("https://cdn.example/x._AC_SX342_.jpg", "https://cdn.example/x._AC_SX342_.jpg"),
])
def test_amazon_images_are_asked_at_full_size(given, full):
    assert amazon.full_size_image(given) == full


async def test_gallery_counts_pictures_not_their_thumbnails(site, tmp_path):
    _serve_image(site, "/big.png", _image(500, 500, "#aa0000"))
    _serve_image(site, "/t.png", _image(40, 40, "#aa0000"))
    site.routes["/p"] = """<body><div class=product-gallery>
      <img src=/big.png><img src=/t.png data-zoom=/big.png></div>"""

    _, report = await convert(site.url("/p"), tmp_path, attach_images=True)

    assert (report.images_gallery, report.images_attached) == (1, 1)


async def test_a_throttled_download_is_retried_once(site, tmp_path):
    png = _image(500, 500, "#aa0000")
    calls = []

    def throttled(request):
        calls.append(1)
        # The page's own <img> request comes first, then the two downloads.
        if len(calls) == 2:
            return 429, {"Retry-After": "1"}, "slow down"
        return 200, {"Content-Type": "image/png", "Cache-Control": "no-store"}, png

    site.routes["/a.png"] = throttled
    site.routes["/p"] = "<body><img src=/a.png>"

    _, report = await convert(site.url("/p"), tmp_path, attach_images=True)

    assert (report.images_attached, report.images_failed) == (1, 0)
