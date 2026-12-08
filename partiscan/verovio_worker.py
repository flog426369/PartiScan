"""Verovio engraving in a separate process (recognised score engraved in chunks in the
background: the interface stays responsive while the next chunks are engraved).
Qt-free module: it is imported by the engraving process."""
from __future__ import annotations

import json

_TK = [None]


def _toolkit():
    if _TK[0] is None:
        import verovio
        try:
            verovio.enableLog(False)
        except Exception:  # noqa: BLE001
            pass
        _TK[0] = verovio.toolkit()
    return _TK[0]


def render_svg(opts_json: str, xml: str) -> str:
    """SVG of the first page (single-line engraving: a single page)."""
    tk = _toolkit()
    tk.setOptions(json.loads(opts_json))
    if not tk.loadData(xml):
        return ""
    return tk.renderToSVG(1) if tk.getPageCount() else ""
