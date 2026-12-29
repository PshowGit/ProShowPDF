"""Make hidden content visible: tabs, accordions, truncated text, scroll boxes.

Content already in the DOM is revealed without clicking. A click is used only
when the content does not exist until the control is used, and never on links
to other pages, purchase / cart / wishlist / form controls, variant selectors,
menus, filters, login or chat. While clicks happen, navigations, form
submissions and cart-like requests are blocked as a second line of defence.
"""
from __future__ import annotations

import asyncio
import logging
import re

from .dom_scripts import TOKENS_JS
from .report import PageReport
from .url_utils import navigated_away

log = logging.getLogger(__name__)

_MAX_PASSES = 5
_MAX_CLICKS = 80
_BUDGET_S = 30.0
_DANGEROUS_URL = re.compile(
    r"cart|basket|carrello|wishlist|checkout|/order|/buy|add-?to|subscribe|newsletter", re.I)

_LIBRARY_JS = r"""
() => {
  if (window.__psp) return;
""" + TOKENS_JS + r"""
  const ZONES = 'nav, footer, dialog, [role=navigation], [role=menu], [role=menubar], ' +
    '[role=dialog], [role=alertdialog], [aria-modal=true], [role=search], [role=listbox], [role=combobox]';
  const ZONE_TOKENS = new Set(['nav','navbar','navigation','menu','dropdown','flyout','filter','filters',
    'filtri','facet','facets','refinements','login','signin','account','chat','cart','carrello',
    'minicart','modal','popup','popover','drawer','search','cookie','consent']);
  const VARIANT_TOKENS = new Set(['variant','variants','variation','variations','variante',
    'varianti','swatch','swatches','twister']);
  const FORBIDDEN = new RegExp('add to (cart|basket|bag|wish)|\\bbuy\\b|checkout|carrello|' +
    'compra|acquista|\\bordina\\b|aggiungi|lista (dei )?desideri|wish ?list|subscribe|iscriviti|' +
    '\\binvia\\b|\\bsubmit\\b|\\bsend\\b|prenota|book now|delete|rimuovi|elimina|' +
    'log ?in|sign ?in|accedi|registrati|share|condividi|\\bpaga\\b|\\bpay\\b|add.?to.?cart', 'i');
  const MORE = /^(leggi (di più|tutto|altro)|mostra (tutto|di più|altro|più)|vedi (altro|tutto|di più)|continua a leggere|visualizza (altro|di più|tutto)|read more|show (more|all)|see (more|all))(?![a-zà-ú])/i;

  // Tabs are routinely marked up as "nav nav-tabs": for them that word is no
  // sign of a menu.
  const TAB_ZONES = ZONES.replace('nav, ', '');
  const TAB_ZONE_TOKENS = new Set([...ZONE_TOKENS].filter(t => t !== 'nav'));
  const excluded = (el, tabs = false) => {
    if (el.closest(tabs ? TAB_ZONES : ZONES)) return true;
    for (let n = el; n && n !== document.body && n !== document.documentElement; n = n.parentElement) {
      if (n.tagName === 'HEADER' && !n.closest('main, article')) return true;
      if (hasToken(n, tabs ? TAB_ZONE_TOKENS : ZONE_TOKENS)) return true;
    }
    return false;
  };

  const clickable = (el) => {
    if (el.matches('select, option, input, label')) return false;
    if (el.closest('[role=radio], [role=radiogroup], [role=option], select')) return false;
    for (let n = el; n && n !== document.body; n = n.parentElement) {
      if (hasToken(n, VARIANT_TOKENS)) return false;
    }
    // Popup openers: what they show floats over the page, it is not a section of it.
    if (el.closest('[aria-haspopup], [data-action$=modal], [data-action$=popover], ' +
                   '[data-a-modal], [data-a-popover]')) return false;
    const link = el.closest('a[href]');
    if (link) {
      const href = link.getAttribute('href').trim();
      if (href && !href.startsWith('#') && !href.toLowerCase().startsWith('javascript:')) return false;
    }
    const button = el.closest('button');
    if (button && button.form && button.type === 'submit') return false;
    const label = [el.innerText, el.getAttribute('aria-label'), el.getAttribute('title'),
                   el.getAttribute('name'), el.id, tokens(el).join(' ')].join(' ');
    return !FORBIDDEN.test(label);
  };

  const hasContent = (el) => {
    const text = el.textContent.trim();
    if (text && !(text.length < 40 && /^(loading|caricamento)/i.test(text))) return true;
    return !!el.querySelector('img, video, iframe, canvas, table, picture');
  };

  const isHidden = (el) => {
    const cs = getComputedStyle(el);
    return el.hidden || cs.display === 'none' || cs.visibility === 'hidden' ||
      cs.maxHeight === '0px' || (cs.height === '0px' && cs.overflow !== 'visible');
  };

  const force = (el, props) => {
    for (const [k, v] of Object.entries(props)) el.style.setProperty(k, v, 'important');
  };

  const showOne = (el) => {
    el.removeAttribute('hidden');
    el.removeAttribute('inert');
    if (el.getAttribute('aria-hidden') === 'true') el.setAttribute('aria-hidden', 'false');
    const cs = getComputedStyle(el);
    if (cs.display === 'none') force(el, {display: 'revert'});
    if (cs.position === 'absolute' || cs.position === 'fixed') {
      force(el, {position: 'static'});
    }
    force(el, {visibility: 'visible', opacity: '1', height: 'auto', 'max-height': 'none',
               overflow: 'visible', transform: 'none', 'content-visibility': 'visible'});
    el.setAttribute('data-psp-open', '');
  };

  const show = (el) => {
    showOne(el);
    let n = el.parentElement;
    for (let i = 0; i < 3 && n && n !== document.body; i++, n = n.parentElement) {
      if (isHidden(n)) showOne(n);
    }
  };

  const heading = (title) => {
    const h = document.createElement('div');
    h.setAttribute('data-psp-title', '');
    h.textContent = title;
    force(h, {'font-weight': '700', 'font-size': '1.15em', margin: '16px 0 8px', display: 'block'});
    return h;
  };
  const startsWithTitle = (el, title) =>
    el.textContent.trim().toLowerCase().startsWith(title.toLowerCase());

  const targetOf = (control) => {
    const id = control.getAttribute('aria-controls') || control.getAttribute('data-bs-target') ||
      control.getAttribute('data-target') || control.getAttribute('href') || '';
    const key = id.startsWith('#') ? id.slice(1) : (control.hasAttribute('href') && id === control.getAttribute('href') ? '' : id);
    return key ? document.getElementById(key) : null;
  };

  const siblingTarget = (control) => {
    for (const n of [control.nextElementSibling, control.parentElement && control.parentElement.nextElementSibling]) {
      if (n && isHidden(n)) return n;
    }
    return null;
  };

  const TABS = '[role=tab], [data-toggle=tab], [data-bs-toggle=tab], [data-toggle=pill], [data-bs-toggle=pill]';
  const items = new Map();
  const groups = [];
  const seen = new WeakSet();
  let next = 0;
  const add = (item) => { item.id = ++next; items.set(item.id, item); return item; };

  // Carousel dots are tabs too, labelled "slide-1": that is not a title.
  const titleOf = (control) => {
    const text = (control.innerText || control.getAttribute('aria-label') || '').trim();
    return /^(slide|diapositiva)?[-\s]*\d*$/i.test(text) ? '' : text;
  };

  const revealTabs = (state) => {
    const byList = new Map();
    for (const tab of document.querySelectorAll(TABS)) {
      if (seen.has(tab) || excluded(tab, true)) continue;
      const list = tab.closest('[role=tablist]') || tab.closest('ul, ol') || tab.parentElement;
      if (!byList.has(list)) byList.set(list, []);
      byList.get(list).push(tab);
    }
    for (const [list, tabs] of byList) {
      tabs.forEach(t => seen.add(t));
      const entries = tabs.map(control => ({control, target: targetOf(control),
        title: titleOf(control)}));
      const targets = entries.map(e => e.target);
      const complete = entries.every(e => e.target && hasContent(e.target)) &&
        new Set(targets).size === targets.length;
      if (complete) {
        for (const e of entries) {
          show(e.target);
          if (e.title && !startsWithTitle(e.target, e.title)) e.target.before(heading(e.title));
        }
        force(list, {display: 'none'});
        state.changed++;
        continue;
      }
      const group = {list, entries: []};
      groups.push(group);
      for (const e of entries) {
        const item = add({...e, kind: 'tab', clone: null, group});
        group.entries.push(item);
        if (clickable(e.control)) state.clicks.push(item.id);
      }
    }
  };

  const revealDisclosures = (state) => {
    const selector = '[aria-expanded="false"], [data-toggle=collapse], [data-bs-toggle=collapse]';
    for (const control of document.querySelectorAll(selector)) {
      if (seen.has(control) || control.matches(TABS) || control.hasAttribute('aria-haspopup') ||
          control.tagName === 'SUMMARY' || excluded(control)) continue;
      seen.add(control);
      const target = targetOf(control) || siblingTarget(control);
      // A floating layer is a popup, not a section of the page.
      if (target && ['absolute', 'fixed'].includes(getComputedStyle(target).position)) continue;
      const item = add({kind: 'disclosure', control, target, clone: null});
      if (target && hasContent(target)) {
        show(target);
        control.setAttribute('aria-expanded', 'true');
        state.changed++;
      } else if (clickable(control)) {
        state.clicks.push(item.id);
      } else if (!target) {
        items.delete(item.id);
      }
    }
    const words = new Set(['accordion', 'collapsible', 'expander']);
    const parts = new Set(['header', 'heading', 'title', 'toggle', 'trigger', 'button']);
    for (const el of document.querySelectorAll('body *')) {
      if (!hasToken(el, words) || !hasToken(el, parts) || excluded(el)) continue;
      const sib = el.nextElementSibling;
      if (sib && isHidden(sib) && hasContent(sib)) { show(sib); state.changed++; }
    }
  };

  // Accordions driven by a script often carry no marking at all. What gives them
  // away: items of one shape, and the body that one of them shows the others hide.
  const revealPeers = (state) => {
    for (const list of document.querySelectorAll('ul, ol')) {
      const items = Array.from(list.children).filter(c => c.tagName === 'LI');
      if (items.length < 3 || excluded(list)) continue;
      // Only the first class: the open item usually gets an extra "active".
      const shape = (li) => Array.from(li.children, c => c.tagName + '.' + c.classList[0]).join('|');
      if (items.some(li => shape(li) !== shape(items[0]))) continue;
      for (let k = 1; k < items[0].children.length; k++) {
        const bodies = items.map(li => li.children[k]);
        const closed = bodies.filter(b => isHidden(b) && b.textContent.trim());
        const open = bodies.some(b => !isHidden(b) && b.textContent.trim());
        const titled = closed.every(b => !isHidden(b.previousElementSibling) &&
          b.previousElementSibling.textContent.trim());
        if (!open || !closed.length || !titled) continue;
        closed.forEach(b => show(b));
        state.changed++;
      }
    }
  };

  const unclip = (state) => {
    for (const el of document.querySelectorAll('body *')) {
      if (el.matches('textarea, select, input') || el.hasAttribute('data-psp-unclipped')) continue;
      const cs = getComputedStyle(el);
      if (cs.display === 'none') continue;
      const taller = el.scrollHeight > el.clientHeight + 4;
      const clamped = cs.webkitLineClamp && cs.webkitLineClamp !== 'none';
      const limited = taller && cs.maxHeight !== 'none' && ['hidden', 'clip'].includes(cs.overflowY);
      const scrolls = el.scrollHeight > el.clientHeight + 20 && ['auto', 'scroll'].includes(cs.overflowY);
      if (!(clamped && taller) && !limited && !scrolls) continue;
      if (excluded(el) || !hasContent(el)) continue;
      force(el, {'max-height': 'none', height: 'auto', overflow: 'visible', '-webkit-line-clamp': 'unset'});
      el.setAttribute('data-psp-unclipped', '');
      el.setAttribute('data-psp-open', '');
      state.changed++;
    }
  };

  // Long code lines scroll sideways on screen; on paper they must wrap.
  const wrapCode = (state) => {
    for (const el of document.querySelectorAll('pre:not([data-psp-unclipped])')) {
      if (el.scrollWidth <= el.clientWidth + 4 || excluded(el)) continue;
      for (const part of [el, ...el.querySelectorAll('*')]) {
        force(part, {'white-space': 'pre-wrap', 'overflow-wrap': 'anywhere'});
      }
      el.setAttribute('data-psp-unclipped', '');
      state.changed++;
    }
  };

  const readMore = (state) => {
    for (const control of document.querySelectorAll('a, button, [role=button]')) {
      const text = (control.innerText || '').trim();
      if (seen.has(control) || text.length > 40 || !MORE.test(text) || excluded(control)) continue;
      if (control.hasAttribute('aria-expanded') || !control.getClientRects().length) continue;
      seen.add(control);
      let n = control.parentElement, served = false;
      for (let i = 0; i < 2 && n && n !== document.body; i++, n = n.parentElement) {
        if (n.querySelector('[data-psp-unclipped]')) { served = true; break; }
      }
      if (served && !control.closest('a[href]:not([href^="#"]):not([href^="javascript"])')) {
        force(control, {display: 'none'});
      } else if (clickable(control)) {
        state.clicks.push(add({kind: 'more', control, target: null, clone: null}).id);
      }
    }
  };

  // A click may still open a dialog or lightbox: whatever newly floats is closed.
  const LAYERS = 'body > *, [role=dialog], [role=alertdialog], [aria-modal=true]';
  const rendered = () => new WeakSet(
    Array.from(document.querySelectorAll(LAYERS)).filter(e => e.getClientRects().length));
  const atStart = rendered();
  let beforeClick = atStart;
  const dismiss = (known) => {
    for (const el of document.querySelectorAll(LAYERS)) {
      if (known.has(el) || !el.getClientRects().length) continue;
      const floating = ['fixed', 'absolute'].includes(getComputedStyle(el).position);
      const dialog = '[role=dialog], [role=alertdialog], [aria-modal=true]';
      if (!floating && !el.matches(dialog) && !el.querySelector(dialog)) continue;
      force(el, {display: 'none'});
      el.setAttribute('data-psp-popup', '');
    }
  };

  document.addEventListener('submit', (e) => e.preventDefault(), true);

  window.__psp = {
    reveal() {
      const state = {changed: 0, clicks: []};
      for (const d of document.querySelectorAll('details:not([open])')) {
        if (!excluded(d)) { d.open = true; state.changed++; }
      }
      revealTabs(state);
      revealDisclosures(state);
      revealPeers(state);
      unclip(state);
      wrapCode(state);
      readMore(state);
      return state;
    },
    click(id) {
      const item = items.get(id);
      if (!item || !item.control.isConnected) return false;
      beforeClick = rendered();
      item.control.click();
      return true;
    },
    capture(id) {
      const item = items.get(id);
      if (!item) return;
      dismiss(beforeClick);
      let target = targetOf(item.control) || item.target;
      if (!target && item.kind === 'tab') {
        target = Array.from(document.querySelectorAll('[role=tabpanel]')).find(p => !isHidden(p)) || null;
      }
      if (!target && item.kind === 'disclosure') target = item.control.nextElementSibling;
      if (target && !target.closest('[data-psp-popup]') && hasContent(target)) {
        item.target = target;
        item.clone = target.cloneNode(true);
      }
      if (item.kind === 'more') force(item.control, {display: 'none'});
    },
    finish() {
      // Some popups arrive after the click has been dealt with.
      dismiss(atStart);
      let unresolved = 0;
      for (const group of groups) {
        const ready = group.entries.filter(e => e.clone || (e.target && hasContent(e.target)));
        unresolved += group.entries.length - ready.length;
        if (!ready.length) continue;
        const originals = new Set(group.entries.map(e => e.target).filter(t => t && t.isConnected));
        const contents = ready.map(e => [e.title, e.clone || e.target.cloneNode(true)]);
        const anchor = [...originals][0] || group.list.nextElementSibling;
        const holder = document.createElement('div');
        if (anchor) anchor.before(holder); else group.list.after(holder);
        for (const [title, content] of contents) {
          if (title && !startsWithTitle(content, title)) holder.append(heading(title));
          holder.append(content);
          showOne(content);
        }
        originals.forEach(o => force(o, {display: 'none'}));
        force(group.list, {display: 'none'});
      }
      for (const item of items.values()) {
        if (item.kind !== 'disclosure') continue;
        let target = item.target;
        if (item.clone && (!target || !target.isConnected)) {
          item.control.after(item.clone);
          target = item.clone;
        } else if (item.clone && !hasContent(target)) {
          target.replaceWith(item.clone);
          target = item.clone;
        }
        if (target && hasContent(target)) {
          show(target);
          item.control.setAttribute('aria-expanded', 'true');
        } else if (target) {
          unresolved++;
        }
      }
      return unresolved;
    }
  };
}
"""


