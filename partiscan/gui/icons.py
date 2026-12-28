"""Palette icons drawn with the Bravura music font (SMuFL glyphs shipped with Verovio):
notes, rests, accidentals, dynamics…"""
from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap

FONT = "Bravura"


@lru_cache(maxsize=1)
def _data_dir() -> str:
    import verovio
    return os.path.join(os.path.dirname(verovio.__file__), "data")


@lru_cache(maxsize=1)
def _bboxes() -> dict:
    out = {}
    try:
        root = ET.parse(os.path.join(_data_dir(), f"{FONT}.xml")).getroot()
        for g in root.iter("g"):
            c = g.get("c")
            if c:
                out[c] = (float(g.get("x", 0)), float(g.get("y", 0)), float(g.get("w", 0)), float(g.get("h", 0)),
                          float(g.get("h-a-x", g.get("w", 0))))
    except (OSError, ET.ParseError):
        pass
    out.setdefault("E09C", (0.0, -377.0, 405.0, 752.0, 405.0))
    return out


@lru_cache(maxsize=None)
def _path(code: str) -> str | None:
    if code == "E09C":   # free time signature: not in the fonts of every version of Verovio
        from ..verovio_worker import FREE_TIME_PATH
        return FREE_TIME_PATH
    try:
        with open(os.path.join(_data_dir(), FONT, code + ".xml"), encoding="utf-8") as f:
            m = re.search(r'\sd="([^"]+)"', f.read())
        return m.group(1) if m else None
    except OSError:
        return None


def glyph_svg(glyphs, extra: str = "", color: str = "#202020", pad: float = 60.0) -> str | None:
    """SVG (font units, 250 = one staff space) of the given glyphs:
    glyphs = [(code, x, y)] with y pointing up."""
    bb = _bboxes()
    parts, xs0, ys0, xs1, ys1 = [], [], [], [], []
    for code, x, y in glyphs:
        p = _path(code)
        b = bb.get(code)
        if p is None or b is None:
            continue
        bx, by, bw, bh, _ = b
        xs0.append(x + bx)
        xs1.append(x + bx + bw)
        ys0.append(-(y + by + bh))
        ys1.append(-(y + by))
        parts.append(f'<g transform="translate({x},{-y})"><path transform="scale(1,-1)" d="{p}"/></g>')
    if extra:
        m = re.search(r"<!--bbox ([-\d.]+) ([-\d.]+) ([-\d.]+) ([-\d.]+)-->", extra)
        if m:
            a, b_, c, d = (float(v) for v in m.groups())
            xs0.append(a)
            ys0.append(b_)
            xs1.append(c)
            ys1.append(d)
    if not xs0:
        return None
    x0, y0, x1, y1 = min(xs0) - pad, min(ys0) - pad, max(xs1) + pad, max(ys1) + pad
    w, h = x1 - x0, y1 - y0
    side = max(w, h)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    vb = f"{cx - side / 2:.1f} {cy - side / 2:.1f} {side:.1f} {side:.1f}"
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb}" fill="{color}" stroke="{color}" '
            f'stroke-width="0">{"".join(parts)}{extra}</svg>')


def svg_icon(svg: str, size: int = 64) -> QIcon:
    from PySide6.QtSvg import QSvgRenderer
    r = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    r.render(p, QRectF(0, 0, size, size))
    p.end()
    return QIcon(pm)


def _text_svg(text: str, color: str, italic=False, bold=False, size=420) -> str:
    st = ' font-style="italic"' if italic else ""
    wt = ' font-weight="bold"' if bold else ""
    w = 0.62 * size * max(1, len(text))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{-w / 2 - 40:.0f} {-size * 0.85:.0f} '
            f'{w + 80:.0f} {w + 80:.0f}"><text x="0" y="0" text-anchor="middle" font-family="Times New Roman, serif"'
            f' font-size="{size}" fill="{color}"{st}{wt} dominant-baseline="middle">{text}</text></svg>')


