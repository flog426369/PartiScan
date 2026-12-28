"""List of the pages in the Score panel: its rows (pages, parts, ignored pages), its two views (cards or
reduced list) and the large preview shown beside the panel when the image of a row is hovered."""
from __future__ import annotations

import time

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QListView, QListWidget, QToolTip, QVBoxLayout, QWidget

SCORE = "score"   # identifier of the group of the full score (full score + parts)


# ------------------------------------------------------------------ rows
def span(pages) -> str:
    """Pages of a part, as written on its row: "p. 5–7"."""
    nums = sorted(p.index + 1 for p in pages)
    if not nums:
        return ""
    if len(nums) == 1:
        return f"p. {nums[0]}"
    return f"p. {nums[0]}–{nums[-1]}" if nums[-1] - nums[0] == len(nums) - 1 else f"p. {nums[0]}…{nums[-1]}"


def panel_groups(project) -> list:
    """[(identifier, name, [pages])] of the panel: the parts of the project, after the full score that
    they correct; [] when the pages are not grouped."""
    if project.is_parts():
        groups = [(gid, name or f"Partie {k + 1}", pgs) for k, (gid, name, pgs) in enumerate(project.page_groups())]
        return groups if len(groups) > 1 else []
    if project.is_score_parts():
        parts = [(gid, name or f"Partie {k + 1}", pgs) for k, (gid, name, pgs) in enumerate(project.page_groups())]
        if parts:
            score = [p for p in project.pages if not project.is_part_page(p)]
            return ([(SCORE, "Conducteur", score)] if score else []) + parts
    return []


def panel_rows(project) -> list:
    """Rows of the list, in their order: ("page", page) or ("row", {kind, …}). Everything is there (what
    is not offered in the mode is hidden by the window)."""
    rows, done = [], set()
    groups = panel_groups(project)
    captioned = False
    for gid, name, pgs in groups:
        if groups[0][0] == SCORE and gid != SCORE and not captioned:
            rows.append(("row", {"kind": "caption", "name": "Parties séparées"}))
            captioned = True
        rows.append(("row", {"kind": "group", "gid": gid, "name": name, "span": span(pgs), "open": True,
                             "pages": [p.index for p in pgs]}))
        for p in pgs:
            rows.append(("page", p))
            done.add(p.index)
    rows += [("page", p) for p in project.pages if p.index not in done]
    aside = list(getattr(project.score, "set_aside", None) or [])
    if aside:
        rows.append(("row", {"kind": "ignored", "n": len(aside)}))
        rows += [("row", {"kind": "ignored_page", "file": p.image_file, "number": p.source_page + 1})
                 for p in aside]
    return rows


def dropped_order(project, order: list) -> list:
    """Order of the pages after a drag in the list. order: what the list shows from top to bottom, a page
    index, or (part identifier,) for the row of a part. A page dropped just below the row of a part goes
    after the first page of the part (which carries its start); in a full score with parts, each group
    keeps its places in the project."""
    pages = list(project.pages)
    start = {gid: pgs[0].index for gid, _n, pgs in panel_groups(project) if gid != SCORE}
    out: list = []
    waiting, first = [], None       # pages dropped between a row and the first page of its part
    for x in order:
        if isinstance(x, tuple):
            out += waiting
            waiting, first = [], start.get(x[0])
        elif first is not None and x != first:
            waiting.append(x)
        else:
            out.append(x)
            if first is not None:
                out += waiting
                waiting, first = [], None
    out += waiting
    if not project.is_score_parts():
        return out
    score = [i for i in out if not project.is_part_page(pages[i])]
    parts = [i for i in out if project.is_part_page(pages[i])]
    a, b = iter(score), iter(parts)
    return [next(b) if project.is_part_page(p) else next(a) for p in pages]


