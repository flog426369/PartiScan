"""Export mode (lightened, "Export — proposal 2" mock-up): score card, destinations as
tiles, file settings as switches, parts and movements on the right, and at the bottom a
sentence saying what will happen with the "Export to …" button. MusicXML conformity is
always checked.
"""
from __future__ import annotations

import re

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QAbstractItemView, QCheckBox, QFrame, QGridLayout, QHBoxLayout,
                               QHeaderView, QLabel, QListWidget, QPushButton, QRadioButton, QScrollArea, QSizePolicy,
                               QTableWidget, QToolButton, QVBoxLayout, QWidget)

from ..i18n import tr
from ..theme import pill_css as _pill
from .modes import CheckNav, ExportPane, _accent, _colors, mode_bar_frame, segmented

DESTS = (
    ("dorico", "Dorico", "Ouvre directement dans Dorico", "D", "#e0453b"),
    ("musescore", "MuseScore", "Ouvre directement dans MuseScore", "M", "#2b74c8"),
    ("sibelius", "Sibelius", "Ouvre directement dans Sibelius", "S", "#3b8c4a"),
    ("xml", "Fichier MusicXML", ".musicxml ou .mxl compressé", "</>", "#5b6575"),
    ("clip", "Copier pour MuseScore", "Presse-papiers, Ctrl+V sur la 1re mesure", "⎘", "#7b5bd6"),
    ("midi", "Fichier MIDI", "Pour l'écoute ou un séquenceur", "♪", "#c77d1a"),
)


class _Switch(QAbstractButton):
    """Switch (drawn check box)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(36, 20)

    def sizeHint(self):
        return QSize(36, 20)

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.isChecked()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(_accent() if on else "#c3c8d0"))
        if not self.isEnabled():
            p.setOpacity(0.45)
        p.drawRoundedRect(QRectF(0, 0, 36, 20), 10, 10)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QRectF(18 if on else 2, 2, 16, 16))
        p.end()


class _Ring(QWidget):
    """Ring: share of measures with nothing to report."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pct = 0
        self.setFixedSize(76, 76)

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(6, 6, 64, 64)
        p.setPen(QPen(QColor("#d9730d"), 9))
        p.drawArc(r, 0, 360 * 16)
        p.setPen(QPen(QColor("#1a7f37"), 9))
        p.drawArc(r, 90 * 16, -int(360 * 16 * self.pct / 100))
        f = QFont(self.font())
        f.setBold(True)
        f.setPixelSize(15)
        p.setFont(f)
        p.setPen(self.palette().windowText().color())
        p.drawText(r, Qt.AlignCenter, f"{self.pct} %")
        p.end()


class _Tile(QFrame):
    """A destination: colour badge, name, explanation; selected: blue border."""
    clicked = Signal(str)

    def __init__(self, key, name, sub, mark, col, parent=None):
        super().__init__(parent)
        self.key = key
        self.setObjectName("tile")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(78)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(12)
        ic = QLabel(mark)
        ic.setAlignment(Qt.AlignCenter)
        ic.setFixedSize(46, 46)
        ic.setStyleSheet(f"background:{col};color:#ffffff;border-radius:11px;font-weight:700;font-size:17px;")
        lay.addWidget(ic)
        col_ = QVBoxLayout()
        col_.setSpacing(2)
        n = QLabel(name)
        n.setStyleSheet("font-size:15px;font-weight:700;background:transparent;")
        s = QLabel(sub)
        s.setWordWrap(True)
        s.setStyleSheet("font-size:12px;color:gray;background:transparent;")
        col_.addWidget(n)
        col_.addWidget(s)
        lay.addLayout(col_, 1)
        self.set_selected(False)

    def set_selected(self, on: bool):
        c = _colors()
        self.setStyleSheet(f"QFrame#tile{{background:{c['base']};border-radius:12px;"
                           + (f"border:2px solid {_accent()};}}" if on else f"border:1px solid {c['border']};}}")
                           + f"QFrame#tile:hover{{border-color:{_accent()};}}")

    def mousePressEvent(self, ev):  # noqa: N802
        if ev.button() == Qt.LeftButton:
            self.clicked.emit(self.key)


def _card():
    c = _colors()
    f = QFrame()
    f.setObjectName("xcard")
    f.setStyleSheet(f"QFrame#xcard{{background:{c['base']};border:1px solid {c['border']};border-radius:12px;}}")
    return f


