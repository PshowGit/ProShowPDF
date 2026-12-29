"""Collect the content images of a page and append them to its PDF.

URLs are gathered from the live page *before* printing (printing re-lays the
page out); files are downloaded afterwards with the page's own cookies, one
image per PDF page, never enlarged beyond its own pixels.

On a product page only the main product's gallery is taken. Elsewhere, what
counts as a content image: at least 200 px on the short side and 60 000 px
in total, no more stretched than 5:1, not in headers, menus, footers, ads,
related products or reviews. Two files are the same picture when their 16x16
colour thumbnails and proportions match; the larger one is kept.
"""
from __future__ import annotations

import asyncio
import base64
import logging
import os
from dataclasses import dataclass
from urllib.parse import parse_qsl, unquote_to_bytes, urlencode, urlsplit, urlunsplit

import fitz

from .dom_scripts import TOKENS_JS
from .product_filter import is_product_page
from .report import PageReport
from .sites import amazon

log = logging.getLogger(__name__)

MIN_SIDE_PX = 200
MIN_AREA_PX = 60_000
MAX_RATIO = 5.0
_MAX_IMAGES = 150
_MAX_THUMB_DIFF = 6.0
_MAX_PAGE_PT = 14_400.0
_PT_PER_PX = 0.75
_SIZE_PARAMS = {"w", "width", "h", "height", "size", "q", "quality", "dpr", "fit", "resize"}

_COLLECT_JS = r"""
(productPage) => {
""" + TOKENS_JS + r"""
  const SKIP = new Set(['related','similar','recommendation','recommendations','recommended',
    'sponsored','upsell','review','reviews','recensione','recensioni','advert','advertisement',
    'adv','ads','ad','comparison','browsinghistory','viewhistory','viewedhistory','breadcrumb','breadcrumbs','icon','icons','logo',
    'avatar','sprite','badge','badges','flag','flags','payment','pixel','tracking','newsletter']);
  const excluded = (el) => {
    if (el.closest('nav, footer, [role=navigation], [data-psp-removed], [data-psp-unrelated]')) return true;
    for (let n = el; n && n !== document.body && n !== document.documentElement; n = n.parentElement) {
      if (n.tagName === 'HEADER' && !n.closest('main, article')) return true;
      // A wrapper of the whole product is not an exclusion, whatever its name.
      if (hasToken(n, SKIP) && !n.querySelector('h1, #productTitle')) return true;
    }
    return false;
  };
  const absolute = (u) => { try { return new URL(u, document.baseURI).href; } catch (e) { return null; } };
  const largest = (srcset) => {
    let best = null, size = -1;
    for (const part of (srcset || '').split(/,(?=\s)|,(?=[^,\s]+\s+[\d.]+[wx])/)) {
      const [url, descriptor] = part.trim().split(/\s+/);
      if (!url) continue;
      const value = parseFloat(descriptor) || 1;
      if (value > size) { best = url; size = value; }
    }
    return best;
  };
  const IMAGE_FILE = /\.(jpe?g|png|webp|avif|gif|svg)($|\?)/i;
  const best = (img) => {
    for (const name of ['data-old-hires', 'data-zoom', 'data-zoom-image', 'data-zoom-src',
                        'data-large', 'data-large-image', 'data-large_image', 'data-full', 'data-hires']) {
      const value = img.getAttribute(name);
      if (value && /^(https?:|\/|data:image)|\.(jpe?g|png|webp|avif)/i.test(value)) return value;
    }
    try {
      const sizes = Object.entries(JSON.parse(img.getAttribute('data-a-dynamic-image')));
      if (sizes.length) return sizes.sort((a, b) => b[1][0] - a[1][0])[0][0];
    } catch (e) {}
    const link = img.closest('a[href]');
    if (link && IMAGE_FILE.test(link.getAttribute('href'))) return link.getAttribute('href');
    const picture = img.closest('picture');
    if (picture) {
      for (const source of picture.querySelectorAll('source')) {
        if (source.media && !matchMedia(source.media).matches) continue;
        const found = largest(source.getAttribute('srcset') || source.getAttribute('data-srcset'));
        if (found) return found;
      }
    }
    return largest(img.getAttribute('srcset') || img.getAttribute('data-srcset')) ||
      img.getAttribute('data-src') || img.getAttribute('data-lazy-src') ||
      img.currentSrc || img.getAttribute('src');
  };

  const galleryWords = new Set(['gallery', 'galleria', 'carousel', 'slider', 'swiper', 'thumbnails']);
  const usable = (u) => u && /^(https?:|data:image)/.test(u) &&
    !(u.startsWith('data:') && u.length < 2000);

  if (productPage) {
    // The main picture is the first large one near the top that sits in a
    // gallery-like box (description pictures can be bigger than it); its
    // gallery is the widest such box that does not also hold the title.
    const words = new Set([...galleryWords, 'images', 'media', 'photos']);
    const boxOf = (img) => {
      let box = null;
      for (let n = img.parentElement; n && n !== document.body; n = n.parentElement) {
        if (n.querySelector('h1')) break;
        if (hasToken(n, words)) box = n;
      }
      return box;
    };
    const large = Array.from(document.images).filter(img => {
      const r = img.getBoundingClientRect();
      return r.width * r.height >= 40000 && r.width <= r.height * 2.5 &&
        r.top + scrollY <= innerHeight * 2 && !excluded(img);
    });
    const main = large.find(boxOf) || large[0];
    const box = main && boxOf(main);
    const images = box ? Array.from(box.querySelectorAll('img')) : (main ? [main] : []);
    return images.filter(img => !excluded(img)).map(img => absolute(best(img))).filter(usable);
  }

  const urls = [];
  const add = (raw) => {
    if (!raw) return;
    // Short data: URLs are lazy-loading placeholders.
    if (raw.startsWith('data:') && raw.length < 2000) return;
    const url = absolute(raw);
    if (url && /^(https?:|data:image)/.test(url)) urls.push(url);
  };
  for (const el of document.querySelectorAll('body *')) {
    if (el.tagName === 'IMG') { if (!excluded(el)) add(best(el)); continue; }
    if (el.tagName === 'VIDEO') { if (!excluded(el)) add(el.getAttribute('poster')); continue; }
    const background = getComputedStyle(el).backgroundImage;
    if (!background || !background.startsWith('url(')) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 200 || r.height < 200 || excluded(el)) continue;
    add(background.slice(4, background.indexOf(')')).replace(/^["']|["']$/g, ''));
  }

  const gallery = Array.from(document.images).filter(img => {
    if (excluded(img)) return false;
    for (let n = img.parentElement; n && n !== document.body; n = n.parentElement) {
      if (hasToken(n, galleryWords)) return true;
    }
    return false;
  }).map(img => absolute(best(img))).filter(usable);
  return {urls, gallery};
}
"""

