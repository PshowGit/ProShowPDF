"""Per-page conversion: load, clear the way, load everything, render the PDF."""
from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import TimeoutError as PlaywrightTimeout

from .cookie_banner import (
    dismiss_cookie_banner,
    remove_blocking_overlays,
    remove_floating_widgets,
)
from .errors import (
    BlockedError,
    ConversionTimeoutError,
    IncompletePageError,
    LoginRequiredError,
    NavigationError,
    OutputError,
    RenderError,
)
from .expander import expand_hidden_content
from .images import append_images, append_videos, collect_image_urls, download_images
from .login_detection import is_login_wall, looks_signed_out
from .models import ConversionSettings
from .naming import build_pdf_name, resolve_collision, sanitize_filename
from .page_layout import (
    HEIGHT_JS,
    freeze_layout,
    hide_empty_layers,
    scroll_through,
    wait_for_images,
)
from .pdf_postprocess import finalize_pdf
from .product_filter import keep_only_product, mark_unrelated
from .report import PageReport
from .sites import amazon
from .url_utils import navigated_away as _navigated_away

# Substrings in a Playwright error that indicate a filesystem write failure
# rather than a rendering problem (so we can classify it as OutputError).
_OUTPUT_ERROR_HINTS = ("enoent", "eacces", "eperm", "enospc", "failed to write")

log = logging.getLogger(__name__)

def compute_pdf_height(measured: int, min_height: int) -> int:
    """Clamp a measured scrollHeight to at least `min_height`."""
    return max(int(measured), min_height)


async def _wait_settled(page, timeout_ms: int) -> None:
    """Wait for the page to go quiet again (e.g. after a consent reload)."""
    try:
        await page.wait_for_load_state(
            "networkidle", timeout=min(timeout_ms, 10_000)
        )
    except PlaywrightTimeout:
        log.debug("networkidle wait timed out after banner dismissal")
    await asyncio.sleep(0.3)


# Markers of an anti-bot interstitial (Cloudflare "Just a moment…", CAPTCHA
# walls). We only ever wait: solving it is left to the user.
_CHALLENGE_TITLES = ["just a moment", "robot check", "attention required"]
_CHALLENGE_TEXTS = [
    "performing security verification",
    "checking your browser",
    "verifying you are",
    "verifica di sicurezza",
    "inserisci i caratteri",
    "enter the characters you see",
]
_CHALLENGE_JS = """
([titles, texts]) => {
  const title = document.title.toLowerCase();
  if (titles.some(m => title.includes(m))) return true;
  const body = (document.body ? document.body.innerText : '').toLowerCase();
  // A real page that merely mentions these words is much longer than a wall.
  if (body.length > 1500) return false;
  return texts.some(m => body.includes(m)) || !!document.querySelector(
    'form[action*="validateCaptcha"], #captchacharacters, #challenge-form, #challenge-running');
}
"""
_CHALLENGE_BUDGET_S = 25.0
_BLOCKING_STATUSES = (403, 429, 503)


