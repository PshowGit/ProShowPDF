"""Bring the live page to the state the PDF must show.

Chromium's printToPDF re-lays the page out against the paper: ``vh`` follows the
paper height and ``fixed`` elements move to the paper edges. Freezing both to
their on-screen geometry is what keeps the PDF equal to the browser.
"""
from __future__ import annotations

import asyncio
import logging
import re
from urllib.parse import urljoin

log = logging.getLogger(__name__)

HEIGHT_JS = (
    "Math.max(document.body.scrollHeight, document.documentElement.scrollHeight,"
    " document.body.offsetHeight, document.documentElement.offsetHeight)"
)

_SCROLL_STEP_JS = """
() => {
  window.scrollBy({top: window.innerHeight, behavior: 'instant'});
  return [window.scrollY + window.innerHeight, document.documentElement.scrollHeight];
}
"""
_MAX_SCROLL_STEPS = 150
# At the bottom, how long to wait for the next batch of an endless list.
_BOTTOM_WAIT_S = 1.2

_EAGER_JS = "() => document.querySelectorAll('img[loading=lazy]').forEach(i => i.loading = 'eager')"
_IMAGES_DONE_JS = "() => [...document.images].every(i => i.complete)"

_VIEWPORT_UNIT = re.compile(
    r"(?<![\w-])(-?\d*\.?\d+)(dvh|svh|lvh|vh|vmin|vmax)(?![\w-])"
)
_CSS_URL = re.compile(r"url\(\s*(['\"]?)(.*?)\1\s*\)")

_FREEZE_CSS_UNITS_JS = r"""
() => {
  const unit = /(^|[^\w-])(-?\d*\.?\d+)(dvh|svh|lvh|vh|vmin|vmax)(?![\w-])/g;
  const w = window.innerWidth, h = window.innerHeight;
  const toPx = (m, pre, n, u) => {
    const base = u === 'vmin' ? Math.min(w, h) : u === 'vmax' ? Math.max(w, h) : h;
    return pre + (parseFloat(n) * base / 100).toFixed(2) + 'px';
  };
  const fix = (style) => {
    for (const prop of Array.from(style)) {
      const value = style.getPropertyValue(prop);
      const fixed = value.replace(unit, toPx);
      if (fixed !== value) style.setProperty(prop, fixed, style.getPropertyPriority(prop));
    }
  };
  const unreadable = [];
  const walk = (sheet) => {
    let rules;
    try { rules = sheet.cssRules; } catch (e) { if (sheet.href) unreadable.push(sheet.href); return; }
    const visit = (list) => {
      for (const rule of list) {
        if (rule.style) fix(rule.style);
        if (rule.styleSheet) walk(rule.styleSheet);
        if (rule.cssRules) visit(rule.cssRules);
      }
    };
    visit(rules);
  };
  Array.from(document.styleSheets).forEach(walk);
  document.querySelectorAll('[style]').forEach(el => fix(el.style));
  return unreadable;
}
"""

_REPLACE_SHEET_JS = """
([href, css]) => {
  for (const link of document.querySelectorAll('link[rel~=stylesheet]')) {
    if (link.href !== href) continue;
    const style = document.createElement('style');
    if (link.media) style.media = link.media;
    style.textContent = css;
    link.after(style);
    link.disabled = true;
  }
}
"""

# An absolute box is taken for a panel only when it casts a shadow: without one it
# is usually part of the design.
_HIDE_EMPTY_LAYERS_JS = """
() => {
  const big = (el, side) => {
    const r = el.getBoundingClientRect();
    return r.width >= side && r.height >= side;
  };
  for (const el of document.querySelectorAll('body *')) {
    const cs = getComputedStyle(el);
    if (!(cs.position === 'fixed' || (cs.position === 'absolute' && cs.boxShadow !== 'none'))) continue;
    if (cs.display === 'none' || cs.visibility === 'hidden' || !big(el, 200)) continue;
    if (el.innerText && el.innerText.trim()) continue;
    const media = 'img, video, canvas, svg, iframe, picture';
    const painted = [el, ...el.querySelectorAll('*')].some(n =>
      big(n, 100) && (n.matches(media) || getComputedStyle(n).backgroundImage !== 'none'));
    if (!painted) el.style.setProperty('display', 'none', 'important');
  }
}
"""