_DECODE_JS = """
async ([b64, mime]) => {
  const img = new Image();
  img.src = 'data:' + mime + ';base64,' + b64;
  await img.decode();
  const width = img.naturalWidth, height = img.naturalHeight;
  const draw = (w, h) => {
    const canvas = document.createElement('canvas');
    canvas.width = w; canvas.height = h;
    const ctx = canvas.getContext('2d');
    ctx.drawImage(img, 0, 0, w, h);
    return [canvas, ctx];
  };
  // Each cell averages all of its pixels. Letting the canvas shrink the picture
  // samples only a few, and the same one in two sizes then looks different.
  const [, full] = draw(width || 16, height || 16);
  const w = width || 16, h = height || 16;
  const data = full.getImageData(0, 0, w, h).data;
  const sum = new Array(16 * 16 * 3).fill(0), count = new Array(16 * 16).fill(0);
  for (let y = 0; y < h; y++) {
    const row = Math.min(15, y * 16 / h | 0) * 16;
    for (let x = 0; x < w; x++) {
      const cell = row + Math.min(15, x * 16 / w | 0), at = (y * w + x) * 4;
      for (let c = 0; c < 3; c++) sum[cell * 3 + c] += data[at + c];
      count[cell]++;
    }
  }
  const thumb = sum.map((v, i) => Math.round(v / (count[i / 3 | 0] || 1)));
  let converted = null;
  if (mime !== 'image/jpeg' && mime !== 'image/png' && width && height) {
    const [canvas, ctx] = draw(width, height);
    const pixels = ctx.getImageData(0, 0, width, height).data;
    let alpha = false;
    for (let i = 3; i < pixels.length; i += 4) if (pixels[i] < 255) { alpha = true; break; }
    converted = canvas.toDataURL(alpha ? 'image/png' : 'image/jpeg', 0.92).split(',')[1];
  }
  return {width, height, thumb, converted};
}
"""


@dataclass
class ContentImage:
    data: bytes
    width: int
    height: int
    thumb: list[int]


def _sniff(data: bytes) -> str | None:
    head = data[:256]
    if head.startswith(b"\xff\xd8"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG"):
        return "image/png"
    if head.startswith(b"GIF8"):
        return "image/gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head[4:12] in (b"ftypavif", b"ftypavis"):
        return "image/avif"
    if head.lstrip().startswith((b"<svg", b"<?xml", b"<!DOCTYPE svg")):
        return "image/svg+xml"
    return None


def _url_key(url: str) -> str:
    if url.startswith("data:"):
        return url
    parts = urlsplit(url)
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query) if k.lower() not in _SIZE_PARAMS])
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, ""))


def fits(width: int, height: int) -> bool:
    if min(width, height) < MIN_SIDE_PX or width * height < MIN_AREA_PX:
        return False
    return max(width, height) / min(width, height) <= MAX_RATIO


def same_picture(a: ContentImage, b: ContentImage) -> bool:
    if abs(a.width / a.height - b.width / b.height) > 0.03 * (b.width / b.height):
        return False
    diff = sum(abs(x - y) for x, y in zip(a.thumb, b.thumb)) / max(len(a.thumb), 1)
    return diff < _MAX_THUMB_DIFF


