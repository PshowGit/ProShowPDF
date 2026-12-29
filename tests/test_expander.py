"""Requirement 2: tabs, accordions, truncated text and scroll boxes are all visible."""
import pytest

from proshowpdf.core.expander import expand_hidden_content
from proshowpdf.core.report import PageReport
from tests.conftest import pdf_text
from tests.helpers import convert


async def _expand(page, site, html, **kwargs):
    site.routes["/p"] = "<!doctype html><body>" + html
    await page.goto(site.url("/p"))
    report = PageReport()
    stayed = await expand_hidden_content(page, report, **kwargs)
    return report, stayed


async def _visible_text(page):
    return await page.inner_text("body")


async def test_details_open_but_not_inside_navigation(page, site):
    await _expand(page, site, """
      <details><summary>S</summary><p>INSIDE</p></details>
      <nav><details><summary>Menu</summary><p>MENUITEM</p></details></nav>""")

    text = await _visible_text(page)
    assert "INSIDE" in text and "MENUITEM" not in text


async def test_tabs_with_content_show_every_panel_with_its_title(page, site):
    report, _ = await _expand(page, site, """
      <div role=tablist>
        <button role=tab aria-controls=a aria-selected=true>Descrizione</button>
        <button role=tab aria-controls=b>Specifiche</button></div>
      <div role=tabpanel id=a>TEXT-A</div>
      <div role=tabpanel id=b hidden>TEXT-B</div>""")

    text = await _visible_text(page)
    assert text.split() == ["Descrizione", "TEXT-A", "Specifiche", "TEXT-B"]
    assert report.warnings == []


async def test_tabs_that_load_on_click_into_one_panel_are_all_collected(page, site):
    await _expand(page, site, """
      <div role=tablist>
        <button role=tab aria-controls=p>Uno</button>
        <button role=tab aria-controls=p>Due</button>
        <button role=tab aria-controls=p>Tre</button></div>
      <div role=tabpanel id=p>CONTENT-Uno</div>
      <script>for (const t of document.querySelectorAll('[role=tab]')) t.onclick = () => {
        const p = document.getElementById('p'); p.textContent = '';
        setTimeout(() => p.textContent = 'CONTENT-' + t.textContent, 100); };</script>""")

    text = await _visible_text(page)
    assert text.split() == ["Uno", "CONTENT-Uno", "Due", "CONTENT-Due", "Tre", "CONTENT-Tre"]


async def test_single_open_accordion_ends_with_every_section_open(page, site):
    await _expand(page, site, """
      <button aria-expanded=false aria-controls=a>A</button><div id=a style="display:none">ALPHA</div>
      <button aria-expanded=false aria-controls=b>B</button><div id=b style="display:none"></div>
      <button aria-expanded=false aria-controls=c>C</button><div id=c style="display:none"></div>
      <script>
        const data = {b: 'BETA', c: 'GAMMA'};
        for (const btn of document.querySelectorAll('button')) btn.onclick = () => {
          for (const other of ['a','b','c']) document.getElementById(other).style.display = 'none';
          const t = document.getElementById(btn.getAttribute('aria-controls'));
          if (data[t.id]) t.textContent = data[t.id];
          t.style.display = 'block';
        };</script>""")

    text = await _visible_text(page)
    assert all(word in text for word in ("ALPHA", "BETA", "GAMMA"))


async def test_truncated_text_and_inner_scroll_boxes_are_unrolled(page, site):
    lines = "<br>".join(f"line{i}" for i in range(30))
    await _expand(page, site, f"""
      <div><div id=cut style="max-height:40px;overflow:hidden">{lines}</div>
        <a href="#">Leggi di più</a></div>
      <div id=box style="height:60px;overflow:auto">{lines}</div>
      <p id=clamp style="display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden">{lines}</p>""")

    for element in ("cut", "box", "clamp"):
        clipped = await page.evaluate(
            "id => { const e = document.getElementById(id); return e.scrollHeight - e.clientHeight; }",
            element)
        assert clipped <= 1, element
    assert "Leggi di più" not in await _visible_text(page)


async def test_read_more_that_loads_text_is_clicked(page, site):
    await _expand(page, site, """
      <div><p id=t>short</p><button type=button onclick="t.textContent='FULLTEXT'">Mostra tutto</button></div>""")

    assert "FULLTEXT" in await _visible_text(page)


async def test_nested_sections_are_expanded_until_nothing_new_appears(page, site):
    await _expand(page, site, """
      <button type=button aria-expanded=false aria-controls=o>Apri</button><div id=o hidden></div>
      <script>document.querySelector('button').onclick = () => {
        o.hidden = false;
        o.innerHTML = '<div><p id=i>x</p><button type=button onclick="i.textContent=\\'DEEP\\'">Leggi tutto</button></div>';
      };</script>""")

    assert "DEEP" in await _visible_text(page)


