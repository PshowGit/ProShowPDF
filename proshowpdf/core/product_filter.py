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
  if ((names.size === 1 || micro === 1 || og) && (buttons > 0 || price)) return true;
  return buttons > 0 && buttons <= 2 && price && gallery;
}
"""

_FILTER_JS = r"""
([siteSelectors, markOnly, siteHeadings]) => {
""" + TOKENS_JS + r"""
  const UNWANTED = new Set(['related','similar','recommendation','recommendations','recommended',
    'sponsored','upsell','crosssell','review','reviews','recensione','recensioni','questions','qna',
    'newsletter','advert','advertisement','adv','ads','ad','comparison','compare','history',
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


async def mark_unrelated(page, url: str) -> None:
    """Tag, without hiding, the sections that are not about the main content."""
    await page.evaluate(_FILTER_JS, [_site_selectors(url), True, _site_headings(url)])


def _site_headings(url: str) -> list[str]:
    return amazon.NON_PRODUCT_HEADINGS if amazon.is_amazon(url) else []


def _site_selectors(url: str) -> list[str]:
    return amazon.NON_PRODUCT_SELECTORS if amazon.is_amazon(url) else []
