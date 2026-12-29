"""Manages a single Chromium instance and per-URL isolated contexts.

The browser is deliberately not disguised: it sends its own User-Agent and
reports itself as automated. A site that refuses it gets a clear error.
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from playwright.async_api import Browser, Playwright, async_playwright

from .models import ConversionSettings

log = logging.getLogger(__name__)

VIEWPORT_HEIGHT = 1024
# The login window uses the user's own browser when there is one; None is the
# bundled Chromium.
VISIBLE_CHANNELS = ("chrome", "msedge", None)
# It renders through the graphics driver, and an old one can hang
# the whole PC.
VISIBLE_ARGS = ["--disable-gpu"]


class BrowserPool:
    """Owns the Playwright driver and one reusable Chromium browser."""

    def __init__(self, settings: ConversionSettings) -> None:
        self._settings = settings
        self._pw: Playwright | None = None
        self._browser: Browser | None = None

    async def start(self) -> None:
        self._pw = await async_playwright().start()
        self._browser = await self._pw.chromium.launch(headless=True)
        log.info("Chromium launched")

    @asynccontextmanager
    async def new_page(self, storage_state: dict | None = None):
        """Yield a fresh page in an isolated context; always tears down."""
        assert self._browser is not None, "BrowserPool not started"
        context = await self._browser.new_context(
            viewport={"width": self._settings.width_px, "height": VIEWPORT_HEIGHT},
            device_scale_factor=self._settings.device_scale_factor,
            locale=self._settings.locale,
            color_scheme=self._settings.color_scheme,
            # Frozen stylesheets are re-inserted as inline <style>.
            bypass_csp=True,
            storage_state=storage_state,
        )
        try:
            yield await context.new_page()
        finally:
            await context.close()

    async def close(self) -> None:
        """Close browser and driver; safe to call multiple times."""
        try:
            if self._browser is not None:
                await self._browser.close()
                self._browser = None
        finally:
            if self._pw is not None:
                await self._pw.stop()
                self._pw = None
        log.info("Chromium closed")
