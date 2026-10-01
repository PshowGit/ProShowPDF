import hashlib
import io
import threading
from pathlib import Path

import pytest

from proshowpdf import updater
from proshowpdf.update_checker import ReleaseInfo
from proshowpdf.updater import (
    UpdateCancelled,
    UpdateError,
    Updater,
    download_installer,
    sha256_of,
    verify_sha256,
)

_URL = "https://github.com/PshowGit/ProShowPDF/releases/download/v1.0.4/ProShowPDF-Setup.exe"
_PAYLOAD = b"ProShowPDF installer bytes " * 40


@pytest.fixture(autouse=True)
def small_chunks(monkeypatch):
    monkeypatch.setattr(updater, "_CHUNK", 64)


def _release(data: bytes = _PAYLOAD, **overrides) -> ReleaseInfo:
    fields = dict(
        version="v1.0.4",
        url="https://github.com/PshowGit/ProShowPDF/releases/tag/v1.0.4",
        asset_name="ProShowPDF-Setup.exe",
        asset_url=_URL,
        asset_size=len(data),
        asset_sha256=hashlib.sha256(data).hexdigest(),
    )
    fields.update(overrides)
    return ReleaseInfo(**fields)


class _FakeResponse:
    def __init__(self, data: bytes, fail_after: int | None = None) -> None:
        self._buf = io.BytesIO(data)
        self._fail_after = fail_after
        self._served = 0

    def read(self, n: int) -> bytes:
        if self._fail_after is not None and self._served >= self._fail_after:
            raise ConnectionResetError("connection dropped")
        chunk = self._buf.read(n)
        self._served += len(chunk)
        return chunk

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _opener(data: bytes = _PAYLOAD, **kwargs):
    return lambda url: _FakeResponse(data, **kwargs)


def _never_cancelled() -> bool:
    return False


def test_sha256_of_matches_hashlib(tmp_path):
    f = tmp_path / "f.bin"
    f.write_bytes(_PAYLOAD)
    assert sha256_of(f) == hashlib.sha256(_PAYLOAD).hexdigest()


def test_verify_sha256_accepts_matching_digest(tmp_path):
    f = tmp_path / "f.bin"
    f.write_bytes(_PAYLOAD)
    verify_sha256(f, _release())


def test_verify_sha256_rejects_wrong_digest(tmp_path):
    f = tmp_path / "f.bin"
    f.write_bytes(_PAYLOAD + b"tampered")
    with pytest.raises(UpdateError, match="SHA-256"):
        verify_sha256(f, _release())


def test_download_writes_file_and_reports_progress(tmp_path):
    calls: list[tuple[int, int]] = []
    path = download_installer(
        _release(), tmp_path / "dl", lambda d, t: calls.append((d, t)),
        _never_cancelled, opener=_opener(),
    )
    assert path == tmp_path / "dl" / "ProShowPDF-Setup.exe"
    assert path.read_bytes() == _PAYLOAD
    assert calls[-1] == (len(_PAYLOAD), len(_PAYLOAD))
    assert [d for d, _ in calls] == sorted(d for d, _ in calls)
    assert not list((tmp_path / "dl").glob("*.part"))


def test_download_interrupted_removes_partial_file(tmp_path):
    with pytest.raises(UpdateError, match="download"):
        download_installer(
            _release(), tmp_path / "dl", lambda d, t: None,
            _never_cancelled, opener=_opener(fail_after=128),
        )
    assert list((tmp_path / "dl").iterdir()) == []


def test_download_cancel_raises_and_cleans_up(tmp_path):
    cancel = threading.Event()

    def progress(done: int, total: int) -> None:
        cancel.set()

    with pytest.raises(UpdateCancelled):
        download_installer(
            _release(), tmp_path / "dl", progress, cancel.is_set, opener=_opener(),
        )
    assert list((tmp_path / "dl").iterdir()) == []