# action name → icon description
_STAFF = 250
ICONS = {
    "whole": [("E1D2", 0, 0)], "half": [("E1D3", 0, 0)], "quarter": [("E1D5", 0, 0)],
    "eighth": [("E1D7", 0, 0)], "16th": [("E1D9", 0, 0)], "32nd": [("E1DB", 0, 0)],
    "dot": [("E0A4", 0, 0), ("E1E7", 400, 0)], "ddot": [("E0A4", 0, 0), ("E1E7", 400, 0), ("E1E7", 560, 0)],
    "triplet": [("E883", 0, 0)], "rest": [("E4E5", 0, 0)], "mrest": [("E4E3", 0, 0)],
    "sharp": [("E262", 0, 0)], "flat": [("E260", 0, 0)], "natural": [("E261", 0, 0)],
    "dsharp": [("E263", 0, 0)], "dflat": [("E264", 0, 0)],
    "staccato": [("E4A2", 0, 0)], "accent": [("E4A0", 0, 0)],
    "fermata": [("E4C0", 0, 0)], "tenuto": [("E4A4", 0, 0)],
    "tuplet": [("E883", 0, 0)], "tb_clef": [("E050", 0, 0)], "tb_key": [("E262", 0, 0), ("E262", 270, 250)],
    "tb_time": [("E083", 0, 250), ("E084", 0, -250)], "tb_dyn": [("E522", 0, 0)], "tb_orn": [("E566", 0, 0)],
    "tb_hold": [("E4C0", 0, 0)],
    "trill": [("E566", 0, 0)], "short_trill": [("E56C", 0, 0)],
    "breath": [("E4CE", 0, 0)], "caesura": [("E4D1", 0, 0)],
    "trem1": [("E1D5", 0, 0), ("E220", 316, 520)], "trem2": [("E1D5", 0, 0), ("E221", 316, 520)],
    "trem3": [("E1D5", 0, 0), ("E222", 316, 500)], "notrem": [("E1D5", 0, 0)],
    "tb_trem": [("E1D5", 0, 0), ("E222", 316, 500)],
    "marcato": [("E4AC", 0, 0)], "staccatissimo": [("E4A6", 0, 0)],
    "appo": [("E1D7", 0, 0)],
    "notehead": [("E0A9", 0, 0), ("E0DB", 420, 0)],
    "dyn_ppp": [("E52A", 0, 0)], "dyn_pp": [("E52B", 0, 0)], "dyn_p": [("E520", 0, 0)],
    "dyn_mp": [("E52C", 0, 0)], "dyn_mf": [("E52D", 0, 0)], "dyn_f": [("E522", 0, 0)],
    "dyn_ff": [("E52F", 0, 0)], "dyn_fff": [("E530", 0, 0)], "dyn_fp": [("E534", 0, 0)],
    "dyn_sf": [("E536", 0, 0)], "dyn_sfz": [("E539", 0, 0)], "dyn_sfp": [("E537", 0, 0)],
    "dyn_sffz": [("E53B", 0, 0)],
}
EXTRA = {
    "tie": ([("E0A4", 0, 0), ("E0A4", 700, 0)],
            '<path d="M150,-260 Q500,-470 850,-260 Q500,-400 150,-260 Z" stroke-width="12"/>'),
    "slur": ([("E0A4", 0, 0), ("E0A4", 700, -250)],
             '<path d="M140,-280 Q520,-720 860,-60 Q520,-620 140,-280 Z" stroke-width="12"/>'),
    "cresc": ([], '<!--bbox 0 -260 900 260--><path d="M900,-230 L0,0 L900,230" fill="none" stroke-width="30"/>'),
    "dim": ([], '<!--bbox 0 -260 900 260--><path d="M0,-230 L900,0 L0,230" fill="none" stroke-width="30"/>'),
    "multirest": ([], '<!--bbox 0 -260 900 260--><path d="M120,-70 L780,-70 L780,70 L120,70 Z"/>'
                      '<path d="M90,-230 L120,-230 L120,230 L90,230 Z"/><path d="M780,-230 L810,-230 L810,230 '
                      'L780,230 Z"/>'),
}
EXTRA["tb_tempo"] = ([("E1D5", 0, 0)], '<!--bbox -20 -900 640 80--><path d="M360,-470 L620,-470 L620,-420 '
                     'L360,-420 Z"/><path d="M360,-350 L620,-350 L620,-300 L360,-300 Z"/>')
