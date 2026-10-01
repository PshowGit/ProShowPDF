"""In-app update: download the Inno Setup installer, verify it, launch it.

No Qt here. The GUI (`proshowpdf.ui.update_flow`) owns dialogs and threads; this
module owns network, integrity and process launch. `Updater` takes a list of
verifiers (each `(path, release) -> None`, raising `UpdateError`), so a
code-signing check can be appended later without touching the download flow.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import ContextManager, Protocol

from proshowpdf.update_checker import ReleaseInfo

log = logging.getLogger(__name__)

_TRUSTED_HOST = "github.com"
_UNINSTALLER = "unins000.exe"
_CHUNK = 256 * 1024
_TIMEOUT_S = 30
# /relaunch=1 is handled by installer.iss; the setup closes the old exe itself.
_INSTALLER_ARGS = ("/SILENT", "/NORESTART", "/relaunch=1")
_DETACHED_PROCESS = 0x00000008
_CREATE_NEW_PROCESS_GROUP = 0x00000200

ProgressCallback = Callable[[int, int], None]
CancelCheck = Callable[[], bool]
Verifier = Callable[[Path, ReleaseInfo], None]


class _Response(Protocol):
    def read(self, n: int) -> bytes: ...


Opener = Callable[[str], ContextManager[_Response]]


class UpdateError(Exception):
    """Any failure of the update flow; the app keeps running the current version."""


class UpdateCancelled(UpdateError):
    """The user cancelled the download."""


class _HttpsOnlyRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        if urllib.parse.urlparse(newurl).scheme != "https":
            raise UpdateError("download redirected to a non-HTTPS URL")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open_https(url: str) -> ContextManager[_Response]:
    opener = urllib.request.build_opener(_HttpsOnlyRedirects)
    request = urllib.request.Request(url, headers={"User-Agent": "ProShowPDF"})
    return opener.open(request, timeout=_TIMEOUT_S)


def _require_trusted_url(url: str) -> None:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != _TRUSTED_HOST:
        raise UpdateError(f"untrusted download URL: {url}")


def _discard(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        log.warning("[UPDATE] Could not delete %s: %s", path, exc)


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def verify_sha256(path: Path, release: ReleaseInfo) -> None:
    """Default verifier: the file must match the digest GitHub reported."""
    if not release.asset_sha256:
        raise UpdateError("no SHA-256 digest to verify against")
    if not hmac.compare_digest(sha256_of(path), release.asset_sha256.lower()):
        raise UpdateError("SHA-256 mismatch: the downloaded installer is not the published one")


def download_installer(
    release: ReleaseInfo,
    dest_dir: Path,
    progress: ProgressCallback,
    is_cancelled: CancelCheck,
    opener: Opener = _open_https,
) -> Path:
    """Stream the setup to `dest_dir`; the file only gets its final name when complete."""
    if not release.has_installer:
        raise UpdateError("release has no installer asset")
    _require_trusted_url(release.asset_url)
    total = release.asset_size
    dest_dir.mkdir(parents=True, exist_ok=True)
    final = dest_dir / release.asset_name
    part = final.with_name(final.name + ".part")
    _discard(final)
    done = 0
    try:
        with opener(release.asset_url) as response, open(part, "wb") as out:
            while True:
                if is_cancelled():
                    raise UpdateCancelled("download cancelled")
                chunk = response.read(_CHUNK)
                if not chunk:
                    break
                done += len(chunk)
                if done > total:
                    raise UpdateError("download larger than the published size")
                out.write(chunk)
                progress(done, total)
        if done != total:
            raise UpdateError(f"incomplete download: size {done} of {total} bytes")
        os.replace(part, final)
    except UpdateError:
        _discard(part)
        raise
    except Exception as exc:  # connection reset, timeout, disk full...
        _discard(part)
        raise UpdateError(f"download failed: {exc}") from exc
    return final


def _safe_component(text: str) -> str:
    return re.sub(r"[^0-9A-Za-z._-]", "_", text)


def _default_app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent


class Updater:
    def __init__(
        self,
        app_dir: Path | None = None,
        work_root: Path | None = None,
        verifiers: Sequence[Verifier] = (verify_sha256,),
        opener: Opener = _open_https,
        launcher: Callable[..., object] = subprocess.Popen,
    ) -> None:
        self._app_dir = app_dir or _default_app_dir()
        self._work_root = work_root or Path(tempfile.gettempdir()) / "ProShowPDF"
        self._verifiers = tuple(verifiers)
        self._opener = opener
        self._launcher = launcher

    def is_updatable_installation(self) -> bool:
        """Only installs made by the setup have an uninstaller; ZIP installs don't."""
        return (self._app_dir / _UNINSTALLER).is_file()

    def can_auto_update(self, release: ReleaseInfo) -> bool:
        return release.has_installer and self.is_updatable_installation()

    def prepare(
        self, release: ReleaseInfo, progress: ProgressCallback, is_cancelled: CancelCheck
    ) -> Path:
        """Download and verify the installer; any failure leaves no file behind."""
        dest = self._work_root / "updates" / _safe_component(release.version)
        log.info("[UPDATE] Download started: %s", release.asset_url)
        path = download_installer(release, dest, progress, is_cancelled, self._opener)
        log.info("[UPDATE] Download completed")
        log.info("[UPDATE] SHA256 verification started")
        try:
            for verify in self._verifiers:
                verify(path, release)
        except Exception as exc:
            _discard(path)
            log.error("[UPDATE][ERROR] Verification failed: %s", exc)
            if isinstance(exc, UpdateError):
                raise
            raise UpdateError(f"verification failed: {exc}") from exc
        log.info("[UPDATE] SHA256 verification successful")
        return path

    def launch(self, installer: Path) -> None:
        if not installer.is_file():
            raise UpdateError(f"installer not found: {installer}")
        flags = getattr(subprocess, "DETACHED_PROCESS", _DETACHED_PROCESS) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", _CREATE_NEW_PROCESS_GROUP
        )
        try:
            self._launcher([str(installer), *_INSTALLER_ARGS], creationflags=flags, close_fds=True)
        except OSError as exc:
            raise UpdateError(f"could not start the installer: {exc}") from exc
        log.info("[UPDATE] Installer started")

    def relaunch_current(self) -> None:
        """Last resort when the installer could not start after the app was closed."""
        exe = self._app_dir / "ProShowPDF.exe"
        if not exe.is_file():
            return
        try:
            self._launcher([str(exe)], close_fds=True)
        except OSError as exc:
            log.error("[UPDATE][ERROR] Could not relaunch the current version: %s", exc)
