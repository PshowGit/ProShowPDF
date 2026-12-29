"""Requirement 1: the PDF keeps what the browser shows."""
import time

import fitz
import pytest

from proshowpdf.core.errors import BlockedError
from tests.conftest import pdf_size, pdf_text
from tests.helpers import convert

_BODY = '<body style="margin:0;font:20px sans-serif">'


async def test_lazy_blocks_below_the_fold_are_all_loaded(site, tmp_path):
    site.routes["/p"] = _BODY + """<div id=fill></div><script>
      for (let i = 0; i < 12; i++) {
        const d = document.createElement('div');
        d.style.cssText = 'height:900px';
        d.textContent = 'BLOCK' + i + ' pending';
        document.getElementById('fill').appendChild(d);
        new IntersectionObserver((e, o) => {
          if (e[0].isIntersecting) { d.textContent = 'BLOCK' + i + ' ready'; o.disconnect(); }
        }).observe(d);
      }</script>"""

    path, _ = await convert(site.url("/p"), tmp_path)

    text = pdf_text(path)
    assert text.count("ready") == 12
    assert "pending" not in text


async def test_content_after_a_large_blank_gap_is_not_cut(site, tmp_path):
    site.routes["/p"] = _BODY + "<div>TOP</div><div style='height:1500px'></div><div>AFTERGAP</div>"

    path, _ = await convert(site.url("/p"), tmp_path)

    assert "AFTERGAP" in pdf_text(path)


async def test_vh_sections_keep_their_screen_height(site, tmp_path):
    site.routes["/p"] = _BODY + """<style>.hero{height:50vh;background:#f00}</style>
      <div class=hero></div><div style="height:1500px"></div><div>ENDMARK</div>"""

    path, _ = await convert(site.url("/p"), tmp_path)

    assert "ENDMARK" in pdf_text(path)
    with fitz.open(path) as doc:
        red = [d["rect"] for d in doc[0].get_drawings() if d.get("fill") == (1.0, 0.0, 0.0)]
    # 50vh of the 1024px screen viewport is 512px = 384pt.
    assert red and red[0].height == pytest.approx(384, abs=2)


async def test_vh_in_cross_origin_stylesheet_is_also_frozen(site, tmp_path):
    other = site.base.replace("127.0.0.1", "localhost")
    site.routes["/s.css"] = (200, {"Content-Type": "text/css"}, ".hero{height:50vh;background:#f00}")
    site.routes["/p"] = (
        f"<link rel=stylesheet href='{other}/s.css'>" + _BODY
        + "<div class=hero></div><div style='height:1500px'></div><div>ENDMARK</div>"
    )

    path, _ = await convert(site.url("/p"), tmp_path)

    with fitz.open(path) as doc:
        red = [d["rect"] for d in doc[0].get_drawings() if d.get("fill") == (1.0, 0.0, 0.0)]
    assert red and red[0].height == pytest.approx(384, abs=2)


async def test_very_tall_page_is_scaled_as_a_vector_without_reflow(site, tmp_path):
    rows = "".join(
        f"<div style='height:1000px;width:1280px;box-sizing:border-box;border-bottom:4px solid #000'>ROW{i:02d}"
        f"<span style='float:right'>END{i:02d}</span></div>"
        for i in range(30)
    )
    site.routes["/p"] = _BODY + rows

    path, report = await convert(site.url("/p"), tmp_path)

    pages, width, height = pdf_size(path)
    text = pdf_text(path)
    assert pages == 1
    assert height <= 14400
    # Same proportions as the 1280px-wide screen layout: nothing re-flowed.
    assert height / width == pytest.approx(30000 / 1280, rel=0.02)
    assert all(f"ROW{i:02d}" in text and f"END{i:02d}" in text for i in range(30))
    assert any("ridotta" in w for w in report.warnings)


@pytest.mark.parametrize("remove", [True, False])
async def test_bottom_widget_option_and_trim(site, tmp_path, remove):
    site.routes["/p"] = _BODY + """<div style="height:2000px;border-bottom:4px solid #000">content</div>
      <div style="position:fixed;bottom:0;right:0;width:200px;height:60px">CHATBUBBLE</div>"""

    path, _ = await convert(site.url("/p"), tmp_path, remove_widgets=remove)

    assert ("CHATBUBBLE" in pdf_text(path)) is not remove
    with fitz.open(path) as doc:
        assert doc[0].rect.height == pytest.approx(1500, abs=40)
        if not remove:
            # Where it sits on screen (bottom of the first viewport), not at the page end.
            assert doc[0].search_for("CHATBUBBLE")[0].y0 < 800