EXTRA["tb_measure"] = EXTRA["multirest"]
# beams: two beamed eighth notes / two eighth notes with separate flags
EXTRA["beam_join"] = ([("E0A4", 0, 0), ("E0A4", 520, 0)],
                      '<!--bbox -20 -900 860 140--><path d="M265,-860 L295,-860 L295,-20 L265,-20 Z"/>'
                      '<path d="M785,-860 L815,-860 L815,-20 L785,-20 Z"/><path d="M265,-880 L815,-880 L815,-760 '
                      'L265,-760 Z"/>')
EXTRA["beam_split"] = ([("E0A4", 0, 0), ("E0A4", 560, 0), ("E240", 265, 860), ("E240", 825, 860)],
                       '<!--bbox -20 -900 1000 140--><path d="M265,-860 L295,-860 L295,-20 L265,-20 Z"/>'
                       '<path d="M825,-860 L855,-860 L855,-20 L825,-20 Z"/>')
EXTRA["grace"] = ([("E1D7", 0, 0)], '<path d="M-70,-300 L470,-700 L490,-670 L-50,-270 Z" stroke-width="10"/>')
EXTRA["gliss"] = ([("E0A4", 0, -250), ("E0A4", 900, 250)],
                  '<!--bbox 0 -400 1200 400--><path d="M300,-180 q40,-70 80,0 t80,0 t80,0 t80,0 t80,0 t80,0 t80,0" '
                  'fill="none" stroke-width="34" transform="rotate(-18 300 -180)"/>')
EXTRA["tb_bar"] = ([], '<!--bbox 0 -500 520 500--><path d="M40,-480 L170,-480 L170,480 L40,480 Z"/>'
                       '<path d="M250,-480 L290,-480 L290,480 L250,480 Z"/>'
                       '<path d="M400,-170 a55,55 0 1,0 0.1,0 Z"/><path d="M400,130 a55,55 0 1,0 0.1,0 Z"/>')
# interval: two-note chord, the added note (on top) marked with a "+"
EXTRA["intervals"] = ([("E0A4", 0, 0), ("E0A4", 0, 500)],
                      '<!--bbox -20 -1150 800 160--><path d="M268,-1150 L300,-1150 L300,0 L268,0 Z"/>'
                      '<path d="M440,-535 L800,-535 L800,-465 L440,-465 Z"/>'
                      '<path d="M585,-680 L655,-680 L655,-320 L585,-320 Z"/>')
TEXT_ICONS = {
    "voice1": ("1", False, True), "voice2": ("2", False, True), "voice3": ("3", False, True),
    "voice4": ("4", False, True),
    # intervals added above (2 = second … 8 = octave), like Alt+digit in MuseScore
    "intervals": ("±3", False, True),
    "delete": ("✕", False, True), "tempo": ("Allegro", False, True), "technique": ("pizz.", True, False),
    "freetext": ("Solo", False, False), "dyntext": ("cresc.", True, False), "noacc": ("∅", False, False),
    "nodyn": ("∅", True, False), "insert": ("✎", False, False), "tb_text": ("T", False, True),
    "tb_voice": ("1·2", False, True), "lyrics": ("L", False, True),
}
VOICE_COLORS = {"voice1": "#1e88e5", "voice2": "#43a047", "voice3": "#d81b60", "voice4": "#8e24aa"}


