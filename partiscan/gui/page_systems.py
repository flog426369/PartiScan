"""Systems of the page corrected in the Page tab of Recognition mode, without a window.

Once "Edit the systems" is on, every system of the displayed page is shown as a zone with rounded
corners, from the left of the instrument names, and a tab above it (S1, S2…); its staves are framed
in the same colour. On the page:
- a click on a system (its tab, or between its staves) makes it the active system;
  the instruments panel on the right shows it when the page has been read;
- a click on a staff chooses it, Ctrl+click adds one, a rectangle drawn in the left margin
  chooses several;
- right-click: Assign to the system (A), New system (N), Ignore / Read again (I), Delete the
  system (Del); the same actions are in the left bar.
Each change is stored on the page at once (manual_systems, manual_staves, removed_staves) and
undone with Ctrl+Z. A system changed since the reading (or, before reading, since the last analysis
of the page) is shown in orange, with ↻ on its tab: before reading, it analyses the staves and the
instrument names again (not the notes) and the instruments panel shows the system; after reading,
it re-reads the changed systems, like "Re-read the changed systems", the other systems keeping their
corrections.
"""
from __future__ import annotations
import os

from statistics import median

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QGraphicsDropShadowEffect, QGraphicsItem, QGraphicsLineItem, QGraphicsPathItem,
                               QGraphicsRectItem, QMenu)

from .. import system_edits as SE
from ..i18n import tr
from ..page_state import image_size
from . import reading_guard as guard

COLORS = [QColor(21, 101, 192), QColor(46, 125, 50), QColor(142, 36, 170), QColor(0, 131, 143),
          QColor(173, 20, 87), QColor(93, 64, 55)]
ORANGE = QColor(230, 81, 0)
SELECT = QColor(255, 143, 0)

ICONS = {
    "assign": '<path d="M4 3v18"/><path d="M4 3h3M4 21h3"/><path d="M21 12H10M14.5 7.5L10 12l4.5 4.5"/>',
    "new_system": '<path d="M3 3v18"/><path d="M6 5h9M6 8h9M6 16h9M6 19h9"/><path d="M19.5 9v6M16.5 12h6"/>',
    "ignore": '<path d="M2 5h12M2 9h12M2 13h12M2 17h12"/><path d="M16.5 8.5l5.5 5.5M22 8.5l-5.5 5.5"/>',
    # a system (bracket and staff lines) with a cross of deletion
    "delete": '<path d="M3 4v16"/><path d="M3 4h3M3 20h3"/><path d="M7 7h6M7 11h5M7 15h3"/>'
              '<path d="M15 13l6 6M21 13l-6 6"/>',
    "reread": '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4v7h-7"/>',
    "draw_system": '<path d="M3 5h3M3 19h3M3 5v14"/><path d="M9 8h11M9 12h11M9 16h11" stroke-dasharray="2 2"/>'
                   '<path d="M19.5 2.5v5M17 5h5"/>',
    "edit": '<path d="M3 4v16"/><path d="M3 4h3M3 20h3"/><path d="M10 18l1-4 7.5-7.5 3 3L14 17z"/>',
}
TIPS = {
    "edit": "Modifier les systèmes de la page.",
    "assign": "Affecter les portées choisies au système actif (A).",
    "new_system": "Nouveau système avec les portées choisies (N).",
    "ignore": "Ignorer cette portée dans le système (I).",
    "delete": "Supprimer le système actif (Suppr).",
    "draw_system": "Créer un système : tracer sa hauteur sur la page (D).",
    "reread": "Relire les systèmes modifiés.",
    "refresh": "Actualiser ce système.",
    "refresh_read": "Relire les systèmes modifiés.",
    "refresh_unread": "Lire la page avec ces systèmes.",
    "refresh_same": "Détecter à nouveau les portées de ce système (sans lire les notes).",
}

class SystemTab(QGraphicsItem):
    """Tab of a system above its zone: rounded pill in the colour of the system, its number in
    white and, for a changed system, the ↻ button (refresh). Same size whatever the zoom."""
    H, R = 22.0, 7.0

    def __init__(self, text: str, color: QColor, refresh: bool, active: bool):
        super().__init__()
        self.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
        self.text, self.color, self.refresh, self.active = text, QColor(color), refresh, active
        self.hover_refresh = False
        self.font = QFont()
        self.font.setPixelSize(12)
        self.font.setWeight(QFont.DemiBold)
        self.tw = QFontMetricsF(self.font).horizontalAdvance(text)
        self.w = self.tw + 20 + (26 if refresh else 0)
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.PointingHandCursor)

    def boundingRect(self):
        return QRectF(-2, -self.H - 6, self.w + 4, self.H + 8)

    def refresh_rect(self) -> QRectF:
        """↻ button, in the coordinates of the tab."""
        return QRectF(self.w - 26, -self.H - 4, 26, self.H) if self.refresh else QRectF()

    def paint(self, p: QPainter, _opt, _w=None):
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(0, -self.H - 4, self.w, self.H)
        c = QColor(self.color)
        if not self.active:
            c = c.lighter(112)
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(r, self.R, self.R)
        p.setPen(QColor("white"))
        p.setFont(self.font)
        p.drawText(QRectF(10, r.y(), self.tw + 1, self.H), Qt.AlignVCenter | Qt.AlignLeft, self.text)
        if self.refresh:
            rr = self.refresh_rect()
            p.setPen(QPen(QColor(255, 255, 255, 110), 1))
            p.drawLine(QPointF(rr.x(), rr.y() + 5), QPointF(rr.x(), rr.bottom() - 5))
            if self.hover_refresh:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 255, 255, 60))
                p.drawRoundedRect(rr.adjusted(2, 3, -2, -3), 5, 5)
            # ↻ drawn (arc and arrow head): same look whatever the fonts of the system
            pen = QPen(QColor("white"), 1.8)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            cx, cy, rad = rr.center().x(), rr.center().y(), 5.0
            p.drawArc(QRectF(cx - rad, cy - rad, 2 * rad, 2 * rad), 60 * 16, 290 * 16)
            p.setBrush(QColor("white"))
            p.setPen(Qt.NoPen)
            tip = QPointF(cx + rad * 0.5, cy - rad * 0.87)
            path = QPainterPath(QPointF(tip.x() + 3.6, tip.y() - 0.6))
            path.lineTo(QPointF(tip.x() - 1.0, tip.y() - 3.6))
            path.lineTo(QPointF(tip.x() - 0.4, tip.y() + 2.6))
            path.closeSubpath()
            p.drawPath(path)

    def hoverMoveEvent(self, ev):  # noqa: N802
        on = self.refresh and self.refresh_rect().contains(ev.pos())
        if on != self.hover_refresh:
            self.hover_refresh = on
            self.update()

    def hoverLeaveEvent(self, _ev):  # noqa: N802
        if self.hover_refresh:
            self.hover_refresh = False
            self.update()


class RestorePill(SystemTab):
    """"Put back" button on a deleted staff (greyed), centred on it."""

    def __init__(self, text: str):
        super().__init__(text, QColor("#5f6b7a"), False, True)

    def boundingRect(self):
        return QRectF(-2, -self.H / 2 - 2, self.w + 4, self.H + 4)

    def paint(self, p: QPainter, opt, w=None):
        p.translate(0, self.H / 2 + 4)
        super().paint(p, opt, w)


def tool_icon(body: str, color: str = ""):
    """Icon of a button of the left bar, clearly greyed when the button is disabled (the default
    disabled look of Qt hardly changes a light icon on a dark background)."""
    from PySide6.QtGui import QIcon, QPixmap
    from .source_tools import _c, _icon
    base = _icon(body, color or _c()["text"])
    pm = base.pixmap(48, 48)
    dim = QPixmap(pm.size())
    dim.setDevicePixelRatio(pm.devicePixelRatio())
    dim.fill(Qt.transparent)
    p = QPainter(dim)
    p.setOpacity(0.28)
    p.drawPixmap(0, 0, pm)
    p.end()
    ic = QIcon()
    ic.addPixmap(pm, QIcon.Normal)
    ic.addPixmap(pm, QIcon.Active)
    ic.addPixmap(dim, QIcon.Disabled)
    return ic


def _rounded(rect: QRectF, r: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(rect, r, r)
    return path


# staves found by the detection alone, per page (computed in the background)
_CACHE: dict = {}
_POOL = None


def _pool():
    global _POOL
    if _POOL is None:
        from concurrent.futures import ThreadPoolExecutor
        _POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="systems")
    return _POOL


def _staff_mid(st) -> float:
    xm = (st.x0 + st.x1) / 2
    return (float(st.top(xm)) + float(st.bottom(xm))) / 2