# ------------------------------------------------------------------ large preview
class PagePreview(QFrame):
    """The page, large, with what is left to do on it; shown beside the panel, never under the mouse."""

    def __init__(self, delegate, parent):
        super().__init__(parent, Qt.ToolTip | Qt.FramelessWindowHint)
        self.delegate = delegate
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setObjectName("pagepreview")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(6)
        self.image = QLabel()
        self.image.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.image)
        self.lines = QWidget()
        self.ll = QVBoxLayout(self.lines)
        self.ll.setContentsMargins(0, 0, 0, 0)
        self.ll.setSpacing(3)
        lay.addWidget(self.lines)

    def fill(self, pixmap: QPixmap, title: str, todo: list, more: str, height: int):
        """todo: [(state, count, text)], one line each, with its badge; more: the rest of the summary."""
        from ..theme import colors
        from .pages_panel import legend_pixmap
        c = colors()
        self.setStyleSheet(f"QFrame#pagepreview{{background:{c['menu']};border:1px solid {c['border']};}}"
                           f"QFrame#pagepreview QLabel{{color:{c['text']};font-size:13px;}}")
        dpr = self.devicePixelRatioF()
        if not pixmap.isNull():
            pm = pixmap.scaled(round(height * 0.95 * dpr), round(height * dpr), Qt.KeepAspectRatio,
                               Qt.SmoothTransformation)
            pm.setDevicePixelRatio(dpr)
            self.image.setPixmap(pm)
            w = round(pm.width() / dpr)
        else:
            self.image.clear()
            w = 240
        self.image.setVisible(not pixmap.isNull())
        while self.ll.count():
            it = self.ll.takeAt(0).widget()
            if it is not None:
                it.hide()
                it.deleteLater()
        t = QLabel(title, self.lines)
        t.setStyleSheet("font-weight:700;")
        self.ll.addWidget(t)
        for key, count, text in todo:
            line = QWidget(self.lines)
            hl = QHBoxLayout(line)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setSpacing(6)
            ic = QLabel(line)
            ic.setPixmap(legend_pixmap(self.delegate, key, count=count))
            hl.addWidget(ic, 0, Qt.AlignTop)
            tx = QLabel(text, line)
            tx.setWordWrap(True)
            hl.addWidget(tx, 1)
            self.ll.addWidget(line)
        if more:
            m = QLabel(more, self.lines)
            m.setWordWrap(True)
            m.setStyleSheet(f"color:{c['dim']};font-size:12px;")
            self.ll.addWidget(m)
        self.lines.setFixedWidth(max(240, w))
        self.adjustSize()

    def place(self, panel: QWidget, y: int, right_docked: bool):
        """Beside the panel (on the side of the score), level with the row, inside the screen."""
        g = panel.mapToGlobal(QPoint(0, 0))
        scr = panel.screen().availableGeometry()
        x = g.x() - self.width() - 6 if right_docked else g.x() + panel.width() + 6
        y = max(scr.top() + 6, min(y - self.height() // 3, scr.bottom() - self.height() - 6))
        x = max(scr.left() + 6, min(x, scr.right() - self.width() - 6))
        self.move(x, y)


# ------------------------------------------------------------------ list
class PagesList(QListWidget):
    """The pages. A click on the row of a part folds it; the links of the ignored pages answer to a click."""
    group_clicked = Signal(str)
    restore_clicked = Signal(str)     # image file of an ignored page ("" : all of them)
    opened = Signal(int)              # Enter on a page
    badge_clicked = Signal(int, str)  # page and state of the badge

    DELAY = 350        # ms on the image of a page before its preview (then at once, from image to image)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.preview_of = None        # function(index of the page) → arguments of PagePreview.fill
        self.docked_right = lambda: False
        self.preview: PagePreview | None = None
        self._over = -1               # page whose image is under the mouse
        self._hidden_at = -10.0       # when the last preview was hidden
        self._pressed = None          # badge pressed: (page, state)
        self.badge_tip = lambda _i, _key: ""   # tooltip of a badge ("" : a click on it does nothing special)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._show_preview)
        self.verticalScrollBar().valueChanged.connect(lambda _v: self.hide_preview())

    # ------------------------------------------------ views
    def set_rows(self, rows: bool):
        """rows: reduced list, one page per line; otherwise cards on one or several columns."""
        self.itemDelegate().rows = rows
        self.setFlow(QListView.TopToBottom if rows else QListView.LeftToRight)
        self.setWrapping(not rows)
        self.hide_preview()
        self.scheduleDelayedItemsLayout()

    def row_data(self, item) -> dict:
        return (item.data(self.itemDelegate().KIND) or {}) if item is not None else {}

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self.scheduleDelayedItemsLayout()   # (the size of the rows and of the cards follows the width)

    # ------------------------------------------------ mouse and keyboard
    def _hot_at(self, pos):
        """(page, state) of the badge under the mouse that opens a mode, (page, "image") on the image of a
        row, else None."""
        from ..page_state import WHERE
        it = self.itemAt(pos)
        if it is None or self.row_data(it):
            return None
        d, i, r = self.itemDelegate(), it.data(Qt.UserRole), self.visualItemRect(it)
        for key, _n, br in d.page_badges(r, i, self.font()):
            if br.adjusted(-2, -4, 2, 4).contains(pos):
                return (i, key) if key in WHERE else None
        if d.rows and d.image_rect(r, self.font()).contains(pos):
            return i, "image"
        return None

    def _badge_at(self, pos):
        hot = self._hot_at(pos)
        return hot if hot is not None and hot[1] != "image" else None

    def _link_at(self, pos):
        """(kind, file) of the link under the mouse, or None."""
        it = self.itemAt(pos)
        row = self.row_data(it)
        if row and self.itemDelegate().link_rect(self.visualItemRect(it), row).contains(pos):
            return row["kind"], row.get("file", "")
        return None

    def mousePressEvent(self, ev):  # noqa: N802
        self.hide_preview()
        self._pressed = self._badge_at(ev.position().toPoint()) if ev.button() == Qt.LeftButton \
            and ev.modifiers() == Qt.NoModifier else None
        if self._pressed is not None:
            ev.accept()   # (neither a selection nor the start of a drag)
            return
        row = self.row_data(self.itemAt(ev.position().toPoint()))
        if row and ev.button() == Qt.LeftButton:
            link = self._link_at(ev.position().toPoint())
            if row["kind"] == "group":
                self.group_clicked.emit(row["gid"])
            elif link is not None:
                self.restore_clicked.emit(link[1])
            ev.accept()   # (the selection of the pages does not change)
            return
        super().mousePressEvent(ev)

    def mouseReleaseEvent(self, ev):  # noqa: N802
        if self._pressed is None:
            super().mouseReleaseEvent(ev)
            return
        hot, self._pressed = self._pressed, None
        if hot == self._badge_at(ev.position().toPoint()):
            # (once the event is over: the list may be filled again in the other mode)
            QTimer.singleShot(0, lambda: self.badge_clicked.emit(*hot))
        ev.accept()

    def mouseDoubleClickEvent(self, ev):  # noqa: N802
        if self._badge_at(ev.position().toPoint()) is not None:
            ev.accept()
            return
        super().mouseDoubleClickEvent(ev)

    def mouseMoveEvent(self, ev):  # noqa: N802
        if self._pressed is not None:
            return
        super().mouseMoveEvent(ev)
        pos = ev.position().toPoint()
        row = self.row_data(self.itemAt(pos))
        hot = self._hot_at(pos) if not ev.buttons() else None
        image = hot is not None and hot[1] == "image"
        hand = hot is not None and not image or \
            bool(row) and (row["kind"] == "group" or self._link_at(pos) is not None)
        self.viewport().setCursor(QCursor(Qt.PointingHandCursor) if hand else QCursor(Qt.ArrowCursor))
        self.itemDelegate().set_hot(hot)
        self._preview_later(hot[0] if image else -1)

    def _preview_later(self, i, delay=None):
        if i == self._over:
            return
        self._over = i
        if not self.itemDelegate().rows or not isinstance(i, int) or i < 0:
            self.hide_preview(False)
            return
        shown = self.preview is not None and (self.preview.isVisible() or time.monotonic() - self._hidden_at < 0.4)
        self._timer.start(30 if shown else self.DELAY if delay is None else delay)

    def leaveEvent(self, ev):  # noqa: N802
        super().leaveEvent(ev)
        self.itemDelegate().set_hot(None)
        self.hide_preview()

    def focusOutEvent(self, ev):  # noqa: N802
        super().focusOutEvent(ev)
        self.hide_preview()

    def hideEvent(self, ev):  # noqa: N802
        super().hideEvent(ev)
        self.hide_preview()

    def keyPressEvent(self, ev):  # noqa: N802
        it = self.currentItem()
        row = self.row_data(it)
        if ev.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space) and row.get("kind") == "group":
            self.group_clicked.emit(row["gid"])
            return
        if ev.key() in (Qt.Key_Return, Qt.Key_Enter) and it is not None and not row:
            self.hide_preview()
            self.opened.emit(it.data(Qt.UserRole))
            return
        if ev.key() == Qt.Key_Escape and self.preview is not None and self.preview.isVisible():
            self.hide_preview()
            return
        self.hide_preview()
        super().keyPressEvent(ev)

    def viewportEvent(self, ev):  # noqa: N802
        if ev.type() == QEvent.ToolTip and hasattr(self.itemDelegate(), "rows"):
            hot = self._badge_at(ev.pos())
            tip = self.badge_tip(*hot) if hot is not None else ""
            if tip:
                QToolTip.showText(ev.globalPos(), tip, self.viewport())
                return True
            it = self.itemAt(ev.pos())
            if self.itemDelegate().rows and it is not None and not self.row_data(it):
                QToolTip.hideText()   # (the preview of the image says it all)
                return True
        return super().viewportEvent(ev)

    # ------------------------------------------------ preview
    def hide_preview(self, forget: bool = True):
        self._timer.stop()
        if forget:
            self._over = -1
        if self.preview is not None and self.preview.isVisible():
            self._hidden_at = time.monotonic()
            self.preview.hide()

    def _show_preview(self):
        i = self._over
        it = next((self.item(k) for k in range(self.count()) if self.item(k).data(Qt.UserRole) == i), None)
        if it is None or i < 0 or self.preview_of is None or not self.isVisible():
            return
        data = self.preview_of(i)
        if data is None:
            return
        if self.preview is None:
            self.preview = PagePreview(self.itemDelegate(), self)
        scr = self.screen().availableGeometry()
        self.preview.fill(*data, height=max(260, min(620, int(scr.height() * 0.6))))
        r: QRect = self.visualItemRect(it)
        self.preview.place(self.window_panel(), self.viewport().mapToGlobal(r.center()).y(), self.docked_right())
        self.preview.show()

    def window_panel(self) -> QWidget:
        """The dock widget that holds the list (the preview is put beside it)."""
        from PySide6.QtWidgets import QDockWidget
        w = self.parentWidget()
        while w is not None and not isinstance(w, QDockWidget):
            w = w.parentWidget()
        return w or self
