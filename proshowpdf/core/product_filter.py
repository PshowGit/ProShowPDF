"""On product pages, hide what is not about the product.

Sections are hidden, never deleted, and only when the page is recognised as a
product with confidence. An element containing the title, price, buy button or
main image is never hidden: better one section too many than lost information.
"""
from __future__ import annotations

import logging

from .dom_scripts import TOKENS_JS
from .report import PageReport
from .sites import amazon

log = logging.getLogger(__name__)

_DETECT_JS = r"""
() => {
""" + TOKENS_JS + r"""
  // Products listed beside the main one must not make the page look like a list.
  const ASIDE = new Set(['related','similar','recommended','recommendations','upsell','sponsored']);
  const beside = (el) => {
    for (let n = el; n && n !== document.body; n = n.parentElement) {
      if (hasToken(n, ASIDE) && !n.querySelector('h1')) return true;
    }
    return false;
  };
  const visible = (e) => e.getClientRects().length > 0;
  const types = (node) => [].concat(node['@type'] || []);
  const names = new Set();
  let structured = 0;
  const visit = (node) => {
    if (Array.isArray(node)) return node.forEach(visit);
    if (!node || typeof node !== 'object') return;
    if (types(node).some(t => t === 'Product' || t === 'ProductGroup')) {
      names.add(node.name || String(structured++));
      return;
    }
    if (node['@graph']) visit(node['@graph']);
    if (node.mainEntity) visit(node.mainEntity);
  };
  for (const s of document.querySelectorAll('script[type="application/ld+json"]')) {
    try { visit(JSON.parse(s.textContent)); } catch (e) {}
  }
  const marked = Array.from(document.querySelectorAll('[itemtype$="schema.org/Product"]'))
    .filter(e => !beside(e));
  const micro = marked.filter(e => e.querySelector('h1')).length === 1 ? 1 : marked.length;
  const og = /product/i.test(document.querySelector('meta[property="og:type"]')?.content || '');
  const h1 = Array.from(document.querySelectorAll('h1')).some(visible);
  const buyText = /add to (cart|basket|bag)|aggiungi al carrello|metti nel carrello|acquista ora|compra ora|buy now/i;
  const buttons = Array.from(document.querySelectorAll('button, input[type=submit], input[type=button], a'))
    .filter(e => visible(e) && buyText.test(e.innerText || e.value || '')).length;
  const price = /(€|\$|£|EUR|CHF)\s?\d|\d([.,]\d{2})?\s?(€|\$|£|EUR|CHF)/.test(document.body.innerText);
  const gallery = Array.from(document.images)
    .some(i => { const r = i.getBoundingClientRect(); return r.width >= 250 && r.height >= 250; });
  if (!h1 || names.size > 1 || micro > 1) return false;
  // A maker's catalogue shows no price or cart: the page saying it is about one
  // product, by the very name in its title, is proof enough.
  const plain = (t) => (t || '').toLowerCase().replace(/[^a-z0-9à-ú]+/g, '');
  const titles = Array.from(document.querySelectorAll('h1')).filter(visible).map(e => plain(e.innerText));
  if (names.size === 1 && titles.includes(plain([...names][0]))) return true;
  if ((names.size === 1 || micro === 1 || og) && (buttons > 0 || price)) return true;
  return buttons > 0 && buttons <= 2 && price && gallery;
}
"""

