"""Turn Chromium's raw PDF into the final single page.

Three steps, all vectorial (text stays selectable):

1. stack any overflow pages under the first, so nothing is ever dropped;
2. crop the blank band Chromium can leave after the last content;
3. shrink pages taller than the 14400pt limit of most PDF readers.

The crop looks for the *lowest* inked row. It never stops at a gap: a page may
legitimately contain large empty areas followed by more content.
"""
from __future__ import annotations

import logging
import os

import fitz  # PyMuPDF

log = logging.getLogger(__name__)

# Downscale factor for the whitespace scan: small enough to be cheap, large
# enough that a row of real content keeps at least one ink pixel.
_RASTER_SCALE = 0.125
# Anything that is not pure white counts: light grey footer text must survive.
_INK_THRESHOLD = 254
# Padding kept below the detected content bottom so descenders/borders survive.
_PAD_PT = 18.0
# Only rewrite the file if trimming removes at least this much (avoid churning
# pages that have no meaningful trailing whitespace).
_MIN_TRIM_PT = 72.0
MAX_PAGE_PT = 14_400.0


def _bottom_row(row_has_ink: list[bool]) -> int:
    """Index of the last content row, or -1 if there is no ink."""
    for y in range(len(row_has_ink) - 1, -1, -1):
        if row_has_ink[y]:
            return y
    return -1


def _gray(page) -> fitz.Pixmap:
    return page.get_pixmap(
        matrix=fitz.Matrix(_RASTER_SCALE, _RASTER_SCALE), colorspace=fitz.csGRAY
    )


def _content_bottom_pt(page) -> float | None:
    """Lowest point carrying ink or text, in PDF points; None for a blank page."""
    pix = _gray(page)
    width, height, stride = pix.width, pix.height, pix.stride
    samples = pix.samples
    rows = [
        min(samples[y * stride : y * stride + width]) < _INK_THRESHOLD
        for y in range(height)
    ]
    bottom_row = _bottom_row(rows)
    ink = (bottom_row + 1) * page.rect.height / height if bottom_row >= 0 else None
    text = max((block[3] for block in page.get_text("blocks")), default=None)
    found = [v for v in (ink, text) if v is not None]
    return min(max(found), page.rect.height) if found else None


def _is_uniform(page) -> bool:
    """A spill-over page with nothing on it but the background."""
    samples = _gray(page).samples
    return min(samples) == max(samples) and not page.get_text().strip()


def _copy_links(source, out, offsets: dict[int, float], limit: float, k: float) -> None:
    """Carry the links over to the composed page.

    Written as raw annotations in one go: pages with thousands of links are
    common, and PyMuPDF's get_links/insert_link take quadratic time on them.
    """
    target = out[0]
    target_xref, height = target.xref, target.rect.height
    annotations = []
    for number, offset in offsets.items():
        # Links only hold a weak reference to their page: keep it alive.
        page = source[number]
        link = page.first_link
        while link:
            area = (link.rect + (0, offset, 0, offset))
            action = None
            if area.y0 < limit:
                if link.is_external:
                    action = f"/A<</S/URI/URI{fitz.get_pdf_str(link.uri)}>>"
                else:
                    page_number, x, y = source.resolve_link(link.uri)
                    if page_number in offsets:
                        top = height - (y + offsets[page_number]) * k
                        action = f"/Dest[{target_xref} 0 R/XYZ {x * k:.2f} {top:.2f} 0]"
            if action:
                area = area * fitz.Matrix(k, k)
                xref = out.get_new_xref()
                out.update_object(xref, (
                    "<</Type/Annot/Subtype/Link/Border[0 0 0]"
                    f"/Rect[{area.x0:.2f} {height - area.y1:.2f} "
                    f"{area.x1:.2f} {height - area.y0:.2f}]{action}>>"))
                annotations.append(f"{xref} 0 R")
            link = link.next
    if annotations:
        out.xref_set_key(target_xref, "Annots", "[" + " ".join(annotations) + "]")


def _rewrite(pdf_path: str, limit_height: float | None) -> float:
    """Stack, crop and (when `limit_height` is set) shrink; return the scale used."""
    out = None
    tmp_path = pdf_path + ".tmp"
    with fitz.open(pdf_path) as doc:
        kept = [0] + [i for i in range(1, doc.page_count) if not _is_uniform(doc[i])]
        offsets: dict[int, float] = {}
        total, bottom = 0.0, None
        for number in kept:
            offsets[number] = total
            content = _content_bottom_pt(doc[number])
            if content is not None:
                bottom = total + content
            total += doc[number].rect.height
        height = total
        if bottom is not None and total - (bottom + _PAD_PT) >= _MIN_TRIM_PT:
            height = bottom + _PAD_PT
        k = min(1.0, limit_height / height) if limit_height else 1.0
        if doc.page_count == 1 and height == total and k == 1.0:
            return 1.0

        width = doc[0].rect.width
        out = fitz.open()
        page = out.new_page(width=width * k, height=height * k)
        for number, offset in offsets.items():
            visible = min(doc[number].rect.height, height - offset)
            if visible <= 0:
                continue
            clip = fitz.Rect(0, 0, width, visible)
            target = fitz.Rect(0, offset * k, width * k, (offset + visible) * k)
            page.show_pdf_page(target, doc, number, clip=clip)
        _copy_links(doc, out, offsets, height, k)
        # Level 1 only: higher levels compare every object with every other.
        out.save(tmp_path, garbage=1, deflate=True)
        out.close()
    os.replace(tmp_path, pdf_path)
    return k


def finalize_pdf(pdf_path: str) -> float | None:
    """Make the render a single, trimmed, readable page.

    Returns the scale applied (1.0 = none), or None if the file could not be
    processed, in which case Chromium's original pages are left untouched.
    """
    try:
        return _rewrite(pdf_path, MAX_PAGE_PT)
    except Exception as exc:
        log.warning("PDF post-processing failed for %s: %s", pdf_path, exc)
        return None


def trim_trailing_whitespace(pdf_path: str) -> None:
    """Crop trailing whitespace in place (best effort)."""
    try:
        _rewrite(pdf_path, None)
    except Exception as exc:
        log.debug("PDF trim skipped for %s: %s", pdf_path, exc)
