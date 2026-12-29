"""Saved logins, one per site, encrypted with Windows DPAPI.

Only the current Windows user can decrypt the files. They live under
%LOCALAPPDATA%, outside the installation folder. Passwords are never seen:
what is stored is the state (cookies, localStorage) exported after a login.
"""
from __future__ import annotations

import ctypes
import json
import logging
import os
from ctypes import wintypes
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from .naming import sanitize_filename

log = logging.getLogger(__name__)

_SUFFIX = ".session"
_SECOND_LEVEL = {"co", "com", "org", "net", "gov", "ac", "edu"}
_NO_UI = 0x1  # CRYPTPROTECT_UI_FORBIDDEN


class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


def _dpapi(function: str, data: bytes) -> bytes:
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    buffer = ctypes.create_string_buffer(data, len(data))
    source = _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    result = _Blob()
    ok = getattr(crypt32, function)(
        ctypes.byref(source), None, None, None, None, _NO_UI, ctypes.byref(result))
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        kernel32.LocalFree(result.data)


def site_key(url: str) -> str:
    """The site a login belongs to: registrable domain, or the bare host."""
    host = (urlsplit(url).hostname or "").lower()
    labels = host.split(".")
    if len(labels) < 3 or all(part.isdigit() for part in labels):
        return host
    two_level = labels[-2] in _SECOND_LEVEL and len(labels[-1]) == 2
    return ".".join(labels[-3 if two_level else -2:])


@dataclass(frozen=True)
class SavedSite:
    site: str
    saved_at: datetime


class SessionStore:
    def __init__(self, directory: Path | None = None) -> None:
        if directory is None:
            base = os.environ.get("LOCALAPPDATA", str(Path.home()))
            directory = Path(base) / "ProShowPDF" / "sessions"
        self._dir = Path(directory)

    def _path(self, site: str) -> Path:
        return self._dir / (sanitize_filename(site) + _SUFFIX)

    def _read(self, path: Path) -> dict | None:
        try:
            return json.loads(_dpapi("CryptUnprotectData", path.read_bytes()))
        except FileNotFoundError:
            return None
        except Exception as exc:
            log.warning("Saved session %s cannot be read: %s", path.name, type(exc).__name__)
            return None

    def save(self, url: str, state: dict) -> str:
        site = site_key(url)
        payload = {"site": site, "saved_at": datetime.now().isoformat(), "state": state}
        self._dir.mkdir(parents=True, exist_ok=True)
        path = self._path(site)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(_dpapi("CryptProtectData", json.dumps(payload).encode("utf-8")))
        os.replace(tmp, path)
        return site

    def find(self, url: str) -> dict | None:
        data = self._read(self._path(site_key(url)))
        return data["state"] if data else None

    def list(self) -> list[SavedSite]:
        found = []
        for path in sorted(self._dir.glob("*" + _SUFFIX)):
            data = self._read(path)
            if data:
                found.append(SavedSite(data["site"], datetime.fromisoformat(data["saved_at"])))
        return found

    def delete(self, site: str) -> None:
        self._path(site).unlink(missing_ok=True)
