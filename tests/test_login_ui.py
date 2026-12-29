"""The login flow as driven from the GUI."""
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from functools import partial

import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from proshowpdf.bridge.controller import ConversionController
from proshowpdf.core.login_session import LoginSession
from proshowpdf.core.models import ConversionSettings
from proshowpdf.core.session_store import SessionStore
from proshowpdf.ui.login_dialog import LoginDialog


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _wait(qapp, condition, timeout=30.0):
    deadline = time.time() + timeout
    while not condition() and time.time() < deadline:
        qapp.processEvents()
        time.sleep(0.02)
    assert condition()


@pytest.fixture
def controller(qapp, tmp_path):
    instance = ConversionController(
        SessionStore(tmp_path / "sessions"),
        partial(LoginSession, tmp_path / "profiles", headless=True))
    instance.start_engine()
    yield instance
    instance.shutdown()


def _events(controller):
    seen = []
    controller.login_opened.connect(lambda: seen.append(("opened",)))
    controller.login_saved.connect(lambda site, w: seen.append(("saved", site)))
    controller.login_failed.connect(lambda message: seen.append(("failed", message)))
    return seen


def test_open_confirm_saves_the_session(qapp, controller, site, tmp_path):
    site.routes["/login"] = (200, {"Set-Cookie": "auth=1; Max-Age=60"}, "<body>ok")
    seen = _events(controller)

    controller.start_login(site.url("/login"))
    _wait(qapp, lambda: seen == [("opened",)])
    controller.confirm_login(site.url("/login"))
    _wait(qapp, lambda: len(seen) == 2)

    assert seen[1] == ("saved", "127.0.0.1")
    assert [s.site for s in controller.sessions.list()] == ["127.0.0.1"]


def test_shutdown_during_a_login_and_a_conversion_leaves_nothing_behind(
        qapp, controller, site, tmp_path):
    site.routes["/slow"] = "<body>checking your browser"
    seen = _events(controller)
    controller.start_login(site.url("/slow"))
    _wait(qapp, lambda: seen)
    controller.start([site.url("/slow")], ConversionSettings(output_dir=str(tmp_path)))
    time.sleep(2)

    started = time.time()
    controller.shutdown()

    assert time.time() - started < 12
    assert list((tmp_path / "profiles").iterdir()) == []


class _FakeController(QObject):
    login_opened = Signal()
    login_saved = Signal(str, list)
    login_failed = Signal(str)

    def __init__(self, sessions):
        super().__init__()
        self.sessions = sessions
        self.calls = []

    def start_login(self, url):
        self.calls.append(("start", url))

    def confirm_login(self, url):
        self.calls.append(("confirm", url))

    def cancel_login(self):
        self.calls.append(("cancel",))


def test_dialog_guides_through_open_confirm_and_delete(qapp, tmp_path):
    store = SessionStore(tmp_path)
    fake = _FakeController(store)
    dialog = LoginDialog(fake, "example.com/account")
    assert not dialog._confirm_btn.isEnabled()

    dialog._open_btn.click()
    fake.login_opened.emit()
    assert dialog._confirm_btn.isEnabled()

    store.save("https://example.com", {"cookies": [], "origins": []})
    dialog._confirm_btn.click()
    fake.login_saved.emit("example.com", ["attenzione storage"])

    assert fake.calls == [("start", "https://example.com/account"),
                          ("confirm", "https://example.com/account")]
    assert "attenzione storage" in dialog._status.text()
    assert dialog._list.count() == 1 and "example.com" in dialog._list.item(0).text()

    dialog._list.setCurrentRow(0)
    dialog._delete_btn.click()
    assert store.list() == [] and dialog._list.count() == 0


def test_dialog_rejects_an_invalid_address_and_cancels_on_close(qapp, tmp_path):
    fake = _FakeController(SessionStore(tmp_path))
    dialog = LoginDialog(fake, "not a url")

    dialog._open_btn.click()
    assert fake.calls == []

    dialog.reject()
    assert fake.calls == [("cancel",)]
