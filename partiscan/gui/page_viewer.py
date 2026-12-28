"""Preview of the score pages (next to a setting: instruments of a full score…): zoom
(buttons, Ctrl+wheel) and page change."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QGraphicsPixmapItem, QGraphicsRectItem, QGraphicsScene, QGraphicsSimpleTextItem,
                               QGraphicsView, QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget)


def gray_to_qimage(a) -> QImage:
    """Greyscale numpy array → QImage (copy)."""
    import numpy as np
    a = np.ascontiguousarray(a)
    if a.ndim == 3:
        a = np.ascontiguousarray(a.mean(axis=2).astype(np.uint8))
    h, w = a.shape[:2]
    return QImage(a.data, w, h, a.strides[0], QImage.Format_Grayscale8).copy()


class _View(QGraphicsView):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.setRenderHint(QPainter.SmoothPixmapTransform, True)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)

    def wheelEvent(self, ev):  # noqa: N802
        if ev.modifiers() & Qt.ControlModifier or self.owner.wheel_zooms:
            self.owner.zoom(1.15 if ev.angleDelta().y() > 0 else 1 / 1.15)
            ev.accept()
            return
        super().wheelEvent(ev)


class PageViewer(QWidget):
    """loader(i) → QImage of page i; count: number of pages."""

    def __init__(self, loader, count: int, start: int = 0, parent=None, header: bool = True):
        """header=False: no top bar (pages, zoom); bottom bar with an information text (info) and
        the zoom, like the one of Corrections mode."""
        super().__init__(parent)
        self.loader = loader
        self.count = max(0, int(count))
        self.index = -1
        self.wait_shown = False   # image of the page loaded only once the viewer is shown again (overview in its place)
        self._late = False        # image of the page not loaded yet
        self.scale = 1.0
        self.fit = True
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()

        from .. import theme
        from .icons import flat_icon
        col = theme.colors()["text"]

        def btn(name, tip, fn):
            b = QToolButton()
            b.setIcon(flat_icon(name, col))
            b.setIconSize(QSize(22, 22))
            b.setToolTip(tip)
            b.setAutoRaise(True)
            b.setFixedSize(38, 38)
            b.setStyleSheet("QToolButton { border: none; border-radius: 8px; }"
                            f"QToolButton:hover {{ background: {theme.colors()['button_hover']}; }}"
                            "QToolButton:disabled { opacity: 0.4; }")
            b.clicked.connect(fn)
            bar.addWidget(b)
            return b
        self.prev_b = btn("page_prev", "Page précédente", lambda: self.show_page(self.index - 1))
        self.label = QLabel()
        f = self.label.font()
        f.setPointSizeF(f.pointSizeF() * 1.05)
        f.setBold(True)
        self.label.setFont(f)
        self.label.setMinimumWidth(100)
        self.label.setAlignment(Qt.AlignCenter)
        bar.addWidget(self.label)
        self.next_b = btn("page_next", "Page suivante", lambda: self.show_page(self.index + 1))
        bar.addStretch(1)
        btn("zoom_out", "Zoom arrière (aussi Ctrl+molette)", lambda: self.zoom(1 / 1.25))
        btn("zoom_in", "Zoom avant (aussi Ctrl+molette)", lambda: self.zoom(1.25))
        btn("fit_width", "Pleine largeur", self.fit_width)
        hdr = QWidget()
        hdr.setLayout(bar)
        bar.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(hdr)
        hdr.setVisible(header)
        self.scene = QGraphicsScene(self)
        self.item = QGraphicsPixmapItem()
        self.item.setTransformationMode(Qt.SmoothTransformation)
        self.scene.addItem(self.item)
        self.view = _View(self)
        self.view.setScene(self.scene)
        # (vertical toolbar on the left of the page, optional: add_side_widget)
        self._mid = QHBoxLayout()
        self._mid.setContentsMargins(0, 0, 0, 0)
        self._mid.setSpacing(0)
        self._mid.addWidget(self.view, 1)
        lay.addLayout(self._mid, 1)
        self.info = QLabel("")
        self.zoom_slider = None
        if not header:
            lay.setSpacing(0)
            lay.addWidget(self._bottom_bar())
        if self.count:
            self.show_page(min(max(0, start), self.count - 1))
        else:
            self.label.setText("Aucune page")

    def set_marks(self, page: int, marks: list, focus=None):
        """Markers on page "page": [(x, y, w, h, text)] (numbered staves); focus: rectangle
        (x, y, w, h) to show."""
        self._marks = (page, list(marks), focus)
        self._hl = set()
        self._draw_marks()

    def mark_anchor(self, text: str):
        """Point (viewport coordinates) of the marker number "text" of the displayed page: right
        edge of its label; None if absent."""
        page, marks, _ = getattr(self, "_marks", (-1, [], None))
        if page != self.index:
            return None
        if text in getattr(self, "hidden_texts", ()):
            return None   # staff moved to another system (not linked any more)
        for x, y, w, h, t in marks:
            if t == text:
                return self.view.mapFromScene(QPointF(x + w, y + h / 2))
        return None

    def box_anchor(self, box):
        """Point (viewport coordinates) of the right edge of a staff (x, y, w, h) of the page."""
        x, y, w, h = box
        return self.view.mapFromScene(QPointF(x + w, y + h / 2))

    wheel_zooms = False  # wheel alone: zoom (otherwise Ctrl+wheel)
    mark_labels = True   # numbers drawn on the page (otherwise by the window that shows it)

    def set_mark_colors(self, colors: dict):
        """Colour of each marker (text → #rrggbb)."""
        colors = dict(colors or {})
        if colors != getattr(self, "_colors", {}):
            self._colors = colors
            page, marks, _ = getattr(self, "_marks", (-1, [], None))
            self._marks = (page, marks, None)
            self._draw_marks()

    def set_bad(self, texts):
        """Markers in red: staves read without an instrument."""
        texts = set(texts or ())
        if texts != getattr(self, "_bad", set()):
            self._bad = texts
            page, marks, _ = getattr(self, "_marks", (-1, [], None))
            self._marks = (page, marks, None)
            self._draw_marks()

    def highlight(self, texts):
        """Markers (by their text) highlighted: staves of the hovered instrument."""
        texts = set(texts or ())
        if texts != getattr(self, "_hl", set()):
            self._hl = texts
            page, marks, _ = getattr(self, "_marks", (-1, [], None))
            self._marks = (page, marks, None)
            self._draw_marks()

    def _draw_marks(self):
        for it in getattr(self, "_mark_items", []):
            self.scene.removeItem(it)
        self._mark_items = []
        page, marks, focus = getattr(self, "_marks", (-1, [], None))
        if page != self.index:
            return
        f = QFont()
        f.setPixelSize(28)
        f.setBold(True)
        hl = getattr(self, "_hl", set())
        cols = getattr(self, "_colors", {})
        for x, y, w, h, text in marks:
            if text in getattr(self, "hidden_texts", ()):
                continue   # staff moved to another system on the page: no longer linked to this one
            if text in getattr(self, "_removed_texts", set()):
                # staff deleted by hand: greyed out (the systems of the page put a "Put back" button on it)
                r = QGraphicsRectItem(QRectF(x, y, w, h))
                r.setPen(QPen(QColor(140, 140, 140, 200), 2, Qt.DashLine))
                r.setBrush(QBrush(QColor(150, 155, 162, 60)))
                self.scene.addItem(r)
                self._mark_items.append(r)
                continue
            on = text in hl
            if text in cols:
                base = QColor(cols[text])
            else:
                base = QColor(255, 143, 0) if on else (QColor(229, 72, 77) if text in getattr(self, "_bad", set())
                                                         else QColor(25, 118, 210))
            r = QGraphicsRectItem(QRectF(x, y, w, h))
            pen_ = QPen(QColor(base.red(), base.green(), base.blue(), 230 if on else 170), 6 if on else 2.5)
            if text in getattr(self, "_added_texts", set()):
                pen_.setStyle(Qt.DashLine)   # staff added by hand
                pen_.setWidthF(pen_.widthF() + 1.5)
            r.setPen(pen_)
            r.setBrush(QBrush(QColor(base.red(), base.green(), base.blue(), 75 if on else 28)))
            self.scene.addItem(r)
            self._mark_items.append(r)
            if text and self.mark_labels:
                t = QGraphicsSimpleTextItem(text)
                f.setPixelSize(max(28, int(h * 0.7)))
                t.setFont(f)
                t.setBrush(QBrush(QColor("white")))
                br = t.boundingRect()
                bg = QGraphicsRectItem(QRectF(x + w - br.width() - 14, y + h / 2 - br.height() / 2 - 2,
                                              br.width() + 10, br.height() + 4))
                bg.setPen(QPen(Qt.NoPen))
                bg.setBrush(QBrush(base))
                self.scene.addItem(bg)
                t.setPos(x + w - br.width() - 9, y + h / 2 - br.height() / 2)
                self.scene.addItem(t)
                self._mark_items += [bg, t]
        if focus is not None:
            self.view.centerOn(focus[0] + focus[2] / 2, focus[1] + focus[3] / 2)

    def prefetch(self, i: int):
        """Prepares page i in the background (image decoding in a thread: it releases the Python
        lock); show_page(i) will find it ready."""
        pre = self.__dict__.setdefault("_pre", {})
        if not (0 <= i < self.count) or i == self.index or i in pre or self.wait_shown and not self.isVisible():
            return
        ex = self.__dict__.get("_pool")
        if ex is None:
            from concurrent.futures import ThreadPoolExecutor
            ex = self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="page")
        while len(pre) >= 3:
            pre.pop(next(iter(pre)))
        pre[i] = ex.submit(self.loader, i)

    def show_page(self, i: int):
        if not (0 <= i < self.count) or i == self.index:
            return
        self.index = i
        self._late = self.wait_shown and not self.isVisible()
        self._page_label()
        if self._late:
            self._draw_marks()
        else:
            self._load_image()

    def showEvent(self, ev):  # noqa: N802
        super().showEvent(ev)
        if self._late:
            self._late = False
            self._load_image()

    def _load_image(self):
        i = self.index
        try:
            fut = self.__dict__.get("_pre", {}).pop(i, None)
            img = fut.result() if fut is not None else self.loader(i)
        except Exception:  # noqa: BLE001
            img = None
        if img is None or img.isNull():
            self.item.setPixmap(QPixmap())
            return
        self.item.setPixmap(QPixmap.fromImage(img))
        self.scene.setSceneRect(self.item.boundingRect())
        if self.fit:
            self.fit_width()
        else:
            self._apply()
        self._draw_marks()

    def _page_label(self):
        i = self.index
        self.label.setText(f"Page {i + 1} / {self.count}")
        if self.zoom_slider is not None:   # bottom bar: displayed page (text replaced by the caller)
            self.info.setText(f"Page {i + 1} / {self.count}")
        self.prev_b.setEnabled(i > 0)
        self.next_b.setEnabled(i < self.count - 1)

    def _bottom_bar(self):
        from PySide6.QtWidgets import QSlider
        from .. import theme
        from .icons import svg_icon
        c = theme.colors()
        w = QWidget()
        w.setObjectName("viewerbar")
        w.setAttribute(Qt.WA_StyledBackground, True)
        w.setStyleSheet(f"QWidget#viewerbar{{background:{c.get('label_bg', c['panel'])};}}"
                        f"QLabel{{color:{c.get('label_fg', c['text'])};}}")
        bl = QHBoxLayout(w)
        bl.setContentsMargins(8, 2, 8, 2)
        bl.setSpacing(8)
        bl.addWidget(self.info, 1)
        self._bottom_layout = bl
        self._bottom_extra = bl.count()   # display options of the mode: inserted here
        bl.addWidget(QLabel("Zoom :"))
        fg = c.get("label_fg", c["text"])

        def zbtn(body, tip, fn):
            b = QToolButton()
            b.setIcon(svg_icon(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
                               f'stroke="{fg}" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">'
                               f'{body}</svg>', 40))
            b.setIconSize(QSize(18, 18))
            b.setAutoRaise(True)
            b.setFocusPolicy(Qt.NoFocus)
            b.setToolTip(tip)
            b.setStyleSheet("QToolButton{border:1px solid transparent;border-radius:3px;padding:1px;}"
                            "QToolButton:hover{background:rgba(128,128,128,50);}")
            b.clicked.connect(fn)
            bl.addWidget(b)
        zbtn('<circle cx="11" cy="11" r="7"/><path d="M8 11h6M16.5 16.5L21 21"/>', "Réduire (Ctrl+molette)",
             lambda: self.zoom(1 / 1.25))
        self.zoom_slider = QSlider(Qt.Horizontal)
        self.zoom_slider.setRange(5, 200)
        self.zoom_slider.setFixedWidth(140)
        self.zoom_slider.setFocusPolicy(Qt.NoFocus)
        self.zoom_slider.valueChanged.connect(self._slider_moved)
        bl.addWidget(self.zoom_slider)
        zbtn('<circle cx="11" cy="11" r="7"/><path d="M8 11h6M11 8v6M16.5 16.5L21 21"/>', "Agrandir (Ctrl+molette)",
             lambda: self.zoom(1.25))
        self.zoom_label = QLabel("100 %")
        self.zoom_label.setMinimumWidth(42)
        bl.addWidget(self.zoom_label)
        zbtn('<path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"/><rect x="8" y="8" width="8" height="8" rx="1"/>',
             "Pleine largeur", self.fit_width)
        return w

    def add_side_widget(self, w):
        """Vertical toolbar on the left of the page (as in Source mode)."""
        self._mid.insertWidget(0, w)

    def add_bar_widget(self, w):
        """Display option of the mode (Before / after, Page / Overview…) in the bottom bar, before
        the zoom."""
        bl = getattr(self, "_bottom_layout", None)
        if bl is None:
            return False
        bl.insertWidget(self._bottom_extra, w)
        self._bottom_extra += 1
        return True

    def _slider_moved(self, v):
        if getattr(self, "_quiet", False):
            return
        self.fit = False
        self.scale = max(0.05, min(4.0, v / 100.0))
        self._apply()

    def _apply(self):
        self.view.resetTransform()
        self.view.scale(self.scale, self.scale)
        if self.zoom_slider is not None:
            self._quiet = True
            self.zoom_slider.setValue(int(round(self.scale * 100)))
            self._quiet = False
            self.zoom_label.setText(f"{round(self.scale * 100)} %")

    def zoom(self, f: float):
        self.fit = False
        self.scale = max(0.05, min(4.0, self.scale * f))
        self._apply()

    def fit_width(self):
        w = self.item.boundingRect().width()
        if w <= 0:
            return
        self.fit = True
        self.scale = max(0.05, (self.view.viewport().width() - 4) / w)
        self._apply()
        self.view.verticalScrollBar().setValue(0)

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        if self.fit:
            self.fit_width()