_PIN_POSITIONS_JS = """
() => {
  for (const a of document.getAnimations()) { try { a.finish(); } catch (e) {} }
  window.scrollTo({top: 0, left: 0, behavior: 'instant'});
  const fixed = [], sticky = [];
  for (const el of document.querySelectorAll('body *')) {
    const cs = getComputedStyle(el);
    if (cs.position === 'sticky') sticky.push(el);
    else if (cs.position === 'fixed' && cs.display !== 'none' && cs.visibility !== 'hidden') {
      fixed.push([el, el.getBoundingClientRect()]);
    }
  }
  const set = (el, props) => {
    for (const [k, v] of Object.entries(props)) el.style.setProperty(k, v, 'important');
  };
  for (const el of sticky) {
    set(el, {position: 'relative', top: 'auto', bottom: 'auto', left: 'auto', right: 'auto'});
  }
  for (const [el, rect] of fixed) {
    set(el, {position: 'absolute', top: '0px', left: '0px', right: 'auto', bottom: 'auto',
             margin: '0px', transform: 'none', translate: 'none', 'box-sizing': 'border-box',
             width: rect.width + 'px', height: rect.height + 'px'});
    const at = el.getBoundingClientRect();
    set(el, {top: (rect.top - at.top) + 'px', left: (rect.left - at.left) + 'px'});
  }
}
"""


async def hide_empty_layers(page) -> None:
    """Hide floating panels that show nothing: on paper they blank out what is below."""
    await page.evaluate(_HIDE_EMPTY_LAYERS_JS)


def rewrite_viewport_units(css: str, width: int, height: int, base_url: str) -> str:
    """Replace viewport units with pixels and make ``url()`` absolute, so the
    text can move from an external sheet into an inline ``<style>``."""
    bases = {"vmin": min(width, height), "vmax": max(width, height)}

    def to_px(m: re.Match) -> str:
        return f"{float(m[1]) * bases.get(m[2], height) / 100:.2f}px"

    def absolute(m: re.Match) -> str:
        target = m[2]
        if not target or target.startswith(("data:", "#")):
            return m[0]
        return f'url("{urljoin(base_url, target)}")'

    return _CSS_URL.sub(absolute, _VIEWPORT_UNIT.sub(to_px, css))


async def scroll_through(page) -> bool:
    """Scroll to the bottom to trigger lazy content, then back to the top.

    Returns False when the page kept growing until the step limit.
    """
    previous = None
    reached = False
    for _ in range(_MAX_SCROLL_STEPS):
        state = await page.evaluate(_SCROLL_STEP_JS)
        await asyncio.sleep(0.15)
        if not state:
            reached = True
            break
        bottom, height = state
        if bottom >= height - 2 and height == previous:
            await asyncio.sleep(_BOTTOM_WAIT_S)
            if await page.evaluate("document.documentElement.scrollHeight") == height:
                reached = True
                break
        previous = height
    await page.evaluate("window.scrollTo({top: 0, behavior: 'instant'})")
    return reached


async def wait_for_images(page, timeout_ms: int) -> bool:
    await page.evaluate(_EAGER_JS)
    try:
        await page.wait_for_function(_IMAGES_DONE_JS, timeout=min(timeout_ms, 10_000))
    except Exception:
        return False
    return True


async def freeze_layout(page) -> None:
    """Pin viewport units and fixed/sticky elements to their screen geometry."""
    unreadable = await page.evaluate(_FREEZE_CSS_UNITS_JS)
    if unreadable:
        viewport = page.viewport_size or {"width": 1280, "height": 1024}
        for href in unreadable:
            try:
                response = await page.context.request.get(href, timeout=10_000)
                css = await response.text()
                if not _VIEWPORT_UNIT.search(css):
                    continue
                await page.evaluate(
                    _REPLACE_SHEET_JS,
                    [href, rewrite_viewport_units(
                        css, viewport["width"], viewport["height"], href)],
                )
            except Exception as exc:
                log.debug("Could not freeze viewport units of a stylesheet: %s", exc)
    await page.evaluate(_PIN_POSITIONS_JS)
