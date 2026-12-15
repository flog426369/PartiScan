"""Systems of a page set by hand: add, delete, merge, split, enlarge or shrink a system.

The page is shown with its staves (blue; dashed green: added by hand; crossed out in red:
ignored) and its systems (coloured bands). A band holds the staves whose middle falls in it.
Tools of the vertical bar on the left (one active at a time):
- Select (V): click a band to select it, drag its top or bottom edge to resize it (to take a
  staff from the neighbouring system, or to give one back);
- Add a system (A): draw its band on the page. If no staff of the page falls in it, PartiScan
  looks for the staves there with tolerant thresholds, otherwise asks how many to create;
- Split (C): click between two staves of a system to cut it in two;
- Add a staff (P): draw the height of a staff that was not detected (a click: staff centred on
  the click); it joins the system around it, or the nearest one;
- Ignore a staff (I): click a staff detected by mistake (a frame, a line of text, an ossia);
  click again to bring it back; a staff added by hand is removed.
Actions: merge the selected system with the next one (F), delete it (Del), automatic detection,
undo / redo (Ctrl+Z / Ctrl+Y).
The result is stored on the page (manual_systems, manual_staves, removed_staves).
"""
from __future__ import annotations

from statistics import median

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QDialog, QDialogButtonBox, QGraphicsScene, QGraphicsView, QHBoxLayout,
                               QInputDialog, QLabel, QVBoxLayout)

from .. import system_edits as SE

COLORS = [QColor(230, 81, 0), QColor(21, 101, 192), QColor(46, 125, 50), QColor(142, 36, 170),
          QColor(0, 131, 143), QColor(173, 20, 87)]

ICONS = {
    "select": '<path d="M6 3l12 9.5-5.2.9 3 5.8-2.4 1.2-3-5.8L6 18.5z"/>',
    "add_system": '<path d="M3 3v18"/><path d="M6 5h9M6 8h9M6 16h9M6 19h9"/><path d="M19.5 9v6M16.5 12h6"/>',
    "split": '<circle cx="6" cy="6" r="2.8"/><circle cx="6" cy="18" r="2.8"/><path d="M8.2 7.8L20 19"/>'
             '<path d="M8.2 16.2L20 5"/>',
    "merge": '<path d="M3 3h18M3 21h18"/><path d="M12 5.5v5M9.3 8L12 10.7 14.7 8"/><path d="M12 18.5v-5'
             'M9.3 16L12 13.3 14.7 16"/>',
    "delete": '<path d="M4 7h16"/><path d="M9.5 7V4.5h5V7"/><path d="M6.5 7l1 13h9l1-13"/><path d="M10 11v5.5'
              'M14 11v5.5"/>',
    "add_staff": '<path d="M2 5h12M2 9h12M2 13h12M2 17h12"/><path d="M19 8v9M14.5 12.5h9"/>',
    "ignore_staff": '<path d="M2 5h12M2 9h12M2 13h12M2 17h12"/><path d="M16.5 8.5l5.5 5.5M22 8.5l-5.5 5.5"/>',
    "auto": '<path d="M15 4V2M15 16v-2M8 9h2M20 9h2M17.8 11.8L19 13M17.8 6.2L19 5M3 21l9-9M12.2 6.2L11 5"/>',
    "undo": '<path d="M9 14L4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/>',
    "redo": '<path d="M15 14l5-5-5-5"/><path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13"/>',
}
TOOLS = [  # (key, tip, shortcut)
    ("select", "Sélectionner un système, faire glisser son bord haut ou bas pour l'agrandir ou le rétrécir (V)",
     "V"),
    ("add_system", "Ajouter un système omis : tracer sa bande sur la page. Sans portée détectée dedans, "
                   "PartiScan les cherche, sinon demande combien en créer (A)", "A"),
    ("split", "Couper un système en deux : cliquer entre deux de ses portées (C)", "C"),
    ("add_staff", "Ajouter une portée non détectée : tracer sa hauteur (un clic : portée centrée sur le clic) ; "
                  "elle rejoint le système qui l'entoure, ou le plus proche (P)", "P"),
    ("ignore_staff", "Ignorer une portée détectée à tort (cadre, texte, ossia) : cliquer dessus ; cliquer à "
                     "nouveau pour la rétablir. Une portée ajoutée à la main est retirée (I)", "I"),
]
ACTIONS = [
    ("merge", "Fusionner le système sélectionné avec le suivant (F)", "F"),
    ("delete", "Supprimer le système sélectionné : ses portées ne sont plus lues (Suppr)", "Delete"),
    ("auto", "Revenir aux systèmes trouvés par la détection (les portées ajoutées ou ignorées restent)", ""),
    ("undo", "Annuler (Ctrl+Z)", "Ctrl+Z"),
    ("redo", "Rétablir (Ctrl+Y)", "Ctrl+Y"),
]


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