def _title(text):
    t = QLabel(text)
    t.setStyleSheet("font-size:15px;font-weight:700;")
    return t


class ExportPane2(ExportPane):
    """Export mode, new layout (sections, options and parts keep the logic of ExportPane)."""

    def __init__(self, win, parent=None):  # noqa: C901 — building the screen
        QWidget.__init__(self, parent)
        self.win = win
        c = _colors()
        s = win.settings

        def flag(key, default="true"):
            return str(s.value(key, default)).lower() in ("true", "1")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        bar, bl = mode_bar_frame("exportbar")
        # (no page navigation nor "to check" in Export mode: the card says it)
        self.checks = CheckNav(win._checks_export, empty="Prêt à exporter")
        self.checks.hide()
        bl.addStretch(1)
        self.next_b = QToolButton()   # (compatibility: Ctrl+Enter)
        self.next_b.clicked.connect(lambda: self.export_now())
        self.next_b.hide()
        bl.addWidget(self.next_b)
        self.bar = bar
        outer.addWidget(bar)
        self.excluded: set = set()
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        # ---- main column (scrolling)
        main = QWidget()
        ml = QVBoxLayout(main)
        ml.setContentsMargins(30, 22, 30, 22)
        ml.setSpacing(20)
        card = _card()
        cl = QHBoxLayout(card)
        cl.setContentsMargins(18, 14, 18, 14)
        cl.setSpacing(18)
        self.thumb = QLabel()
        self.thumb.setFixedSize(74, 96)
        self.thumb.setStyleSheet("background:#fbfaf6;border:1px solid #d6dae0;border-radius:3px;")
        cl.addWidget(self.thumb)
        tcol = QVBoxLayout()
        tcol.setSpacing(4)
        self.title_lbl = QLabel("")
        self.title_lbl.setStyleSheet("font-size:20px;font-weight:700;")
        self.title_lbl.setWordWrap(True)
        self.sub_lbl = QLabel("")
        self.sub_lbl.setStyleSheet("color:gray;")
        tcol.addWidget(self.title_lbl)
        tcol.addWidget(self.sub_lbl)
        pills = QHBoxLayout()
        pills.setSpacing(8)
        self.ok_pill = QLabel("")
        self.ok_pill.setStyleSheet(_pill("ok") + "border-radius:11px;padding:3px 10px;"
                                   "font-weight:600;")
        # one count everywhere: pages left to deal with, as in the Score panel
        self.bad_pill = QLabel("")
        self.bad_pill.setTextFormat(Qt.RichText)
        self.bad_pill.setStyleSheet(_pill("warn") + "border-radius:11px;padding:3px 10px;"
                                    "font-weight:600;")
        self.bad_pill.linkActivated.connect(win.show_state)
        pills.addWidget(self.ok_pill)
        pills.addWidget(self.bad_pill)
        pills.addStretch(1)
        tcol.addLayout(pills)
        cl.addLayout(tcol, 1)
        self.ring = _Ring()
        cl.addWidget(self.ring)
        ml.addWidget(card)
        self.summary = self.sub_lbl   # (compatibility)
        # destinations
        ml.addWidget(_title("Où envoyer la partition ?"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        self.tiles = {}
        for k, (key, name, sub, mark, col) in enumerate(DESTS):
            t = _Tile(key, name, sub, mark, col)
            t.clicked.connect(self.set_dest)
            grid.addWidget(t, k // 3, k % 3)
            self.tiles[key] = t
        ml.addLayout(grid)
        # file settings
        ml.addWidget(_title("Options"))
        fcard = _card()
        fg = QGridLayout(fcard)
        fg.setContentsMargins(18, 14, 18, 14)
        fg.setHorizontalSpacing(28)
        fg.setVerticalSpacing(10)
        self.opts = {}
        items = [("export_pad", "Compléter les mesures incomplètes par des silences", "true"),
                 ("export_trim", "Couper ce qui dépasse la fin de la mesure", "true"),
                 ("export_staves", "Piano, harpe, orgue : un instrument à plusieurs portées", "true"),
                 ("export_hide", "Conducteur : masquer les portées absentes d'un système", "true"),
                 ("export_split_multi", "Séparer les portées à plusieurs instruments (« Cor 1.2 »)", "false")]
        self._opt_rows = {}
        for k, (key, lbl, dflt) in enumerate(items):
            sw = _Switch()
            sw.setChecked(flag(key, dflt))
            row = QWidget()
            hl = QHBoxLayout(row)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setSpacing(10)
            hl.addWidget(sw)
            lab = QLabel(lbl)
            lab.setWordWrap(True)
            hl.addWidget(lab, 1)
            fg.addWidget(row, k // 2, k % 2)
            self._opt_rows[key] = row
            if key == "export_split_multi":
                self.split_multi = sw
                sw.toggled.connect(lambda on: (s.setValue("export_split_multi", on), self._update_summary()))
            else:
                self.opts[key] = sw
                sw.toggled.connect(lambda _on: (self._opt_changed(), self._update_summary()))
        # language of the instrument names in the file (the project keeps its French names)
        lrow = QWidget()
        ll_ = QHBoxLayout(lrow)
        ll_.setContentsMargins(0, 0, 0, 0)
        ll_.setSpacing(10)
        ll_.addWidget(QLabel("Noms des instruments :"))
        from PySide6.QtWidgets import QComboBox as _QCB
        self.names_lang = _QCB()
        for code, lbl in (("fr", "Français"), ("en", "English"), ("de", "Deutsch"), ("es", "Español")):
            self.names_lang.addItem(lbl, code)
        k_ = self.names_lang.findData(str(s.value("export_names_lang", "fr") or "fr"))
        self.names_lang.setCurrentIndex(max(0, k_))
        self.names_lang.setToolTip("Langue des noms d'instruments écrits dans le fichier exporté "
                                   "(« Clarinette en Si♭ 1 » → « Clarinet in B♭ 1 »). Les noms du projet ne "
                                   "changent pas ; les noms qui ne viennent pas du dictionnaire restent tels quels.")

        def _names_changed(_i):
            code = self.names_lang.currentData() or "fr"
            s.setValue("export_names_lang", code)
            from ..musicxml_export import set_names_language
            set_names_language(code)
        self.names_lang.currentIndexChanged.connect(_names_changed)
        ll_.addWidget(self.names_lang)
        ll_.addStretch(1)
        fg.addWidget(lrow, 2, 1)
        note = QLabel("Ces réglages ne touchent que le fichier écrit, pas la partition du projet. La conformité "
                      "MusicXML 4.0 est contrôlée à chaque export.")
        note.setWordWrap(True)
        note.setStyleSheet("color:gray;font-size:12px;")
        fg.addWidget(note, 3, 0, 1, 2)
        ml.addWidget(fcard)
        ml.addStretch(1)
        self._main_lay = ml
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.NoFrame)
        sa.setWidget(main)
        body.addWidget(sa, 1)
        # ---- right column: parts and movements
        side = QFrame()
        side.setObjectName("xside")
        side.setFixedWidth(400)
        side.setStyleSheet(f"QFrame#xside{{background:{c['base']};border-left:1px solid {c['border']};}}")
        sl = QVBoxLayout(side)
        sl.setContentsMargins(20, 20, 20, 20)
        sl.setSpacing(10)
        ph = QHBoxLayout()
        ph.addWidget(_title("Parties"), 1)
        for txt, on in (("Tout cocher", True), ("Tout décocher", False)):
            a = QLabel(f"<a href='#'>{txt}</a>")
            a.linkActivated.connect(lambda _l, on=on: self._check_all(on))
            ph.addWidget(a)
        self.parts_count = QLabel("")
        self.parts_count.setStyleSheet("color:gray;padding-left:6px;")
        ph.addWidget(self.parts_count)
        sl.addLayout(ph)
        self.parts_box = QWidget()
        self.parts_lay = QVBoxLayout(self.parts_box)
        self.parts_lay.setContentsMargins(0, 0, 0, 0)
        self.parts_lay.setSpacing(6)
        psa = QScrollArea()
        psa.setWidgetResizable(True)
        psa.setFrameShape(QFrame.NoFrame)
        psa.setWidget(self.parts_box)
        psa.setMinimumHeight(120)
        sl.addWidget(psa, 3)
        self.parts_list = QListWidget()   # (compatibility)
        self.parts_list.hide()
        self.chips_box = None
        seg, sb = segmented([("one", "Un seul fichier", "Toutes les parties dans un fichier"),
                             ("per", "Un fichier par partie", "« Titre - Flûte.musicxml »…")],
                            lambda k: (self.per_part.setChecked(k == "per"), self._update_summary()))
        self._per_seg = sb
        self.per_part = QCheckBox()   # state (read by the export)
        self.per_part.setChecked(flag("export_per_part", "false"))
        self.per_part.toggled.connect(lambda on: (s.setValue("export_per_part", on),
                                                  sb["per" if on else "one"].setChecked(True)))
        sb["per" if self.per_part.isChecked() else "one"].setChecked(True)
        sl.addWidget(seg)
        mh = QHBoxLayout()
        mh.addWidget(_title("Mouvements"), 1)
        addl = QPushButton("+ Ajouter")
        addl.setToolTip("Ajouter un mouvement")
        addl.clicked.connect(lambda: self._add_section())
        reml = QPushButton("Retirer")
        reml.setToolTip("Retirer le mouvement sélectionné")
        reml.clicked.connect(lambda: self._remove_section())
        for b_ in (addl, reml):
            b_.setCursor(Qt.PointingHandCursor)
            b_.setStyleSheet(f"QPushButton{{border:1px solid {c['border']};border-radius:6px;padding:4px 12px;"
                             f"background:{c['base']};}}QPushButton:hover{{border-color:{_accent()};}}")
        mh.addWidget(addl)
        mh.addWidget(reml)
        self._sec_buttons = (addl, reml)
        sl.addLayout(mh)
        self.sec_table = QTableWidget(0, 3)
        self.sec_table.setHorizontalHeaderLabels(["Titre", "De", "À"])
        self.sec_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.sec_table.verticalHeader().setVisible(False)
        self.sec_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.sec_table.setFrameShape(QFrame.NoFrame)
        self.sec_table.setToolTip("Double-clic pour modifier le titre ou les mesures de début et de fin")
        self.sec_table.itemChanged.connect(self._sections_edited)
        sl.addWidget(self.sec_table, 2)
        seg2, sb2 = segmented([("files", "Un fichier par mouvement", "Dorico : Importer ▸ Flows"),
                               ("single", "Tout ensemble", "Titres des mouvements en repères, double barre avant")],
                              lambda k: (self.sec_files.setChecked(k == "files"), self._update_summary()))
        self._sec_seg = (seg2, sb2)
        self.sec_files = QRadioButton()
        self.sec_single = QRadioButton()
        (self.sec_single if str(s.value("export_sections", "files")) == "single" else self.sec_files).setChecked(True)
        self.sec_files.toggled.connect(lambda on: (s.setValue("export_sections", "files" if on else "single"),
                                                   sb2["files" if on else "single"].setChecked(True)))
        sb2["files" if self.sec_files.isChecked() else "single"].setChecked(True)
        sl.addWidget(seg2)
        body.addWidget(side)
        outer.addLayout(body, 1)
        # ---- action bar: in the central column, under the options
        act = _card()
        al = QHBoxLayout(act)
        al.setContentsMargins(20, 14, 14, 14)
        al.setSpacing(14)
        tc = QVBoxLayout()
        tc.setSpacing(2)
        self.what = QLabel("")
        self.what.setStyleSheet("font-weight:600;font-size:15px;")
        self.what.setWordWrap(True)
        self.what2 = QLabel("")
        self.what2.setStyleSheet("color:gray;")
        self.what2.setWordWrap(True)
        tc.addWidget(self.what)
        tc.addWidget(self.what2)
        al.addLayout(tc, 1)
        sv = QPushButton("Enregistrer le projet")
        sv.setMinimumHeight(64)
        sv.setStyleSheet(f"QPushButton{{border:1px solid {c['border']};border-radius:10px;padding:16px 22px;"
                         f"font-size:15px;font-weight:600;background:{c['base']};}}")
        sv.clicked.connect(win.save_act.trigger)
        al.addWidget(sv)
        self.go = QPushButton("Exporter")
        self.go.setMinimumHeight(64)
        self.go.setMinimumWidth(260)
        self.go.setStyleSheet(f"QPushButton{{background:{_accent()};color:#ffffff;border:0;border-radius:10px;"
                              "padding:16px 32px;font-size:17px;font-weight:700;}"
                              "QPushButton:disabled{background:#b8c2cf;}")
        self.go.clicked.connect(self.export_now)
        al.addWidget(self.go)
        self._main_lay.insertWidget(self._main_lay.count() - 1, act)
        self.dest_buttons = [self.go]
        self.dest_key = str(s.value("export_dest_key", "xml") or "xml")
        if self.dest_key not in self.tiles:
            self.dest_key = "xml"
        self.set_dest(self.dest_key)

    # ------------------------------------------------------------ destination and action
    def set_dest(self, key: str):
        self.dest_key = key
        self.win.settings.setValue("export_dest_key", key)
        for k, t in self.tiles.items():
            t.set_selected(k == key)
        name = next(d[1] for d in DESTS if d[0] == key)
        self.go.setText({"xml": "Exporter le fichier ›", "midi": "Exporter le MIDI ›",
                         "clip": "Copier ›"}.get(key, f"Exporter vers {name} ›"))
        files_ok = key == "xml"
        for w_ in (self._per_seg["one"], self._per_seg["per"], self._sec_seg[1]["files"], self._sec_seg[1]["single"]):
            w_.setEnabled(files_ok)
            w_.setToolTip("" if files_ok else "Pour Dorico, MuseScore, Sibelius ou le presse-papiers : un seul "
                          "fichier, tout ensemble")
        self._update_summary()

    def export_now(self):
        w = self.win
        k = self.dest_key
        if k == "xml":
            w.export_musicxml()
        elif k == "midi":
            w.export_midi()
        elif k == "clip":
            w.copy_for_musescore()
        else:
            w.export_to(k)

    def _update_summary(self):
        if not hasattr(self, "what"):
            return
        sc = self.win.project.score
        n = len(sc.parts) - len(self.excluded & {q.id for q in sc.parts})
        key = self.dest_key
        name = next(d[1] for d in DESTS if d[0] == key)
        secs = len(sc.sections or [])
        if key == "xml":
            n_files = (n if self.per_part.isChecked() else 1) * (secs if secs and self.sec_files.isChecked() else 1)
            txt = tr(f"{n} partie(s) → 1 fichier MusicXML" if n_files == 1
                     else f"{n} partie(s) → {n_files} fichiers MusicXML")
            if secs and self.sec_files.isChecked():
                txt += tr(" (un par mouvement)")
        elif key == "midi":
            txt = f"{n} partie(s) → 1 fichier MIDI"
        elif key == "clip":
            txt = f"{n} partie(s) → presse-papiers, à coller dans MuseScore"
        else:
            txt = f"{n} partie(s) → 1 fichier MusicXML, ouvert dans {name}"
        self.what.setText(tr(txt))
        bits = []
        if self.opts["export_pad"].isChecked():
            bits.append("mesures incomplètes complétées")
        if self.opts["export_trim"].isChecked():
            bits.append("dépassements coupés")
        if self.opts["export_hide"].isChecked() and self._opt_rows["export_hide"].isVisible():
            bits.append("portées absentes masquées")
        if self.split_multi.isChecked() and self._opt_rows["export_split_multi"].isVisible():
            bits.append("portées « 1.2 » séparées")
        if key in ("xml", "dorico", "musescore", "sibelius"):
            bits.append("conformité MusicXML 4.0 contrôlée")
        bits = [tr(b) for b in bits]
        if bits:
            bits[0] = bits[0][:1].upper() + bits[0][1:]
        self.what2.setText(" · ".join(bits))
        self.go.setEnabled(n > 0)

    # ------------------------------------------------------------ data
    def refresh_todo(self):
        """Pages left to deal with, by state, each with "See"."""
        from ..page_state import todo_counts
        todo = todo_counts(self.win.page_states()) if self.win.project.score.parts else []
        see = tr("Voir")
        col = re.search(r"(?<!-)color:([^;]+)", _pill("warn"))   # (default blue of the links: unreadable here)
        css = f" style='color:{col.group(1)}'" if col else ""
        self.bad_pill.setText("&nbsp;&nbsp;·&nbsp;&nbsp;".join(f"{tr(t)} <a href='{k}'{css}>{see} ›</a>"
                                                               for k, t in todo))
        self.bad_pill.setVisible(bool(todo))

    def refresh(self):
        w = self.win
        pr = w.project
        sc = pr.score
        score = (sc.kind or ("score" if len(sc.parts) > 1 else "part")) == "score"
        self._opt_rows["export_split_multi"].setVisible(score)
        self._opt_rows["export_hide"].setVisible(score)
        if pr.is_parts():
            key = (id(pr), bool(getattr(sc, "rebuild_conductor", False)))
            if getattr(self, "_parts_key", None) != key:
                self._parts_key = key
                self.per_part.setChecked(not key[1])
        nm = max((len(p.measures) for p in sc.parts), default=0)
        self.title_lbl.setText(sc.title or "Partition sans titre")
        bits = [x for x in (sc.composer, f"{len(sc.parts)} partie(s)", f"{nm} mesure(s)",
                            f"{len(sc.sections)} mouvement(s)" if sc.sections else "") if x]
        self.sub_lbl.setText(" · ".join(bits))
        issues = w._counted_issues()
        cells = {(i.part_index, i.measure_index) for i in issues}
        from ..stats import counted
        total = sum(counted(sc, cells)) or 1
        pct = int(100 * max(0, total - len(cells)) // total)
        self.ring.pct = pct
        self.ring.update()
        self.ok_pill.setText(f"{pct} % de mesures sans rien à signaler")
        self.ok_pill.setToolTip("Les mesures de silence ne sont pas comptées.")
        self.refresh_todo()
        self._bad_by_part = {}
        for pi, _mi in cells:
            self._bad_by_part[pi] = self._bad_by_part.get(pi, 0) + 1
        pg = next(iter(sorted(pr.pages, key=lambda q: q.index)), None)
        pm = QPixmap()
        if pg is not None:
            try:
                pm = QPixmap(pr.thumbnail_path(pg))
            except Exception:  # noqa: BLE001
                pm = QPixmap()
        if not pm.isNull():
            self.thumb.setPixmap(pm.scaled(72, 94, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self._fill_parts()
        self._fill_sections()
        self._update_summary()

    def _fill_sections(self):
        super()._fill_sections()
        en = len(self.win.project.score.sections) > 0
        self._sec_seg[0].setVisible(en)

    def _fill_parts(self):
        sc = self.win.project.score
        ids = {q.id for q in sc.parts}
        self.excluded &= ids
        while self.parts_lay.count():
            it = self.parts_lay.takeAt(0)
            w_ = it.widget() if it is not None else None
            if w_ is not None:
                # (hidden, not detached: setParent(None) left each old row on screen for a moment as
                # a small window of its own)
                w_.hide()
                w_.deleteLater()
        c = _colors()
        from .system_instruments import family_color
        for pi, q in enumerate(sc.parts):
            row = QFrame(self.parts_box)
            row.setObjectName("prow")
            row.setStyleSheet(f"QFrame#prow{{border:1px solid {c['border']};border-radius:9px;}}")
            hl = QHBoxLayout(row)
            hl.setContentsMargins(10, 6, 10, 6)
            hl.setSpacing(8)
            cb = QCheckBox()
            cb.setChecked(q.id not in self.excluded)
            cb.toggled.connect(lambda on, pid=q.id: self._chip_toggled(pid, on))
            hl.addWidget(cb)
            dot = QLabel()
            dot.setFixedSize(10, 10)
            try:
                col = family_color(getattr(q, "instrument", "") or q.name)
            except Exception:  # noqa: BLE001
                col = "#2093fe"
            dot.setStyleSheet(f"background:{col};border-radius:5px;")
            hl.addWidget(dot)
            nm = QLabel(q.shown_name() if hasattr(q, "shown_name") else q.name)
            nm.setStyleSheet("font-weight:600;")
            hl.addWidget(nm, 1)
            nb = self._bad_by_part.get(pi, 0) if hasattr(self, "_bad_by_part") else 0
            st = QLabel("Rien à signaler" if not nb else f"{nb} erreur(s)")
            st.setStyleSheet("border-radius:9px;padding:1px 8px;font-size:12px;font-weight:600;"
                             + _pill("warn" if nb else "ok"))
            hl.addWidget(st)
            self.parts_lay.addWidget(row)
        self.parts_lay.addStretch(1)
        self._update_count()

    def _chip_toggled(self, pid, on):
        super()._chip_toggled(pid, on)
        self._update_summary()

    def _update_count(self):
        sc = self.win.project.score
        n = len(sc.parts) - len(self.excluded)
        self.parts_count.setText(f"{n} / {len(sc.parts)}")
        self._update_summary()

    def _adv_title(self):
        return
