"""Requirement 4: converting pages behind a login."""
import logging

import pytest

from proshowpdf.core.converter_engine import ConverterEngine
from proshowpdf.core.errors import LoginRequiredError
from proshowpdf.core.login_session import LoginError, LoginSession
from proshowpdf.core.models import ConversionSettings, JobStatus
from proshowpdf.core.session_store import SessionStore, site_key
from proshowpdf.logging_setup import RedactSecrets
from tests.conftest import pdf_text
from tests.helpers import convert

_STATE = {"cookies": [{"name": "auth", "value": "S3CRET-VALUE", "domain": "127.0.0.1",
                       "path": "/", "expires": -1, "httpOnly": True, "secure": False,
                       "sameSite": "Lax"}], "origins": []}


@pytest.mark.parametrize("url,key", [
    ("https://www.amazon.it/dp/1", "amazon.it"),
    ("https://shop.example.co.uk/x", "example.co.uk"),
    ("https://login.example.com", "example.com"),
    ("http://127.0.0.1:8000/a", "127.0.0.1"),
    ("http://localhost/a", "localhost"),
])
def test_site_key(url, key):
    assert site_key(url) == key


def test_saved_session_is_encrypted_listed_found_and_deleted(tmp_path):
    store = SessionStore(tmp_path)

    store.save("https://www.example.com/login", _STATE)

    [file] = list(tmp_path.iterdir())
    raw = file.read_bytes()
    assert b"S3CRET-VALUE" not in raw and b"cookies" not in raw
    again = SessionStore(tmp_path)  # as after a restart
    assert [s.site for s in again.list()] == ["example.com"]
    assert again.find("https://shop.example.com/x") == _STATE
    assert again.find("https://example.org/x") is None
    again.delete("example.com")
    assert again.list() == [] and again.find("https://example.com") is None


def test_unreadable_session_file_is_ignored(tmp_path):
    (tmp_path / "example.com.session").write_bytes(b"garbage")

    assert SessionStore(tmp_path).find("https://example.com") is None


def test_secrets_are_removed_from_log_records():
    record = logging.LogRecord(
        "x", logging.WARNING, "f", 1, "Failed for %s",
        ("https://a.example/p?access_token=abc123&q=tv&sid=zzz",), None)

    RedactSecrets().filter(record)

    message = record.getMessage()
    assert "abc123" not in message and "zzz" not in message and "q=tv" in message


def _protected_site(site):
    """/private needs the auth cookie; /login hands it out."""
    def private(request):
        if "auth=good" in request.headers.get("Cookie", ""):
            return "<body>TOPSECRET"
        return 302, {"Location": "/accedi?next=/private"}, ""

    def public(request):
        if "auth=good" in request.headers.get("Cookie", ""):
            return "<body><a href=/out>Esci</a> <p>PUBLIC member</p>"
        return "<body><a href=/accedi>Accedi</a> <p>PUBLIC guest</p>"

    site.routes["/private"] = private
    site.routes["/public"] = public
    site.routes["/accedi"] = "<body><form>Password <input type=password></form>"
    site.routes["/login"] = (200, {"Set-Cookie": "auth=good; Max-Age=3600; HttpOnly"},
                             "<body><script>localStorage.setItem('k', 'v')</script>OK")


async def _log_in(site, tmp_path) -> SessionStore:
    login = LoginSession(tmp_path / "profiles", headless=True)
    await login.open(site.url("/login"))
    try:
        state, _warnings = await login.export()
    finally:
        await login.close()
    store = SessionStore(tmp_path / "sessions")
    store.save(site.url("/login"), state)
    return store


def _settings(tmp_path):
    return ConversionSettings(output_dir=str(tmp_path), expand_hidden=False,
                              product_only=False, retries=2, timeout_ms=10_000)


async def _convert(tmp_path, url, sessions):
    [result] = await ConverterEngine(_settings(tmp_path), sessions).run([url], lambda *a: None)
    return result


async def test_login_is_exported_and_the_temporary_profile_deleted(site, tmp_path):
    _protected_site(site)

    store = await _log_in(site, tmp_path)

    state = store.find(site.url("/private"))
    assert [c["name"] for c in state["cookies"]] == ["auth"]
    assert state["origins"][0]["localStorage"] == [{"name": "k", "value": "v"}]
    assert list((tmp_path / "profiles").iterdir()) == []


async def test_protected_page_needs_and_then_uses_the_login(site, tmp_path):
    _protected_site(site)

    before = await _convert(tmp_path, site.url("/private"), SessionStore(tmp_path / "none"))
    assert before.status is JobStatus.ERROR and before.error_type == "login_required"
    assert "Accedi al sito" in before.error_message
    assert not list(tmp_path.glob("*.pdf"))
    assert sum(h[1] == "/private" for h in site.hits) == 1  # not retried

    store = await _log_in(site, tmp_path)
    after = await _convert(tmp_path, site.url("/private"), store)

    assert after.status is JobStatus.DONE and after.warnings == []
    assert "TOPSECRET" in pdf_text(after.output_path)


async def test_expired_session_that_redirects_to_login_is_an_error(site, tmp_path):
    _protected_site(site)
    store = SessionStore(tmp_path / "sessions")
    store.save(site.base, _STATE)  # a cookie the site no longer accepts

    result = await _convert(tmp_path, site.url("/private"), store)

    assert result.error_type == "login_required"
    assert "scadut" in result.error_message


async def test_expired_session_on_a_public_page_converts_with_a_warning(site, tmp_path):
    _protected_site(site)
    store = SessionStore(tmp_path / "sessions")
    store.save(site.base, _STATE)

    result = await _convert(tmp_path, site.url("/public"), store)

    assert result.status is JobStatus.DONE
    assert any("non sembra più valida" in w for w in result.warnings)


async def test_valid_session_on_a_public_page_has_no_warning(site, tmp_path):
    _protected_site(site)
    store = await _log_in(site, tmp_path)

    result = await _convert(tmp_path, site.url("/public"), store)

    assert result.warnings == [] and "member" in pdf_text(result.output_path)


async def test_login_wall_served_at_the_same_address_is_not_printed(site, tmp_path):
    site.routes["/doc"] = "<body><h1>Area riservata</h1><input type=password>"

    with pytest.raises(LoginRequiredError):
        await convert(site.url("/doc"), tmp_path)


async def test_asking_for_the_login_page_itself_converts_it(site, tmp_path):
    _protected_site(site)

    path, _ = await convert(site.url("/accedi"), tmp_path)

    assert "Password" in pdf_text(path)


async def test_closing_the_window_before_confirming_is_reported(site, tmp_path):
    _protected_site(site)
    login = LoginSession(tmp_path / "profiles", headless=True)
    await login.open(site.url("/login"))
    await login._context.close()

    with pytest.raises(LoginError):
        await login.export()
    await login.close()
