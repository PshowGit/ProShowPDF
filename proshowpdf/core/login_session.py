"""A visible browser window in which the user logs in by hand.

It uses a throwaway profile of its own (never the personal Chrome/Edge one),
deleted as soon as the login state has been exported. Automation is not hidden:
some providers, Google among them, may refuse the login.
"""
from __future__ import annotations

import asyncio
import logging
import os
import shutil
import tempfile
from pathlib import Path

from playwright.async_api import async_playwright

from .browser_pool import VISIBLE_ARGS, VISIBLE_CHANNELS

log = logging.getLogger(__name__)

# What storage_state() does not carry over to the conversions.
_UNSAVED_JS = """
async () => ({
  session: sessionStorage.length > 0,
  indexed: indexedDB.databases ? (await indexedDB.databases()).length > 0 : false,
})
"""


class LoginError(Exception):
    """The login could not be captured; the message is meant for the user."""


def default_profile_root() -> Path:
    base = os.environ.get("LOCALAPPDATA", str(Path.home()))
    return Path(base) / "ProShowPDF" / "login-profiles"


class LoginSession:
    def __init__(self, profile_root: Path | None = None, *, headless: bool = False) -> None:
        self._root = Path(profile_root or default_profile_root())
        self._headless = headless
        self._profile: str | None = None
        self._pw = None
        self._context = None
        self._closed = False

    async def open(self, url: str) -> None:
        self._root.mkdir(parents=True, exist_ok=True)
        # A crash may have left an earlier profile, with its login data, behind.
        for leftover in self._root.iterdir():
            shutil.rmtree(leftover, ignore_errors=True)
        self._profile = tempfile.mkdtemp(dir=self._root)
        self._pw = await async_playwright().start()
        channels = (None,) if self._headless else VISIBLE_CHANNELS
        for channel in channels:
            try:
                self._context = await self._pw.chromium.launch_persistent_context(
                    self._profile, channel=channel, headless=self._headless,
                    no_viewport=True, args=VISIBLE_ARGS)
                break
            except Exception as exc:
                log.info("Login browser channel %s failed: %s", channel, type(exc).__name__)
        if self._context is None:
            raise LoginError("Impossibile aprire il browser per l'accesso.")
        self._context.on("close", lambda *_: setattr(self, "_closed", True))
        page = self._context.pages[0] if self._context.pages else await self._context.new_page()
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        except Exception as exc:
            # The window is open: the user can still type the address.
            log.info("Login page did not load: %s", type(exc).__name__)

    async def export(self) -> tuple[dict, list[str]]:
        """Return the login state and warnings about what it cannot carry."""
        if self._context is None or self._closed:
            raise LoginError(
                "La finestra di accesso è stata chiusa: riaprila e conferma "
                "senza chiuderla.")
        warnings = await self._unsaved_warnings()
        try:
            state = await self._context.storage_state()
        except Exception as exc:
            raise LoginError("Impossibile leggere la sessione dal browser.") from exc
        if not state.get("cookies") and not state.get("origins"):
            raise LoginError("Il sito non ha salvato alcun dato di accesso.")
        return state, warnings

    async def _unsaved_warnings(self) -> list[str]:
        session = indexed = False
        for page in self._context.pages:
            try:
                found = await page.evaluate(_UNSAVED_JS)
            except Exception:
                continue
            session = session or found["session"]
            indexed = indexed or found["indexed"]
        names = [n for n, used in (("sessionStorage", session), ("IndexedDB", indexed)) if used]
        if not names:
            return []
        return [f"Il sito usa {' e '.join(names)}, che non viene salvato: se nelle "
                "conversioni l'accesso non risulta, questo sito non è supportato."]

    async def close(self) -> None:
        """Close the window and delete the temporary profile."""
        try:
            if self._context is not None:
                await self._context.close()
        except Exception as exc:
            log.info("Closing the login window: %s", type(exc).__name__)
        finally:
            self._context = None
            if self._pw is not None:
                await self._pw.stop()
                self._pw = None
            if self._profile is not None:
                await self._delete_profile()

    async def _delete_profile(self) -> None:
        # Chrome may hold its files for a moment after closing.
        for _ in range(10):
            shutil.rmtree(self._profile, ignore_errors=True)
            if not os.path.exists(self._profile):
                break
            await asyncio.sleep(0.3)
        else:
            log.warning("The temporary login profile could not be deleted: %s", self._profile)
        self._profile = None