def test_download_rejects_size_mismatch(tmp_path):
    with pytest.raises(UpdateError, match="size"):
        download_installer(
            _release(asset_size=len(_PAYLOAD) + 100), tmp_path / "dl",
            lambda d, t: None, _never_cancelled, opener=_opener(),
        )
    assert list((tmp_path / "dl").iterdir()) == []


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/x/ProShowPDF-Setup.exe",
        "https://evil.example.com/ProShowPDF-Setup.exe",
        "https://github.com.evil.example/ProShowPDF-Setup.exe",
        "file:///C:/Windows/System32/cmd.exe",
    ],
)
def test_download_refuses_untrusted_urls(tmp_path, url):
    with pytest.raises(UpdateError, match="untrusted"):
        download_installer(
            _release(asset_url=url), tmp_path / "dl", lambda d, t: None,
            _never_cancelled, opener=_opener(),
        )


def test_download_refuses_release_without_installer(tmp_path):
    bare = ReleaseInfo(version="v1.0.4", url="https://github.com/x/y/releases/tag/v1.0.4")
    with pytest.raises(UpdateError):
        download_installer(bare, tmp_path / "dl", lambda d, t: None, _never_cancelled)


def _updater(tmp_path: Path, **kwargs) -> Updater:
    app_dir = tmp_path / "app"
    app_dir.mkdir(exist_ok=True)
    return Updater(app_dir=app_dir, work_root=tmp_path / "work", opener=_opener(), **kwargs)


def test_prepare_returns_verified_installer(tmp_path):
    path = _updater(tmp_path).prepare(_release(), lambda d, t: None, _never_cancelled)
    assert path.read_bytes() == _PAYLOAD
    assert path.parent == tmp_path / "work" / "updates" / "v1.0.4"


def test_prepare_deletes_installer_on_hash_mismatch(tmp_path):
    release = _release(asset_sha256="00" * 32)
    with pytest.raises(UpdateError, match="SHA-256"):
        _updater(tmp_path).prepare(release, lambda d, t: None, _never_cancelled)
    assert list((tmp_path / "work" / "updates" / "v1.0.4").iterdir()) == []


def test_prepare_runs_extra_verifiers_after_sha256(tmp_path):
    seen: list[Path] = []

    def signature_check(path: Path, release: ReleaseInfo) -> None:
        seen.append(path)
        raise UpdateError("bad signature")

    up = _updater(tmp_path, verifiers=(verify_sha256, signature_check))
    with pytest.raises(UpdateError, match="bad signature"):
        up.prepare(_release(), lambda d, t: None, _never_cancelled)
    assert len(seen) == 1
    assert list((tmp_path / "work" / "updates" / "v1.0.4").iterdir()) == []


def test_launch_starts_installer_silently_with_relaunch(tmp_path):
    installer = tmp_path / "ProShowPDF-Setup.exe"
    installer.write_bytes(b"x")
    started: list[tuple] = []
    up = _updater(tmp_path, launcher=lambda *a, **k: started.append((a, k)))
    up.launch(installer)
    args = started[0][0][0]
    assert args == [str(installer), "/SILENT", "/NORESTART", "/relaunch=1"]


def test_launch_failure_is_reported_as_update_error(tmp_path):
    installer = tmp_path / "ProShowPDF-Setup.exe"
    installer.write_bytes(b"x")

    def broken(*a, **k):
        raise OSError("access denied")

    with pytest.raises(UpdateError, match="installer"):
        _updater(tmp_path, launcher=broken).launch(installer)


def test_launch_missing_installer_is_an_error(tmp_path):
    with pytest.raises(UpdateError):
        _updater(tmp_path, launcher=lambda *a, **k: None).launch(tmp_path / "gone.exe")


def test_installation_without_uninstaller_is_not_updatable(tmp_path):
    up = _updater(tmp_path)
    assert not up.is_updatable_installation()
    assert not up.can_auto_update(_release())


def test_installation_with_uninstaller_is_updatable(tmp_path):
    up = _updater(tmp_path)
    (tmp_path / "app" / "unins000.exe").write_bytes(b"")
    assert up.is_updatable_installation()
    assert up.can_auto_update(_release())


def test_updatable_installation_still_needs_an_installer_asset(tmp_path):
    up = _updater(tmp_path)
    (tmp_path / "app" / "unins000.exe").write_bytes(b"")
    bare = ReleaseInfo(version="v1.0.4", url="https://github.com/x/y/releases/tag/v1.0.4")
    assert not up.can_auto_update(bare)
