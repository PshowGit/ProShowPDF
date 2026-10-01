"""Background check for a newer release on GitHub; notify without blocking UI.

`is_newer`/`should_offer`/`_parse_version` are pure and unit-tested.
`fetch_latest_release` does the network call (stdlib only) and extracts the
installer asset (name, size, SHA-256 digest) that `proshowpdf.updater` downloads.
`UpdateChecker` runs the check on a worker thread and emits a Qt signal when a
newer release exists; all failures are swallowed so a flaky network never
disrupts startup.
"""
from __future__ import annotations

import json
import logging
import re
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlparse

from PySide6.QtCore import QThread, Signal

from proshowpdf import __version__

log = logging.getLogger(__name__)

# Repo that publishes releases; the Inno Setup installer is attached to each one.
_RELEASES_API = "https://api.github.com/repos/PshowGit/ProShowPDF/releases/latest"
_TIMEOUT_S = 6
SETUP_ASSET_NAME = "ProShowPDF-Setup.exe"

_VERSION_RE = re.compile(
    r"^[vV]?(\d+(?:\.\d+)*)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$"
)
_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def _parse_version(tag: str) -> tuple[int, ...]:
    """Parse 'v1.2.3' / '1.2.3' into a comparable int tuple; junk parts -> 0.

    Prerelease ('-rc.1') and build ('+5') suffixes are ignored here; see
    `_prerelease` for the part that orders prereleases.
    """
    cleaned = tag.strip().lstrip("vV").split("+")[0].split("-")[0]
    parts = []
    for chunk in cleaned.split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts) or (0,)


def _prerelease(tag: str) -> str | None:
    match = _VERSION_RE.match(tag.strip())
    return match.group(2) if match else None


def _prerelease_key(pre: str) -> list[tuple[int, int | str]]:
    # SemVer: numeric identifiers sort below alphanumeric ones.
    return [(0, int(p)) if p.isdigit() else (1, p) for p in pre.split(".")]


def is_newer(latest: str, current: str) -> bool:
    """True if `latest` is a strictly newer version than `current`."""
    lt, ct = _parse_version(latest), _parse_version(current)
    width = max(len(lt), len(ct))
    lt += (0,) * (width - len(lt))
    ct += (0,) * (width - len(ct))
    if lt != ct:
        return lt > ct
    latest_pre, current_pre = _prerelease(latest), _prerelease(current)
    if current_pre is None:
        return False
    if latest_pre is None:
        return True
    return _prerelease_key(latest_pre) > _prerelease_key(current_pre)


@dataclass(frozen=True)
class ReleaseInfo:
    version: str
    url: str  # the release page to open in a browser
    release_notes: str = ""
    asset_name: str | None = None
    asset_url: str | None = None
    asset_size: int | None = None
    asset_sha256: str | None = None

    @property
    def tag_name(self) -> str:
        return self.version

    @property
    def release_url(self) -> str:
        return self.url

    @property
    def has_installer(self) -> bool:
        """True only when everything needed to download and verify the setup is known."""
        return bool(
            self.asset_name and self.asset_url and self.asset_size and self.asset_sha256
        )


def should_offer(info: ReleaseInfo, current: str) -> bool:
    """A newer release, but never a prerelease to someone on a stable build."""
    if not is_newer(info.version, current):
        return False
    return _prerelease(info.version) is None or _prerelease(current) is not None


def _parse_digest(value: object) -> str | None:
    """'sha256:<hex>' -> lowercase hex; anything else -> None."""
    if not isinstance(value, str) or not value.lower().startswith("sha256:"):
        return None
    digest = value.split(":", 1)[1]
    return digest.lower() if _SHA256_RE.match(digest) else None


def _installer_fields(assets: object) -> dict[str, object]:
    """Fields of the asset named exactly SETUP_ASSET_NAME; empty if unusable."""
    if not isinstance(assets, list):
        return {}
    for asset in assets:
        if not isinstance(asset, dict) or asset.get("name") != SETUP_ASSET_NAME:
            continue
        url, size = asset.get("browser_download_url"), asset.get("size")
        sha256 = _parse_digest(asset.get("digest"))
        if (
            isinstance(url, str) and urlparse(url).scheme == "https"
            and isinstance(size, int) and not isinstance(size, bool) and size > 0
            and sha256
        ):
            return {
                "asset_name": SETUP_ASSET_NAME, "asset_url": url,
                "asset_size": size, "asset_sha256": sha256,
            }
        log.info("[UPDATE] Installer asset present but unusable (url/size/digest)")
        return {}
    return {}


def fetch_latest_release() -> ReleaseInfo | None:
    """Return the latest GitHub release, or None on any failure."""
    log.info("[UPDATE] Checking GitHub")
    request = urllib.request.Request(
        _RELEASES_API,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "ProShowPDF"},
    )
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT_S) as response:
            data = json.load(response)
    except Exception as exc:  # network, JSON, HTTP — all non-fatal
        log.info("[UPDATE][ERROR] Update check failed: %s", exc)
        return None
    if not isinstance(data, dict) or data.get("prerelease") or data.get("draft"):
        return None
    tag, url = data.get("tag_name"), data.get("html_url")
    if not isinstance(tag, str) or not isinstance(url, str) or not tag or not url:
        return None
    if not _VERSION_RE.match(tag.strip()):
        log.info("[UPDATE][ERROR] Ignoring release with invalid version tag: %r", tag)
        return None
    notes = data.get("body")
    info = ReleaseInfo(
        version=tag.strip(), url=url,
        release_notes=notes if isinstance(notes, str) else "",
        **_installer_fields(data.get("assets")),
    )
    log.info("[UPDATE] Latest version: %s", info.version)
    if info.has_installer:
        log.info("[UPDATE] Asset found: %s", info.asset_name)
    return info


class UpdateChecker(QThread):
    """Worker thread that emits `update_available(ReleaseInfo)` when a newer
    release than the running version is published. Silent otherwise."""

    update_available = Signal(object)

    def __init__(self, current_version: str = __version__, parent=None) -> None:
        super().__init__(parent)
        self._current = current_version

    def run(self) -> None:  # noqa: D401 — QThread entry point
        log.info("[UPDATE] Current version: %s", self._current)
        info = fetch_latest_release()
        if info and should_offer(info, self._current):
            log.info("[UPDATE] Update available: %s (current %s)", info.version, self._current)
            self.update_available.emit(info)
