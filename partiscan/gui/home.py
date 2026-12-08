"""Home screen ("Home" tab): new quick or full project, opening, recent projects as
thumbnails (first page of each project)."""
from __future__ import annotations

import json
import os
import time
import zipfile

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QListView, QListWidget, QListWidgetItem, QMenu,
                               QPushButton, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget)

THUMB_W, THUMB_H = 150, 200


def _c():
    from ..theme import colors
    return colors()


def _acc():
    from ..theme import accent
    return accent()


def _svg_icon(body: str, color: str, size: int = 48) -> QIcon:
    from .icons import svg_icon
    return svg_icon(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
                    f'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{body}</svg>', size)


ICON_QUICK = '<path d="M13 2L4.5 13.5H11L10 22l8.5-11.5H12L13 2z"/>'
ICON_FULL = ('<path d="M12 3l9 4.5-9 4.5-9-4.5z"/><path d="M3 12l9 4.5 9-4.5"/>'
             '<path d="M3 16.5L12 21l9-4.5"/>')
ICON_OPEN = '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'
ICON_XML = ('<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/>'
            '<path d="M9.5 13l-2 2 2 2M14.5 13l2 2-2 2"/>')


def project_thumbnail(path: str) -> QPixmap | None:
    """Thumbnail of the first page of a .psproj project (kept in the project)."""
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            thumbs = sorted(n for n in names if n.startswith("pages/thumb_"))
            name = thumbs[0] if thumbs else None
            if name is None:
                pages = sorted(n for n in names if n.startswith("pages/page_") and n.endswith(".png"))
                name = pages[0] if pages else None
            if name is None:
                return None
            data = z.read(name)
    except (OSError, zipfile.BadZipFile, KeyError):
        return None
    pm = QPixmap()
    if not pm.loadFromData(data):
        return None
    return pm.scaled(THUMB_W * 2, THUMB_H * 2, Qt.KeepAspectRatio, Qt.SmoothTransformation)


class _RecentDelegate(QStyledItemDelegate):
    """Card of a recent project: thumbnail, name, folder, date."""

    def sizeHint(self, option, index):
        return QSize(THUMB_W + 24, THUMB_H + 74)

    def paint(self, p, option, index):
        c = _c()
        r = QRectF(option.rect).adjusted(6, 6, -6, -6)
        sel = bool(option.state & QStyle.State_Selected)
        hover = bool(option.state & QStyle.State_MouseOver)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 50))
        p.drawRoundedRect(r.translated(0, 2), 8, 8)
        p.setBrush(QColor(c["panel"]))
        p.drawRoundedRect(r, 8, 8)
        img = QRectF(r.left() + 6, r.top() + 6, r.width() - 12, THUMB_H)
        path = QPainterPath()
        path.addRoundedRect(img, 5, 5)
        p.setClipPath(path)
        p.fillRect(img, QColor("white"))
        pm = index.data(Qt.DecorationRole)
        if isinstance(pm, QPixmap) and not pm.isNull():
            k = min(img.width() / pm.width(), img.height() / pm.height())
            w, h = pm.width() * k, pm.height() * k
            p.drawPixmap(QRectF(img.center().x() - w / 2, img.top(), w, h), pm, QRectF(pm.rect()))
        else:
            p.setPen(QColor(150, 150, 150))
            p.drawText(img, Qt.AlignCenter, "Aperçu\nindisponible")
        p.setClipping(False)
        info = index.data(Qt.UserRole + 1) or {}
        f = QFont(p.font())
        f.setPixelSize(13)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(c["text"]))
        tr = QRectF(r.left() + 8, img.bottom() + 6, r.width() - 16, 20)
        p.drawText(tr, Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(info.get("name", ""), Qt.ElideRight, int(tr.width())))
        f.setBold(False)
        f.setPixelSize(11)
        p.setFont(f)
        p.setPen(QColor(c["dim"]))
        dr = QRectF(r.left() + 8, tr.bottom(), r.width() - 16, 18)
        p.drawText(dr, Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(info.get("date", ""), Qt.ElideRight, int(dr.width())))
        if not info.get("exists", True):
            p.setPen(QColor("#d64545"))
            p.drawText(QRectF(dr.left(), dr.bottom(), dr.width(), 16), Qt.AlignLeft | Qt.AlignVCenter, "Introuvable")
        p.setBrush(Qt.NoBrush)
        if sel or hover:
            p.setPen(QPen(QColor(_acc()) if sel else QColor(128, 128, 128, 160), 2))
            p.drawRoundedRect(r.adjusted(-2, -2, 2, 2), 9, 9)
        p.restore()


