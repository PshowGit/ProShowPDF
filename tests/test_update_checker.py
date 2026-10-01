import io
import json
import urllib.error
from contextlib import contextmanager
from unittest.mock import patch

import pytest

from proshowpdf.update_checker import (
    ReleaseInfo,
    _parse_version,
    fetch_latest_release,
    is_newer,
    should_offer,
)


def test_parse_version_strips_v_and_handles_junk():
    assert _parse_version("v1.2.3") == (1, 2, 3)
    assert _parse_version("1.0.0") == (1, 0, 0)
    assert _parse_version("v2.0") == (2, 0)
    assert _parse_version("garbage") == (0,)


def test_is_newer_compares_semantically():
    assert is_newer("v1.0.1", "1.0.0")
    assert is_newer("v1.1.0", "1.0.9")
    assert is_newer("2.0", "1.9.9")


def test_is_newer_false_when_same_or_older():
    assert not is_newer("1.0.0", "1.0.0")
    assert not is_newer("v1.0.0", "1.0.1")
    # Differing component counts compare correctly (1.0 == 1.0.0).
    assert not is_newer("1.0", "1.0.0")


@contextmanager
def _fake_urlopen(payload: dict):
    yield io.BytesIO(json.dumps(payload).encode())


def test_fetch_latest_release_parses_payload():
    payload = {"tag_name": "v1.2.0", "html_url": "https://example/releases/v1.2.0"}
    with patch("urllib.request.urlopen", return_value=_fake_urlopen(payload)):
        info = fetch_latest_release()
    assert info == ReleaseInfo(version="v1.2.0", url="https://example/releases/v1.2.0")


def test_fetch_latest_release_returns_none_on_error():
    with patch("urllib.request.urlopen", side_effect=OSError("offline")):
        assert fetch_latest_release() is None


def test_fetch_latest_release_returns_none_on_incomplete_payload():
    with patch("urllib.request.urlopen", return_value=_fake_urlopen({"tag_name": "v1"})):
        assert fetch_latest_release() is None


_HASH = "ab" * 32
_BASE = "https://github.com/PshowGit/ProShowPDF/releases/download/v1.2.0"


def _payload(**overrides) -> dict:
    data = {
        "tag_name": "v1.2.0",
        "html_url": "https://github.com/PshowGit/ProShowPDF/releases/tag/v1.2.0",
        "body": "Novita della release",
        "prerelease": False,
        "draft": False,
        "assets": [
            {
                "name": "other.zip", "size": 10,
                "digest": "sha256:" + "11" * 32,
                "browser_download_url": f"{_BASE}/other.zip",
            },
            {
                "name": "ProShowPDF-Setup.exe", "size": 245_487_602,
                "digest": "sha256:" + _HASH.upper(),
                "browser_download_url": f"{_BASE}/ProShowPDF-Setup.exe",
            },
        ],
    }
    data.update(overrides)
    return data


def _fetch(payload: dict):
    with patch("urllib.request.urlopen", return_value=_fake_urlopen(payload)):
        return fetch_latest_release()


def _setup_asset(payload: dict) -> dict:
    return next(a for a in payload["assets"] if a["name"] == "ProShowPDF-Setup.exe")


def test_fetch_parses_release_and_picks_only_the_setup_asset():
    info = _fetch(_payload())
    assert info.version == "v1.2.0"
    assert info.tag_name == "v1.2.0"
    assert info.release_url == info.url
    assert info.release_notes == "Novita della release"
    assert info.asset_name == "ProShowPDF-Setup.exe"
    assert info.asset_url == f"{_BASE}/ProShowPDF-Setup.exe"
    assert info.asset_size == 245_487_602
    assert info.has_installer


def test_fetch_strips_sha256_prefix_and_lowercases():
    assert _fetch(_payload()).asset_sha256 == _HASH


def test_fetch_does_not_fall_back_to_the_first_asset():
    payload = _payload()
    payload["assets"] = payload["assets"][:1]
    info = _fetch(payload)
    assert info is not None and not info.has_installer
    assert info.asset_url is None


def test_fetch_without_digest_has_no_installer_but_keeps_release_page():
    payload = _payload()
    del _setup_asset(payload)["digest"]
    info = _fetch(payload)
    assert info.url.endswith("/tag/v1.2.0")
    assert not info.has_installer


@pytest.mark.parametrize(
    "digest", ["md5:" + "ab" * 16, "sha256:zz", "sha256:" + "ab" * 31, ""]
)
def test_fetch_rejects_malformed_digest(digest):
    payload = _payload()
    _setup_asset(payload)["digest"] = digest
    assert not _fetch(payload).has_installer


def test_fetch_rejects_non_https_asset_url():
    payload = _payload()
    _setup_asset(payload)["browser_download_url"] = "http://github.com/x/ProShowPDF-Setup.exe"
    assert not _fetch(payload).has_installer


@pytest.mark.parametrize("tag", ["", "latest", "v1.x", "release-1"])
def test_fetch_returns_none_for_invalid_version_tag(tag):
    assert _fetch(_payload(tag_name=tag)) is None


@pytest.mark.parametrize("flag", ["prerelease", "draft"])
def test_fetch_ignores_prerelease_and_draft_releases(flag):
    assert _fetch(_payload(**{flag: True})) is None


@pytest.mark.parametrize(
    "error",
    [
        urllib.error.HTTPError("u", 403, "rate limit exceeded", {}, None),
        TimeoutError("timed out"),
        urllib.error.URLError("unreachable"),
    ],
)
def test_fetch_returns_none_on_network_errors(error):
    with patch("urllib.request.urlopen", side_effect=error):
        assert fetch_latest_release() is None


def test_fetch_returns_none_on_invalid_json():
    @contextmanager
    def bad_json():
        yield io.BytesIO(b"<html>not json</html>")

    with patch("urllib.request.urlopen", return_value=bad_json()):
        assert fetch_latest_release() is None


@pytest.mark.parametrize(
    "latest,current,expected",
    [
        ("1.0.4", "1.0.3", True),
        ("v1.1.0", "1.0.3", True),
        ("2.0.0", "1.0.3", True),
        ("1.0.3", "1.0.3", False),
        ("1.0.2", "1.0.3", False),
        ("1.0.10", "1.0.9", True),
        ("1.0.3", "1.0.3-beta.1", True),
        ("1.0.3-beta.2", "1.0.3-beta.1", True),
        ("1.0.3-beta.1", "1.0.3", False),
        ("1.0.3-rc.1", "1.0.3-beta.9", True),
        ("1.0.4-beta.1", "1.0.3", True),
    ],
)
def test_is_newer_semver_table(latest, current, expected):
    assert is_newer(latest, current) is expected


def test_parse_version_ignores_prerelease_and_build_suffix():
    assert _parse_version("v1.0.0-rc.1") == (1, 0, 0)
    assert _parse_version("1.2.3+build.5") == (1, 2, 3)


def _info(version: str) -> ReleaseInfo:
    return ReleaseInfo(version=version, url="https://github.com/x/y/releases/tag/" + version)


def test_should_offer_hides_prerelease_tags_from_stable_users():
    assert should_offer(_info("v1.0.4"), "1.0.3")
    assert not should_offer(_info("v1.0.4-beta.1"), "1.0.3")
    assert should_offer(_info("v1.0.4-beta.2"), "1.0.4-beta.1")
    assert not should_offer(_info("v1.0.3"), "1.0.3")