def bands_from_systems(staves, systems, height: float) -> list:
    """Bands [y0, y1] of the detected systems: each band goes halfway to the neighbouring
    systems (so that a resized band keeps all its staves)."""
    spans = []
    for sys_ in systems:
        if not sys_:
            continue
        tops = [float(staves[k].top((staves[k].x0 + staves[k].x1) / 2)) for k in sys_]
        bots = [float(staves[k].bottom((staves[k].x0 + staves[k].x1) / 2)) for k in sys_]
        spans.append([min(tops), max(bots)])
    spans.sort()
    out = []
    for i, (a, b) in enumerate(spans):
        y0 = (spans[i - 1][1] + a) / 2 if i > 0 else max(0.0, a - (b - a) * 0.15 - 20)
        y1 = (b + spans[i + 1][0]) / 2 if i + 1 < len(spans) else min(float(height), b + (b - a) * 0.15 + 20)
        out.append([int(round(y0)), int(round(y1))])
    return out


def raw_data(staves, systems, height: int) -> dict:
    """Staves of the detection alone (dicts) and the bands of its systems."""
    spaces = [float(st.space) for st in staves if getattr(st, "space", 0)]
    space = median(spaces) if spaces else 20.0
    ext = (int(median([st.x0 for st in staves])), int(median([st.x1 for st in staves]))) if staves else None
    out = []
    for st in staves:
        out.append({"x0": float(st.x0), "x1": float(st.x1), "mid": _staff_mid(st), "manual": False,
                    "removed": False, "lines": [(st.x0, float(ln.y(st.x0)), st.x1, float(ln.y(st.x1)))
                                                for ln in st.lines]})
    return {"staves": out, "space": space, "extent": ext, "height": int(height),
            "auto": bands_from_systems(staves, systems, height)}


def _compute(project, page) -> dict:
    from ..project import page_staves_raw
    g, b, staves, systems = page_staves_raw(project, page)
    d = raw_data(staves, systems, g.shape[0])
    if d["extent"] is None:
        d["extent"] = (int(g.shape[1] * 0.08), int(g.shape[1] * 0.92))
    elif b is not None:
        d["left"] = left_of_names(b, staves, d["extent"][0], d["space"])
    return d


def left_of_names(binary, staves, x0: int, space: float):
    """x just before the instrument names written in the margin of the staves (left edge of the ink
    between the page edge and the staves), None if not found."""
    try:
        import numpy as np
        h, w = binary.shape[:2]
        y0 = int(max(0, min(float(st.top(st.x0)) for st in staves) - 2 * space))
        y1 = int(min(h, max(float(st.bottom(st.x0)) for st in staves) + 2 * space))
        a = int(w * 0.02)
        if x0 - a < 4 * space:
            return None
        cols = (np.asarray(binary[y0:y1, a:int(x0)]) > 0).sum(axis=0)
        ink = np.where(cols >= max(2, int(space * 0.3)))[0]
        if ink.size == 0:
            return None
        return float(max(space * 0.4, a + int(ink[0]) - 1.5 * space))
    except Exception:  # noqa: BLE001
        return None


def _key(page):
    return (page.index, getattr(page, "image_file", ""), image_size(page), repr(getattr(page, "prep", None)),
            repr(getattr(page, "crop", None)))


def _in_rect(r, xm, ym) -> bool:
    try:
        x0, y0, x1, y1 = (float(v) for v in r[:4])
    except (TypeError, ValueError):
        return False
    return y0 <= ym <= y1 and x0 - 1 <= xm <= x1 + 1


def model(raw: dict, page) -> dict:
    """The staves of the page as they are read now (added and ignored by hand) and its systems."""
    sp = raw["space"]
    removed = [list(r) for r in (getattr(page, "removed_staves", None) or [])]
    used = set()
    staves = []
    for st in raw["staves"]:
        xm = (st["x0"] + st["x1"]) / 2
        hit = next((k for k, r in enumerate(removed) if _in_rect(r, xm, st["mid"])), None)
        if hit is not None:
            used.add(hit)
        staves.append(dict(st, removed=hit is not None))
    for r in getattr(page, "manual_staves", None) or []:
        try:
            x0, y0, x1, y1 = (float(v) for v in r[:4])
        except (TypeError, ValueError):
            continue
        cy = (y0 + y1) / 2
        if any(not st["removed"] and abs(st["mid"] - cy) <= 3 * sp and min(st["x1"], x1) > max(st["x0"], x0)
               for st in staves):
            continue   # found by the detection as well: a single staff (as the reading does)
        staves.append({"x0": x0, "x1": x1, "mid": cy, "manual": True, "removed": False,
                       "lines": [(x0, cy + (k - 2) * sp, x1, cy + (k - 2) * sp) for k in range(5)]})
    bands = [list(b) for b in (getattr(page, "manual_systems", None) or [])] or [list(b) for b in raw["auto"]]
    drawn = [(float(r[1]) + float(r[3])) / 2 for r in getattr(page, "manual_staves", None) or [] if len(r) > 3]
    bands = SE.cover(bands, [st["mid"] for st in staves if not st["removed"]
                             and any(abs(st["mid"] - y) <= 3 * sp for y in drawn)],
                     [st["mid"] for st in staves if not st["removed"]])
    return {"staves": staves, "bands": bands, "other_removed": [r for k, r in enumerate(removed) if k not in used]}


def result(raw: dict, m: dict, page=None) -> tuple[list, list, list]:
    """(manual_systems, manual_staves, removed_staves) to store on the page; no band when they give
    the systems of the detection (and, on a page already read, those of the reading: the reading may have
    grouped the staves otherwise, a single system of 21 staves where the detection sees two)."""
    sp = raw["space"]
    manual = [[int(st["x0"]), int(round(st["mid"] - 2 * sp)), int(st["x1"]), int(round(st["mid"] + 2 * sp))]
              for st in m["staves"] if st.get("manual")]
    removed = [[int(st["x0"]), int(round(st["lines"][0][1])), int(st["x1"]), int(round(st["lines"][-1][1]))]
               for st in m["staves"] if st.get("removed") and not st.get("manual")] + \
              [list(r) for r in m["other_removed"]]
    bands = [[int(a), int(b)] for a, b in m["bands"]]
    if not manual and not removed:
        auto = [g for g in SE.staff_groups(m["staves"], raw["auto"]) if g]
        mine = [g for g in SE.staff_groups(m["staves"], bands) if g]
        same_read = True
        if page is not None and getattr(page, "read", False):
            rs = read_systems(page)
            same_read = [len(rs[k]) for k in sorted(rs)] == [len(g) for g in mine]
        if mine == auto and sum(len(g) for g in mine) == len(m["staves"]) and same_read:
            bands = []
    return bands, manual, removed


def read_systems(page) -> dict:
    """Middles of the staves of each system read on the page ({} if the page is not read)."""
    if not getattr(page, "read", False):
        return {}
    out: dict = {}
    for st in getattr(page, "staves", None) or []:
        ys = [float(v) for v in getattr(st, "lines", None) or []]
        if ys:
            out.setdefault(int(st.system), []).append(sum(ys) / len(ys))
    return out