async def test_widget_option_is_independent_from_cookie_handling(site, tmp_path):
    site.routes["/p"] = _BODY + """<div>content</div>
      <div style="position:fixed;bottom:0;right:0;width:200px;height:60px">CHATBUBBLE</div>"""

    path, _ = await convert(site.url("/p"), tmp_path, handle_cookie_banners=False)

    assert "CHATBUBBLE" not in pdf_text(path)


async def test_links_stay_clickable(site, tmp_path):
    site.routes["/p"] = _BODY + "<a href='https://example.invalid/x'>a link</a><div style='height:3000px'></div>"

    path, _ = await convert(site.url("/p"), tmp_path)

    with fitz.open(path) as doc:
        assert [link["uri"] for link in doc[0].get_links()] == ["https://example.invalid/x"]


async def test_browser_is_not_disguised_and_follows_the_user_environment(site, tmp_path):
    site.routes["/p"] = """<body><script>document.body.textContent = [navigator.webdriver,
      navigator.language, matchMedia('(prefers-color-scheme: dark)').matches].join(' ')</script>"""

    path, _ = await convert(site.url("/p"), tmp_path, locale="de-DE", color_scheme="dark")

    assert "true de-DE true" in pdf_text(path)
    user_agent = site.hits[0][2]["User-Agent"]
    assert "HeadlessChrome" in user_agent


async def test_challenge_that_never_clears_is_an_error_not_a_pdf(site, tmp_path):
    site.routes["/p"] = "<title>Just a moment...</title><body>Checking your browser"

    with pytest.raises(BlockedError):
        await convert(site.url("/p"), tmp_path, timeout_ms=3_000)

    assert not list(tmp_path.glob("*.pdf"))


@pytest.mark.parametrize("status", [403, 429, 503])
async def test_blocking_http_status_is_an_error(site, tmp_path, status):
    site.routes["/p"] = (status, {}, "<body>Access denied")

    with pytest.raises(BlockedError):
        await convert(site.url("/p"), tmp_path)


async def test_http_404_is_converted_with_a_warning(site, tmp_path):
    path, report = await convert(site.url("/missing"), tmp_path)

    assert "not found" in pdf_text(path)
    assert any("404" in w for w in report.warnings)


async def test_content_appended_by_a_slow_request_while_scrolling_is_loaded(site, tmp_path):
    def slow(request):
        time.sleep(0.8)
        return "MORE"

    site.routes["/more"] = slow
    site.routes["/p"] = _BODY + """<div style="height:3000px"></div><div id=end>end</div><script>
      let done = false;
      new IntersectionObserver(async e => {
        if (!e[0].isIntersecting || done) return; done = true;
        const text = await (await fetch('/more')).text();
        const d = document.createElement('div'); d.style.height = '900px'; d.textContent = text;
        document.body.appendChild(d);
      }).observe(document.getElementById('end'));</script>"""

    path, _ = await convert(site.url("/p"), tmp_path)

    assert "MORE" in pdf_text(path)


async def test_thousands_of_links_are_kept_without_stalling(site, tmp_path):
    links = "".join(f"<a href='https://example.invalid/({i})'>l{i}</a> " for i in range(5000))
    site.routes["/p"] = _BODY + "<a href='#end'>jump</a><br>" + links + (
        "<div style='height:20000px'></div><div id=end>END</div>")

    started = time.time()
    path, _ = await convert(site.url("/p"), tmp_path)

    assert time.time() - started < 45
    with fitz.open(path) as doc:
        first = doc[0]
        found, link = [], first.first_link
        while link:
            found.append(link)
            link = link.next
        external = [x.uri for x in found if x.is_external]
        assert len(external) == 5000 and external[7] == "https://example.invalid/(7)"
        [internal] = [x for x in found if not x.is_external]
        _page, _x, y = doc.resolve_link(internal.uri)
        assert y == pytest.approx(doc[0].search_for("END")[0].y0, abs=30)