class _Banner(QWidget):
    """Top banner: visual of the splash screen (logo, name, version, full-score sheet)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(170)

    def paintEvent(self, _ev):  # noqa: N802
        # same visual as the splash screen (dark background, logo, name, reading beam on a full score)
        from .. import __version__
        from .splash import paint_banner
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        paint_banner(p, self.width(), self.height(), __version__)
        # engines (HOMR network under AGPL): kept on the banner
        f = QFont(self.font())
        f.setPixelSize(12)
        p.setFont(f)
        p.setPen(QColor(255, 255, 255, 170))
        p.drawText(QRectF(36, self.height() - 26, self.width() * 0.6, 20), Qt.AlignLeft | Qt.AlignVCenter,
                   __import__("partiscan.i18n", fromlist=["tr"]).tr(
                       "Reconnaissance : moteur PartiScan et réseau HOMR (lecteur de portées, licence AGPL)"))
        p.end()


class _Card(QFrame):
    """"New project" card: icon, title, description, buttons."""

    def __init__(self, icon_svg, title, text, buttons, parent=None):
        super().__init__(parent)
        c = _c()
        self.setObjectName("homecard")
        self.setStyleSheet(f"QFrame#homecard{{background:{c['panel']};border:1px solid {c['border']};"
                           "border-radius:10px;}"
                           f"QFrame#homecard QLabel{{color:{c['text']};background:transparent;border:0;}}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(16)
        ic = QLabel()
        ic.setPixmap(_svg_icon(icon_svg, _acc(), 96).pixmap(QSize(44, 44)))
        ic.setFixedSize(52, 52)
        ic.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
        lay.addWidget(ic, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(6)
        t = QLabel(title)
        t.setStyleSheet("font-size:17px;font-weight:700;")
        col.addWidget(t)
        d = QLabel(text)
        d.setWordWrap(True)
        d.setStyleSheet(f"font-size:13px;color:{c['dim']};")
        col.addWidget(d)
        row = QHBoxLayout()
        row.setSpacing(8)
        for k, (label, fn) in enumerate(buttons):
            b = QPushButton(label)
            b.setCursor(Qt.PointingHandCursor)
            if k == 0:
                b.setStyleSheet(f"QPushButton{{background:{_acc()};color:white;border:0;border-radius:5px;"
                                "padding:7px 16px;font-weight:600;}"
                                f"QPushButton:hover{{background:{QColor(_acc()).lighter(112).name()};}}")
            else:
                b.setStyleSheet(f"QPushButton{{background:transparent;color:{c['text']};border:1px solid "
                                f"{c['border']};border-radius:5px;padding:6px 14px;}}"
                                "QPushButton:hover{background:rgba(128,128,128,40);}")
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        col.addSpacing(4)
        col.addLayout(row)
        lay.addLayout(col, 1)


class HomePane(QWidget):
    """Home: create a project (quick or full), open, recent projects."""

    open_recent = Signal(str)

    def __init__(self, win, parent=None):
        super().__init__(parent)
        self.win = win
        c = _c()
        self.setObjectName("homepane")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(f"QWidget#homepane{{background:{c['window']};}}")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(_Banner())
        body = QHBoxLayout()
        body.setContentsMargins(36, 26, 36, 26)
        body.setSpacing(32)
        outer.addLayout(body, 1)
        # left column: new project
        left = QVBoxLayout()
        left.setSpacing(14)
        h = QLabel("Nouveau projet")
        h.setStyleSheet(f"font-size:20px;font-weight:700;color:{c['text']};")
        left.addWidget(h)
        # recognition engine of the new project (default: the one in the Preferences)
        from PySide6.QtWidgets import QComboBox
        from .main_window import ENGINE_CHOICES
        er = QHBoxLayout()
        el = QLabel("Moteur de reconnaissance :")
        el.setStyleSheet(f"color:{c['text']};font-size:13px;")
        er.addWidget(el)
        self.engine = QComboBox()
        self.engine.setToolTip("Moteur qui lira les notes de ce projet (modifiable ensuite dans le menu "
                               "Reconnaissance).")
        try:
            from ..omr import homr_reader as _HR
            homr_ok = _HR.models_present()
        except Exception:  # noqa: BLE001
            homr_ok = False
        for key, label in ENGINE_CHOICES:
            self.engine.addItem(label, key)
            if key != "partiscan" and not homr_ok:
                self.engine.model().item(self.engine.count() - 1).setEnabled(False)
        er.addWidget(self.engine, 1)
        from .. import debug_mode
        left.addLayout(er)
        if not debug_mode.on():   # engine chosen in debug mode only (otherwise HOMR/PS)
            el.hide()
            self.engine.hide()
        self._sync_engine()
        left.addWidget(_Card(
            ICON_QUICK, "Projet rapide",
            "Partitions simples et de bonne qualité. Choisissez le fichier (ou collez une capture d'écran) : "
            "PartiScan prépare les pages, reconnaît la partition et vous amène directement aux corrections. "
            "Les modes Source et Reconnaissance restent accessibles pour reprendre la main.",
            [("Choisir des fichiers…", lambda: win.new_project_flow("quick")),
             ("Coller une capture", lambda: win.new_project_flow("quick", capture=True))]))
        left.addWidget(_Card(
            ICON_FULL, "Projet complet",
            "Partitions complexes, conducteurs, parties à la suite. Vous préparez les images en mode Source, "
            "confirmez les informations et le type de projet, vérifiez les portées et les instruments, puis "
            "lancez la reconnaissance.",
            [("Choisir des fichiers…", lambda: win.new_project_flow("full")),
             ("Coller une capture", lambda: win.new_project_flow("full", capture=True))]))
        links = QHBoxLayout()
        links.setSpacing(10)
        for svg, label, fn in ((ICON_OPEN, "Ouvrir un projet…", win.open_project),
                               (ICON_XML, "Ouvrir un fichier MusicXML…", win.open_musicxml)):
            b = QPushButton(label)
            b.setIcon(_svg_icon(svg, c["text"]))
            b.setIconSize(QSize(18, 18))
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(f"QPushButton{{background:transparent;color:{c['text']};border:1px solid {c['border']};"
                            "border-radius:5px;padding:7px 14px;text-align:left;}"
                            "QPushButton:hover{background:rgba(128,128,128,40);}")
            b.clicked.connect(fn)
            links.addWidget(b)
        links.addStretch(1)
        left.addLayout(links)
        left.addStretch(1)
        lw = QWidget()
        lw.setLayout(left)
        lw.setMaximumWidth(560)
        lw.setMinimumWidth(380)
        body.addWidget(lw, 4)
        # right column: recent projects
        right = QVBoxLayout()
        right.setSpacing(10)
        h2 = QLabel("Projets récents")
        h2.setStyleSheet(f"font-size:20px;font-weight:700;color:{c['text']};")
        right.addWidget(h2)
        self.empty = QLabel("Aucun projet récent : les projets enregistrés apparaîtront ici.")
        self.empty.setStyleSheet(f"color:{c['dim']};font-size:13px;")
        right.addWidget(self.empty)
        self.recent = QListWidget()
        self.recent.setViewMode(QListView.IconMode)
        self.recent.setResizeMode(QListView.Adjust)
        self.recent.setMovement(QListView.Static)
        self.recent.setWrapping(True)
        self.recent.setSpacing(4)
        self.recent.setUniformItemSizes(True)
        self.recent.setMouseTracking(True)
        self.recent.setFrameShape(QFrame.NoFrame)
        self.recent.setStyleSheet("QListWidget{background:transparent;border:0;}")
        self.recent.setItemDelegate(_RecentDelegate(self.recent))
        self.recent.setContextMenuPolicy(Qt.CustomContextMenu)
        self.recent.customContextMenuRequested.connect(self._menu)
        self.recent.itemClicked.connect(self._open)
        right.addWidget(self.recent, 1)
        body.addLayout(right, 6)
        self._thumbs: dict = {}

    def _sync_engine(self):
        """Suggested engine: HOMR/PS."""
        try:
            key = self.win._engine_setting()
        except Exception:  # noqa: BLE001
            key = "partiscan"
        self.engine.setCurrentIndex(max(0, self.engine.findData(key)))

    def engine_choice(self) -> str:
        from .. import debug_mode
        if not debug_mode.on():
            return ""
        return str(self.engine.currentData() or "")

    def refresh(self):
        self._sync_engine()
        try:
            paths = json.loads(self.win.settings.value("recent", "[]"))
        except (TypeError, ValueError):
            paths = []
        self.recent.clear()
        for path in paths:
            exists = os.path.exists(path)
            key = (path, os.path.getmtime(path) if exists else 0)
            if key not in self._thumbs:
                self._thumbs[key] = project_thumbnail(path) if exists else None
            pm = self._thumbs[key]
            it = QListWidgetItem()
            it.setData(Qt.DecorationRole, pm if pm is not None else QPixmap())
            date = time.strftime("%d/%m/%Y %H:%M", time.localtime(key[1])) if exists else ""
            it.setData(Qt.UserRole, path)
            it.setData(Qt.UserRole + 1, {"name": os.path.splitext(os.path.basename(path))[0],
                                         "date": date, "exists": exists})
            it.setToolTip(path)
            self.recent.addItem(it)
        self.empty.setVisible(not paths)
        self.recent.setVisible(bool(paths))

    def _open(self, it):
        path = it.data(Qt.UserRole)
        if path and os.path.exists(path):
            self.win.open_recent_project(path)

    def _menu(self, pos):
        it = self.recent.itemAt(pos)
        if it is None:
            return
        path = it.data(Qt.UserRole)
        m = QMenu(self)
        m.addAction("Ouvrir", lambda: self._open(it)).setEnabled(os.path.exists(path))
        m.addAction("Ouvrir le dossier", lambda: self._show_folder(path)).setEnabled(os.path.exists(path))
        m.addSeparator()
        m.addAction("Retirer de la liste", lambda: self._forget(path))
        m.exec(self.recent.viewport().mapToGlobal(pos))

    @staticmethod
    def _show_folder(path):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))

    def _forget(self, path):
        try:
            paths = json.loads(self.win.settings.value("recent", "[]"))
        except (TypeError, ValueError):
            paths = []
        self.win.settings.setValue("recent", json.dumps([p for p in paths if p != path]))
        self.win._update_recent()
        self.refresh()
