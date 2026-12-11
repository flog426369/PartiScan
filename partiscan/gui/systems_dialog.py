"""Systems of a page set by hand: add, delete, resize a system.

The page is shown with its staves (blue) and its systems (coloured bands). A band holds the
staves whose middle falls in it:
- drag the top or bottom edge of a band to resize it (to take a staff from the neighbouring
  system, or to give one back);
- "Add a system": draw the band on the page with the mouse;
- "Delete the system": the selected band is removed; its staves are no longer read (an ossia,
  an incipit) unless another band takes them;
- "Automatic detection": back to the systems found by the detection.
The result is stored on the page (PageImage.manual_systems) and applied at the next reading.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPen
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QGraphicsScene, QGraphicsView, QHBoxLayout, QLabel,
                               QPushButton, QVBoxLayout)

COLORS = [QColor(230, 81, 0), QColor(21, 101, 192), QColor(46, 125, 50), QColor(142, 36, 170),
          QColor(0, 131, 143), QColor(173, 20, 87)]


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
    """Staves (indices) of each band, in band order; [] for a band without a staff."""
    out = [[] for _ in bands]
    for k, st in enumerate(staves):
        cy = _staff_mid(st)
        for g, (y0, y1) in zip(out, bands):
            if min(y0, y1) <= cy <= max(y0, y1):
                g.append(k)
                break
    return out


class _BandView(QGraphicsView):
    changed = Signal()

    def __init__(self, image, staves, bands, parent=None):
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
        self.staves = staves
        sp = [float(st.space) for st in staves]
        d = sorted(sp)[len(sp) // 2] if sp else 20.0
        pen = QPen(QColor(0, 150, 255, 160), max(1.0, d / 8))
        for st in staves:
            for ln in st.lines:
                self.scene().addLine(st.x0, float(ln.y(st.x0)), st.x1, float(ln.y(st.x1)), pen)
        self.bands = [list(b) for b in bands]
        self.selected = -1
        self.adding = False
        self._drag = None   # (band, "top" / "bottom" / "new", start y)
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
            t = sc.addSimpleText(txt, f)
            t.setBrush(QBrush(col))
            t.setPos(12, min(y0, y1) + 4)
            self._items.append(t)
        # staves outside every system: not read
        inside = {k for g in groups for k in g}
        red = QPen(QColor(211, 47, 47), 4, Qt.DashLine)
        for k, st in enumerate(self.staves):
            if k not in inside:
                xm = (st.x0 + st.x1) / 2
                r = sc.addRect(QRectF(st.x0 - 6, float(st.top(xm)) - 6, st.x1 - st.x0 + 12,
                                      float(st.bottom(xm) - st.top(xm)) + 12), red)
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
        for i, (y0, y1) in enumerate(self.bands):
            if min(y0, y1) <= y <= max(y0, y1):
                return i
        return -1

    def mousePressEvent(self, ev):  # noqa: N802
        if ev.button() != Qt.LeftButton:
            return super().mousePressEvent(ev)
        p = self.mapToScene(ev.position().toPoint())
        y = min(max(0.0, p.y()), float(self.H))
        if self.adding:
            self.bands.append([int(y), int(y)])
            self.selected = len(self.bands) - 1
            self._drag = (self.selected, "new", y)
            self.redraw()
            return
        edge = self._edge_at(y)
        if edge is not None:
            self.selected = edge[0]
            self._drag = (edge[0], edge[1], y)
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
            b = self.bands[i]
            if which == "new":
                b[0], b[1] = int(min(y_start, y)), int(max(y_start, y))
            elif which == "top":
                b[0], b[1] = min(y, max(b) - 2), max(b)
            else:
                b[0], b[1] = min(b), max(y, min(b) + 2)
            j = getattr(self, "_linked", None)
            if which != "new" and j is not None and 0 <= j < len(self.bands):
                o = self.bands[j]
                if which == "top":
                    o[0], o[1] = min(o), max(min(b) - 1, min(o) + 2)
                else:
                    o[0], o[1] = min(max(b) + 1, max(o) - 2), max(o)
            self.redraw()
            return
        if self.adding:
            self.viewport().setCursor(Qt.CrossCursor)
        elif self._edge_at(y) is not None:
            self.viewport().setCursor(Qt.SizeVerCursor)
        else:
            self.viewport().unsetCursor()

    def mouseReleaseEvent(self, ev):  # noqa: N802
        if self._drag is not None:
            i, which, _ = self._drag
            self._drag = None
            self._linked = None
            if which == "new":
                self.adding = False
                if abs(self.bands[i][1] - self.bands[i][0]) < 10:
                    del self.bands[i]   # a click, not a band
                    self.selected = -1
            self._tidy()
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
    """Systems of one page. image: QImage of the page; staves: detected staves (omr.staves.Staff);
    auto_systems: detected grouping; bands: systems set by hand ([] = automatic)."""

    def __init__(self, parent, image, staves, auto_systems, bands, page_no: int):
        super().__init__(parent)
        self.setWindowTitle(f"Systèmes de la page {page_no}")
        self.resize(900, 1000)
        self.staves = staves
        self.auto_bands = bands_from_systems(staves, auto_systems, image.height())
        lay = QVBoxLayout(self)
        help_ = QLabel("Chaque bande colorée est un système : les portées dont le milieu est dans la bande en font "
                       "partie. Cliquez sur un système pour le sélectionner, puis faites glisser son bord haut ou "
                       "bas pour le redimensionner, ou supprimez-le. « Ajouter un système » : tracez sa bande sur "
                       "la page. Une portée encadrée de rouge n'appartient à aucun système et ne sera pas lue.")
        help_.setWordWrap(True)
        lay.addWidget(help_)
        self.view = _BandView(image, staves, bands or self.auto_bands, self)
        lay.addWidget(self.view, 1)
        row = QHBoxLayout()
        self.add_btn = QPushButton("Ajouter un système")
        self.add_btn.setToolTip("Tracez ensuite la bande du système sur la page (de haut en bas)")
        self.add_btn.setCheckable(True)
        self.add_btn.toggled.connect(self._toggle_add)
        self.del_btn = QPushButton("Supprimer le système")
        self.del_btn.clicked.connect(self._delete)
        self.auto_btn = QPushButton("Détection automatique")
        self.auto_btn.setToolTip("Revenir aux systèmes trouvés par la détection")
        self.auto_btn.clicked.connect(self._auto)
        for b in (self.add_btn, self.del_btn, self.auto_btn):
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        lay.addWidget(self.summary)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.view.changed.connect(self._update)
        self.view.redraw()

    def showEvent(self, ev):  # noqa: N802
        super().showEvent(ev)
        self.view.fit()

    def _toggle_add(self, on):
        self.view.adding = bool(on)
        if not on:
            self.view.viewport().unsetCursor()

    def _delete(self):
        v = self.view
        if 0 <= v.selected < len(v.bands):
            del v.bands[v.selected]
            v.selected = -1
            v.redraw()

    def _auto(self):
        self.view.bands = [list(b) for b in self.auto_bands]
        self.view.selected = -1
        self.view.redraw()

    def _update(self):
        v = self.view
        if not v.adding and self.add_btn.isChecked():
            self.add_btn.setChecked(False)
        self.del_btn.setEnabled(0 <= v.selected < len(v.bands))
        groups = [g for g in grouping(self.staves, v.bands) if g]
        out = len(self.staves) - sum(len(g) for g in groups)
        txt = f"{len(groups)} système(s) : " + ", ".join(str(len(g)) for g in groups) + " portée(s)"
        if out:
            txt += f" ; {out} portée(s) hors système, non lue(s)"
        self.summary.setText(txt + ".")

    def result_bands(self) -> list:
        """Bands to store on the page; [] when they give the same systems as the detection."""
        bands = [list(map(int, b)) for b in self.view.bands]
        auto = [g for g in grouping(self.staves, self.auto_bands) if g]
        mine = [g for g in grouping(self.staves, bands) if g]
        if mine == auto and sum(len(g) for g in mine) == len(self.staves):
            return []
        return bands