async def test_purchase_variant_form_and_menu_controls_are_never_clicked(page, site):
    await _expand(page, site, """
      <script>window.hit = [];</script>
      <button type=button aria-expanded=false onclick="hit.push('cart')">Aggiungi al carrello</button>
      <button type=button aria-expanded=false onclick="hit.push('buy')">Acquista ora</button>
      <button type=button aria-expanded=false onclick="hit.push('wish')">Aggiungi alla Lista desideri</button>
      <div id=addToCart_feature_div><button type=button aria-expanded=false onclick="hit.push('cartbox')">Vedi altro</button></div>
      <div class="twister-swatches"><button type=button aria-expanded=false onclick="hit.push('variant')">Vedi altro</button></div>
      <form action="/sent" method=post><button aria-expanded=false onclick="hit.push('form')">Mostra tutto</button></form>
      <a href="/other" aria-expanded=false onclick="hit.push('link')">Leggi di più</a>
      <nav><button type=button aria-expanded=false onclick="hit.push('nav')">Mostra tutto</button></nav>
      <button type=button aria-haspopup=true aria-expanded=false onclick="hit.push('popup')">Menu</button>
      <div class="search-filters"><button type=button aria-expanded=false onclick="hit.push('filter')">Vedi tutto</button></div>
      <button type=button aria-expanded=false onclick="hit.push('login')">Accedi</button>
      <div class="chat-widget"><button type=button aria-expanded=false onclick="hit.push('chat')">Mostra altro</button></div>""")

    assert await page.evaluate("window.hit") == []
    assert [h[1] for h in site.hits] .count("/sent") == 0


async def test_navigation_and_cart_requests_triggered_by_a_click_are_blocked(page, site):
    _, stayed = await _expand(page, site, """
      <p>KEEPME</p>
      <button type=button aria-expanded=false onclick="location.href='/elsewhere'">Vedi altro</button>
      <button type=button aria-expanded=false onclick="fetch('/cart/add', {method: 'POST'})">Mostra tutto</button>""")

    assert stayed
    assert page.url == site.url("/p")
    assert "KEEPME" in await _visible_text(page)
    assert not [h for h in site.hits if h[1] in ("/elsewhere", "/cart/add")]


async def test_history_navigation_without_a_request_is_reported(page, site):
    _, stayed = await _expand(page, site, """
      <button type=button aria-expanded=false
              onclick="history.pushState({}, '', '/other'); history.pushState({}, '', '/other2')">Vedi altro</button>""")

    assert not stayed


async def test_section_that_cannot_be_expanded_is_reported(page, site):
    report, _ = await _expand(page, site, """
      <button type=button aria-expanded=false aria-controls=e>Vuota</button><div id=e hidden></div>""")

    assert any("non espans" in w for w in report.warnings)


@pytest.mark.parametrize("enabled", [True, False])
async def test_pdf_contains_hidden_content_only_when_the_option_is_on(site, tmp_path, enabled):
    site.routes["/p"] = """<body><button aria-expanded=false aria-controls=a type=button>Info</button>
      <div id=a hidden><p>SECRETSPEC</p></div>"""

    path, _ = await convert(site.url("/p"), tmp_path, expand_hidden=enabled)

    assert ("SECRETSPEC" in pdf_text(path)) is enabled


async def test_bootstrap_style_tabs_are_not_mistaken_for_a_menu(page, site):
    await _expand(page, site, """
      <nav><ul class="nav nav-tabs" role=tablist>
        <li class=nav-item><button class=nav-link data-bs-toggle=tab data-bs-target="#a">Uno</button></li>
        <li class=nav-item><button class=nav-link data-bs-toggle=tab data-bs-target="#b">Due</button></li>
      </ul></nav>
      <div class=tab-content><div class=tab-pane id=a>TEXT-A</div>
        <div class=tab-pane id=b style="display:none">TEXT-B</div></div>""")

    text = await _visible_text(page)
    assert "TEXT-A" in text and "TEXT-B" in text


async def test_reviews_tab_is_removed_and_the_others_stay_with_product_only(site, tmp_path):
    site.routes["/p"] = """<!doctype html><script type="application/ld+json">{"@type":"Product","name":"x"}</script>
      <body><main><h1>TITLE</h1><div class=price>10,00 €</div>
      <div role=tablist><button type=button role=tab aria-controls=d>Descrizione</button>
        <button type=button role=tab aria-controls=s>Specifiche</button>
        <button type=button role=tab aria-controls=r>Recensioni</button></div>
      <div role=tabpanel id=d>DESCTEXT</div><div role=tabpanel id=s hidden>SPECTEXT</div>
      <div role=tabpanel id=r hidden>OPINIONTEXT</div></main>"""

    path, _ = await convert(site.url("/p"), tmp_path, expand_hidden=True, product_only=True)

    text = pdf_text(path)
    assert "DESCTEXT" in text and "SPECTEXT" in text
    assert "OPINIONTEXT" not in text and "Recensioni" not in text


async def test_code_scrolling_sideways_is_wrapped(page, site):
    await _expand(page, site, f"""<div style="width:400px">
      <pre id=code style="overflow:auto"><code>{'x ' * 300}END</code></pre></div>""")

    assert await page.evaluate("code.scrollWidth - code.clientWidth") <= 1
