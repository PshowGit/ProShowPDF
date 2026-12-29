"""Bridge: runs the async engine in a dedicated thread, emits Qt signals.

The GUI talks ONLY to this object. It never touches Playwright or asyncio
directly. All cross-thread communication uses Qt signals (thread-safe).
"""
from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable

from PySide6.QtCore import QObject, Signal

from proshowpdf.core.converter_engine import ConverterEngine
from proshowpdf.core.login_session import LoginError, LoginSession
from proshowpdf.core.models import ConversionSettings, JobResult
from proshowpdf.core.session_store import SessionStore

log = logging.getLogger(__name__)


class ConversionController(QObject):
    """Owns the worker thread + asyncio loop; exposes start()/cancel()."""

    progress = Signal(object, int, int)   # (JobResult, completed, total)
    finished = Signal(list)               # list[JobResult]
    failed = Signal(str)                  # fatal error message
    cancelled = Signal()
    login_opened = Signal()
    login_saved = Signal(str, list)        # (site, warnings)
    login_failed = Signal(str)

    def __init__(
        self,
        sessions: SessionStore | None = None,
        login_factory: Callable[[], LoginSession] = LoginSession,
    ) -> None:
        super().__init__()
        self.sessions = sessions or SessionStore()
        self._login_factory = login_factory
        self._login: LoginSession | None = None
        self._login_lock: asyncio.Lock | None = None
        self._task: asyncio.Task | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._run_task: asyncio.Future | None = None
        self._ready = threading.Event()

    def start_engine(self) -> None:
        """Spin up the background thread hosting the asyncio loop."""
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        self._ready.wait()

    def _run_loop(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._login_lock = asyncio.Lock()
        self._ready.set()
        self._loop.run_forever()

    def start(self, urls: list[str], settings: ConversionSettings,
              custom_filenames: list[str | None] | None = None) -> None:
        """Schedule a batch on the worker loop (returns immediately)."""
        assert self._loop is not None, "engine not started"
        self._run_task = asyncio.run_coroutine_threadsafe(
            self._run(urls, settings, custom_filenames), self._loop
        )

    async def _run(self, urls: list[str], settings: ConversionSettings,
                   custom_filenames: list[str | None] | None = None) -> None:
        self._task = asyncio.current_task()
        engine = ConverterEngine(settings, self.sessions)

        def on_progress(result: JobResult, completed: int, total: int) -> None:
            self.progress.emit(result, completed, total)

        try:
            results = await engine.run(urls, on_progress, custom_filenames)
            self.finished.emit(results)
        except asyncio.CancelledError:
            self.cancelled.emit()
        except Exception as exc:  # noqa: BLE001 — surface any fatal error to UI
            log.exception("Fatal batch error")
            self.failed.emit(str(exc))

    def cancel(self) -> None:
        """Request cooperative cancellation of the running batch."""
        if self._run_task is not None and self._loop is not None:
            self._loop.call_soon_threadsafe(self._run_task.cancel)

    # ---- Login -------------------------------------------------------------
    def _submit(self, coroutine) -> None:
        assert self._loop is not None, "engine not started"
        asyncio.run_coroutine_threadsafe(coroutine, self._loop)

    def start_login(self, url: str) -> None:
        self._submit(self._open_login(url))

    def confirm_login(self, url: str) -> None:
        self._submit(self._confirm_login(url))

    def cancel_login(self) -> None:
        self._submit(self._cancel_login())

    async def _open_login(self, url: str) -> None:
        async with self._login_lock:
            await self._close_login()
            self._login = self._login_factory()
            try:
                await self._login.open(url)
            except Exception as exc:  # noqa: BLE001
                log.warning("Login window failed: %s", type(exc).__name__)
                await self._close_login()
                self.login_failed.emit(
                    str(exc) if isinstance(exc, LoginError)
                    else "Impossibile aprire il browser per l'accesso.")
            else:
                self.login_opened.emit()

    async def _confirm_login(self, url: str) -> None:
        async with self._login_lock:
            if self._login is None:
                self.login_failed.emit("Nessuna finestra di accesso aperta.")
                return
            try:
                state, warnings = await self._login.export()
                site = self.sessions.save(url, state)
            except LoginError as exc:
                self.login_failed.emit(str(exc))
            except Exception as exc:  # noqa: BLE001 — never log the state itself
                log.warning("Saving the session failed: %s", type(exc).__name__)
                self.login_failed.emit("Impossibile salvare la sessione.")
            else:
                self.login_saved.emit(site, warnings)
            finally:
                await self._close_login()

    async def _cancel_login(self) -> None:
        async with self._login_lock:
            await self._close_login()

    async def _close_login(self) -> None:
        if self._login is not None:
            login, self._login = self._login, None
            await login.close()

    async def _stop_all(self) -> None:
        """Cancel the batch and close every browser before the loop stops."""
        if self._task is not None and not self._task.done():
            self._task.cancel()
            await asyncio.wait({self._task}, timeout=8)
        await self._cancel_login()

    def shutdown(self) -> None:
        """Stop the loop and join the thread on app exit."""
        if self._loop is not None and self._loop.is_running():
            try:
                asyncio.run_coroutine_threadsafe(self._stop_all(), self._loop).result(timeout=12)
            except Exception as exc:  # noqa: BLE001 — closing must go on
                log.warning("Shutdown did not complete cleanly: %s", type(exc).__name__)
            self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread is not None:
            self._thread.join(timeout=5)