class PageSystemsLayer(QObject):
    """Systems of the displayed page drawn over the page viewer of the Page tab, and their
    corrections. win: main window; dlg: instruments window of the tab; viewer: its PageViewer."""

    def __init__(self, win, dlg, viewer):
        super().__init__(dlg)
        self.win, self.dlg, self.viewer = win, dlg, viewer
        self.items = []
        self.sel: set = set()
        self.active = -1
        self.buttons = {}
        self._press = None
        self._rb = None
        self._zones = {}      # system → (x0, top, x1, bottom) of its zone as drawn
        self._resize = None   # edge of a zone being dragged: (system, "top"/"bottom", line item)
        self._edge_cursor = False
        self._sig = None
        self._dlg_k = None
        self.m = None
        self.raw = None
        self.editing = False   # systems shown and corrected (on as soon as the left bar is built)
        self.drawing = False   # "Draw a system" tool
        self._tabs = {}
        viewer.view.viewport().installEventFilter(self)
        viewer.view.viewport().setMouseTracking(True)
        t_ = getattr(dlg, "add_staff", None)
        if t_ is not None and hasattr(t_, "toggled"):
            # one drawing tool at a time: tracing a staff ends the drawing of a system
            t_.toggled.connect(lambda on: on and self.drawing and self.set_drawing(False))
        viewer.view.installEventFilter(self)
        orig = viewer._draw_marks
        self._draw_marks_only = orig

        def draw_marks_and_systems(orig=orig):
            orig()
            self.redraw()
        viewer._draw_marks = draw_marks_and_systems
        self.timer = QTimer(self)
        self.timer.setInterval(300)
        self.timer.timeout.connect(self._poll)
        self.timer.start()

    # ------------------------------------------------------------ page and data
    def page(self):
        pr = getattr(self.win, "project", None)
        i = getattr(self.viewer, "index", -1)
        if pr is None or not (0 <= i < len(pr.pages)):
            return None
        return pr.pages[i]

    def _raw(self, page):
        """Detection of the page: ready, or asked in the background (None meanwhile)."""
        k = _key(page)
        ent = _CACHE.get(k)
        if ent is None:
            if not self.viewer.isVisible():
                return None   # (overview: the detection waits until the page is shown, see _poll)
            while len(_CACHE) > 8:
                _CACHE.pop(next(iter(_CACHE)))
            ent = _CACHE[k] = _pool().submit(_compute, self.win.project, page)
        if hasattr(ent, "done"):
            if not ent.done():
                return None
            try:
                ent = _CACHE[k] = ent.result()
            except Exception:  # noqa: BLE001 — no systems shown on this page
                import traceback
                traceback.print_exc()
                ent = _CACHE[k] = {"staves": [], "space": 20.0, "extent": (0, 0), "height": 0, "auto": []}
        return ent

    def _state_sig(self, page):
        return (page.index, repr(getattr(page, "manual_systems", None)), repr(getattr(page, "manual_staves", None)),
                repr(getattr(page, "removed_staves", None)), bool(getattr(page, "read", False)),
                len(getattr(page, "staves", None) or []), id(page))

    def _poll(self):
        if not self.viewer.isVisible():
            return
        page = self.page()
        if page is None:
            return
        raw = self._raw(page)
        sig = (self._state_sig(page), raw is not None)
        if sig != self._sig:
            if self._sig is None or sig[0][0] != self._sig[0][0]:
                self.sel = set()   # other page
                self.active = -1
                self._dlg_k = None
            self.redraw()
            if raw is not None and getattr(self, "_after_detect", None) is not None:
                self._report_detection(page)
                self.redraw()
        k = getattr(self.dlg, "k", None)
        if k != self._dlg_k and self.m is not None:
            self._dlg_k = k
            b = self._dialog_band()
            if b >= 0 and b != self.active:
                self.active = b
                self.redraw()

    # ------------------------------------------------------------ drawing
    def _clear(self):
        self._tabs = {}
        sc = self.viewer.scene
        for it in self.items:
            try:
                sc.removeItem(it)
            except RuntimeError:
                pass
        self.items = []

    def _add(self, it, z=0.5):
        it.setZValue(z)
        self.viewer.scene.addItem(it)
        self.items.append(it)
        return it

    def redraw(self):
        self._clear()
        page = self.page()
        self.m = self.raw = None
        if page is None:
            self._sig = None
            self._update_buttons()
            self._unlink(page)
            return
        raw = self._raw(page)
        self._sig = (self._state_sig(page), raw is not None)
        if raw is None or not raw["staves"] and not getattr(page, "manual_staves", None):
            self._update_buttons()
            self._unlink(page)
            return
        self.raw, self.m = raw, model(raw, page)
        staves, bands = self.m["staves"], self.m["bands"]
        self.sel = {k for k in self.sel if k < len(staves)}
        if self.active >= len(bands):
            self.active = -1
        sp = raw["space"]
        groups = SE.staff_groups(staves, bands)
        olds = read_systems(page) or self._shown_systems(page, staves, groups)
        changed, gone = SE.changed_systems(staves, bands, olds, sp) if olds else ([], 0)
        self.changed = (changed, gone)
        # state kept for the page (the re-read is offered when the page is left: by then the systems window
        # may already show the next page)
        st_ = self.win.__dict__.setdefault("_systems_state", {})
        st_.pop(id(page), None)
        st_[id(page)] = (self.m, self.raw, self.changed)
        while len(st_) > 4:
            st_.pop(next(iter(st_)))
        if not self.editing:
            # (systems shown only when editing them; the re-read button and the unlinking stay)
            self._update_buttons()
            self._unlink(page)
            return
        x_bar = raw.get("left") or max(sp * 0.5, raw["extent"][0] - 2.6 * sp)
        x_bar = max(sp * 0.4, min(x_bar, raw["extent"][0] - 2 * sp))
        x_end = raw["extent"][1] + sp
        pads = self._zone_extents(staves, groups, sp)
        n = 0
        owner = {}
        self._tabs = {}
        self._restore = {}   # deleted staff → its "Put back" button
        self._zones = {}
        for i, (y0, y1) in enumerate(bands):
            for k in groups[i]:
                owner[k] = i
            if not groups[i]:
                continue
            n += 1
            col = ORANGE if i in changed else COLORS[i % len(COLORS)]
            on = i == self.active
            top, bot = pads[i]
            # zone of the system: rounded corners, fine edge (solid when active, discreet otherwise), very light
            # tint of its colour (the coloured staves stay readable)
            z = QGraphicsPathItem(_rounded(QRectF(x_bar, top, x_end - x_bar, bot - top), 0.9 * sp))
            edge = QColor(col)
            edge.setAlpha(255 if on else 110)
            pen = QPen(edge, 2.0 if on else 1.5)
            pen.setCosmetic(True)
            z.setPen(pen)
            fill = QColor(col)
            fill.setAlpha(22 if on else 9)
            z.setBrush(QBrush(fill))
            self._add(z, 0.4)
            self._zones[i] = (x_bar, top, x_end, bot)
            # tab above the system: pill with its number, ↻ on a changed system
            # ↻ on every system (an undetected staff, a system to read again), not only the changed ones
            refresh = self._can_refresh(page)
            tab = SystemTab(f"S{n}", col, refresh, on)
            tab.setPos(x_bar, top)
            if refresh:
                tab.setToolTip(TIPS["refresh_same"] if i not in changed and not hasattr(self.dlg, "refresh_system")
                               else TIPS["refresh_read"] if getattr(page, "read", False) else
                               TIPS["refresh"] if hasattr(self.dlg, "refresh_system") else TIPS["refresh_unread"])
            sh = QGraphicsDropShadowEffect()
            sh.setBlurRadius(8)
            sh.setOffset(0, 1.5)
            sh.setColor(QColor(0, 0, 0, 70))
            tab.setGraphicsEffect(sh)
            self._add(tab, 0.6)
            self._tabs[i] = tab
        for k, st in enumerate(staves):
            top, bot = st["lines"][0][1], st["lines"][-1][1]
            rect = QRectF(st["x0"] - sp * 0.3, top - sp * 0.4, st["x1"] - st["x0"] + sp * 0.6, bot - top + sp * 0.8)
            chosen = k in self.sel
            if st.get("removed"):
                pen = QPen(QColor(140, 140, 140, 220), 1.5, Qt.DashLine)
                col = QColor(150, 155, 162, 120)
            elif k not in owner:
                pen = QPen(QColor(211, 47, 47), 1.5, Qt.DashLine)    # in no system: not read
                col = None
            else:
                i = owner[k]
                c = ORANGE if i in changed else COLORS[i % len(COLORS)]
                c = QColor(c)
                c.setAlpha(150)
                pen = QPen(c, 1.0, Qt.DashLine if st.get("manual") else Qt.SolidLine)
                col = None
            if chosen:
                pen = QPen(SELECT, 2.5)
            pen.setCosmetic(True)
            r = QGraphicsPathItem(_rounded(rect, 0.35 * sp))
            r.setPen(pen)
            if not self.drawing and not self._tool_busy():
                r.setCursor(Qt.PointingHandCursor)   # a staff can be chosen
            if chosen:
                fill = QColor(SELECT)
                fill.setAlpha(60)
                r.setBrush(QBrush(fill))
            self._add(r, 0.55)
            if st.get("removed"):
                # deleted staff: greyed, with a button to put it back
                v = QGraphicsRectItem(rect)
                v.setPen(QPen(Qt.NoPen))
                v.setBrush(QBrush(col))
                self._add(v, 0.52)
                pill = RestorePill("↩ " + tr("Rétablir la portée"))
                pill.setPos(st["x0"] + 1.5 * sp, (top + bot) / 2)
                pill.setToolTip(tr("Portée supprimée : la rétablir"))
                self._add(pill, 0.65)
                self._restore[k] = pill
        self._update_buttons()
        self._unlink(page)
        self._sync_dialog()

    def _sync_dialog(self):
        """Staves ignored on the page: also deleted in the instruments panel (marked ✕, their instrument
        loses a staff, no instrument can be linked to them); read again (or Ctrl+Z): back in the panel."""
        dlg, vw = self.dlg, self.viewer
        base = getattr(dlg, "_base", None)
        page = self.page()
        if page is not None and self.m is not None and getattr(dlg, "_pv_page", None) == page.index \
                and hasattr(dlg, "refresh_system"):
            self._sync_preview(page)
            return
        if not base or self.m is None or page is None or not hasattr(dlg, "drop_staff") \
                or getattr(dlg, "_mpage", -1) != getattr(vw, "index", -2) or getattr(dlg, "_pv_page", None) is not None:
            return
        want = set()
        for st in self.m["staves"]:
            if not st.get("removed") or st.get("manual"):
                continue
            xm = (st["x0"] + st["x1"]) / 2
            for b in base:
                x, y, w, h = b
                if y <= st["mid"] <= y + h and x - 1 <= xm <= x + w + 1:
                    want.add(tuple(b))
        moved = set()
        # staves of the panel's system that a change of the systems (zone resized, system drawn) put in
        # another system: detached from its instruments
        bands = self.m["bands"]
        cs = [(tuple(b), b[1] + b[3] / 2) for b in base]
        hits = [sum(1 for _b, c in cs if min(bd) <= c <= max(bd)) for bd in bands]
        if hits and max(hits) > 0:
            bi = self._dialog_band()
            if not (0 <= bi < len(bands)) or hits[bi] == 0:
                bi = max(range(len(hits)), key=lambda i: hits[i])
            bd = bands[bi]
            moved = {b for b, c in cs if not min(bd) <= c <= max(bd)} - want
        want |= moved
        key = (page.index, tuple(tuple(b) for b in base))
        if getattr(self, "_dlg_removed_key", None) != key:
            self._dlg_removed_key, self._dlg_removed = key, set()
        mine = self._dlg_removed
        have = {tuple(b) for b in dlg.removed}
        for b in sorted(want - have, key=lambda b: b[1]):
            try:
                if (dlg.drop_staff(b, moved=True) if b in moved else dlg.drop_staff(b)):
                    mine.add(b)
            except Exception:  # noqa: BLE001
                import traceback
                traceback.print_exc()
        for b in sorted(mine - want, key=lambda b: b[1]):
            try:
                dlg.restore_staff(b)
            except Exception:  # noqa: BLE001
                import traceback
                traceback.print_exc()
            mine.discard(b)

    def _sync_preview(self, page):
        """Before reading, page other than the model page shown by the instruments panel (its staves
        analysed, instruments proposed): staves ignored, read again or added on the page (Ctrl+Z
        included) → the system shown analysed again, so that an ignored staff has no instrument left."""
        sig = (page.index, repr(getattr(page, "removed_staves", None) or []),
               repr(getattr(page, "manual_staves", None) or []))
        prev = getattr(self, "_pv_sig", None)
        self._pv_sig = sig
        if prev is None or prev[0] != sig[0] or prev == sig:
            return   # (first look at this page: the panel analysed it as it is)
        mk = getattr(self.viewer, "_marks", (-1, [], None))
        if mk[0] != page.index or not mk[1]:
            return
        y0 = min(m[1] for m in mk[1])
        y1 = max(m[1] + m[3] for m in mk[1])
        dlg, win = self.dlg, self.win

        def go():
            try:
                dlg.refresh_system(win, page.index, y0, y1)
            except Exception:  # noqa: BLE001
                import traceback
                traceback.print_exc()
        QTimer.singleShot(0, go)

    @staticmethod
    def _zone_extents(staves, groups, sp) -> dict:
        """Top and bottom of the zone of each system: an inner margin of about two staff spaces above
        its first staff and below its last one, less where the next system is near (the zones do not
        overlap)."""
        ext = {i: (min(staves[k]["lines"][0][1] for k in g), max(staves[k]["lines"][-1][1] for k in g))
               for i, g in enumerate(groups) if g}
        order = sorted(ext, key=lambda i: ext[i][0])
        out = {}
        for n_, i in enumerate(order):
            t, b = ext[i]
            up = 3.2 * sp
            down = 3.2 * sp
            if n_ > 0:
                gap = t - ext[order[n_ - 1]][1]
                up = max(1.0 * sp, min(up, gap / 2 - 0.1 * sp))
            if n_ < len(order) - 1:
                gap = ext[order[n_ + 1]][0] - b
                down = max(1.0 * sp, min(down, gap / 2 - 0.1 * sp))
            out[i] = (t - up, b + down)
        return out

    def _shown_systems(self, page, staves, groups) -> dict:
        """Page not read: middles of the staves of each system as analysed last (staves and names
        shown by the instruments panel); the first time, the systems as they are now."""
        if getattr(page, "read", False):
            return {}
        shown = self.win.__dict__.setdefault("_systems_shown", {})
        key = (page.index, getattr(page, "image_file", ""), image_size(page))
        if key not in shown:
            shown[key] = self._groups_mids(staves, groups)
        return {i: list(m) for i, m in enumerate(shown[key])}

    @staticmethod
    def _groups_mids(staves, groups) -> list:
        return [[staves[k]["mid"] for k in g] for g in groups if g]

    def _can_refresh(self, page) -> bool:
        return True

    def refresh_system(self, b: int):
        """↻ of the tab of system b. Page read: re-read of the changed systems. Page not read: staves and
        instrument names analysed again (not the notes), the instruments panel shows system b."""
        page = self.page()
        if page is None or self.m is None or not (0 <= b < len(self.m["bands"])):
            return
        ch = list(getattr(self, "changed", ([], 0))[0])
        if not os.environ.get("PS_REFRESHREADS"):
            if getattr(page, "read", False) or not hasattr(self.dlg, "refresh_system"):
                # ↻: staff detection only, never a reading (the re-read is offered when the page is applied
                # or left, if staves were added)
                self.detect_again(b)
                return
        if getattr(page, "read", False):
            self.reread(only=None if b in ch else b)
            return
        if not hasattr(self.dlg, "refresh_system"):
            # instruments panel of a score already partly read: the page is read with its systems
            if getattr(self.win, "bg", None) is None and getattr(self.win, "worker", None) is None \
                    and hasattr(self.win, "read_pages"):
                self.win.statusBar().showMessage(f"Lecture de la page {page.index + 1} avec ces systèmes…", 5000)
                self.win.read_pages([page])
            return
        staves, bands = self.m["staves"], self.m["bands"]
        groups = SE.staff_groups(staves, bands)
        if not groups[b]:
            return
        sp = self.raw["space"]
        y0 = min(staves[k]["lines"][0][1] for k in groups[b]) - sp
        y1 = max(staves[k]["lines"][-1][1] for k in groups[b]) + sp
        label = self._label(b)
        self.win.statusBar().showMessage(f"Analyse des portées et des instruments de {label}…", 4000)
        try:
            s = self.dlg.refresh_system(self.win, page.index, y0, y1)
        except Exception:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            s = -1
        page = self.page()   # (same page; fetched again, as after any change)
        if page is None:
            return
        # the whole page was analysed: all its systems are now as the panel shows them
        self.win.__dict__.setdefault("_systems_shown", {})[
            (page.index, getattr(page, "image_file", ""), image_size(page))] = \
            self._groups_mids(staves, groups)
        self.active = b
        self.redraw()
        self.win.statusBar().showMessage(
            f"{label} actualisé : {len(groups[b])} portée(s), instruments proposés dans le panneau de droite."
            if s >= 0 else f"{label} : aucune portée trouvée à cet endroit par l'analyse.", 8000)

    def detect_again(self, b: int):
        """↻ of an unchanged system: the staves of the page are detected again on its image (not the notes);
        a system whose staves then differ from the reading turns orange (its ↻ reads it)."""
        page = self.page()
        if page is None or self.m is None:
            return
        groups = SE.staff_groups(self.m["staves"], self.m["bands"])
        mid = None
        if 0 <= b < len(groups) and groups[b]:
            mid = sorted(self.m["staves"][k]["mid"] for k in groups[b])[len(groups[b]) // 2]
        _CACHE.pop(_key(page), None)
        self._after_detect = (page.index, mid, self._label(b))
        self.win.statusBar().showMessage(f"{self._label(b)} : détection des portées…", 4000)
        self.redraw()

    def _report_detection(self, page):
        pend = getattr(self, "_after_detect", None)
        if pend is None or self.m is None or page is None or pend[0] != page.index:
            return
        self._after_detect = None
        _i, mid, label = pend
        staves, bands = self.m["staves"], self.m["bands"]
        groups = SE.staff_groups(staves, bands)
        b = next((i for i, g in enumerate(groups) if g and mid is not None and
                  min(staves[k]["mid"] for k in g) - 1 <= mid <= max(staves[k]["mid"] for k in g) + 1), -1)
        n = len(groups[b]) if b >= 0 else 0
        if b >= 0 and b in (getattr(self, "changed", ([], 0))[0]) and getattr(page, "read", False):
            # page read: the system changed is read again (its instruments assigned), the others keep theirs
            self.active = b
            self.win.statusBar().showMessage(f"{label} : {n} portée(s) détectée(s) ; lecture du système et "
                                             "affectation des instruments…", 10000)
            from PySide6.QtCore import QTimer as _QT
            _QT.singleShot(0, self.reread)
            return
        if b >= 0 and b in (getattr(self, "changed", ([], 0))[0]):
            self.active = b
            msg = (f"{label} : {n} portée(s) détectée(s), différentes de la lecture : page à relire."
                   if getattr(page, "read", False) else f"{label} : {n} portée(s) détectée(s).")
        else:
            msg = f"{label} : {n} portée(s) détectée(s), rien de nouveau. Portée manquante : la tracer avec « Ajouter une portée »."
        self.win.statusBar().showMessage(msg, 10000)

    def _refresh_hit(self, vpos) -> int:
        """System whose ↻ button is under the point (viewport coordinates), -1 if none."""
        vw = self.viewer.view
        for i, tab in self._tabs.items():
            if not tab.refresh:
                continue
            try:
                r = tab.deviceTransform(vw.viewportTransform()).mapRect(tab.refresh_rect())
            except RuntimeError:
                continue
            if r.contains(QPointF(vpos)):
                return i
        return -1

    def _tab_hit(self, vpos) -> int:
        vw = self.viewer.view
        for i, tab in self._tabs.items():
            try:
                r = tab.deviceTransform(vw.viewportTransform()).mapRect(tab.boundingRect())
            except RuntimeError:
                continue
            if r.contains(QPointF(vpos)):
                return i
        return -1

    def _unlink(self, page):
        """Staves of the system shown by the instruments window that a change of the systems put in
        another system: no longer linked to its instruments (number and line hidden) until the
        re-read."""
        vw = self.viewer
        hidden = set()
        mk = getattr(vw, "_marks", (-1, [], None))
        if self.m is not None and getattr(page, "read", False) and getattr(self, "changed", ([], 0))[0] \
                and mk[0] == getattr(vw, "index", -2):
            b = self._dialog_band()
            if b >= 0:
                y0, y1 = sorted(self.m["bands"][b])
                hidden = {t for x, y, w, h, t in mk[1] if t and not y0 <= y + h / 2 <= y1}
        if hidden != set(getattr(vw, "hidden_texts", set())):
            vw.hidden_texts = hidden
            self._draw_marks_only()
            sub = getattr(self.dlg, "sub", None)
            if sub is not None and hidden:
                sub.setText(tr(f"{len(hidden)} portée(s) passée(s) dans un autre système : déliée(s) de ce système.")
                            + " " + tr("Relire la page (bouton bleu) pour les relier à leurs instruments."))
            lk = getattr(self.dlg, "links", None)
            if lk is not None:
                lk.update()

    def set_editing(self, on: bool, quiet: bool = False):
        """Systems shown on the page and tools available (on as soon as the left bar is built)."""
        self.editing = bool(on)
        self.win._systems_editing = self.editing   # kept when the tab is rebuilt (after a re-read)
        if not self.editing:
            self.sel = set()
        if not self.editing:
            self.set_drawing(False)
        for k in ("draw_system", "assign", "ignore", "delete"):
            if k in self.buttons:
                self.buttons[k].setVisible(self.editing)
        e = self.buttons.get("edit")
        if e is not None and e.isChecked() != self.editing:
            e.setChecked(self.editing)
        self.redraw()
        if self.editing and not quiet:
            self.win.statusBar().showMessage(
                "Édition des systèmes : cliquez sur un système (son onglet ou entre ses portées), puis sur ses "
                "portées (Ctrl+clic, ou rectangle dans la marge) ; clic droit pour les actions.", 10000)

    def _update_buttons(self):
        b = self.buttons
        if not b:
            return
        ok = self.m is not None
        sel = ok and bool(self.sel)
        act = ok and 0 <= self.active < len(self.m["bands"])
        b["assign"].setEnabled(sel and act)
        if "new_system" in b:
            b["new_system"].setEnabled(sel)
        b["ignore"].setEnabled(sel)
        b["delete"].setEnabled(act)
        if "draw_system" in b:
            b["draw_system"].setEnabled(ok)
        page = self.page()
        ch, gone = getattr(self, "changed", ([], 0)) if ok else ([], 0)
        n = len(ch) or (1 if gone else 0)
        can = bool(page is not None and n)
        rb = b["reread"]
        rb.setEnabled(can and not self._waits(page))
        tip = TIPS["reread"] if page is None or getattr(page, "read", False) else \
            TIPS["refresh"] if hasattr(self.dlg, "refresh_system") else TIPS["refresh_unread"]
        rb.setToolTip(tip)
        rb.setStyleSheet(f"QToolButton{{background:{ORANGE.name()};}}" if can else "")

    # ------------------------------------------------------------ hits
    def _staff_at(self, x, y) -> int:
        if self.m is None:
            return -1
        sp = self.raw["space"]
        best = None
        for k, st in enumerate(self.m["staves"]):
            top, bot = st["lines"][0][1], st["lines"][-1][1]
            if top - sp <= y <= bot + sp and st["x0"] - sp <= x <= st["x1"] + sp:
                d = abs(y - st["mid"])
                if best is None or d < best[0]:
                    best = (d, k)
        return best[1] if best else -1

    def _band_at(self, y) -> int:
        if self.m is None:
            return -1
        i = SE.band_at(self.m["bands"], y)
        if i < 0:
            # tab of the system, just above its band
            i = SE.band_at(self.m["bands"], y + 2.5 * self.raw["space"])
        groups = SE.staff_groups(self.m["staves"], self.m["bands"])
        return i if i >= 0 and groups[i] else -1

    def _in_margin(self, x) -> bool:
        return self.raw is not None and x < self.raw["extent"][0] - 0.5 * self.raw["space"]

    def set_drawing(self, on: bool):
        """Draw a system tool: a band drawn on the page makes a new system."""
        on = bool(on) and self.editing
        if on and getattr(self.dlg, "add_staff", None) is not None and self.dlg.add_staff.isChecked():
            self.dlg.add_staff.setChecked(False)   # one drawing tool at a time
        self.drawing = on
        b = self.buttons.get("draw_system")
        if b is not None and b.isChecked() != on:
            b.setChecked(on)
        try:
            vp = self.viewer.view.viewport()
            if on:
                vp.setCursor(Qt.CrossCursor)
            else:
                vp.unsetCursor()
        except RuntimeError:
            pass
        self.redraw()
        if on:
            self.sel = set()
            self.win.statusBar().showMessage("Créer un système : tracez sa hauteur sur la page, de haut en bas "
                                             "(Échap pour arrêter).", 8000)

    def draw_system(self, y0: float, y1: float):
        """Band drawn: new system. Without any staff in it, the staves are looked for in the band (tolerant
        thresholds), otherwise their number is asked."""
        win = self.win
        page = self.page()
        if page is None or self.m is None:
            return
        raw, m = self.raw, self.m
        sp = raw["space"]
        y0, y1 = sorted((float(y0), float(y1)))
        if y1 - y0 < max(10.0, 2 * sp):
            win.statusBar().showMessage("Tracez la bande du système de haut en bas sur la page.", 5000)
            return
        staves = [dict(st) for st in m["staves"]]
        mids = [st["mid"] for st in staves if not st.get("removed") and y0 <= st["mid"] <= y1]
        added = []
        if not mids:
            x0, x1 = raw["extent"]
            found = []
            try:
                from ..project import page_staves_raw
                _g, binary, _s, _y = win.run_waiting(lambda: page_staves_raw(win.project, page),
                                                     "Recherche des portées dans la bande…") \
                    if hasattr(win, "run_waiting") else page_staves_raw(win.project, page)
                found = SE.find_staves(binary, int(y0), int(y1), x0, x1, sp)
            except Exception:  # noqa: BLE001 — the number is asked instead
                found = []
            if not found:
                from PySide6.QtWidgets import QInputDialog
                sizes = [len(g) for g in SE.staff_groups(m["staves"], m["bands"]) if g]
                n0 = int(median(sizes)) if sizes else 1
                n_max = max(1, int((y1 - y0) // (5 * sp)))
                n, ok = QInputDialog.getInt(self.viewer, tr("Système omis"),
                                            tr("Aucune portée trouvée dans cette bande. Nombre de portées du "
                                               "système à créer :"), min(n0, n_max), 1, max(n_max, 1))
                if not ok:
                    return
                found = SE.even_staves(y0, y1, x0, x1, n, sp)
            for r in found:
                fx0, fy0, fx1, fy1 = (float(v) for v in r[:4])
                cy = (fy0 + fy1) / 2
                added.append({"x0": fx0, "x1": fx1, "mid": cy, "manual": True, "removed": False,
                              "lines": [(fx0, cy + (k - 2) * sp, fx1, cy + (k - 2) * sp) for k in range(5)]})
            staves += added
        bands, i = SE.add(m["bands"], int(y0), int(y1))
        label = tr(f"Système dessiné ({len(added)} portée(s) ajoutée(s))" if added else "Système dessiné")
        self.set_drawing(False)
        self._commit(label, page, staves, bands, i, [])
        if self.m is not None and 0 <= i < len(self.m["bands"]) \
                and SE.staff_groups(self.m["staves"], self.m["bands"])[i]:
            self._assign_new(i, label)

    def draw_staff(self, y0: float, y1: float):
        """Staff that was not detected, drawn on the page (panel shown during a reading: no instruments)."""
        page = self.page()
        if page is None or self.m is None:
            return
        raw, m = self.raw, self.m
        sp = raw["space"]
        y0, y1 = sorted((float(y0), float(y1)))
        if y1 - y0 < max(6.0, sp):
            self.win.statusBar().showMessage("Tracez la hauteur de la portée de haut en bas sur la page.", 5000)
            return
        cy, (x0, x1) = (y0 + y1) / 2, raw["extent"]
        if any(not st.get("removed") and abs(st["mid"] - cy) <= 3 * sp for st in m["staves"]):
            self.win.statusBar().showMessage("Cette portée est déjà détectée.", 5000)
            return
        staves = [dict(st) for st in m["staves"]]
        staves.append({"x0": x0, "x1": x1, "mid": cy, "manual": True, "removed": False,
                       "lines": [(x0, cy + (k - 2) * sp, x1, cy + (k - 2) * sp) for k in range(5)]})
        bands = SE.cover(m["bands"], [cy], [st["mid"] for st in staves if not st.get("removed")])
        self._commit(tr("Portée ajoutée"), page, staves, bands, SE.band_at(bands, cy), [])

    def _waits(self, page) -> bool:
        """Page waiting for its reading, which will use what is set by hand."""
        return getattr(self.win, "bg", None) is not None and page.index in self.win._bg_locked()

    def _tool_busy(self) -> bool:
        t = getattr(self.dlg, "add_staff", None)
        return bool(t is not None and t.isChecked())

    # ------------------------------------------------------------ mouse and keys
    def eventFilter(self, obj, ev):  # noqa: N802
        try:
            vp = self.viewer.view.viewport()
        except RuntimeError:
            return False
        t = ev.type()
        if getattr(self.dlg, "draws_staves", False) and self._tool_busy() and self.m is not None and self.editing:
            if obj is vp:
                return self._draw_event(t, ev)
            if t in (QEvent.ShortcutOverride, QEvent.KeyPress) and ev.key() == Qt.Key_Escape:
                if t == QEvent.KeyPress:
                    self.dlg.add_staff.setChecked(False)
                ev.accept()
                return True
        if obj is self.viewer.view and t == QEvent.ShortcutOverride and not self._tool_busy() \
                and self.m is not None and self.editing \
                and not (ev.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier)) \
                and self._key_used(ev.key()):
            ev.accept()   # keys of the systems before the shortcuts of the window (A: note A…)
            return True
        if obj is self.viewer.view and t == QEvent.KeyPress:
            if self._tool_busy() or self.m is None or not self.editing:
                return False
            key = ev.key()
            acts = {Qt.Key_A: "assign", Qt.Key_I: "ignore", Qt.Key_Delete: "delete",
                    Qt.Key_Backspace: "delete"}
            if ev.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier) or not self._key_used(key):
                return False
            if key == Qt.Key_D:
                self.set_drawing(not self.drawing)
                return True
            if key == Qt.Key_Escape and self.drawing:
                self.set_drawing(False)
                return True
            if key in acts:
                self.action(acts[key])
                return True
            if key == Qt.Key_Escape and self.sel:
                self.sel = set()
                self.redraw()
                return True
            return False
        if obj is not vp or self.m is None or self._tool_busy() or not self.editing:
            return False
        if self.drawing:
            return self._draw_event(t, ev)
        if self._edge_event(t, ev):
            return True
        if t == QEvent.MouseButtonPress:
            pt = self.viewer.view.mapToScene(ev.position().toPoint())
            if ev.button() == Qt.RightButton:
                return self._context(pt, ev.globalPosition().toPoint())
            if ev.button() != Qt.LeftButton:
                return False
            b = self._refresh_hit(ev.position())
            if b >= 0:
                QTimer.singleShot(0, lambda b=b: self.refresh_system(b))
                return True
            k = self._restore_hit(ev.position())
            if k >= 0:
                QTimer.singleShot(0, lambda k=k: self.restore(k))
                return True
            b = self._tab_hit(ev.position())
            if b >= 0:
                if not ev.modifiers() & Qt.ControlModifier:
                    self.sel = set()
                self.set_active(b)
                return True
            self._press = (ev.position(), pt, bool(ev.modifiers() & Qt.ControlModifier))
            if self._in_margin(pt.x()):
                r = QGraphicsRectItem(QRectF(pt, pt))
                pen = QPen(SELECT, 1.5, Qt.DashLine)
                pen.setCosmetic(True)
                r.setPen(pen)
                self._rb = self._add(r, 0.9)
                return True
            return False
        if t == QEvent.MouseMove and self._rb is not None and self._press is not None:
            pt = self.viewer.view.mapToScene(ev.position().toPoint())
            p0 = self._press[1]
            self._rb.setRect(QRectF(QPointF(p0.x(), p0.y()), QPointF(max(pt.x(), self.raw["extent"][1]), pt.y()))
                             .normalized())
            return True
        if t == QEvent.MouseButtonRelease and ev.button() == Qt.LeftButton and self._press is not None:
            pos0, p0, ctrl = self._press
            self._press = None
            pt = self.viewer.view.mapToScene(ev.position().toPoint())
            moved = (ev.position() - pos0).manhattanLength() > 5
            rb, self._rb = self._rb, None
            if rb is not None:
                try:
                    self.viewer.scene.removeItem(rb)
                except RuntimeError:
                    pass
                if rb in self.items:
                    self.items.remove(rb)
                if moved:
                    y0, y1 = sorted((p0.y(), pt.y()))
                    hit = {k for k, st in enumerate(self.m["staves"]) if y0 <= st["mid"] <= y1}
                    self.sel = (self.sel | hit) if ctrl else hit
                    self.redraw()
                    self._say_selection()
                    return True
            if not moved:
                self._click(pt, ctrl)
            return rb is not None
        return False

    def _restore_hit(self, vpos) -> int:
        """Deleted staff whose "Put back" button is under the point (viewport coordinates), or -1."""
        vw = self.viewer.view
        for k, it in (getattr(self, "_restore", None) or {}).items():
            try:
                if it.deviceTransform(vw.viewportTransform()).mapRect(it.boundingRect()).contains(vpos):
                    return k
            except RuntimeError:
                pass
        return -1

    def restore(self, k: int):
        """Deleted staff read again."""
        if self.m is not None and 0 <= k < len(self.m["staves"]) and self.m["staves"][k].get("removed"):
            mid = self.m["staves"][k]["mid"]
            self.sel = {k}
            self.action("ignore")
            dlg, page = self.dlg, self.page()
            # staff deleted before the reading: the panel does not have it yet
            if page is not None and getattr(page, "read", False) and hasattr(dlg, "staff_back") \
                    and getattr(dlg, "_base", None) and getattr(dlg, "_mpage", -1) == page.index \
                    and not any(y <= mid <= y + h for _x, y, _w, h in dlg._base):
                dlg.staff_back(mid)

    def _key_used(self, key) -> bool:
        """Key of the systems tools, used now (otherwise it goes on to the window)."""
        if key in (Qt.Key_A, Qt.Key_I):
            return bool(self.sel)
        if key in (Qt.Key_Delete, Qt.Key_Backspace):
            return bool(self.sel) or (self.m is not None and 0 <= self.active < len(self.m["bands"]))
        if key == Qt.Key_D:
            return True
        if key == Qt.Key_Escape:
            return bool(self.sel) or self.drawing
        return False

    def _draw_event(self, t, ev) -> bool:
        """Draw a system tool: band drawn from top to bottom (the whole width of the staves)."""
        if t == QEvent.MouseButtonPress and ev.button() == Qt.LeftButton:
            pt = self.viewer.view.mapToScene(ev.position().toPoint())
            x0, x1 = self.raw["extent"]
            r = QGraphicsRectItem(QRectF(x0, pt.y(), x1 - x0, 0))
            pen = QPen(SELECT, 2, Qt.DashLine)
            pen.setCosmetic(True)
            r.setPen(pen)
            fill = QColor(SELECT)
            fill.setAlpha(40)
            r.setBrush(QBrush(fill))
            self._rb = self._add(r, 0.9)
            self._press = (ev.position(), pt, False)
            return True
        if t == QEvent.MouseMove and self._rb is not None and self._press is not None:
            pt = self.viewer.view.mapToScene(ev.position().toPoint())
            y0 = self._press[1].y()
            x0, x1 = self.raw["extent"]
            self._rb.setRect(QRectF(x0, min(y0, pt.y()), x1 - x0, abs(pt.y() - y0)))
            return True
        if t == QEvent.MouseButtonRelease and ev.button() == Qt.LeftButton and self._press is not None:
            pt = self.viewer.view.mapToScene(ev.position().toPoint())
            y0 = self._press[1].y()
            self._press = None
            rb, self._rb = self._rb, None
            if rb is not None:
                try:
                    self.viewer.scene.removeItem(rb)
                except RuntimeError:
                    pass
                if rb in self.items:
                    self.items.remove(rb)
            draw = self.draw_staff if self._tool_busy() else self.draw_system
            QTimer.singleShot(0, lambda a=y0, b=pt.y(): draw(a, b))
            return True
        return t in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease, QEvent.MouseButtonDblClick)

    # ------------------------------------------------------------ zone of a system resized
    def _edge_at(self, vpos):
        """(system, "top"/"bottom") whose zone edge is under the point (viewport coordinates), None."""
        vw = self.viewer.view
        pt = vw.mapToScene(vpos.toPoint())
        scale = max(1e-6, vw.transform().m22())
        tol = 6 / scale
        best = None
        for i, (x0, top, x1, bot) in self._zones.items():
            if not (x0 - tol <= pt.x() <= x1 + tol):
                continue
            for side, y in (("top", top), ("bottom", bot)):
                d = abs(pt.y() - y)
                if d <= tol and (best is None or d < best[0]):
                    best = (d, i, side)
        return None if best is None else (best[1], best[2])

    def _edge_event(self, t, ev) -> bool:
        """Top or bottom edge of a system zone dragged: the band of the system follows; the staves left
        outside are no longer in the system (not read), those taken in join it."""
        vp = self.viewer.view.viewport()
        if t == QEvent.MouseMove and self._resize is None and self._press is None:
            on = self._edge_at(ev.position()) is not None
            if on or on != self._edge_cursor:
                self._edge_cursor = on
                if on:
                    vp.setCursor(Qt.SizeVerCursor)
                    # (the view puts back its own cursor after the move when the mouse left a staff, whose
                    # cursor is a hand: set again once it is done)
                    QTimer.singleShot(0, lambda v=vp: self._edge_cursor and v.setCursor(Qt.SizeVerCursor))
                else:
                    vp.unsetCursor()
            return False
        if t == QEvent.MouseButtonPress and ev.button() == Qt.LeftButton and self._resize is None:
            hit = self._edge_at(ev.position())
            if hit is None:
                return False
            x0, top, x1, bot = self._zones[hit[0]]
            y = top if hit[1] == "top" else bot
            ln = QGraphicsLineItem(x0, y, x1, y)
            pen = QPen(SELECT, 2.0, Qt.DashLine)
            pen.setCosmetic(True)
            ln.setPen(pen)
            self._add(ln, 0.95)
            self._resize = (hit[0], hit[1], ln)
            return True
        if t == QEvent.MouseMove and self._resize is not None:
            pt = self.viewer.view.mapToScene(ev.position().toPoint())
            ln = self._resize[2]
            l_ = ln.line()
            ln.setLine(l_.x1(), pt.y(), l_.x2(), pt.y())
            return True
        if t == QEvent.MouseButtonRelease and self._resize is not None:
            i, side, ln = self._resize
            self._resize = None
            y = ln.line().y1()
            try:
                self.viewer.scene.removeItem(ln)
            except RuntimeError:
                pass
            if ln in self.items:
                self.items.remove(ln)
            QTimer.singleShot(0, lambda: self.resize_zone(i, side, y))
            return True
        return False

    def resize_zone(self, i: int, side: str, y: float):
        """Edge of system i moved to y (page coordinates): its band follows, kept between its neighbours."""
        page = self.page()
        if page is None or self.m is None or not (0 <= i < len(self.m["bands"])):
            return
        staves = self.m["staves"]
        bands = [list(b) for b in self.m["bands"]]
        y0, y1 = sorted(bands[i])
        others = [sorted(b) for j, b in enumerate(bands) if j != i]
        if side == "top":
            lim = max([b[1] for b in others if b[1] <= y0 + 1] or [0.0])
            y0 = max(lim, min(y, y1 - 1))
        else:
            lim = min([b[0] for b in others if b[0] >= y1 - 1] or [float(self.raw.get("height") or 1e9)])
            y1 = min(lim, max(y, y0 + 1))
        bands[i] = [int(round(y0)), int(round(y1))]
        old_n = len(SE.staff_groups(staves, self.m["bands"])[i])
        # zone enlarged over ignored staves (crossed out) inside the band: they are read again and join the
        # system (the band already held them, only the zone drawn around its read staves was smaller)
        z = getattr(self, "_zones", {}).get(i)
        if z is not None:
            lo, hi = (z[3], y) if side == "bottom" else (y, z[1])
            back = [k for k, st in enumerate(staves) if st.get("removed") and not st.get("manual")
                    and lo < st["mid"] < hi and min(bands[i]) <= st["mid"] <= max(bands[i])]
            if back:
                staves = [dict(st, removed=False) if k in back else st for k, st in enumerate(staves)]
                pts = [((st["x0"] + st["x1"]) / 2, st["mid"]) for k, st in enumerate(staves) if k in back]
                other = [r for r in self.m.get("other_removed", [])
                         if not any(_in_rect(r, xm, ym) for xm, ym in pts)]
                if other != self.m.get("other_removed", []):
                    self.m = dict(self.m, other_removed=other)
        new_n = len(SE.staff_groups(staves, bands)[i])
        label = self._label(i) or tr("Système")
        self._commit(f"{label} : zone redimensionnée ({old_n} → {new_n} portée(s))", page, staves, bands, i, [])
        if new_n > old_n:
            self._assign_new(i, f"{label} : {new_n - old_n} portée(s) ajoutée(s)")

    def _assign_new(self, i: int, what: str):
        """Staves that joined system i (zone enlarged, system drawn): read and given their instruments at once
        (page read: the system is read again; page not read: its staves and instrument names analysed again)."""
        from PySide6.QtCore import QTimer as _QT
        page = self.page()
        if page is not None and getattr(page, "read", False):
            self.win.statusBar().showMessage(f"{what} ; lecture du système et affectation des instruments…", 10000)
            _QT.singleShot(0, self.reread)
        elif page is not None and hasattr(self.dlg, "refresh_system"):
            _QT.singleShot(0, lambda b=i: self.refresh_system(b))

    def _click(self, pt, ctrl: bool):
        k = -1 if self._in_margin(pt.x()) else self._staff_at(pt.x(), pt.y())
        if k >= 0:
            if ctrl:
                self.sel ^= {k}
            else:
                self.sel = {k}
            self.redraw()
            self._say_selection()
            return
        b = self._band_at(pt.y())
        if not ctrl:
            self.sel = set()
        if b >= 0:
            self.set_active(b)
        else:
            self.redraw()

    def _say_selection(self):
        n = len(self.sel)
        if not n:
            return
        a = self._label(self.active)
        # (each piece translated: the whole sentence depends on the selection)
        self.win.statusBar().showMessage(
            tr(f"{n} portée(s) choisie(s)") + " — "
            + (tr("A pour les affecter à #").replace("#", a, 1) if a else
               tr("cliquez sur un système pour pouvoir les lui affecter"))
            + " — " + tr("N pour en faire un nouveau système, I pour les ignorer (clic droit : menu)."), 8000)

    def _label(self, i) -> str:
        if self.m is None or not (0 <= i < len(self.m["bands"])):
            return ""
        groups = SE.staff_groups(self.m["staves"], self.m["bands"])
        if not groups[i]:
            return ""
        return f"S{sum(1 for g in groups[:i + 1] if g)}"

    def set_active(self, b: int):
        self.active = b
        self.redraw()
        self._show_in_dialog(b)

    # ------------------------------------------------------------ the instruments window follows
    def _dialog_systems(self):
        """(k, middle of the first staff) of the systems of the instruments window on this page."""
        win, dlg, page = self.win, self.dlg, self.page()
        systems = getattr(dlg, "systems", None)
        if page is None or not systems or not hasattr(win, "_system_key") or not getattr(page, "read", False) \
                or type(dlg).__name__ != "SystemInstrumentsDialog":
            return []
        sp = self.raw["space"] if self.raw else 20.0
        out = []
        for k, r in enumerate(systems):
            try:
                key = win._system_key(win._find_system(win._system_key(r), r))
            except Exception:  # noqa: BLE001
                continue
            if key is not None and key[0] == page.index:
                out.append((k, key[1] + 2 * sp))
        return out

    def _dialog_band(self) -> int:
        k = getattr(self.dlg, "k", None)
        if k is None or self.m is None:
            return -1
        for k2, y in self._dialog_systems():
            if k2 == k:
                return self._band_at(y)
        return -1

    def _show_in_dialog(self, b: int):
        if self.m is None:
            return
        for k, y in self._dialog_systems():
            if self._band_at(y) == b:
                if k != getattr(self.dlg, "k", None) and hasattr(self.dlg, "_go"):
                    self._dlg_k = k
                    self.dlg._go(k)
                return

    # ------------------------------------------------------------ context menu
    def _context(self, pt, gpos) -> bool:
        k = self._staff_at(pt.x(), pt.y()) if not self._in_margin(pt.x()) else -1
        b = self._band_at(pt.y())
        if k < 0 and b < 0:
            return False
        if k >= 0 and k not in self.sel:
            self.sel = {k}
        if k < 0:
            self.sel = set()
            self.active = b
            self._show_in_dialog(b)
        self.redraw()
        menu = QMenu(self.viewer)
        a = self._label(self.active)
        n = len(self.sel)
        if n:
            act = menu.addAction(tr("Affecter au système #").replace("#", a, 1) if a else "Affecter au système (choisir d'abord le système)",
                                 lambda: self.action("assign"))
            act.setShortcut("A")
            act.setEnabled(bool(a))
            back = all(self.m["staves"][j].get("removed") for j in self.sel)
            menu.addAction(("Lire à nouveau la portée" if n == 1 else "Lire à nouveau les portées") if back else
                           ("Ignorer la portée" if n == 1 else
                            f"Ignorer les {n} portées"),
                           lambda: self.action("ignore")).setShortcut("I")
            menu.addSeparator()
        if a:
            menu.addAction(tr("Supprimer le système #").replace("#", a, 1), lambda: self.action("delete")).setShortcut("Del")
        if self.buttons.get("reread") is not None and self.buttons["reread"].isEnabled():
            menu.addSeparator()
            menu.addAction("Relire les systèmes modifiés", lambda: self.action("reread"))
        menu.exec(gpos)
        return True

    # ------------------------------------------------------------ actions
    def action(self, key: str):
        win = self.win
        page = self.page()
        if page is None or self.m is None:
            win.statusBar().showMessage("Systèmes de la page : détection des portées en cours…", 4000)
            return
        if key == "reread":
            return self.reread()
        if getattr(win, "worker", None) is not None:
            win.statusBar().showMessage("Lecture en cours : modifiez les systèmes à la fin de la lecture.", 5000)
            return
        if page.index in guard.busy(win):
            win.statusBar().showMessage(guard.PAGE_BUSY, 6000)
            return
        raw, m = self.raw, self.m
        sp, H = raw["space"], raw["height"] or 100000
        sel = sorted(self.sel)
        extra = []
        if key == "assign":
            if not sel or self._label(self.active) == "":
                win.statusBar().showMessage("Choisissez d'abord le système (clic sur sa barre dans la marge), puis "
                                            "les portées à lui affecter.", 6000)
                return
            label = tr("Portées affectées au système #").replace("#", self._label(self.active), 1)
            staves, bands, i, extra = SE.assign(m["staves"], m["bands"], sel, self.active, H, sp)
        elif key == "new_system":
            if not sel:
                win.statusBar().showMessage("Choisissez d'abord les portées du nouveau système.", 5000)
                return
            label = tr("Nouveau système")
            staves, bands, i, extra = SE.new_system(m["staves"], m["bands"], sel, H, sp)
        elif key == "ignore":
            if not sel:
                win.statusBar().showMessage("Choisissez d'abord les portées à ignorer.", 5000)
                return
            back = all(m["staves"][k].get("removed") for k in sel)
            label = tr("Portées lues à nouveau" if back else "Portées ignorées")
            staves, bands = SE.ignore(m["staves"], m["bands"], sel, H, sp)
            if back:
                i = SE.band_at(bands, m["staves"][sel[0]]["mid"])
            else:
                # the active system stays active (found again by one of its staves still read)
                g = SE.staff_groups(m["staves"], m["bands"])
                keep = [m["staves"][k]["mid"] for k in (g[self.active] if 0 <= self.active < len(g) else [])
                        if k not in sel]
                i = SE.band_at(bands, keep[0]) if keep else -1
        elif key == "delete":
            a = self._label(self.active)
            if not a:
                win.statusBar().showMessage("Choisissez d'abord le système à supprimer (clic sur sa barre).", 5000)
                return
            label = tr("Système # supprimé").replace("#", a, 1)
            staves, bands = SE.delete_system(m["staves"], m["bands"], self.active, H, sp)
            i = -1
        else:
            return
        self._commit(label, page, staves, bands, i, extra)

    def _commit(self, label, page, staves, bands, i, extra):
        """Systems changed: stored on the page (one undo step), shown, said in the status bar."""
        win, raw, m = self.win, self.raw, self.m
        new = dict(m, staves=staves, bands=bands)
        res = result(raw, new, page)
        old = ([list(b) for b in (getattr(page, "manual_systems", None) or [])],
               [list(r) for r in (getattr(page, "manual_staves", None) or [])],
               [list(r) for r in (getattr(page, "removed_staves", None) or [])])
        if [[[int(v) for v in r] for r in x] for x in res] == [[[int(v) for v in r] for r in x] for x in old]:
            return
        with guard.structure_edit(win, page, f"{label} ({tr('page')} {page.index + 1})") as ok:
            if ok:
                page = self.page()
                page.manual_systems, page.manual_staves, page.removed_staves = res
        if not ok:   # (its reading has just started)
            win.statusBar().showMessage(guard.PAGE_BUSY, 6000)
            self.redraw()
            return
        waits = self._waits(page)
        win.project.modified = True
        if hasattr(win, "_update_title"):
            win._update_title()
        self.sel = set()
        self.active = i if i is not None else -1
        self.redraw()
        if getattr(page, "read", False) and not waits:
            from ..page_state import structure
            kind, n = self.reread_needed(page)
            page.reread = {"kind": kind, "n": int(n), "struct": structure(page),
                           "ys": (getattr(page, "reread", None) or {}).get("ys", []),
                           **({"unchecked": True} if (getattr(page, "reread", None) or {}).get("unchecked") else {})}
        self._show_in_dialog(self.active)
        # (label already translated; each added piece translated on its own)
        msg = label
        if extra:
            msg += " ; " + tr(f"{len(extra)} portée(s) placée(s) entre elles suivent aussi "
                              "(un système ne peut pas sauter de portée)")
        if getattr(page, "read", False) and not waits:
            msg += ". " + tr("Page à relire pour en tenir compte (bouton bleu) ; Ctrl+Z pour annuler.")
        else:
            msg += ". " + tr("Utilisé à la lecture de la page. Ctrl+Z pour annuler.")
        win.statusBar().showMessage(msg, 10000)

    def reread(self, only=None):
        """Re-read of the changed systems; only: index (or indexes) of an unchanged system to read again as well
        (↻ of its tab)."""
        win, page = self.win, self.page()
        if page is None:
            return
        if not getattr(page, "read", False):
            # page not read: same as the ↻ of a changed system (the active one if it changed)
            ch = list(getattr(self, "changed", ([], 0))[0]) if self.m is not None else []
            if not ch:
                win.statusBar().showMessage("Page pas encore lue : les systèmes corrigés seront utilisés à sa "
                                            "lecture.", 6000)
                return
            self.refresh_system(self.active if self.active in ch else ch[0])
            return
        if self._waits(page):
            win.statusBar().showMessage("Page en attente de lecture : les systèmes corrigés seront utilisés à sa "
                                        "lecture.", 6000)
            return
        if getattr(win, "bg", None) is not None or getattr(win, "worker", None) is not None:
            # (a second change while the first re-read runs: read again once it is over, same page only)
            win.statusBar().showMessage("Lecture en cours : les systèmes modifiés seront relus juste après.", 6000)
            idx = page.index
            if getattr(self, "_reread_queued", None) != idx:
                self._reread_queued = idx

                def later():
                    if getattr(win, "bg", None) is not None or getattr(win, "worker", None) is not None:
                        QTimer.singleShot(500, later)
                        return
                    self._reread_queued = None
                    try:
                        p_ = self.page()
                    except RuntimeError:   # (panel closed meanwhile)
                        return
                    if p_ is not None and p_.index == idx and getattr(p_, "read", False):
                        try:
                            self.redraw()
                        except RuntimeError:
                            return
                        ch = getattr(self, "changed", ([], 0))
                        if ch[0] or ch[1]:
                            self.reread(only)
                QTimer.singleShot(500, later)
            return
        plan = self.reread_plan(page, only)
        win._page_undo(f"Systèmes de la page {page.index + 1} relus", [])
        if self.m is not None and not getattr(page, "manual_systems", None) and \
                (getattr(self, "changed", ([], 0))[0] or getattr(self, "changed", ([], 0))[1]):
            # systems shown = those of the detection, grouped otherwise by the reading: kept for the re-read
            page.manual_systems = [[int(a), int(b)] for a, b in self.m["bands"]]
            win.project.modified = True
        win._reread_keeping_systems(page, plan)

    def reread_needed(self, page, systems: bool = True) -> tuple[str, int]:
        """Structure of a read page changed since its reading, so that only a re-read takes it into account:
        ("staves", n) n staves found (added by hand or detected again) that the reading did not have;
        ("systems", n) n systems regrouped or staves ignored (only if systems); ("", 0) otherwise."""
        st_ = self._state(page)
        if page is None or not getattr(page, "read", False) or st_ is None:
            return "", 0
        m, raw, changed = st_
        sp = raw["space"]
        read = [v for vs in read_systems(page).values() for v in vs]
        if not read:
            return "", 0
        active = [st for st in m["staves"] if not st.get("removed")]
        added = [st for st in active if not any(abs(st["mid"] - v) <= 1.5 * sp for v in read)]
        if added:
            return "staves", len(added)
        if systems:
            ch, gone = changed
            if ch or gone or len(active) < len(read):
                return "systems", max(len(ch), gone, 1)
        return "", 0

    def _state(self, page):
        """(model, detection, changed systems) of the page: the current ones if it is displayed, otherwise those
        of its last display."""
        if page is None:
            return None
        if self.page() is page and self.m is not None and self.raw is not None:
            return self.m, self.raw, getattr(self, "changed", ([], 0))
        return self.win.__dict__.get("_systems_state", {}).get(id(page))

    def reread_plan(self, page, only=None) -> list:
        """Systems of the page whose notes are not read again at its re-read (their measures are put back)."""
        win = self.win
        plan = []
        st_ = self._state(page)
        if st_ is not None:
            m_, raw_ = st_[0], st_[1]
            # unchanged systems: their notes are not read again (their measures are put back)
            try:
                groups = [[m_["staves"][k]["mid"] for k in g]
                          for g in SE.staff_groups(m_["staves"], m_["bands"]) if g]
                plan = SE.skip_plan(win.project.score, page, groups, raw_["space"])
                for only in ([] if only is None else [only] if isinstance(only, int) else list(only)):
                    g_ = SE.staff_groups(m_["staves"], m_["bands"])
                    mids_ = sorted(m_["staves"][k]["mid"] for k in g_[only]) if 0 <= only < len(g_) else []
                    sp_ = raw_["space"]
                    plan = [e for e in plan if not (len(e["mids"]) == len(mids_) and all(
                        abs(a - b_) <= 1.5 * sp_ for a, b_ in zip(sorted(e["mids"]), mids_)))]
            except Exception:  # noqa: BLE001 — whole page read again
                import traceback
                traceback.print_exc()
                plan = []
        return plan