def grouping(staves, bands) -> list:
    """Staves (indices) of each band, in band order; [] for a band without a staff. staves: objects
    with x0, x1, top(x), bottom(x), or dicts with "mid" (and "removed": not counted)."""
    out = [[] for _ in bands]
    for k, st in enumerate(staves):
        if isinstance(st, dict):
            if st.get("removed"):
                continue
            cy = st["mid"]
        else:
            cy = _staff_mid(st)
        for g, (y0, y1) in zip(out, bands):
            if min(y0, y1) <= cy <= max(y0, y1):
                g.append(k)
                break
    return out


def _in_rect(r, xm, ym) -> bool:
    try:
        x0, y0, x1, y1 = (float(v) for v in r[:4])
    except (TypeError, ValueError):
        return False
    return y0 <= ym <= y1 and x0 - 1 <= xm <= x1 + 1


class _BandView(QGraphicsView):
    changed = Signal()
    edited = Signal(str)   # a change made with the mouse (label): the window keeps the undo state

    def __init__(self, image, staves, bands, space, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.NoDrag)
        self.setMouseTracking(True)
        self.setBackgroundBrush(QColor(90, 90, 90))
        from PySide6.QtGui import QPixmap
        pix = self.scene().addPixmap(QPixmap.fromImage(image))
        pix.setZValue(-2)
        self.W, self.H = image.width(), image.height()
        self.scene().setSceneRect(QRectF(0, 0, self.W, self.H))
        self.staves = staves          # dicts: x0, x1, mid, lines [(x0, y0, x1, y1)], manual, removed, rect
        self.space = float(space)
        self.bands = [list(b) for b in bands]
        self.selected = -1
        self.tool = "select"
        self.owner = None             # the window: tool actions (add a system, a staff…)
        self._drag = None   # (band, "top" / "bottom" / "new" / "staff", start y)
        self._linked = None  # neighbouring band sharing the dragged boundary
        self._items = []

    # ---------------------------------------------------------------- drawing
    def redraw(self):
        sc = self.scene()
        for it in self._items:
            sc.removeItem(it)
        self._items = []
        groups = grouping(self.staves, self.bands)
        from PySide6.QtGui import QFont
        f = QFont()
        f.setPixelSize(max(14, int(self.H / 90)))
        f.setBold(True)
        n = 0
        for i, (y0, y1) in enumerate(self.bands):
            col = QColor(COLORS[i % len(COLORS)])
            fill = QColor(col)
            fill.setAlpha(60 if i == self.selected else 28)
            pen = QPen(col, 6 if i == self.selected else 3)
            if not groups[i]:
                pen.setStyle(Qt.DashLine)
            r = sc.addRect(QRectF(4, min(y0, y1), self.W - 8, abs(y1 - y0)), pen, QBrush(fill))
            r.setZValue(-1)
            self._items.append(r)
            if groups[i]:
                n += 1
                txt = f"Système {n} : {len(groups[i])} portée(s)"
            else:
                txt = "Système vide"
            from ..i18n import tr
            t = sc.addSimpleText(tr(txt), f)
            t.setBrush(QBrush(col))
            t.setPos(12, min(y0, y1) + 4)
            self._items.append(t)
        lw = max(1.0, self.space / 8)
        blue = QPen(QColor(0, 150, 255, 170), lw)
        green = QPen(QColor(46, 160, 67, 220), max(1.5, lw * 1.5), Qt.DashLine)
        grey = QPen(QColor(150, 150, 150, 150), lw)
        for st in self.staves:
            pen = grey if st["removed"] else (green if st["manual"] else blue)
            for x0, y0, x1, y1 in st["lines"]:
                self._items.append(sc.addLine(x0, y0, x1, y1, pen))
            if st["removed"]:
                red = QPen(QColor(211, 47, 47), max(2.0, lw * 2))
                top, bot = st["lines"][0][1], st["lines"][-1][1]
                for a, b in (((st["x0"], top), (st["x1"], bot)), ((st["x0"], bot), (st["x1"], top))):
                    self._items.append(sc.addLine(a[0], a[1], b[0], b[1], red))
        # staves outside every system: not read
        inside = {k for g in groups for k in g}
        red = QPen(QColor(211, 47, 47), 4, Qt.DashLine)
        for k, st in enumerate(self.staves):
            if k not in inside and not st["removed"]:
                top, bot = st["lines"][0][1], st["lines"][-1][1]
                r = sc.addRect(QRectF(st["x0"] - 6, top - 6, st["x1"] - st["x0"] + 12, bot - top + 12), red)
                self._items.append(r)
        self.changed.emit()

    def fit(self):
        self.fitInView(self.scene().sceneRect(), Qt.KeepAspectRatio)

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self.fit()

    # ---------------------------------------------------------------- mouse
    def _tol(self) -> float:
        s = self.transform().m22() or 1.0
        return 8.0 / s

    def _edge_at(self, y):
        tol = self._tol()
        best = None
        for i, (y0, y1) in enumerate(self.bands):
            for which, v in (("top", min(y0, y1)), ("bottom", max(y0, y1))):
                dd = abs(y - v)
                if dd <= tol and (best is None or dd < best[0]):
                    best = (dd, i, which)
        return best[1:] if best else None

    def _band_at(self, y):
        return SE.band_at(self.bands, y)

    def staff_at(self, x, y) -> int:
        best = None
        for k, st in enumerate(self.staves):
            top, bot = st["lines"][0][1], st["lines"][-1][1]
            if top - self.space <= y <= bot + self.space and st["x0"] - self.space <= x <= st["x1"] + self.space:
                d = abs(y - st["mid"])
                if best is None or d < best[0]:
                    best = (d, k)
        return best[1] if best else -1

    def mousePressEvent(self, ev):  # noqa: N802
        if ev.button() != Qt.LeftButton:
            return super().mousePressEvent(ev)
        p = self.mapToScene(ev.position().toPoint())
        x = min(max(0.0, p.x()), float(self.W))
        y = min(max(0.0, p.y()), float(self.H))
        if self.tool in ("add_system", "add_staff"):
            self._drag = (-1, "new" if self.tool == "add_system" else "staff", y)
            self._preview = None
            return
        if self.tool == "split":
            self.owner and self.owner.split_at(y)
            return
        if self.tool == "ignore_staff":
            self.owner and self.owner.toggle_staff_at(x, y)
            return
        edge = self._edge_at(y)
        if edge is not None:
            self.selected = edge[0]
            self._drag = (edge[0], edge[1], y)
            self._before = [list(b) for b in self.bands]
            # boundary shared with the neighbouring system: both move (a staff passes from one to the other)
            i0, which0 = edge
            v0 = min(self.bands[i0]) if which0 == "top" else max(self.bands[i0])
            self._linked = next((j for j, b in enumerate(self.bands) if j != i0 and
                                 abs((max(b) if which0 == "top" else min(b)) - v0) <= 2), None)
        else:
            self.selected = self._band_at(y)
        self.redraw()

    def mouseMoveEvent(self, ev):  # noqa: N802
        p = self.mapToScene(ev.position().toPoint())
        y = int(min(max(0.0, p.y()), float(self.H)))
        if self._drag is not None:
            i, which, y_start = self._drag
            if which in ("new", "staff"):
                # rectangle being drawn
                if getattr(self, "_preview", None) is not None:
                    self.scene().removeItem(self._preview)
                col = QColor(46, 160, 67) if which == "staff" else QColor(230, 81, 0)
                fill = QColor(col)
                fill.setAlpha(40)
                self._preview = self.scene().addRect(QRectF(4, min(y_start, y), self.W - 8, abs(y - y_start)),
                                                     QPen(col, 3, Qt.DashLine), QBrush(fill))
                return
            b = self.bands[i]
            if which == "top":
                b[0], b[1] = min(y, max(b) - 2), max(b)
            else:
                b[0], b[1] = min(b), max(y, min(b) + 2)
            j = getattr(self, "_linked", None)
            if j is not None and 0 <= j < len(self.bands):
                o = self.bands[j]
                if which == "top":
                    o[0], o[1] = min(o), max(min(b) - 1, min(o) + 2)
                else:
                    o[0], o[1] = min(max(b) + 1, max(o) - 2), max(o)
            self.redraw()
            return
        if self.tool in ("add_system", "add_staff", "split", "ignore_staff"):
            self.viewport().setCursor(Qt.CrossCursor if self.tool != "ignore_staff" else Qt.PointingHandCursor)
        elif self._edge_at(y) is not None:
            self.viewport().setCursor(Qt.SizeVerCursor)
        else:
            self.viewport().unsetCursor()

    def mouseReleaseEvent(self, ev):  # noqa: N802
        if self._drag is not None:
            i, which, y_start = self._drag
            self._drag = None
            self._linked = None
            if which in ("new", "staff"):
                if getattr(self, "_preview", None) is not None:
                    self.scene().removeItem(self._preview)
                    self._preview = None
                p = self.mapToScene(ev.position().toPoint())
                y = min(max(0.0, p.y()), float(self.H))
                if self.owner is not None:
                    if which == "new":
                        self.owner.add_system(min(y_start, y), max(y_start, y))
                    else:
                        self.owner.add_staff(min(y_start, y), max(y_start, y))
                return
            before = getattr(self, "_before", None)
            self._tidy()
            if before is not None and before != self.bands:
                self.edited.emit("resize")
                if self.owner is not None:
                    self.owner.push_undo_state(before)
            self.redraw()
            return
        super().mouseReleaseEvent(ev)

    def _tidy(self):
        """Bands in page order; an overlap is cut in the middle (a staff belongs to one system)."""
        sel = self.bands[self.selected] if 0 <= self.selected < len(self.bands) else None
        self.bands = sorted(([min(b), max(b)] for b in self.bands), key=lambda b: b[0])
        for a, b in zip(self.bands, self.bands[1:]):
            if a[1] > b[0]:
                if sel is not None and sel == b:
                    a[1] = b[0] - 1      # the band being edited wins
                elif sel is not None and sel == a:
                    b[0] = a[1] + 1
                else:
                    m = (a[1] + b[0]) // 2
                    a[1], b[0] = m, m + 1
        self.bands = [b for b in self.bands if b[1] > b[0]]
        self.selected = next((i for i, b in enumerate(self.bands) if sel is not None and b == sel), -1)