async def _settle(page, pending: set, deadline: float) -> None:
    """Give a click time to load: wait until no request is in flight."""
    loop = asyncio.get_running_loop()
    limit = min(deadline, loop.time() + 4.0)
    await asyncio.sleep(0.25)
    while pending and loop.time() < limit:
        await asyncio.sleep(0.1)


async def expand_hidden_content(
    page, report: PageReport, *, budget_s: float = _BUDGET_S, clicks: bool = True
) -> bool:
    """Reveal everything hidden on the page.

    Returns False when a click left the requested page: the caller must reload
    and call again with ``clicks=False``.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + budget_s
    start_url = page.url
    pending: set = set()

    async def guard(route, request) -> None:
        main_navigation = request.is_navigation_request() and request.frame == page.main_frame
        writes_cart = (request.method not in ("GET", "HEAD", "OPTIONS")
                       and _DANGEROUS_URL.search(request.url))
        if main_navigation or writes_cart:
            log.info("Blocked a request triggered while expanding the page")
            await route.abort("aborted")
        else:
            await route.fallback()

    async def close_popup(popup) -> None:
        await popup.close()

    # Playwright cannot register built-in methods as listeners.
    def on_start(request) -> None:
        pending.add(request)

    def on_end(request) -> None:
        pending.discard(request)

    await page.route("**/*", guard)
    page.on("popup", close_popup)
    page.on("request", on_start)
    page.on("requestfinished", on_end)
    page.on("requestfailed", on_end)
    used = 0
    try:
        await page.evaluate(_LIBRARY_JS)
        for _ in range(_MAX_PASSES):
            state = await page.evaluate("window.__psp.reveal()")
            queue = state["clicks"] if clicks else []
            for item in queue:
                if used >= _MAX_CLICKS or loop.time() >= deadline:
                    report.warn("Espansione interrotta per limite di tempo: qualche sezione "
                                "potrebbe non essere espansa.")
                    break
                used += 1
                if await page.evaluate("id => window.__psp.click(id)", item):
                    await _settle(page, pending, deadline)
                if navigated_away(page.url, start_url):
                    await page.evaluate("history.back()")
                    await asyncio.sleep(0.5)
                    if navigated_away(page.url, start_url):
                        return False
                await page.evaluate("id => window.__psp.capture(id)", item)
            if not state["changed"] and not queue:
                break
            if loop.time() >= deadline:
                break
        unresolved = await page.evaluate("window.__psp.finish()")
        if unresolved:
            report.warn(f"Sezioni non espanse: {unresolved}.")
        return True
    finally:
        page.remove_listener("popup", close_popup)
        page.remove_listener("request", on_start)
        page.remove_listener("requestfinished", on_end)
        page.remove_listener("requestfailed", on_end)
        await page.unroute("**/*", guard)