def deduplicate(images: list[ContentImage]) -> list[ContentImage]:
    """Keep the first position of each picture, at its largest size."""
    kept: list[ContentImage] = []
    for image in images:
        for i, other in enumerate(kept):
            if same_picture(image, other):
                if image.width * image.height > other.width * other.height:
                    kept[i] = image
                break
        else:
            kept.append(image)
    return kept


def _unique(urls: list[str]) -> list[str]:
    found: dict[str, str] = {}
    for raw in urls:
        full = amazon.full_size_image(raw)
        found.setdefault(_url_key(full), full)
    return list(found.values())


async def collect_image_urls(
    page, url: str, report: PageReport | None = None
) -> tuple[list[str], int]:
    """Return the image URLs in page order and the size of the gallery on screen."""
    if await is_product_page(page, url):
        if amazon.is_amazon(url):
            urls = _unique(await amazon.gallery_images(page))
        else:
            urls = _unique(await page.evaluate(_COLLECT_JS, True))
        if not urls and report is not None:
            report.warn("Galleria del prodotto non riconosciuta: nessuna immagine allegata.")
        return urls, len(urls)
    found = await page.evaluate(_COLLECT_JS, False)
    return _unique(found["urls"]), len(_unique(found["gallery"]))


async def _download(context, url: str, referer: str, timeout_ms: int) -> bytes:
    if url.startswith("data:"):
        header, _, payload = url.partition(",")
        raw = unquote_to_bytes(payload)
        return base64.b64decode(raw) if header.endswith(";base64") else raw
    for attempt in (1, 2):
        response = await context.request.get(
            url, headers={"Referer": referer}, timeout=timeout_ms)
        if response.status not in (429, 503) or attempt == 2:
            break
        try:
            wait = float(response.headers.get("retry-after", "2"))
        except ValueError:
            wait = 2.0
        await asyncio.sleep(min(wait, 10.0))
    if not response.ok:
        raise OSError(f"HTTP {response.status}")
    return await response.body()


async def download_images(page, urls: list[str], timeout_ms: int, report: PageReport) -> list[ContentImage]:
    """Download and decode; failures are counted, never fatal."""
    if len(urls) > _MAX_IMAGES:
        report.warn(f"Troppe immagini: considerate le prime {_MAX_IMAGES} di {len(urls)}.")
        urls = urls[:_MAX_IMAGES]
    context, referer = page.context, page.url
    limit = asyncio.Semaphore(4)

    async def fetch(url: str) -> bytes | None:
        async with limit:
            try:
                return await _download(context, url, referer, min(timeout_ms, 20_000))
            except Exception as exc:  # noqa: BLE001 — counted below
                log.debug("Image download failed: %s", type(exc).__name__)
                return None

    files = await asyncio.gather(*(fetch(u) for u in urls))
    # Decoded on a blank page: the site's content policy does not apply there.
    decoder = await context.new_page()
    images: list[ContentImage] = []
    try:
        for data in files:
            mime = _sniff(data) if data else None
            if mime is None:
                report.images_failed += 1
                continue
            try:
                info = await decoder.evaluate(
                    _DECODE_JS, [base64.b64encode(data).decode("ascii"), mime])
            except Exception:  # noqa: BLE001 — corrupt or unsupported file
                report.images_failed += 1
                continue
            if fits(info["width"], info["height"]):
                if info["converted"]:
                    data = base64.b64decode(info["converted"])
                images.append(ContentImage(data, info["width"], info["height"], info["thumb"]))
    finally:
        await decoder.close()
    kept = deduplicate(images)
    log.info("Images kept: %s", ", ".join(f"{i.width}x{i.height}" for i in kept))
    return kept


def append_videos(pdf_path: str, previews: list[tuple[ContentImage, str, str]]) -> None:
    """One page per video: its preview and a caption, all of it a link."""
    tmp = pdf_path + ".vid"
    with fitz.open(pdf_path) as doc:
        for image, title, link in previews:
            width = min(image.width * _PT_PER_PX, 960.0)
            height = width * image.height / image.width
            page = doc.new_page(width=width, height=height + 36)
            page.insert_image(fitz.Rect(0, 0, width, height), stream=image.data)
            caption = f"Guarda il video: {title}" if title else "Guarda il video"
            page.insert_textbox(
                fitz.Rect(8, height + 8, width - 8, height + 34),
                caption.encode("latin-1", "replace").decode("latin-1")[:90],
                fontsize=13, color=(0, 0.3, 0.8))
            page.insert_link({"kind": fitz.LINK_URI, "from": page.rect, "uri": link})
        doc.save(tmp, garbage=1, deflate=True)
    os.replace(tmp, pdf_path)


def append_images(pdf_path: str, images: list[ContentImage]) -> None:
    """One page per image, sized to the image's own pixels."""
    tmp = pdf_path + ".img"
    with fitz.open(pdf_path) as doc:
        for image in images:
            k = min(_PT_PER_PX, _MAX_PAGE_PT / max(image.width, image.height))
            page = doc.new_page(width=image.width * k, height=image.height * k)
            page.insert_image(page.rect, stream=image.data)
        doc.save(tmp, garbage=1, deflate=True)
    os.replace(tmp, pdf_path)