@lru_cache(maxsize=None)
def icon(name: str, color: str = "#202020", own: bool = True) -> QIcon | None:
    """own: voice icons drawn in their voice colour (False: in `color`)."""
    if name in ("voice1", "voice2"):
        # like MuseScore: quarter note with stem up (voice 1) or down (voice 2), with the number
        col = VOICE_COLORS[name] if own else color
        up = name == "voice1"
        stem = ('<path d="M262,-860 L295,-860 L295,-20 L262,-20 Z"/>' if up
                else '<path d="M0,20 L33,20 L33,860 L0,860 Z"/>')
        num = "1" if up else "2"
        ty = 140 if up else 760
        box = "-20 -880 760 170" if up else "-20 -150 760 880"
        extra = (f'<!--bbox {box}-->{stem}'
                 f'<text x="400" y="{ty}" font-family="Arial" font-weight="bold" font-size="520" '
                 f'fill="{col}" stroke="none">{num}</text>')
        s = glyph_svg([("E0A4", 0, 0)], extra.replace("<path ", f'<path fill="{col}" '), color=col, pad=30)
        return svg_icon(s) if s else None
    if name == "rehearsal":
        # rehearsal mark: boxed letter, as on the score
        s = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><rect x="4" y="4" width="16" height="16" '
             f'rx="1.5" fill="none" stroke="{color}" stroke-width="1.6"/><text x="12" y="17" text-anchor="middle" '
             f'font-family="Arial, sans-serif" font-weight="bold" font-size="12" fill="{color}">A</text></svg>')
        return svg_icon(s)
    if name in ICONS:
        s = glyph_svg(ICONS[name], color=color)
    elif name in EXTRA:
        g, extra = EXTRA[name]
        s = glyph_svg(g, extra.replace("<path ", f'<path stroke="{color}" fill="{color}" ')
                      if "fill=" not in extra else extra.replace("<path ", f'<path stroke="{color}" '), color=color)
    elif name in TEXT_ICONS:
        t, it, bd = TEXT_ICONS[name]
        s = _text_svg(t, VOICE_COLORS.get(name, color) if own else color, italic=it, bold=bd)
    else:
        return None
    return svg_icon(s) if s else None


def voice_icon(name: str) -> QIcon | None:
    """Voice button: symbol in the voice colour, white when the button is pressed (accent background,
    like the other buttons)."""
    from PySide6.QtCore import QSize
    base, white = icon(name), icon(name, "#ffffff", own=False)
    if base is None or white is None:
        return base
    ic = QIcon()
    for mode in (QIcon.Normal, QIcon.Active):
        ic.addPixmap(base.pixmap(QSize(64, 64)), mode, QIcon.Off)
        ic.addPixmap(white.pixmap(QSize(64, 64)), mode, QIcon.On)
    return ic