class SystemsDialog(QDialog):
    """Systems of one page. image: QImage of the page; staves: staves found by the detection alone
    (omr.staves.Staff, without the staves added or ignored by hand); auto_systems: their grouping;
    bands, manual, removed: what is stored on the page (manual_systems, manual_staves,
    removed_staves). binary: black-and-white page (search for the staves of an omitted system).
    select_y: the system around this height is selected; tool: tool active at the opening."""

    def __init__(self, parent, image, staves, auto_systems, bands, page_no: int, manual=None, removed=None,
                 binary=None, select_y=None, tool: str = "select"):
        super().__init__(parent)
        self.setWindowTitle(f"Systèmes de la page {page_no}")
        self.resize(1000, 1000)
        self.binary = binary
        spaces = [float(st.space) for st in staves if getattr(st, "space", 0)]
        self.space = median(spaces) if spaces else 20.0
        x0s = [st.x0 for st in staves]
        x1s = [st.x1 for st in staves]
        self.extent = (int(median(x0s)), int(median(x1s))) if staves else (int(image.width() * 0.08),
                                                                           int(image.width() * 0.92))
        removed = [list(r) for r in (removed or [])]
        self.staves = []
        used_rem = set()
        for st in staves:
            xm = (st.x0 + st.x1) / 2
            mid = _staff_mid(st)
            hit = next((k for k, r in enumerate(removed) if _in_rect(r, xm, mid)), None)
            if hit is not None:
                used_rem.add(hit)
            self.staves.append({"x0": st.x0, "x1": st.x1, "mid": mid, "manual": False, "removed": hit is not None,
                                "lines": [(st.x0, float(ln.y(st.x0)), st.x1, float(ln.y(st.x1))) for ln in st.lines]})
        self.other_removed = [r for k, r in enumerate(removed) if k not in used_rem]  # (kept as they are)
        for r in manual or []:
            self._add_manual(r)
        self.auto_bands = bands_from_systems(staves, auto_systems, image.height())
        self._start_state = None
        lay = QVBoxLayout(self)
        help_ = QLabel("Chaque bande colorée est un système : les portées dont le milieu est dans la bande en font "
                       "partie. Outils à gauche : sélectionner (glisser un bord pour agrandir ou rétrécir), "
                       "ajouter un système omis, couper, fusionner, supprimer, ajouter ou ignorer une portée. "
                       "Une portée encadrée de rouge n'appartient à aucun système et ne sera pas lue.")
        help_.setWordWrap(True)
        lay.addWidget(help_)
        mid_row = QHBoxLayout()
        mid_row.setSpacing(0)
        from .source_tools import side_strip, strip_button
        strip, sl = side_strip()
        self.buttons = {}
        self.tool_group = QButtonGroup(self)
        self.tool_group.setExclusive(True)
        for key, tip, _sc in TOOLS:
            b = strip_button(ICONS[key], tip, checkable=True)
            b.clicked.connect(lambda _=False, k=key: self.set_tool(k))
            self.tool_group.addButton(b)
            self.buttons[key] = b
            sl.addWidget(b)
            if key == "split":
                for akey in ("merge", "delete"):
                    self._action_button(akey, sl)
        sl.addSpacing(10)
        for akey in ("auto", "undo", "redo"):
            self._action_button(akey, sl)
        sl.addStretch(1)
        mid_row.addWidget(strip)
        self.view = _BandView(image, self.staves, bands or self.auto_bands, self.space, self)
        self.view.owner = self
        mid_row.addWidget(self.view, 1)
        lay.addLayout(mid_row, 1)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        lay.addWidget(self.summary)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        # keyboard: tools and actions
        for key, _tip, sc_ in TOOLS:
            QShortcut(QKeySequence(sc_), self, lambda k=key: self.set_tool(k))
        for akey, _tip, sc_ in ACTIONS:
            if sc_:
                QShortcut(QKeySequence(sc_), self, lambda k=akey: self.action(k))
        QShortcut(QKeySequence("Backspace"), self, lambda: self.action("delete"))
        QShortcut(QKeySequence("Ctrl+Shift+Z"), self, lambda: self.action("redo"))
        self.undo_stack, self.redo_stack = [], []
        self.view.changed.connect(self._update)
        if select_y is not None:
            self.view.selected = SE.band_at(self.view.bands, select_y)
        self._start_state = self._state()
        self.set_tool(tool if tool in dict((t[0], 1) for t in TOOLS) else "select")
        self.view.redraw()

    # ---------------------------------------------------------------- building
    def _action_button(self, key, sl):
        from .source_tools import strip_button
        tip = next(t for k, t, _s in ACTIONS if k == key)
        b = strip_button(ICONS[key], tip)
        b.clicked.connect(lambda _=False, k=key: self.action(k))
        self.buttons[key] = b
        sl.addWidget(b)

    def _add_manual(self, r):
        """Staff added by hand [x0, y0, x1, y1]: 5 lines at the staff space of the page, centred in
        the frame (as at the reading)."""
        try:
            x0, y0, x1, y1 = (float(v) for v in r[:4])
        except (TypeError, ValueError):
            return
        cy = (y0 + y1) / 2
        lines = [(x0, cy + (k - 2) * self.space, x1, cy + (k - 2) * self.space) for k in range(5)]
        self.staves.append({"x0": x0, "x1": x1, "mid": cy, "manual": True, "removed": False, "lines": lines,
                            "rect": [int(x0), int(round(cy - 2 * self.space)), int(x1),
                                     int(round(cy + 2 * self.space))]})

    def showEvent(self, ev):  # noqa: N802
        super().showEvent(ev)
        self.view.fit()

    # ---------------------------------------------------------------- undo
    def _state(self):
        return ([list(b) for b in self.view.bands] if hasattr(self, "view") else [],
                [dict(st) for st in self.staves])

    def _set_state(self, state):
        bands, staves = state
        self.view.bands = [list(b) for b in bands]
        self.staves[:] = [dict(st) for st in staves]
        self.view.staves = self.staves
        self.view.selected = min(self.view.selected, len(self.view.bands) - 1)

    def push_undo_state(self, bands_before=None):
        """Before a change (bands_before: bands before a drag already made)."""
        st = self._state()
        if bands_before is not None:
            st = ([list(b) for b in bands_before], st[1])
        self.undo_stack.append(st)
        self.redo_stack.clear()
        self._update()

    def _change(self, fn):
        """Change made by a tool or an action: undoable."""
        before = self._state()
        fn()
        if self._state() != before:
            self.undo_stack.append(before)
            self.redo_stack.clear()
        self.view.redraw()

    # ---------------------------------------------------------------- tools
    def set_tool(self, key: str):
        self.view.tool = key
        b = self.buttons.get(key)
        if b is not None and not b.isChecked():
            b.setChecked(True)
        if key == "select":
            self.view.viewport().unsetCursor()

    def keyPressEvent(self, ev):  # noqa: N802
        if ev.key() == Qt.Key_Escape and self.view.tool != "select":
            self.set_tool("select")   # Esc: end of the tool, then (again) closes the window
            return
        super().keyPressEvent(ev)

    def action(self, key: str):
        v = self.view
        if key == "undo":
            if self.undo_stack:
                self.redo_stack.append(self._state())
                self._set_state(self.undo_stack.pop())
                v.redraw()
        elif key == "redo":
            if self.redo_stack:
                self.undo_stack.append(self._state())
                self._set_state(self.redo_stack.pop())
                v.redraw()
        elif key == "merge":
            if 0 <= v.selected < len(v.bands) - 1:
                self._change(lambda: setattr(v, "bands", SE.merge(v.bands, v.selected)))
            else:
                self._say("Sélectionnez d'abord le système à fusionner avec le suivant.")
        elif key == "delete":
            if 0 <= v.selected < len(v.bands):
                def go():
                    v.bands = SE.delete(v.bands, v.selected)
                    v.selected = -1
                self._change(go)
            else:
                self._say("Sélectionnez d'abord le système à supprimer.")
        elif key == "auto":
            def go():
                v.bands = [list(b) for b in self.auto_bands]
                v.selected = -1
            self._change(go)

    def _say(self, text: str):
        from ..i18n import tr
        self.summary.setText(tr(text))

    def _active_mids(self):
        return [st["mid"] for st in self.staves if not st["removed"]]

    def split_at(self, y: float):
        v = self.view
        i = v._band_at(y)
        if i < 0:
            self._say("Cliquez dans le système à couper, entre deux de ses portées.")
            return
        y0, y1 = v.bands[i]
        cut = SE.split_y(self._active_mids(), y0, y1, y)
        if cut is None:
            self._say("Cliquez entre deux portées du système : il faut au moins une portée de chaque côté.")
            return

        def go():
            v.bands = SE.split(v.bands, i, cut)
            v.selected = i + 1
        self._change(go)

    def add_system(self, y0: float, y1: float):
        """Band drawn: new system. Without any staff in it, the staves are looked for in the band, or
        created (number asked)."""
        v = self.view
        if y1 - y0 < max(10.0, 2 * self.space):
            self._say("Tracez la bande du système de haut en bas sur la page.")
            return
        mids = [m for m in self._active_mids() if y0 <= m <= y1]
        new_staves = []
        if not mids:
            x0, x1 = self.extent
            found = []
            if self.binary is not None:
                try:
                    found = SE.find_staves(self.binary, int(y0), int(y1), x0, x1, self.space)
                except Exception:  # noqa: BLE001 — the number is asked instead
                    found = []
            if found:
                new_staves = found
            else:
                sizes = [len(g) for g in grouping(self.staves, v.bands) if g]
                n0 = int(median(sizes)) if sizes else 1
                n_max = max(1, int((y1 - y0) // (5 * self.space)))
                from ..i18n import tr
                n, ok = QInputDialog.getInt(self, tr("Système omis"),
                                            tr("Aucune portée trouvée dans cette bande. Nombre de portées du "
                                               "système à créer :"), min(n0, n_max), 1, max(n_max, 1))
                if not ok:
                    return
                new_staves = SE.even_staves(y0, y1, x0, x1, n, self.space)

        def go():
            for r in new_staves:
                self._add_manual(r)
            v.bands, v.selected = SE.add(v.bands, int(y0), int(y1))
        self._change(go)
        n_new = len(new_staves)
        if n_new:
            self._say(f"Système ajouté avec {n_new} portée(s) créée(s) : vérifiez leur place (outil Ignorer pour "
                      "en retirer une).")
        self.set_tool("select")

    def add_staff(self, y0: float, y1: float):
        """Staff drawn (or clicked): added by hand, in the system around it or the nearest one."""
        v = self.view
        cy = (y0 + y1) / 2
        if any(abs(st["mid"] - cy) < 2.5 * self.space for st in self.staves if not st["removed"]):
            self._say("Il y a déjà une portée à cet endroit.")
            return
        x0, x1 = self.extent

        def go():
            self._add_manual([x0, cy - 2 * self.space, x1, cy + 2 * self.space])
            top, bot = cy - 2 * self.space, cy + 2 * self.space
            i = SE.band_at(v.bands, cy)
            if i < 0:
                if v.bands:
                    # the nearest system grows to take it
                    j = min(range(len(v.bands)), key=lambda k: min(abs(v.bands[k][0] - cy), abs(v.bands[k][1] - cy)))
                    b = v.bands[j]
                    v.bands[j] = [int(min(b[0], top - self.space)), int(max(b[1], bot + self.space))]
                    v.bands = SE.clean(v.bands)
                    v.selected = SE.band_at(v.bands, cy)
                else:
                    v.bands, v.selected = SE.add(v.bands, int(top - self.space), int(bot + self.space))
        self._change(go)

    def toggle_staff_at(self, x: float, y: float):
        k = self.view.staff_at(x, y)
        if k < 0:
            self._say("Cliquez sur une portée pour l'ignorer (ou la rétablir).")
            return

        def go():
            st = self.staves[k]
            if st["manual"]:
                del self.staves[k]
            else:
                st["removed"] = not st["removed"]
        self._change(go)

    # ---------------------------------------------------------------- summary and result
    def _update(self):
        v = self.view
        sel = 0 <= v.selected < len(v.bands)
        if "merge" in self.buttons:
            self.buttons["merge"].setEnabled(sel and v.selected < len(v.bands) - 1)
            self.buttons["delete"].setEnabled(sel)
            self.buttons["undo"].setEnabled(bool(self.undo_stack))
            self.buttons["redo"].setEnabled(bool(self.redo_stack))
        groups = [g for g in grouping(self.staves, v.bands) if g]
        active = sum(1 for st in self.staves if not st["removed"])
        out = active - sum(len(g) for g in groups)
        txt = f"{len(groups)} système(s) : " + ", ".join(str(len(g)) for g in groups) + " portée(s)"
        if out:
            txt += f" ; {out} portée(s) hors système, non lue(s)"
        n_man = sum(1 for st in self.staves if st["manual"])
        n_rem = sum(1 for st in self.staves if st["removed"])
        if n_man:
            txt += f" ; {n_man} portée(s) ajoutée(s) à la main"
        if n_rem:
            txt += f" ; {n_rem} portée(s) ignorée(s)"
        from ..i18n import tr
        self.summary.setText(tr(txt + "."))

    def result_staves(self) -> tuple[list, list]:
        """(staves added by hand, staves ignored) to store on the page."""
        manual = [list(st["rect"]) for st in self.staves if st["manual"]]
        removed = [[int(st["x0"]), int(round(st["lines"][0][1])), int(st["x1"]), int(round(st["lines"][-1][1]))]
                   for st in self.staves if st["removed"]] + [list(r) for r in self.other_removed]
        return manual, removed

    def result_bands(self) -> list:
        """Bands to store on the page; [] when they give the same systems as the detection (and no
        staff was added or ignored)."""
        bands = [list(map(int, b)) for b in self.view.bands]
        manual, removed = self.result_staves()
        if not manual and not removed:
            auto = [g for g in grouping(self.staves, self.auto_bands) if g]
            mine = [g for g in grouping(self.staves, bands) if g]
            if mine == auto and sum(len(g) for g in mine) == len(self.staves):
                return []
        return bands

    def changed_anything(self) -> bool:
        return self._state() != self._start_state
