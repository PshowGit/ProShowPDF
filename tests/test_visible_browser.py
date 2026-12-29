"""The login window runs without GPU acceleration. Playwright is faked: no window opens."""
import pytest

from proshowpdf.core import login_session


class _Launched(Exception):
    pass


class _FakePlaywright:
    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.chromium = self

    async def start(self):
        return self

    async def stop(self) -> None:
        pass

    async def launch_persistent_context(self, profile, **kwargs):
        self.calls.append(kwargs)
        raise _Launched


@pytest.fixture
def fake(monkeypatch):
    playwright = _FakePlaywright()
    monkeypatch.setattr(login_session, "async_playwright", lambda: playwright)
    return playwright


async def test_the_login_window_does_not_use_the_gpu(fake, tmp_path):
    login = login_session.LoginSession(tmp_path / "profiles")
    with pytest.raises(login_session.LoginError):
        await login.open("http://127.0.0.1/")
    await login.close()
    assert fake.calls and all("--disable-gpu" in c["args"] for c in fake.calls)
