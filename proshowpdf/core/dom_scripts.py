"""JavaScript helpers shared by the in-page scripts."""
from __future__ import annotations

# `tokens(el)` splits id and class names into words ("addToCart_box" ->
# add, to, cart, box) so that rules match whole words: "preview" is not "review".
TOKENS_JS = r"""
const tokens = (el) => {
  const cls = typeof el.className === 'string' ? el.className : (el.getAttribute('class') || '');
  return (el.id + ' ' + cls)
    .replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase().split(/[^a-zà-ú]+/).filter(Boolean);
};
const hasToken = (el, set) => tokens(el).some(t => set.has(t));
"""
