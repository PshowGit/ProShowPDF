"""Tell a login wall, or a stale login, from the page that was asked for."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from .url_utils import navigated_away

_LOGIN_PATH = re.compile(
    r"(^|[/._-])(login|log-in|signin|sign-in|sign_in|accedi|auth|sso)([/._-]|$)", re.I)

_PASSWORD_JS = """
() => {
  const field = Array.from(document.querySelectorAll('input[type=password]'))
    .some(e => e.getClientRects().length > 0);
  return [field, (document.body ? document.body.innerText : '').length];
}
"""

_SIGNED_OUT_JS = r"""
() => {
  const items = Array.from(document.querySelectorAll('a, button'));
  const text = (e) => (e.textContent || '').trim().replace(/\s+/g, ' ');
  if (items.some(e => /^(esci|logout|log out|sign out|disconnetti)$/i.test(text(e)))) return false;
  return items.some(e => e.getClientRects().length > 0 &&
    /^(accedi|sign in|log ?in|entra|ciao, accedi.*)$/i.test(text(e)));
}
"""


def looks_like_login_url(url: str) -> bool:
    parts = urlsplit(url)
    host = parts.hostname or ""
    return bool(_LOGIN_PATH.search(parts.path)) or host.startswith(("login.", "accounts.", "auth."))


async def is_login_wall(page, requested_url: str) -> bool:
    """True when the site sent us to a login instead of the requested page."""
    if looks_like_login_url(requested_url):
        return False
    redirected = navigated_away(page.url, requested_url)
    if redirected and looks_like_login_url(page.url):
        return True
    found = await page.evaluate(_PASSWORD_JS)
    if not found:
        return False
    password, text_length = found
    # A password box on a page with little else; a redirect makes it likelier.
    return password and text_length < (1500 if redirected else 600)


async def looks_signed_out(page) -> bool:
    return bool(await page.evaluate(_SIGNED_OUT_JS))