async def _await_challenge_cleared(page, budget_s: float) -> str:
    """Return "none", "cleared" (a challenge went away) or "blocked"."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + budget_s
    seen = False
    while True:
        try:
            present = await page.evaluate(
                _CHALLENGE_JS, [_CHALLENGE_TITLES, _CHALLENGE_TEXTS])
        except PlaywrightError:
            present = seen  # navigating: ask again
        if not present:
            return "cleared" if seen else "none"
        seen = True
        if loop.time() >= deadline:
            return "blocked"
        await asyncio.sleep(1.0)


def _login_required(has_session: bool) -> LoginRequiredError:
    if has_session:
        return LoginRequiredError(
            "La sessione salvata è scaduta: usa di nuovo «Accedi al sito» e riprova.")
    return LoginRequiredError("La pagina richiede l'accesso: usa «Accedi al sito» e riprova.")


async def _open(
    page, url: str, settings: ConversionSettings, report: PageReport,
    has_session: bool = False,
) -> None:
    """Navigate and refuse to go on when the site did not serve the page."""
    response = await page.goto(
        url, wait_until="domcontentloaded", timeout=settings.timeout_ms)
    status = response.status if response else 200
    budget = min(settings.timeout_ms / 1000, _CHALLENGE_BUDGET_S)
    challenge = await _await_challenge_cleared(page, budget)
    if challenge == "blocked":
        raise BlockedError(
            "Il sito mostra un controllo anti-bot o un CAPTCHA, che il programma non aggira. "
            "Riprova più tardi.")
    if status == 401:
        raise _login_required(has_session)
    if challenge == "none":
        if status in _BLOCKING_STATUSES:
            raise BlockedError(f"Il sito ha rifiutato la richiesta (HTTP {status}).")
        if status >= 400:
            report.warn(f"La pagina ha risposto HTTP {status}: controlla il contenuto.")
    await _wait_settled(page, settings.timeout_ms)
    if await is_login_wall(page, url):
        raise _login_required(has_session)


async def _clear_overlays(
    page, url: str, settings: ConversionSettings, report: PageReport,
    has_session: bool,
) -> None:
    target_url = page.url
    if await dismiss_cookie_banner(page):
        # Accepting can reload the page or load deferred content; wait
        # for it to settle, then sweep again for banners shown after.
        await _wait_settled(page, settings.timeout_ms)
        await dismiss_cookie_banner(page)
    # Generic catch-all for anything the semantic clicks missed (consent
    # walls in any language, region/welcome dialogs blocking the page).
    if await remove_blocking_overlays(page):
        await _wait_settled(page, settings.timeout_ms)
    # Safety net: if a misfired consent click navigated off the target
    # page (e.g. a policy link), restore it and only strip overlays,
    # which never navigate, so we still render the intended page.
    if _navigated_away(page.url, target_url):
        log.debug("Banner click left %s; restoring %s", page.url, url)
        await _open(page, url, settings, report, has_session)
        await remove_blocking_overlays(page)


async def _load_everything(page, settings: ConversionSettings, report: PageReport) -> None:
    """Trigger lazy content and wait for images and fonts."""
    if not await scroll_through(page):
        report.warn("La pagina carica contenuti senza fine: convertita fino al punto raggiunto.")
    if not await wait_for_images(page, settings.timeout_ms):
        report.warn("Alcune immagini non hanno finito di caricarsi.")
    try:
        await page.wait_for_function("document.fonts.ready", timeout=5000)
    except PlaywrightTimeout:
        log.debug("fonts.ready timed out")


async def _expand(
    page, url: str, settings: ConversionSettings, report: PageReport,
    has_session: bool,
) -> None:
    if not await expand_hidden_content(page, report):
        # A click escaped the page: start over, revealing without clicks only.
        await _open(page, url, settings, report, has_session)
        if settings.handle_cookie_banners:
            await _clear_overlays(page, url, settings, report, has_session)
        await _load_everything(page, settings, report)
        await expand_hidden_content(page, report, clicks=False)
        report.warn("Un clic ha lasciato la pagina: alcune sezioni potrebbero non essere espanse.")
    # What just appeared may bring lazy images of its own.
    await _load_everything(page, settings, report)


async def _attach_images(
    page, pdf_path: str, urls: list[str], gallery: int,
    settings: ConversionSettings, report: PageReport,
) -> None:
    report.images_gallery = gallery
    try:
        images = await download_images(page, urls, settings.timeout_ms, report)
        if images:
            await asyncio.to_thread(append_images, pdf_path, images)
        report.images_attached = len(images)
    except Exception as exc:  # noqa: BLE001 — the page itself is already saved
        log.warning("Attaching images failed: %s", type(exc).__name__)
        report.warn("Le immagini non sono state allegate.")
    if report.images_failed:
        report.warn(f"Immagini non scaricate: {report.images_failed}.")


async def _attach_videos(
    page, pdf_path: str, url: str, videos: list[dict],
    settings: ConversionSettings, report: PageReport,
) -> None:
    previews = []
    for video in videos:
        found = await download_images(page, [video["poster"]], settings.timeout_ms, PageReport())
        if found:
            previews.append((found[0], video["title"], amazon.video_link(video["url"], url)))
    if previews:
        await asyncio.to_thread(append_videos, pdf_path, previews)
    if len(previews) < len(videos):
        report.warn(f"Video senza anteprima: {len(videos) - len(previews)}.")


_TOO_WIDE_JS = """
(width) => {
  const hidden = [document.documentElement, document.body]
    .some(e => ['hidden', 'clip'].includes(getComputedStyle(e).overflowX));
  return !hidden && document.documentElement.scrollWidth > width + 8;
}
"""


async def convert_page(
    page,
    url: str,
    settings: ConversionSettings,
    custom_filename: str | None = None,
    report: PageReport | None = None,
    has_session: bool = False,
) -> str:
    """Convert one page to a single-page PDF; return the written file path."""
    report = report if report is not None else PageReport()
    output_dir = settings.output_dir
    if not os.path.isdir(output_dir) or not os.access(output_dir, os.W_OK):
        raise OutputError(f"Output directory not writable: {output_dir}")
    try:
        await page.emulate_media(media="screen")
        await _open(page, url, settings, report, has_session)
        if settings.handle_cookie_banners:
            await _clear_overlays(page, url, settings, report, has_session)
        if has_session and await looks_signed_out(page):
            report.warn(
                "La sessione salvata non sembra più valida: il PDF potrebbe mostrare "
                "la pagina senza accesso.")
        # Widgets are swept twice: chat/support scripts often mount their
        # bubble late, after load and scrolling.
        if settings.remove_widgets:
            await remove_floating_widgets(page)
        problem = await amazon.page_problem(page, url)
        if problem:
            raise IncompletePageError(problem)
        await _load_everything(page, settings, report)
        if settings.expand_hidden:
            await _expand(page, url, settings, report, has_session)
        if settings.product_only:
            await keep_only_product(page, url, report)
            await _load_everything(page, settings, report)
        if settings.remove_widgets:
            await remove_floating_widgets(page)
            await hide_empty_layers(page)
        # Gathered now: printing re-lays the page out.
        image_urls: list[str] = []
        gallery = 0
        if settings.attach_images:
            await mark_unrelated(page, url)
            image_urls, gallery = await collect_image_urls(page, url, report)
        videos = await amazon.videos(page) if amazon.is_product_url(url) else []
        await freeze_layout(page)

        if await page.evaluate(_TOO_WIDE_JS, settings.width_px) is True:
            report.warn(
                f"La pagina è più larga di {settings.width_px} px: aumenta «Larghezza PDF».")
        measured = await page.evaluate(HEIGHT_JS)
        height = compute_pdf_height(measured or 0, settings.min_height_px)

        if custom_filename:
            filename = sanitize_filename(custom_filename) + ".pdf"
        else:
            filename = build_pdf_name(await page.title(), url)
        target = resolve_collision(
            Path(settings.output_dir) / filename, settings.conflict_policy
        )

        await page.pdf(
            path=str(target),
            width=f"{settings.width_px}px",
            height=f"{height}px",
            print_background=True,
            margin={"top": "0", "right": "0", "bottom": "0", "left": "0"},
            scale=1.0,
        )
        scale = await asyncio.to_thread(finalize_pdf, str(target))
        if scale is None:
            report.warn("Il PDF non è stato rifinito: controlla pagine e dimensioni.")
        elif scale < 1.0:
            report.warn(
                f"Pagina molto alta: ridotta al {scale:.0%} (testo ancora selezionabile, "
                "usa lo zoom).")
        if settings.attach_images:
            # Opening the viewer changes the page, so only once it is printed.
            if amazon.is_product_url(url):
                extra = await amazon.viewer_images(page)
                log.info("Amazon gallery: %d in the page, %d in the viewer",
                         len(image_urls), len(extra))
                # The page's own list may hold smaller copies of the same pictures.
                if len(extra) < len(image_urls):
                    extra = list(dict.fromkeys(extra + image_urls))
                image_urls = extra or image_urls
                gallery = len(image_urls)
            await _attach_images(page, str(target), image_urls, gallery, settings, report)
        if videos:
            await _attach_videos(page, str(target), url, videos, settings, report)
        return str(target)
    except PlaywrightTimeout as exc:
        raise ConversionTimeoutError(str(exc)) from exc
    except PlaywrightError as exc:
        message = str(exc)
        lowered = message.lower()
        if any(hint in lowered for hint in _OUTPUT_ERROR_HINTS):
            raise OutputError(message) from exc
        if "net::" in message or "navigat" in lowered:
            raise NavigationError(message) from exc
        raise RenderError(message) from exc
