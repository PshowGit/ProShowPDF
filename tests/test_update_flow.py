import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QMainWindow

from proshowpdf.update_checker import ReleaseInfo
from proshowpdf.ui.update_flow import UpdateFlow


class _Store:
    def __init__(self, skipped: str = "") -> None:
        self._skipped = skipped

    def skipped_version(self) -> str:
        return self._skipped

    def set_skipped_version(self, version: str) -> None:
        self._skipped = version


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _release(version: str = "v1.0.4") -> ReleaseInfo:
    return ReleaseInfo(version=version, url="https://github.com/x/y/releases/tag/" + version)


def _flow(qapp, busy: list[bool], store: _Store | None = None):
    window = QMainWindow()
    flow = UpdateFlow(window, store or _Store(), is_busy=lambda: busy[0], updater=object())
    offered: list[ReleaseInfo] = []
    flow._offer = offered.append
    return flow, offered, window


def test_update_is_offered_immediately_when_idle(qapp):
    flow, offered, _w = _flow(qapp, [False])
    flow.on_update_available(_release())
    assert [r.version for r in offered] == ["v1.0.4"]


def test_update_is_deferred_while_a_conversion_runs_then_offered(qapp):
    busy = [True]
    flow, offered, _w = _flow(qapp, busy)
    flow.on_update_available(_release())
    assert offered == []
    flow.offer_pending()
    assert offered == []
    busy[0] = False
    flow.offer_pending()
    assert [r.version for r in offered] == ["v1.0.4"]
    flow.offer_pending()
    assert len(offered) == 1


def test_skipped_version_is_not_offered_again(qapp):
    flow, offered, _w = _flow(qapp, [False], _Store(skipped="v1.0.4"))
    flow.on_update_available(_release("v1.0.4"))
    assert offered == []
    flow.on_update_available(_release("v1.0.5"))
    assert [r.version for r in offered] == ["v1.0.5"]
