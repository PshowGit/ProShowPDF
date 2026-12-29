"""Amazon product pages."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

_HOST = re.compile(r"(^|\.)amazon\.[a-z]{2,3}(\.[a-z]{2})?$")
_PRODUCT_PATH = re.compile(r"/(dp|gp/product)/[A-Z0-9]{10}(/|$)")


# Sections around a product that are not about it. Written from Amazon's usual
# element ids, not yet checked against a saved copy of the live page.
NON_PRODUCT_SELECTORS = [
    "#navbar", "#nav-main", "#nav-subnav", "#navFooter", "#rhf",
    "#wayfinding-breadcrumbs_feature_div",
    "#sims-consolidated-1_feature_div", "#sims-consolidated-2_feature_div",
    "#sponsoredProducts_feature_div", "#sponsoredProducts2_feature_div",
    "[id^='sp_detail']", "#similarities_feature_div", "#valuePick_feature_div",
    "#sims-fbt", "#HLCXComparisonWidget_feature_div", "#product-comparison_feature_div",
    "#reviewsMedley", "#customerReviews", "#ask-dp-search_feature_div",
    "#ask_feature_div", "#ad-endcap", "#DAsims", "[id^='ape_']",
    "#nav-upnav", "#certifiedRefurbishedVersion",
    # Above the product itself there are only banners and other people's offers.
    "#dp :has(~ #ppd)", "#dp > :has(~ #dp-container)",
    "#attach-desktop-sideSheet",
    "#va-related-videos-widget_feature_div",
    # Popups left open over the page (customer photos and videos, offers).
    ".a-popover", ".a-modal-scroller", "#a-popover-lgtbox",
]


# "name._AC_SX342_.jpg" is a resized copy of "name.jpg".
_IMAGE_MODIFIERS = re.compile(r"\._[^/]*_(?=\.(jpg|jpeg|png|gif|webp)$)", re.I)
_IMAGE_HOST = re.compile(r"(^|\.)(media-amazon|images-amazon|ssl-images-amazon)\.com$")


# Sections known only by their title. Amazon's videos mix in third-party reviews.
NON_PRODUCT_HEADINGS = ["video dei prodotti", "product videos"]


# The page's inline script lists every picture of the selected variant, including
# those hidden behind the "4+" thumbnail. Videos are not part of that list.
_GALLERY_JS = r"""
() => {
  for (const script of document.scripts) {
    const text = script.textContent;
    const list = /['"]colorImages['"]\s*:\s*\{\s*['"]initial['"]\s*:\s*\[/.exec(text);
    if (!list) continue;
    const start = list.index + list[0].length - 1;
    for (let i = start, depth = 0; i < text.length; i++) {
      if (text[i] === '[') depth++;
      else if (text[i] === ']' && --depth === 0) {
        try {
          const urls = JSON.parse(text.slice(start, i + 1))
            .map(image => image.hiRes || image.large).filter(Boolean);
          if (urls.length) return urls;
        } catch (e) {}
        break;
      }
    }
    // Not valid JSON after all: take the addresses one by one.
    const hi = Array.from(text.slice(start).matchAll(/"hiRes"\s*:\s*"([^"]+)"/g), m => m[1]);
    if (hi.length) return hi;
  }
  return Array.from(document.querySelectorAll('#altImages li.imageThumbnail img'))
    .map(img => img.src).filter(Boolean);
}
"""


async def gallery_images(page) -> list[str]:
    """Full-size URLs of the main product's gallery, in order."""
    return [full_size_image(url) for url in await page.evaluate(_GALLERY_JS)]


# The thumbnails of the page stop at "9+": the viewer that opens on the main
# picture has them all.
_VIEWER_JS = r"""
async () => {
  const main = document.querySelector('#imgTagWrapperId img, #landingImage');
  if (!main) return [];
  const pause = (ms) => new Promise(done => setTimeout(done, ms));
  main.click();
  for (let i = 0; i < 50 && !document.querySelector('#ivThumbs .ivThumb'); i++) await pause(100);
  // A thumbnail is a different, small file: the full picture is the one shown
  // large after clicking it.
  const shown = () => {
    const img = document.querySelector('#ivLargeImage img');
    const src = img ? img.src : '';
    return /\/images\/I\//.test(src) ? src : '';
  };
  const urls = [];
  const thumbs = Array.from(document.querySelectorAll('#ivThumbs .ivThumb'))
    .filter(t => !/video/i.test(t.className));
  for (let i = 0; i < thumbs.length; i++) {
    const before = shown();
    thumbs[i].click();
    // The first one is usually on show already.
    for (let n = 0; n < (i ? 30 : 5) && (!shown() || shown() === before); n++) await pause(100);
    await pause(200);
    const large = shown();
    if (large && !urls.includes(large)) { urls.push(large); continue; }
    const painted = getComputedStyle(thumbs[i].querySelector('.ivThumbImage') || thumbs[i]).backgroundImage;
    const found = /url\("?(.*?)"?\)/.exec(painted);
    if (found) urls.push(found[1]);
  }
  return urls;
}
"""


async def viewer_images(page) -> list[str]:
    """Full-size URLs of every picture the image viewer offers."""
    try:
        urls = await page.evaluate(_VIEWER_JS)
    except Exception:  # noqa: BLE001 — the list read from the page is still there
        return []
    return list(dict.fromkeys(full_size_image(url) for url in urls))


# Lists of other products and video players below the product. Hidden before the
# generic filter, so that the wrappers they leave empty are collapsed too.
_CLEAN_JS = """
() => {
  const own = '#ppd, [id^=aplus], .aplus';
  const guard = own + ', #productTitle, #dp-container, table';
  // The whole box of the widget, without taking in any text around it.
  const box = (el) => {
    while (el.parentElement && el.parentElement !== document.body) {
      const up = el.parentElement;
      if (up.id === 'dp' || up.matches('#dp-container') || up.querySelector(guard)) break;
      if (up.textContent.trim().length > el.textContent.trim().length + 200) break;
      el = up;
    }
    return el;
  };
  const hide = (el) => {
    el.setAttribute('data-psp-removed', '');
    el.style.setProperty('display', 'none', 'important');
  };
  if (!document.querySelector('#productTitle')) return;
  for (const list of document.querySelectorAll('.a-carousel-container, [class*=carousel i]')) {
    if (!list.closest(own) && !list.querySelector(own + ', #productTitle') &&
        list.querySelector('.a-price, .a-color-price')) hide(box(list));
  }
  for (const player of document.querySelectorAll('video, .video-js, .vse-video-player')) {
    if (!player.closest(own)) hide(box(player));
  }
}
"""


async def hide_related(page) -> None:
    await page.evaluate(_CLEAN_JS)


# The videos of the product's own gallery, as listed in the page's data.
_VIDEOS_JS = r"""
() => {
  const found = [];
  for (const script of document.scripts) {
    const text = script.textContent;
    for (const list of text.matchAll(/"videos"\s*:\s*\[/g)) {
      const start = list.index + list[0].length - 1;
      for (let i = start, depth = 0; i < text.length; i++) {
        if (text[i] === '[') depth++;
        else if (text[i] === ']' && --depth === 0) {
          try {
            for (const v of JSON.parse(text.slice(start, i + 1))) {
              const poster = v.slateUrl || v.thumbUrl || v.imageUrl;
              if (v.url && poster) found.push({url: v.url, poster, title: v.title || ''});
            }
          } catch (e) {}
          break;
        }
      }
    }
  }
  if (found.length) return found;
  // No data: the thumbnails still show what each video looks like.
  return Array.from(document.querySelectorAll('#altImages li.videoThumbnail img'))
    .map(img => ({url: '', poster: img.src, title: ''}));
}
"""


async def videos(page) -> list[dict]:
    """``url``, ``poster`` and ``title`` of each product video."""
    found: dict[str, dict] = {}
    for video in await page.evaluate(_VIDEOS_JS):
        video["poster"] = full_size_image(video["poster"])
        found.setdefault(video["url"] or video["poster"], video)
    return list(found.values())


def video_link(video_url: str, page_url: str) -> str:
    """A link that plays in any browser: the file itself only if it is an MP4."""
    if urlsplit(video_url).path.lower().endswith(".mp4"):
        return video_url
    asin = _PRODUCT_PATH.search(urlsplit(page_url).path)
    if not asin:
        return page_url
    parts = urlsplit(page_url)
    return f"{parts.scheme}://{parts.netloc}{asin[0].rstrip('/')}"


def full_size_image(url: str) -> str:
    """The original file behind a resized Amazon image URL."""
    if not _IMAGE_HOST.search(urlsplit(url).hostname or ""):
        return url
    return _IMAGE_MODIFIERS.sub("", url)


def is_amazon(url: str) -> bool:
    return bool(_HOST.search(urlsplit(url).hostname or ""))


def is_product_url(url: str) -> bool:
    return is_amazon(url) and bool(_PRODUCT_PATH.search(urlsplit(url).path))


async def page_problem(page, url: str) -> str | None:
    """Why the loaded page cannot stand for the requested product, or None.

    Amazon can answer an automated browser with HTTP 200, the right title and
    no product on the page.
    """
    if not is_product_url(url):
        return None
    if await page.evaluate("() => !!document.querySelector('#productTitle, #title')"):
        return None
    return (
        "Amazon ha restituito la pagina senza la scheda del prodotto. "
        "Riprova più tardi oppure dopo «Accedi al sito»."
    )