_FILTER_JS = r"""
([siteSelectors, markOnly, siteHeadings]) => {
""" + TOKENS_JS + r"""
  const UNWANTED = new Set(['related','similar','recommendation','recommendations','recommended',
    'sponsored','upsell','crosssell','review','reviews','recensione','recensioni','questions','qna',
    'newsletter','advert','advertisement','adv','ads','ad','comparison','compare','browsinghistory','viewhistory','viewedhistory',
    'breadcrumb','breadcrumbs']);
  const HEADINGS = new RegExp('^(' + [
    'prodotti (correlati|simili|sponsorizzati|consigliati|visti|visualizzati)',
    'articoli (correlati|simili|sponsorizzati|consigliati)', 'potrebbe(ro)? (piacerti|interessarti)',
    'ti potrebbe(ro)? (piacere|interessare)', 'spesso (comprati|acquistati) insieme',
    'chi ha (comprato|acquistato|visto|guardato)', '(i )?clienti (che )?hanno', 'marchi simili',
    'foto (e video )?(dei|di) clienti', 'customer (images|photos|videos)', 'similar brands',
    'prendi in considerazione', 'articoli alternativi', 'scopri .*amazon ?basics',
    'confronta (con|i prodotti|gli articoli|articoli)', 'confronto (con|prodotti|tra)',
    '(valutazioni e )?recensioni', 'opinioni (dei|degli|sul)', 'domande( e risposte)?( dei clienti)?$',
    'cronologia', 'visti di recente', 'newsletter', 'iscriviti (alla|a)', 'related (products|items)',
    'similar (products|items)', 'you (may|might) (also )?like', 'frequently bought', 'customers who',
    'compare (with|similar)', '(customer )?reviews', 'ratings (and|&) reviews',
    'questions (and|&) answers', 'recently viewed', 'sponsored', ...siteHeadings].join('|') + ')', 'i');

  const visible = (e) => e.getClientRects().length > 0;
  const hide = (el) => {
    if (markOnly) { el.setAttribute('data-psp-unrelated', ''); return; }
    el.setAttribute('data-psp-removed', '');
    el.style.setProperty('display', 'none', 'important');
  };

  // What makes this a product page: whatever holds one of these stays.
  const anchors = [];
  const h1 = Array.from(document.querySelectorAll('h1, #productTitle')).find(visible);
  if (h1) anchors.push(h1);
  const after = (e) => !h1 || (h1.compareDocumentPosition(e) & Node.DOCUMENT_POSITION_FOLLOWING);
  const price = Array.from(document.querySelectorAll('[itemprop=price], [class*=price i], [id*=price i]'))
    .find(e => visible(e) && after(e) && /\d/.test(e.textContent));
  if (price) anchors.push(price);
  const buy = Array.from(document.querySelectorAll('button, input[type=submit], input[type=button]'))
    .find(e => visible(e) && /carrello|add to (cart|basket|bag)|acquista|buy/i.test(e.innerText || e.value || ''));
  if (buy) anchors.push(buy);
  let main = null, area = 40000;
  for (const img of document.images) {
    const r = img.getBoundingClientRect();
    const a = r.width * r.height;
    if (a > area && r.top < window.innerHeight * 2) { main = img; area = a; }
  }
  if (main) anchors.push(main);
  const essential = (el) => el === document.body || el === document.documentElement ||
    el.tagName === 'MAIN' || anchors.some(a => el.contains(a));

  const remove = (el) => { if (!essential(el)) hide(el); };

  for (const sel of siteSelectors) document.querySelectorAll(sel).forEach(hide);

  const semantic = 'nav, [role=navigation], [role=banner], [role=contentinfo], ' +
    '[role=complementary], aside, ' +
    'ins.adsbygoogle, [data-ad], iframe[src*="doubleclick"], iframe[src*="googlesyndication"], ' +
    'iframe[src*="adsystem"]';
  document.querySelectorAll(semantic).forEach(remove);
  document.querySelectorAll('header, footer').forEach(el => {
    if (!el.closest('main, article')) remove(el);
  });

  for (const el of document.querySelectorAll('body *')) {
    const words = tokens(el);
    if (!words.length) continue;
    const pairs = words.slice(1).map((w, i) => words[i] + w);
    if (words.concat(pairs).some(w => UNWANTED.has(w))) remove(el);
  }

  const HEAD = 'h2, h3, h4, [role=heading], [data-psp-title]';
  for (const head of document.querySelectorAll(HEAD)) {
    const title = head.textContent.trim();
    if (!HEADINGS.test(title) || head.closest('[data-psp-removed], [data-psp-unrelated]')) continue;
    let section = head;
    for (let p = head.parentElement; p && !essential(p); p = p.parentElement) {
      if (p.querySelectorAll(HEAD).length !== 1 || !p.textContent.trim().startsWith(title)) break;
      section = p;
    }
    if (section !== head) { hide(section); continue; }
    // Flat layout: the heading and its siblings up to the next heading.
    let node = head;
    do {
      const sibling = node.nextElementSibling;
      remove(node);
      node = sibling;
    } while (node && !essential(node) && !node.matches(HEAD) && !node.querySelector(HEAD));
  }

  // Wrappers left empty would keep their padding as blank space.
  const MEDIA = 'img, video, canvas, svg, iframe, input, button, table, select';
  const empty = (el) => !el.innerText.trim() &&
    !Array.from(el.querySelectorAll(MEDIA)).some(visible);
  for (const gone of Array.from(document.querySelectorAll('[data-psp-removed]'))) {
    for (let p = gone.parentElement; p && !essential(p) && visible(p) && empty(p); p = p.parentElement) {
      hide(p);
    }
  }
}
"""