# --------------------------------------------------------------------------
# "Flat" icons of the command bar (thin lines, 24 × 24), drawn for PartiScan in the style of current
# engraving software.
FLAT = {
    "trash": '<path d="M4 7h16M10 11v6M14 11v6"/><path d="M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12"/>'
             '<path d="M9 7V4h6v3"/>',
    "new": '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/>'
           '<path d="M12 11v6M9 14h6"/>',
    "open": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v1"/>'
            '<path d="M3 7v11a2 2 0 0 0 2 2h13.5a2 2 0 0 0 1.9-1.4L22 12H7.2a2 2 0 0 0-1.9 1.4L3 20"/>',
    "save": '<path d="M5 3h11l3 3v13a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M7 3v5h8V3"/>'
            '<rect x="7" y="13" width="10" height="8" rx="1"/>',
    "capture": '<path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3"/>'
               '<path d="M8 10h8M8 12.5h8M8 15h8"/><circle cx="10" cy="15" r="1.2"/>',
    "scan": '<path d="M4 6h16M4 9.5h16M4 13h16M4 16.5h16"/><path d="M3 21l3-3"/><circle cx="9.5" cy="15.5" r="3.5"/>',
    "undo": '<path d="M9 14L4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/>',
    "redo": '<path d="M15 14l5-5-5-5"/><path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13"/>',
    "export": '<path d="M14 3h7v7"/><path d="M21 3l-9 9"/><path d="M19 14v5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h5"/>',
    "clipboard": '<rect x="7" y="3" width="10" height="4" rx="1"/>'
                 '<path d="M17 5h1a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h1"/>'
                 '<path d="M9 13h6M9 16.5h4"/>',
    "xml": '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/>'
           '<path d="M10 12l-2 2.5 2 2.5M14 12l2 2.5-2 2.5"/>',
    "play": '<path d="M8 5.5v13l10.5-6.5z" fill="FILL"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v6"/><circle cx="12" cy="7.6" r="0.6" fill="FILL"/>',
    "bell": '<path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15z"/><path d="M10 20.5a2 2 0 0 0 4 0"/>',
    "prev": '<path d="M15 6l-6 6 6 6"/>',
    "page_prev": '<circle cx="12" cy="12" r="9.5"/><path d="M13.6 7.8L9.4 12l4.2 4.2"/>',
    "page_next": '<circle cx="12" cy="12" r="9.5"/><path d="M10.4 7.8l4.2 4.2-4.2 4.2"/>',
    "next": '<path d="M9 6l6 6-6 6"/>',
    "up": '<path d="M6 15l6-6 6 6"/>',
    "down": '<path d="M6 9l6 6 6-6"/>',
    "search": '<circle cx="10.5" cy="10.5" r="6.2"/><path d="M15.2 15.2L20.5 20.5"/>',
    "zoom_in": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.3 15.3L21 21"/><path d="M10.5 7.5v6M7.5 10.5h6"/>',
    "zoom_out": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.3 15.3L21 21"/><path d="M7.5 10.5h6"/>',
    "fit_width": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 12h10"/>'
                 '<path d="M9.5 9.5L7 12l2.5 2.5M14.5 9.5L17 12l-2.5 2.5"/>',
    "edit": '<path d="M4 20h4L19 9a2.1 2.1 0 0 0-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    # statistics: bar chart
    "stats": '<path d="M4 20h16"/><path d="M7 16.5V11M12 16.5V5.5M17 16.5v-8"/>',
    # reset: circular arrow back to the start
    "reset": '<path d="M4 4v5h5"/><path d="M4.6 15a8 8 0 1 0 1.9-8.3L4 9"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 '
                '1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1'
                'a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 '
                '1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 '
                '2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 '
                '1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
}


def flat_icon(name: str, color: str = "#e8eaed") -> QIcon | None:
    body = FLAT.get(name)
    if body is None:
        return None
    body = body.replace("FILL", color)
    s = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
         f'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">{body}</svg>')
    return svg_icon(s, 48)


# --------------------------------------------------------------------------
# Icons of the right-hand bar palettes: symbol placed on a staff
_STAFF_W = 1100


def _staff_extra(x0: int = -150, x1: int = _STAFF_W) -> str:
    """Five staff lines (y = 0 … 1000, pointing up; SVG: y pointing down)."""
    lines = "".join(f'<path d="M{x0},{-k * 250 - 9} L{x1},{-k * 250 - 9} L{x1},{-k * 250 + 9} '
                    f'L{x0},{-k * 250 + 9} Z"/>' for k in range(5))
    return f"<!--bbox {x0} -1150 {x1} 150-->" + lines


_CLEF_GLYPH = {("G", 0): "E050", ("G", -1): "E052", ("G", 1): "E053", ("F", 0): "E062", ("F", -1): "E064",
               ("C", 0): "E05C", ("percussion", 0): "E069"}
_SHARP_STEPS = [8, 5, 9, 6, 3, 7, 4]   # F5 C5 G5 D5 A4 E5 B4 (steps above E4, treble clef)
_FLAT_STEPS = [4, 7, 3, 6, 2, 5, 1]    # B4 E5 A4 D5 G4 C5 F4
_DYN_LETTERS = {"p": "E520", "m": "E521", "f": "E522", "r": "E523", "s": "E524", "z": "E525", "n": "E526"}


def _colored(extra: str, color: str) -> str:
    return extra.replace("<path ", f'<path stroke="{color}" fill="{color}" ')


