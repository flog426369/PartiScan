"""View of the original page (scanned image) with, overlaid, the detected staves and the
recognised elements."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QGraphicsScene, QGraphicsView

from ..model import Score

VOICE_COLORS = {1: QColor(25, 118, 210), 2: QColor(46, 125, 50), 3: QColor(173, 20, 87), 4: QColor(106, 27, 154)}


DIRECTION_COLOR = QColor(123, 31, 162)


def _os_env(name: str) -> bool:
    import os
    return bool(os.environ.get(name))


class _PageLevels:
    """Pre-reduced copies of the page image (½, ¼, ⅛…, by averaging): reduced only by the brush
    smoothing, a 300 dpi image would lose its thin lines. Pure Python, with no derived
    graphics item: a Qt item written in Python and destroyed by the scene made Qt crash
    (invalid memory access)."""

    def __init__(self, img: QImage, reduced: dict | None = None):
        self.img = img
        self.reduced = reduced or {}      # {k: image already reduced, in the background}
        self.levels = {1: QPixmap.fromImage(img)}

    def get(self, k: int) -> QPixmap:
        if k not in self.levels:
            img = self.reduced.pop(k, None)
            self.levels[k] = QPixmap.fromImage(img if img is not None else _reduced(self.img, k))
        return self.levels[k]


def _reduced(img: QImage, k: int) -> QImage:
    return img.scaled(max(1, img.width() // k), max(1, img.height() // k), Qt.IgnoreAspectRatio,
                      Qt.SmoothTransformation)


def _stamp(path):
    import os
    try:
        st = os.stat(path)
        return st.st_mtime_ns, st.st_size
    except OSError:
        return None


def _load_ahead(path, k: int):
    """Image of a page and its copy reduced k times (background thread: images only, no pixmap)."""
    stamp, img = _stamp(path), QImage(path)
    return stamp, img, {k: _reduced(img, k)} if k > 1 and not img.isNull() else {}


class PageView(QGraphicsView):
    element_clicked = Signal(str)
    context_requested = Signal(str)          # right-click (element id or "")
    alt_clicked = Signal(float, float)       # Alt+click: copy of the selection at this spot
    ctrl_clicked = Signal(str)               # Ctrl+click: add to / remove from the selection
    shift_clicked = Signal(str)              # Shift+click: extended selection
    double_clicked = Signal(str)             # double-click (edit a text)
    zoom_changed = Signal()                  # scale changed (linked zoom of the recognised score)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(self._new_scene())
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setBackgroundBrush(QColor(90, 90, 90))
        self.page_index = None
        self.items_by_id = {}
        self.hit = []  # (rect, id)
        self.show_overlay = True
        self._sel_item = None
        self._sel_items = []
        self._pix_item = None
        self._fitted = False
        self._images: dict = {}     # {path: image being loaded ahead}
        self._loader = None

    def ahead(self, image_path: str):
        """Loads the image of another page in the background, to show it at once when the user goes there."""
        if image_path in self._images or image_path == getattr(self, "_image_path", None):
            return
        if self._loader is None:
            from concurrent.futures import ThreadPoolExecutor
            self._loader = ThreadPoolExecutor(max_workers=1, thread_name_prefix="page")
        while len(self._images) >= 3:
            self._images.pop(next(iter(self._images)))
        self._images[image_path] = self._loader.submit(_load_ahead, image_path, getattr(self, "_level_k", 1))

    def _image(self, path: str) -> tuple:
        """(image, reduced copies) of a page: loaded ahead if the file has not changed since."""
        job = self._images.pop(path, None)
        if job is not None and not job.cancel():
            try:
                stamp, img, reduced = job.result(timeout=10)
                if stamp is not None and stamp == _stamp(path):
                    return img, reduced
            except Exception:  # noqa: BLE001 — loaded here
                pass
        return QImage(path), {}

    def show_page(self, image_path, page, score: Score, bad_measures=frozenset(), keep_view=False):
        # New scene for each page. The old one is only destroyed when returning to the event loop
        # (deleteLater), once all Python references to its items are dropped: clearing the scene in place
        # (clear) destroyed the items while Python objects still pointed to them, and the garbage collector,
        # running right after, made Qt crash (invalid memory access, Windows).
        if (page is not None and keep_view and self.scene() is not None and self._pix_item is not None
                and self.page_index == page.index and getattr(self, "_image_path", None) == image_path):
            # same page (after a change): the scene and the image are kept, only the recognition boxes are
            # redone — replacing the scene at each change multiplied item destructions (crashes)
            sc = self.scene()
            self._hide_pool()
            self._sel_item = None
            self._sel_items = []
            self.items_by_id = {}
            self.hit = []
            pix = self._pix_item
            pool = set(map(id, getattr(self, "_pool", None) or []))
            self._discard([it for it in sc.items() if it is not pix and it.parentItem() is None and id(it) not in pool])
            if self.show_overlay:
                self._draw_overlay(page, score, bad_measures)
            return
        self._hide_pool()
        self._sel_item = None
        self._sel_items = []
        self._pix_item = None
        self._levels = None
        self.items_by_id = {}
        self.hit = []
        self._image_path = image_path
        old = self.scene()
        if old is not None:
            # other page: the scene is kept and emptied item by item (as for a change of the same page).
            # Destroying the old scene (deleteLater) sometimes crashed when a gauge processed events right
            # after (opening a PDF that replaces the score). Removed items are kept until the next change: a
            # queued event may target them.
            sc = old
            pool = set(map(id, getattr(self, "_pool", None) or []))
            self._discard([it for it in sc.items() if it.parentItem() is None and id(it) not in pool])
            from .. import crashlog
            crashlog.breadcrumb("page originale : scène vidée")
        else:
            sc = self._new_scene()
            self.setScene(sc)
        if old is not None and old is not sc:
            # kept for one more page change: its items may be targeted by an event (hover, click) already
            # queued; destroyed at the next change
            prev = getattr(self, "_old_scene", None)
            self._old_scene = old
            if prev is not None:
                from .. import crashlog
                crashlog.breadcrumb("page originale : ancienne scène libérée")
                prev.deleteLater()
        elif old is not None and old is not sc:
            old.clear()
        self.page_index = page.index if page else None
        if page is None:
            return
        img, reduced = self._image(image_path)
        if img.isNull():
            return
        self._levels = _PageLevels(img, reduced)
        self._pix_item = sc.addPixmap(self._levels.get(1))  # standard Qt item (C++)
        self._pix_item.setTransformationMode(Qt.SmoothTransformation)
        self._pix_item.setZValue(-1)
        self._level_k = 1
        sc.setSceneRect(QRectF(0, 0, img.width(), img.height()))
        if self.show_overlay:
            self._draw_overlay(page, score, bad_measures)
        if not keep_view or not self._fitted:
            self.fit_width()
        else:
            self._update_level()

    def _draw_overlay(self, page, score: Score, bad_measures):
        sc = self.scene()
        d = page.staff_space or 20
        staff_pen = QPen(QColor(0, 150, 255, 90), max(1.0, d / 12))
        for st in page.staves:
            for y in st.lines:
                sc.addLine(st.x0, y, st.x1, y, staff_pen)
        for pi, part in enumerate(score.parts):
            for mi, m in enumerate(part.measures):
                if m.bbox is None or m.bbox.page != page.index:
                    continue
                bb = m.bbox
                # discreet measure box (wrong measures are flagged in the recognised score, not here)
                sc.addRect(bb.x, bb.y, bb.w, bb.h, QPen(QColor(120, 120, 120, 90), 1, Qt.DashLine))
                # barline at the end of the measure: selectable (Delete: delete it; Alt+click: add one),
                # invisible until selected
                bw = max(6.0, d * 0.45)
                bid = "bar:" + m.id
                it = sc.addRect(bb.x + bb.w - bw / 2, bb.y, bw, bb.h, QPen(Qt.NoPen))
                self.items_by_id[bid] = it
                self.hit.append((QRectF(bb.x + bb.w - bw / 2, bb.y, bw, bb.h), bid))
                for dr in m.directions:
                    b = dr.bbox
                    if b is None or b.page != page.index:
                        continue
                    col = QColor(DIRECTION_COLOR)
                    col.setAlpha(170)
                    it = sc.addRect(b.x - 2, b.y - 2, b.w + 4, b.h + 4, QPen(col, max(1.5, d / 10), Qt.DashLine))
                    self.items_by_id[dr.id] = it
                    self.hit.append((QRectF(b.x - 4, b.y - 4, b.w + 8, b.h + 8), dr.id))
                for e in m.events:
                    if e.bbox is None or e.bbox.page != page.index:
                        continue
                    # rests: grey-blue (orange is reserved for the selection)
                    col = QColor(96, 125, 139) if e.is_rest else VOICE_COLORS.get(e.voice, QColor(0, 0, 0))
                    col.setAlpha(170)
                    if e.notes:
                        for n in e.notes:
                            b = n.bbox or e.bbox
                            it = sc.addRect(b.x - 2, b.y - 2, b.w + 4, b.h + 4, QPen(col, max(1.5, d / 10)))
                            self.items_by_id[n.id] = it
                            self.hit.append((QRectF(b.x - 4, b.y - 4, b.w + 8, b.h + 8), n.id))
                    else:
                        b = e.bbox
                        it = sc.addRect(b.x - 2, b.y - 2, b.w + 4, b.h + 4, QPen(col, max(1.5, d / 10)))
                        self.items_by_id[e.id] = it
                        self.hit.append((QRectF(b.x - 4, b.y - 4, b.w + 8, b.h + 8), e.id))

    def select_many(self, ids, center=True):
        """Highlights several elements (multiple selection); centres on the last one."""
        ids = [i for i in (ids or []) if i]
        self.select(ids[-1] if ids else None, center)
        for eid in ids[:-1]:
            it = self.items_by_id.get(eid)
            if it is not None:
                r = it.rect().adjusted(-6, -6, 6, 6)
                self._sel_items.append(self._sel_rect(r, 3, 40))

    def _new_scene(self):
        sc = QGraphicsScene(self)
        # no BSP index: thousands of boxes added / removed at each change left Qt's index pointing to
        # destroyed items
        sc.setItemIndexMethod(QGraphicsScene.NoIndex)
        return sc

    def _hide_pool(self):
        for it in getattr(self, "_pool", None) or []:
            try:
                it.setVisible(False)
            except RuntimeError:
                pass
        self._pool_next = 0

    def _sel_rect(self, r, width, alpha):
        pool = getattr(self, "_pool", None)
        if pool is None or getattr(self, "_pool_scene", None) is not self.scene():
            pool = self._pool = []
            self._pool_scene = self.scene()
        k = getattr(self, "_pool_next", 0)
        while k < len(pool) and pool[k].scene() is not self.scene():
            pool.pop(k)
        if k < len(pool):
            it = pool[k]
            it.setRect(r)
        else:
            it = self.scene().addRect(r)
            it.setZValue(1000)
            pool.append(it)
        it.setPen(QPen(QColor(240, 124, 0), width))  # orange, like Dorico's selection
        it.setBrush(QBrush(QColor(240, 124, 0, alpha)))
        it.setVisible(True)
        self._pool_next = k + 1
        return it

    def _flush_grave(self):
        """Frees the removed boxes, when idle (not during a click or a scroll)."""
        from PySide6.QtWidgets import QApplication
        grave = getattr(self, "_grave", None) or []
        if len(grave) <= 1:
            return
        if QApplication.mouseButtons():
            QTimer.singleShot(2000, self._flush_grave)
            return
        n = sum(len(b) for b in grave[:-1])
        from .. import crashlog
        crashlog.breadcrumb(f"page originale : {n} cadres libérés")
        del grave[:-1]

    def _discard(self, items):
        """Removes items from the scene without destroying them right away: they are kept for a few
        changes (a mouse event or a scene index may still target them; destroying them at once
        made Qt crash)."""
        sc = self.scene()
        batch = []
        for it in items:
            if it is None:
                continue
            try:
                if it.scene() is sc and sc is not None:
                    sc.removeItem(it)
                batch.append(it)
            except RuntimeError:
                pass
        grave = getattr(self, "_grave", None)
        if grave is None:
            grave = self._grave = []
        if batch:
            grave.append(batch)
            # deferred release, when idle; the last batch is always kept
            QTimer.singleShot(5000, self._flush_grave)

    def select_group(self, ids, center=True):
        """A single box around a group (tuplet): the group, not each note."""
        rects = [self.items_by_id[i].rect() for i in (ids or []) if i in self.items_by_id]
        self.select(None, False)
        if not rects:
            return
        r = rects[0]
        for q in rects[1:]:
            r = r.united(q)
        r = r.adjusted(-8, -8, 8, 8)
        self._sel_item = self._sel_rect(r, 3, 25)
        if center:
            self.ensureVisible(r, 80, 80)

    def select_box(self, bb, center=True):
        """Element without its own position on the page (read by HOMR, added): box of its measure,
        and scroll to it."""
        self.select(None, False)
        if bb is None:
            return
        r = QRectF(bb.x, bb.y, bb.w, bb.h).adjusted(-6, -6, 6, 6)
        self._sel_item = self._sel_rect(r, 3, 25)
        if center:
            self.ensureVisible(r, 80, 80)

    def select(self, element_id, center=True):
        # selection boxes: never destroyed, hidden and reused (a selection at each click: destroying and
        # recreating them constantly made Qt crash)
        for it in list(self._sel_items) + [self._sel_item]:
            if it is not None:
                try:
                    it.setVisible(False)
                except RuntimeError:
                    pass
        self._sel_items = []
        self._sel_item = None
        self._pool_next = 0
        it = self.items_by_id.get(element_id)
        if it is None:
            return
        r = it.rect().adjusted(-6, -6, 6, 6)
        self._sel_item = self._sel_rect(r, 4, 50)
        if center:
            self.ensureVisible(r, 80, 80)

    def _avail_w(self) -> int:
        """Available width, vertical scroll bar always counted: otherwise the bar appearing /
        disappearing changes the width, hence the fitted zoom, hence the height, hence the bar…
        and the original flickers."""
        from PySide6.QtWidgets import QStyle
        sb = self.style().pixelMetric(QStyle.PM_ScrollBarExtent, None, self)
        return max(50, self.width() - 2 * self.frameWidth() - sb)

    def fit_width(self):
        r = self.scene().sceneRect()
        if r.width() <= 0:
            return
        self.resetTransform()
        k = (self._avail_w() - 4) / r.width()
        self.scale(k, k)
        self._fitted = True
        self._auto_fit = True   # follows the view width as long as the user does not zoom
        self._fit_w = self._avail_w()
        self._update_level()
        self.zoom_changed.emit()

    def zoom_by(self, f):
        # maximum zoom (provided by the window: 200 % of the recognised score)
        lim = getattr(self, "zoom_limit", None)
        mx = lim() if callable(lim) else None
        cur = self.transform().m11() or 1.0
        if mx and f > 1 and cur * f > mx:
            f = mx / cur
            if f <= 1.0001:
                return
        self._auto_fit = False
        self.scale(f, f)
        self._update_level()
        self.zoom_changed.emit()

    def _update_level(self):
        """Chooses the reduced copy suited to the zoom (the item is enlarged accordingly: scene
        coordinates stay those of the image)."""
        item, lv = getattr(self, "_pix_item", None), getattr(self, "_levels", None)
        if item is None or lv is None:
            return
        scale = self.transform().m11() or 1.0
        k = 1
        while k < 16 and scale * k * 2 <= 1.0:
            k *= 2
        if k != getattr(self, "_level_k", 1):
            item.setPixmap(lv.get(k))
            item.setScale(k)
            self._level_k = k

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        # fitted when the view was hidden (1st arrival in Corrections mode) or narrower: back to the view
        # width
        if getattr(self, "_auto_fit", False) and self.isVisible() \
                and abs(self._avail_w() - getattr(self, "_fit_w", 0)) > 8:
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, self._refit)
        self._update_level()

    def _refit(self):
        if getattr(self, "_auto_fit", False) and self.isVisible() \
                and abs(self._avail_w() - getattr(self, "_fit_w", 0)) > 8:
            self.fit_width()

    def scale_factor(self) -> float:
        return self.transform().m11()

    def wheelEvent(self, ev):  # noqa: N802
        if ev.modifiers() & Qt.ControlModifier:
            self.zoom_by(1.15 if ev.angleDelta().y() > 0 else 1 / 1.15)
        else:
            super().wheelEvent(ev)

    def _hit(self, p):
        best = None
        for r, eid in self.hit:
            if r.contains(p):
                area = r.width() * r.height()
                if best is None or area < best[0]:
                    best = (area, eid)
        return best[1] if best else None

    def mouseDoubleClickEvent(self, ev):  # noqa: N802
        if ev.button() == Qt.LeftButton:
            eid = self._hit(self.mapToScene(ev.position().toPoint()))
            if eid:
                self.double_clicked.emit(eid)
                return
        super().mouseDoubleClickEvent(ev)

    # ------------------------------------------------- cropping: frame drawn with the mouse
    def start_crop(self, callback):
        """Crop mode: the user draws the frame to keep; callback(x0, y0, x1, y1) in fractions of the
        displayed image. Escape cancels."""
        self._crop_cb = callback
        self._crop_origin = None
        self.setDragMode(QGraphicsView.NoDrag)
        self.viewport().setCursor(Qt.CrossCursor)
        self.setFocus()

    def _end_crop(self):
        self._crop_cb = None
        band = getattr(self, "_crop_band", None)
        if band is not None:
            band.hide()
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.viewport().unsetCursor()

    def keyPressEvent(self, ev):  # noqa: N802
        if getattr(self, "_crop_cb", None) and ev.key() == Qt.Key_Escape:
            self._end_crop()
            ev.accept()
            return
        super().keyPressEvent(ev)

    def mouseMoveEvent(self, ev):  # noqa: N802
        if getattr(self, "_crop_cb", None) and getattr(self, "_crop_origin", None) is not None:
            from PySide6.QtCore import QRect
            self._crop_band.setGeometry(QRect(self._crop_origin, ev.position().toPoint()).normalized())
            return
        super().mouseMoveEvent(ev)

    def mouseReleaseEvent(self, ev):  # noqa: N802
        cb = getattr(self, "_crop_cb", None)
        if cb and getattr(self, "_crop_origin", None) is not None and ev.button() == Qt.LeftButton:
            a = self.mapToScene(self._crop_origin)
            b = self.mapToScene(ev.position().toPoint())
            self._crop_origin = None
            self._end_crop()
            if self._pix_item is None:
                return
            r = self.sceneRect()  # size of the original image (pixels)
            W, H = r.width() or 1, r.height() or 1
            x0, x1 = sorted((a.x() / W, b.x() / W))
            y0, y1 = sorted((a.y() / H, b.y() / H))
            cb(x0, y0, x1, y1)
            return
        super().mouseReleaseEvent(ev)

    def mousePressEvent(self, ev):  # noqa: N802
        if getattr(self, "_crop_cb", None):
            if ev.button() == Qt.LeftButton:
                from PySide6.QtWidgets import QRubberBand
                from PySide6.QtCore import QRect, QSize
                if getattr(self, "_crop_band", None) is None:
                    self._crop_band = QRubberBand(QRubberBand.Rectangle, self.viewport())
                self._crop_origin = ev.position().toPoint()
                self._crop_band.setGeometry(QRect(self._crop_origin, QSize()))
                self._crop_band.show()
            else:
                self._end_crop()
            return
        p = self.mapToScene(ev.position().toPoint())
        if ev.button() == Qt.LeftButton and ev.modifiers() & Qt.AltModifier:
            self.alt_clicked.emit(p.x(), p.y())
            return
        if ev.button() == Qt.RightButton:
            eid = self._hit(p)
            if eid:
                self.element_clicked.emit(eid)
            self.context_requested.emit(eid or "")
            return
        if ev.button() == Qt.LeftButton:
            eid = self._hit(p)
            if eid:
                if ev.modifiers() & Qt.ControlModifier:
                    self.ctrl_clicked.emit(eid)
                elif ev.modifiers() & Qt.ShiftModifier:
                    self.shift_clicked.emit(eid)
                else:
                    self.element_clicked.emit(eid)
                return
        super().mousePressEvent(ev)