# Sites with no rules of their own build the page out of anonymous blocks, told
# apart only by where they are and what they hold.
_LAYOUT_JS = r"""
() => {
  const visible = (e) => e.getClientRects().length > 0;
  const h1 = Array.from(document.querySelectorAll('h1')).find(visible);
  if (!h1) return;
  const hide = (el) => {
    el.setAttribute('data-psp-removed', '');
    el.style.setProperty('display', 'none', 'important');
  };
  const big = (el) => Array.from(el.querySelectorAll('img')).some(i => {
    const r = i.getBoundingClientRect(); return r.width >= 200 && r.height >= 200; });
  const priced = (el) => /(€|\$|£|EUR|CHF)\s?\d|\d\s?(€|\$|£|EUR|CHF)/.test(el.innerText);
  const essential = (el) => el === document.body || el.tagName === 'MAIN' || el.contains(h1);

  // The site's logo: a home link or a header picture, found before the title.
  const home = (a) => a && a.origin === location.origin && /^\/(index\.\w+)?$/.test(a.pathname);
  const logo = Array.from(document.querySelectorAll('img, svg, [class*=logo i], [id*=logo i]'))
    .find(e => {
      if (!(h1.compareDocumentPosition(e) & Node.DOCUMENT_POSITION_PRECEDING)) return false;
      const named = /logo/i.test([e.id, e.getAttribute('class'), e.getAttribute('alt'),
                                  e.getAttribute('src')].join(' '));
      const r = e.getBoundingClientRect();
      // Only at the top of the page: a brand's badge by the product is not it.
      return (r.width || e.width) >= 20 && (r.top < 200 || r.top + scrollY < 200) &&
        (home(e.closest('a')) || (named && !!e.closest('header, [role=banner], a[href]')));
    });

  // Page-wide blocks above the title: banners, breadcrumbs, header.
  const wide = document.body.clientWidth * 0.8;
  for (let n = h1; n && n !== document.body; n = n.parentElement) {
    for (let s = n.previousElementSibling; s; s = s.previousElementSibling) {
      if (!visible(s) || s.getBoundingClientRect().width < wide) continue;
      if (big(s) || priced(s) || (logo && s.contains(logo))) continue;
      hide(s);
    }
  }

  // The bar holding the logo comes back with the logo alone in it.
  if (logo) {
    let n = logo;
    for (; n && !essential(n); n = n.parentElement) {
      if (n.hasAttribute('data-psp-removed')) {
        n.removeAttribute('data-psp-removed');
        n.style.removeProperty('display');
      }
      const parent = n.parentElement;
      if (essential(parent)) {
        // What kept the title off the bar is gone.
        n.style.setProperty('margin-bottom', '24px', 'important');
        break;
      }
      for (const s of parent.children) if (s !== n) hide(s);
    }
  }

  // Grow a block upwards while it brings in no other text or pictures of note.
  const block = (el) => {
    let section = el;
    for (let p = el.parentElement; p && !essential(p); p = p.parentElement) {
      if (p.querySelectorAll('img').length !== section.querySelectorAll('img').length) break;
      if (p.innerText.length - section.innerText.length > 200) break;
      section = p;
    }
    return section;
  };

  // Share buttons of the usual services.
  document.querySelectorAll('.st-custom-button, .sharethis-inline-share-buttons, ' +
    '.addthis_toolbox, .addthis_inline_share_toolbox, .a2a_kit').forEach(hide);

  // Enquiry forms.
  for (const area of document.querySelectorAll('textarea')) {
    let form = area.parentElement;
    while (form && !essential(form) && !form.querySelector('input[type=email], input[placeholder*=mail i], input[name*=mail i], input[class*=mail i]')) {
      form = form.parentElement;
    }
    if (form && !essential(form) && visible(form)) hide(block(form));
  }

  // "Related products" written as plain text, and the block that follows it.
  const RELATED = /^(related (products|items)|similar (products|items)|you (may|might) (also )?like|prodotti (correlati|simili)|articoli (correlati|simili))\W*$/i;
  for (const title of document.querySelectorAll('div, span, p, strong')) {
    if (title.children.length || !RELATED.test(title.textContent.trim()) || !visible(title)) continue;
    const section = block(title);
    let next = section.nextElementSibling;
    while (next && !visible(next)) next = next.nextElementSibling;
    hide(section);
    if (next && !essential(next) && next.querySelector('a[href] img, a[href]')) hide(next);
  }

  // The footer: the copyright line, with many links, at the very bottom.
  // Lowest content, not the body's height, which fills the window on short pages.
  const height = Math.max(...Array.from(document.body.children)
    .filter(e => visible(e) && !['fixed', 'absolute'].includes(getComputedStyle(e).position))
    .map(e => e.getBoundingClientRect().bottom + scrollY), 0);
  const texts = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let text = texts.nextNode(); text; text = texts.nextNode()) {
    const line = text.parentElement;
    if (line.closest('script, style')) continue;
    if (!/©|copyright|all rights reserved|diritti riservati/i.test(text.data) || !visible(line)) continue;
    let foot = line;
    while (foot.parentElement && !essential(foot.parentElement)) foot = foot.parentElement;
    const bottom = foot.getBoundingClientRect().bottom + scrollY;
    if (!essential(foot) && foot.querySelectorAll('a[href]').length >= 5 && bottom >= height - 100) hide(foot);
  }
}
"""


async def is_product_page(page, url: str) -> bool:
    if amazon.is_product_url(url):
        return await amazon.page_problem(page, url) is None
    return bool(await page.evaluate(_DETECT_JS))


async def keep_only_product(page, url: str, report: PageReport) -> None:
    if not await is_product_page(page, url):
        report.warn("Scheda prodotto non riconosciuta con certezza: convertita la pagina intera.")
        return
    if amazon.is_amazon(url):
        await amazon.hide_related(page)
    await page.evaluate(_FILTER_JS, [_site_selectors(url), False, _site_headings(url)])
    if not amazon.is_amazon(url):
        await page.evaluate(_LAYOUT_JS)


async def mark_unrelated(page, url: str) -> None:
    """Tag, without hiding, the sections that are not about the main content."""
    await page.evaluate(_FILTER_JS, [_site_selectors(url), True, _site_headings(url)])


def _site_headings(url: str) -> list[str]:
    return amazon.NON_PRODUCT_HEADINGS if amazon.is_amazon(url) else []


def _site_selectors(url: str) -> list[str]:
    return amazon.NON_PRODUCT_SELECTORS if amazon.is_amazon(url) else []