@lru_cache(maxsize=None)
def palette_icon(kind: str, value, color: str = "#202020") -> QIcon | None:
    """Icon of a palette choice: clef, key signature, time signature, dynamic, barline."""
    g, extra = [], ""
    if kind == "clef":
        sign, line, octv = value
        code = _CLEF_GLYPH.get((sign, octv)) or _CLEF_GLYPH.get((sign, 0))
        if code is None:
            return None
        y = 500 if sign == "percussion" else (line - 1) * 250
        g = [(code, 100, y)]
        extra = _staff_extra(-50, 750)
    elif kind == "key":
        g = [("E050", 0, 250)]
        n = abs(int(value))
        steps, code = (_SHARP_STEPS, "E262") if value > 0 else (_FLAT_STEPS, "E260")
        for k in range(n):
            g.append((code, 720 + k * 230, steps[k] * 125))
        extra = _staff_extra(-150, max(1300, 900 + n * 230))
    elif kind == "time":
        b, t = value

        def digits(num, y):
            s = str(num)
            w = 330
            x0 = 200 - (len(s) - 1) * w / 2
            return [(f"E08{d}", x0 + i * w, y) for i, d in enumerate(s)]
        # (free time signature: "X" on the middle line)
        g = digits(b, 750) + digits(t, 250) if b else [("E09C", 60, 500)]
        extra = _staff_extra(-200, 650 + 150 * max(len(str(b)), len(str(t))))
    elif kind == "dyn":
        # dynamic letters as glyphs, the rest ("sub.", "più"…) in italics
        bb = _bboxes()
        x = 0.0
        texts = []
        for tok in str(value).split():
            low = tok.lower()
            if low and all(ch in _DYN_LETTERS for ch in low):
                for ch in low:
                    code = _DYN_LETTERS[ch]
                    g.append((code, x, 0))
                    x += (bb.get(code) or (0, 0, 300, 0, 300))[4] or 300
            else:
                esc = tok.replace("&", "&amp;").replace("<", "&lt;")
                texts.append(f'<text x="{x + 40:.0f}" y="0" font-family="Times New Roman, serif" '
                             f'font-style="italic" font-size="380" fill="{color}" stroke="none">{esc}</text>')
                x += 40 + 190 * len(tok)
            x += 90
        if not g:
            return None
        if texts:
            extra = f"<!--bbox -60 -420 {x:.0f} 160-->" + "".join(texts)
            s = glyph_svg(g, extra, color=color, pad=60)
            return svg_icon(s, 96) if s else None
    elif kind == "volta":
        # volta bracket: vertical line, horizontal line, number
        num, closed = value
        right = '<path d="M1000,-900 L1030,-900 L1030,-500 L1000,-500 Z"/>' if closed else ""
        extra = (f'<!--bbox -40 -1000 1100 -350--><path d="M0,-900 L30,-900 L30,-420 L0,-420 Z"/>'
                 f'<path d="M0,-930 L1030,-930 L1030,-900 L0,-900 Z"/>{right}'
                 + (f'<text x="90" y="-560" font-family="Arial" font-weight="bold" font-size="330" fill="{color}" '
                    f'stroke="none">{num}</text>' if num else ""))
        s = glyph_svg([], _colored(extra, color), color=color, pad=60)
        return svg_icon(s, 96) if s else None
    elif kind == "bar":
        thin, thick = 34, 120
        bars = {"regular": [("l", 0)], "light-light": [("l", 0), ("l", 150)],
                "light-heavy": [("l", 0), ("h", 130)], "repeat-end": [("d", -170), ("l", 0), ("h", 130)],
                "repeat-start": [("h", 0), ("l", 200), ("d", 370)]}.get(value)
        if bars is None:
            return None
        parts = []
        for typ, x in bars:
            x += 500
            if typ == "d":
                parts += [f'<path d="M{x},{-y} m-55,0 a55,55 0 1,0 110,0 a55,55 0 1,0 -110,0 Z"/>' for y in (375, 625)]
            else:
                w = thin if typ == "l" else thick
                parts.append(f'<path d="M{x},-1000 L{x + w},-1000 L{x + w},0 L{x},0 Z"/>')
        extra = _staff_extra(0, 1100) + "".join(parts)
    else:
        return None
    s = glyph_svg(g, _colored(extra, color) if extra else "", color=color, pad=80)
    return svg_icon(s, 96) if s else None
