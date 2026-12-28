"""Windows: validation of the score type and of the instruments of a full score, editing of
the dictionaries (dynamics, tempos, playing techniques, texts, instruments)."""
from __future__ import annotations

import copy

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout,
                               QHeaderView, QLabel, QMessageBox, QPushButton, QRadioButton, QSpinBox, QStyledItemDelegate,
                               QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from .. import dictionaries as dic
from ..i18n import tr
from ..layout import PartSpec
from .ask import ask

INTERVAL_NAMES = {0: "unisson", 1: "2de mineure", 2: "2de majeure", 3: "3ce mineure", 4: "3ce majeure",
                  5: "4te juste", 6: "triton", 7: "5te juste", 8: "6te mineure", 9: "6te majeure",
                  10: "7e mineure", 11: "7e majeure"}


def describe_transposition(chromatic: int) -> str:
    if chromatic == 0:
        return "sons réels"
    direction = "plus haut" if chromatic > 0 else "plus bas"
    c = abs(chromatic)
    octs, rest = divmod(c, 12)
    if rest == 0:
        return f"{octs} octave{'s' if octs > 1 else ''} {direction}"
    txt = INTERVAL_NAMES[rest]
    if octs:
        txt += f" + {octs} octave{'s' if octs > 1 else ''}"
    return f"sonne une {txt} {direction}"


class _WheelGuard(QObject):
    """The mouse wheel over a drop-down list or a spin box of the table scrolls the table
    instead of changing its value (a violin became "Tuba" while scrolling the instrument
    list). The value only changes with the wheel if the control has been clicked (focus)."""

    def __init__(self, table):
        super().__init__(table)
        self.table = table

    def eventFilter(self, obj, ev):  # noqa: N802
        if ev.type() == QEvent.Wheel and not obj.hasFocus():
            from PySide6.QtWidgets import QApplication
            QApplication.sendEvent(self.table.viewport(), ev)
            return True
        return False


class InstrumentsDialog(QDialog):
    """Score type and, for a full score, list of parts: instrument, name, part number and key
    (transposition)."""
    COLS = ["Étiquette lue", "Instrument", "Nom", "N°", "Tonalité", "Octave", "Lignes", "Transposition"]
    LINES = [("auto", 0), ("5 lignes", 5), ("2 lignes", 2), ("1 ligne", 1)]

    def __init__(self, parent, kind: str, specs: list[PartSpec], reason: str = "", staves: int = 1,
                 page_loader=None, page_count: int = 0, page_start: int = 0):
        super().__init__(parent)
        self.setWindowTitle("Type de partition et instruments")
        self.instruments = dic.load().get("instruments", [])
        right = QWidget()
        lay = QVBoxLayout(right)
        lay.setContentsMargins(0, 0, 0, 0)
        outer = QHBoxLayout(self)
        if page_loader is not None and page_count:
            # score preview on the left: see the instruments while setting them
            from PySide6.QtWidgets import QSplitter
            from .page_viewer import PageViewer
            sp_ = QSplitter(Qt.Horizontal)
            self.viewer = PageViewer(page_loader, page_count, page_start)
            sp_.addWidget(self.viewer)
            sp_.addWidget(right)
            sp_.setStretchFactor(0, 1)
            sp_.setStretchFactor(1, 1)
            sp_.setSizes([620, 940])
            outer.addWidget(sp_)
            self.resize(1600, 820)
        else:
            outer.addWidget(right)
            self.resize(940, 620)
        info = QLabel("PartiScan a détecté " + ("un <b>conducteur</b>" if kind == "score" else
                                                "une <b>partie séparée</b>")
                      + (f" ({reason})" if reason else "") + ". Vérifiez puis validez.")
        info.setWordWrap(True)
        lay.addWidget(info)
        self.rb_part = QRadioButton("Partie séparée (« part ») : un seul instrument ; les pauses de plusieurs "
                                    "mesures sont reconnues")
        self.rb_score = QRadioButton("Conducteur (« score ») : plusieurs instruments, éventuellement "
                                     "transpositeurs ; pas de pause multiple")
        grp = QButtonGroup(self)
        grp.addButton(self.rb_part)
        grp.addButton(self.rb_score)
        (self.rb_score if kind == "score" else self.rb_part).setChecked(True)
        lay.addWidget(self.rb_part)
        row = QHBoxLayout()
        row.setContentsMargins(24, 0, 0, 0)
        self.staves_label = QLabel("Nombre de portées de l'instrument par système :")
        self.staves_spin = QSpinBox()
        self.staves_spin.setRange(1, 4)
        self.staves_spin.setValue(max(1, min(4, int(staves or 1))))
        self.staves_spin.setToolTip("1 pour la plupart des instruments ; 2 pour piano, harpe, orgue manuel…")
        row.addWidget(self.staves_label)
        row.addWidget(self.staves_spin)
        row.addStretch(1)
        lay.addLayout(row)
        self.staves_note = QLabel("Les portées de chaque page sont regroupées selon ce nombre, même si un signe "
                                  "(crochet de reprise, hampe) en relie deux. Avec 2 portées ou plus, chaque "
                                  "portée devient une partie (main droite, main gauche…).")
        self.staves_note.setWordWrap(True)
        self.staves_note.setStyleSheet("color:palette(placeholder-text); margin-left:24px;")
        lay.addWidget(self.staves_note)
        lay.addWidget(self.rb_score)
        self.note = QLabel("Les armures de chaque portée sont recalculées d'après la tonalité des instruments "
                           "(ex. : concert en Si♭ majeur → clarinette en Si♭ en Do majeur, saxophone alto en "
                           "Sol majeur, cor en Fa en Fa majeur).")
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color:palette(placeholder-text);")
        lay.addWidget(self.note)
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.verticalHeader().setVisible(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.Interactive)
        hh.setStretchLastSection(True)
        for c, w in enumerate((170, 170, 150, 50, 80, 60, 85)):
            self.table.setColumnWidth(c, w)
        lay.addWidget(self.table, 1)
        hb = QHBoxLayout()
        for txt, fn in (("Ajouter", self._add), ("Supprimer", self._remove), ("Monter", lambda: self._move(-1)),
                        ("Descendre", lambda: self._move(1))):
            b = QPushButton(txt)
            b.clicked.connect(fn)
            hb.addWidget(b)
        hb.addStretch(1)
        lay.addLayout(hb)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Valider")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        for sp in specs:
            self._add_row(sp)
        self.rb_part.toggled.connect(self._update_enabled)
        self._update_enabled()
        if kind == "score":
            # full score: only the instrument list remains to be confirmed (a separate part goes straight to
            # the choice of its instrument)
            self.setWindowTitle("Instruments du conducteur")
            info.setText("PartiScan a détecté un <b>conducteur</b>" + (f" ({reason})" if reason else "")
                         + ". Vérifiez la liste des instruments puis validez.")
            for w in (self.rb_part, self.staves_label, self.staves_spin, self.staves_note, self.rb_score):
                w.hide()

    def _update_enabled(self):
        on = self.rb_score.isChecked()
        self.table.setEnabled(on)
        self.note.setEnabled(on)
        for w in (self.staves_label, self.staves_spin, self.staves_note):
            w.setEnabled(not on)

    def staves(self) -> int:
        return self.staves_spin.value() if self.rb_part.isChecked() else 0

    def _add_row(self, sp: PartSpec, row: int | None = None):
        r = self.table.rowCount() if row is None else row
        self.table.insertRow(r)
        it = QTableWidgetItem(", ".join(sp.labels[:2]))
        it.setFlags(it.flags() & ~Qt.ItemIsEditable)
        self.table.setItem(r, 0, it)
        from .instrument_picker import InstrumentCombo
        cb = InstrumentCombo()
        cb.setEditable(False)
        from ..i18n_instruments import ui_key, ui_name
        cb.addItem("(autre)", "")   # data: French name; text: interface language
        for ins in self.instruments:
            cb.addItem(ui_name(ins["name"]), ins["name"])
        idx = cb.findData(sp.instrument) if sp.instrument else 0
        cb.setCurrentIndex(max(0, idx))
        cb.currentIndexChanged.connect(lambda _=0, c=cb: self._instrument_changed(c))
        self.table.setCellWidget(r, 1, cb)
        self.table.setItem(r, 2, QTableWidgetItem(sp.name))
        self.table.setItem(r, 3, QTableWidgetItem(sp.number))
        ton = QComboBox()
        for t in dic.TRANSPOSING_KEYS:
            ton.addItem(ui_key(t), t)
        ton.setCurrentIndex(max(0, ton.findData(sp.instrument_key or "C")))
        ton.currentIndexChanged.connect(lambda _=0, c=ton: self._update_transpo(self._row_of(c, 4)))
        self.table.setCellWidget(r, 4, ton)
        octv = QSpinBox()
        octv.setRange(-3, 3)
        octv.setValue(sp.octave)
        octv.valueChanged.connect(lambda _=0, c=octv: self._update_transpo(self._row_of(c, 5)))
        self.table.setCellWidget(r, 5, octv)
        lines = QComboBox()
        for label, v in self.LINES:
            lines.addItem(label, v)
        lines.setToolTip("Nombre de lignes de la portée (percussions : 1 ou 2 lignes) ; « auto » : "
                         "détecté à la lecture")
        lines.setCurrentIndex(max(0, lines.findData(getattr(sp, "lines", 0) or 0)))
        self.table.setCellWidget(r, 6, lines)
        self._lines_for(lines, cb.currentData() or "")
        if not hasattr(self, "_wheel_guard"):
            self._wheel_guard = _WheelGuard(self.table)
        for w in (cb, ton, octv, lines):
            w.setFocusPolicy(Qt.StrongFocus)
            w.installEventFilter(self._wheel_guard)
        it = QTableWidgetItem("")
        it.setFlags(it.flags() & ~Qt.ItemIsEditable)
        self.table.setItem(r, 7, it)
        self._update_transpo(r)

    def _lines_for(self, combo, instrument: str):
        """Staff type (1, 2 or 5 lines): only for percussion (and an instrument outside the
        dictionary); other instruments have 5 lines."""
        ins = next((i for i in self.instruments if i["name"] == instrument), None)
        perc = ins is None or ins.get("family") == "percussion" or ins.get("clef") == "percussion"
        if not perc:
            combo.setCurrentIndex(max(0, combo.findData(0)))
        combo.setEnabled(perc)
        combo.setToolTip("Nombre de lignes de la portée de percussion (1, 2 ou 5) ; « auto » : détecté "
                         "à la lecture" if perc else "Portée à 5 lignes (réservé aux percussions)")

    def _row_of(self, widget, col) -> int:
        for r in range(self.table.rowCount()):
            if self.table.cellWidget(r, col) is widget:
                return r
        return -1

    def _instrument_changed(self, cb):
        r = self._row_of(cb, 1)
        if r < 0:
            return
        name = cb.currentData() or ""
        ins = next((i for i in self.instruments if i["name"] == name), None)
        if ins is None:
            self._lines_for(self.table.cellWidget(r, 6), name)
            return
        self.table.item(r, 2).setText(dic.display_name(ins["name"]))
        self._lines_for(self.table.cellWidget(r, 6), ins["name"])
        tw = self.table.cellWidget(r, 4)
        tw.setCurrentIndex(max(0, tw.findData(ins.get("key", "C"))))
        self.table.cellWidget(r, 5).setValue(ins.get("octave", 0))
        self._update_transpo(r)

    def _update_transpo(self, r):
        if r < 0 or self.table.item(r, 7) is None:
            return
        c, _ = dic.transposition_of(self.table.cellWidget(r, 4).currentData() or "C",
                                    self.table.cellWidget(r, 5).value())
        self.table.item(r, 7).setText(describe_transposition(c))

    def _add(self):
        r = self.table.currentRow()
        self._add_row(PartSpec(name="Instrument"), None if r < 0 else r + 1)

    def _remove(self):
        rows = sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True)
        for r in rows:
            self.table.removeRow(r)

    def _move(self, d):
        r = self.table.currentRow()
        if r < 0 or not (0 <= r + d < self.table.rowCount()):
            return
        specs = self.specs()
        specs[r], specs[r + d] = specs[r + d], specs[r]
        self.table.setRowCount(0)
        for sp in specs:
            self._add_row(sp)
        self.table.selectRow(r + d)

    def specs(self) -> list[PartSpec]:
        out = []
        for r in range(self.table.rowCount()):
            ins = self.table.cellWidget(r, 1).currentData() or ""
            labels = [x.strip() for x in self.table.item(r, 0).text().split(",") if x.strip()]
            ins_entry = next((i for i in self.instruments if i["name"] == ins), None)
            out.append(PartSpec(name=self.table.item(r, 2).text().strip() or ins,
                                number=self.table.item(r, 3).text().strip(),
                                instrument=ins if ins_entry else "",
                                instrument_key=self.table.cellWidget(r, 4).currentData() or "C",
                                octave=self.table.cellWidget(r, 5).value(),
                                clef=(ins_entry or {}).get("clef", "G"), labels=labels,
                                lines=int(self.table.cellWidget(r, 6).currentData() or 0)))
        return out

    def result_layout(self):
        return ("score" if self.rb_score.isChecked() else "part"), self.specs()


# ---------------------------------------------------------------- dictionnaires
COLUMNS = {
    "dynamics": [("", "Nuance")],
    "dynamic_words": [("term", "Terme"), ("type", "Effet")],
    "tempos": [("term", "Terme"), ("lang", "Langue"), ("type", "Type"),
               ("bpm", "Tempo indicatif (♩/min)")],
    "techniques": [("term", "Terme"), ("lang", "Langue")],
    "texts": [("term", "Texte")],
    "instruments": [("name", "Nom"), ("aliases", "Abréviations et autres langues (séparées par « ; »)"),
                    ("family", "Famille"), ("key", "Tonalité"), ("octave", "Octave"), ("clef", "Clé")],
}
HELP = {
    "dynamics": "Seules ces nuances sont reconnues (signes de nuance des polices musicales ou lettres isolées).",
    "dynamic_words": "Mots de nuance reconnus dans le texte de la partition.",
    "tempos": "Indications de tempo reconnues. Indication de tempo : Allegro, Lent… ; changement graduel : rit., accel. "
              "Le tempo indicatif est exporté pour la lecture MIDI.",
    "techniques": "Techniques de jeu reconnues (pizz., arco, sourdine…).",
    "texts": "Textes libres reconnus (Solo, Tutti…).",
    "instruments": "Instruments proposés pour les conducteurs. La tonalité est celle de l'instrument ; "
                   "l'octave ajoute un décalage (ex. : saxophone ténor : Si♭, -1).",
}


def dictionary_choices(key: str) -> dict:
    """{value of the file: text shown} of a column with a fixed list of values ({}: free text)."""
    if key == "lang":
        got = {"it": "Italien", "fr": "Français", "de": "Allemand", "en": "Anglais", "": ""}
    elif key == "type":
        got = {"relative": "Indication de tempo", "gradual": "Changement graduel"}
    elif key == "effect":
        got = {"crescendo": "Crescendo", "diminuendo": "Diminuendo"}
    elif key == "family":
        got = dic.FAMILY_LABELS
    elif key == "key":
        from ..i18n_instruments import ui_key
        return {k: ui_key(k) for k in dic.TRANSPOSING_KEYS}
    else:
        return {}
    return {k: tr(v) for k, v in got.items()}


class _ChoiceDelegate(QStyledItemDelegate):
    """Cell of a column with a fixed list of values: its texts in a list, the value of the file kept as data."""

    def __init__(self, choices: dict, parent=None):
        super().__init__(parent)
        self.choices = choices

    def createEditor(self, parent, _option, _index):  # noqa: N802
        cb = QComboBox(parent)
        for value, text in self.choices.items():
            cb.addItem(text, value)
        cb.activated.connect(lambda _i: (self.commitData.emit(cb), self.closeEditor.emit(cb)))
        return cb

    def setEditorData(self, cb, index):  # noqa: N802
        cb.setCurrentIndex(max(0, cb.findData(index.data(Qt.UserRole))))

    def setModelData(self, cb, model, index):  # noqa: N802
        model.setData(index, cb.currentText(), Qt.EditRole)
        model.setData(index, cb.currentData(), Qt.UserRole)
        model.setData(index, cb.currentText(), Qt.UserRole + 1)


class DictionariesDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Dictionnaires de reconnaissance")
        self.resize(900, 600)
        self.data = copy.deepcopy(dic.load())
        lay = QVBoxLayout(self)
        intro = QLabel("La reconnaissance des indications se limite aux termes de ces listes. "
                       "Les modifications sont enregistrées dans votre profil.")
        intro.setWordWrap(True)
        intro.setToolTip(dic.user_file())
        lay.addWidget(intro)
        self.tabs = QTabWidget()
        self.tables = {}
        for cat, cols in COLUMNS.items():
            w = QWidget()
            v = QVBoxLayout(w)
            h = QLabel(HELP[cat])
            h.setWordWrap(True)
            h.setStyleSheet("color:palette(placeholder-text);")
            v.addWidget(h)
            t = QTableWidget(0, len(cols))
            t.setHorizontalHeaderLabels([c[1] for c in cols])
            t.horizontalHeader().setStretchLastSection(True)
            t.setSelectionBehavior(QAbstractItemView.SelectRows)
            v.addWidget(t, 1)
            hb = QHBoxLayout()
            b1 = QPushButton("Ajouter")
            b1.clicked.connect(lambda _=False, tt=t: self._add(tt))
            b2 = QPushButton("Supprimer")
            b2.clicked.connect(lambda _=False, tt=t: self._remove(tt))
            hb.addWidget(b1)
            hb.addWidget(b2)
            hb.addStretch(1)
            v.addLayout(hb)
            for c, (key, _) in enumerate(cols):
                choices = self._choices(cat, key)
                if choices:
                    t.setItemDelegateForColumn(c, _ChoiceDelegate(choices, t))
            self.tables[cat] = t
            self.tabs.addTab(w, dic.CATEGORY_LABELS[cat])
            self._fill(cat)
        lay.addWidget(self.tabs, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.RestoreDefaults)
        bb.button(QDialogButtonBox.Ok).setText("Enregistrer")
        bb.button(QDialogButtonBox.RestoreDefaults).setText("Valeurs par défaut")
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        bb.button(QDialogButtonBox.RestoreDefaults).clicked.connect(self._defaults)
        lay.addWidget(bb)

    @staticmethod
    def _choices(cat: str, key: str) -> dict:
        return dictionary_choices("effect" if (cat, key) == ("dynamic_words", "type") else key)

    def _cell(self, cat: str, key: str, val) -> QTableWidgetItem:
        """Cell of a value of the file: the text shown, and the value as data where they differ."""
        text = self._choices(cat, key).get(val, val)
        if (cat, key) == ("instruments", "name"):
            from ..i18n_instruments import ui_name
            text = ui_name(val)
        it = QTableWidgetItem(str(text))
        it.setData(Qt.UserRole, val)
        it.setData(Qt.UserRole + 1, str(text))
        return it

    @staticmethod
    def _value(it) -> str:
        """Value of the file of a cell: the one it was filled with, unless its text was typed since."""
        if it is None:
            return ""
        text, val = it.text().strip(), it.data(Qt.UserRole)
        return str(val) if val is not None and text == (it.data(Qt.UserRole + 1) or "").strip() else text

    def _fill(self, cat):
        t = self.tables[cat]
        cols = COLUMNS[cat]
        rows = self.data.get(cat, [])
        t.setRowCount(0)
        for item in rows:
            r = t.rowCount()
            t.insertRow(r)
            for c, (key, _) in enumerate(cols):
                if not key:
                    val = item
                else:
                    val = item.get(key, "")
                    if isinstance(val, list):
                        val = "; ".join(val)
                t.setItem(r, c, self._cell(cat, key, val))
        t.resizeColumnsToContents()
        t.horizontalHeader().setStretchLastSection(True)

    def _add(self, t):
        r = t.currentRow() + 1 if t.currentRow() >= 0 else t.rowCount()
        t.insertRow(r)
        for c in range(t.columnCount()):
            t.setItem(r, c, QTableWidgetItem(""))
        t.setCurrentCell(r, 0)
        t.editItem(t.item(r, 0))

    def _remove(self, t):
        for r in sorted({i.row() for i in t.selectedIndexes()}, reverse=True):
            t.removeRow(r)

    def _defaults(self):
        if ask(self, "Dictionnaires", "Revenir aux valeurs par défaut (toutes les listes) ?", yes="Rétablir les valeurs par défaut", no="Annuler", danger=True) \
                != QMessageBox.Yes:
            return
        self.data = dic.defaults()
        for cat in COLUMNS:
            self._fill(cat)

    def _collect(self) -> dict:
        out = {"version": 1}
        for cat, cols in COLUMNS.items():
            t = self.tables[cat]
            rows = []
            for r in range(t.rowCount()):
                vals = [self._value(t.item(r, c)) for c in range(len(cols))]
                if not vals[0]:
                    continue
                if not cols[0][0]:
                    rows.append(vals[0])
                    continue
                item = {}
                old = next((x for x in self.data.get(cat, []) if isinstance(x, dict)
                            and x.get(cols[0][0]) == vals[0]), {})
                item.update({k: v for k, v in old.items() if k not in [c[0] for c in cols]})
                for (key, _), v in zip(cols, vals):
                    if key == "aliases":
                        item[key] = [a.strip() for a in v.split(";") if a.strip()]
                    elif key in ("bpm", "octave"):
                        try:
                            item[key] = int(v or 0)
                        except ValueError:
                            item[key] = 0
                    else:
                        item[key] = v
                rows.append(item)
            out[cat] = rows
        return out

    def _save(self):
        try:
            dic.save(self._collect())
        except OSError as ex:
            QMessageBox.warning(self, "Dictionnaires", f"Enregistrement impossible : {ex}")
            return
        self.accept()


GROUP_SYMBOL_NAMES = [("bracket", "Crochet"), ("brace", "Accolade"), ("square", "Crochet droit"),
                      ("line", "Trait"), ("none", "Aucun signe")]


class StaffGroupsDialog(QDialog):
    """Staff groups of a full score: from which instrument to which instrument, sign at the
    start of the system and barlines joined across the group."""

    def __init__(self, parent, parts, groups, staff_index=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QCheckBox, QLineEdit
        self._QCheckBox, self._QLineEdit = QCheckBox, QLineEdit
        self.setWindowTitle("Groupes de portées")
        self.resize(720, 420)
        self.parts = list(parts)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Les portées d'un groupe sont réunies par un crochet ou une accolade, et leurs barres "
                             "de mesure peuvent les traverser.\nL'écart entre deux groupes est un peu plus grand "
                             "que l'écart entre les portées d'un groupe."))
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Premier instrument", "Dernier instrument", "Signe",
                                              "Barres jointes", "Nom du groupe"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        lay.addWidget(self.table)
        idx = {p.id: k for k, p in enumerate(self.parts)}
        sel = None
        for g in groups:
            a, b = idx.get(g.first), idx.get(g.last)
            if a is None or b is None:
                continue
            self._add_row(min(a, b), max(a, b), g.symbol, g.barline, g.name)
            if staff_index is not None and min(a, b) <= staff_index <= max(a, b):
                sel = self.table.rowCount() - 1
        row = QHBoxLayout()
        add = QPushButton("Ajouter un groupe")
        add.clicked.connect(self._add_new)
        rem = QPushButton("Supprimer le groupe")
        rem.clicked.connect(self._remove)
        clear = QPushButton("Tout supprimer")
        clear.clicked.connect(lambda: self.table.setRowCount(0))
        for w in (add, rem, clear):
            row.addWidget(w)
        row.addStretch(1)
        lay.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        if sel is not None:
            self.table.selectRow(sel)
        elif staff_index is not None and 0 <= staff_index < len(self.parts):
            self._add_row(staff_index, min(staff_index + 1, len(self.parts) - 1), "bracket", True, "")
            self.table.selectRow(self.table.rowCount() - 1)

    def _part_combo(self, k):
        c = QComboBox()
        for i, p in enumerate(self.parts):
            c.addItem(f"{i + 1}. {p.full_name() if hasattr(p, 'full_name') else p.name}")
        c.setCurrentIndex(k)
        return c

    def _add_row(self, a, b, symbol, barline, name):
        r = self.table.rowCount()
        self.table.insertRow(r)
        self.table.setCellWidget(r, 0, self._part_combo(a))
        self.table.setCellWidget(r, 1, self._part_combo(b))
        sym = QComboBox()
        for key, label in GROUP_SYMBOL_NAMES:
            sym.addItem(label, key)
        sym.setCurrentIndex(max(0, [k for k, _ in GROUP_SYMBOL_NAMES].index(symbol)
                                if symbol in [k for k, _ in GROUP_SYMBOL_NAMES] else 0))
        self.table.setCellWidget(r, 2, sym)
        cb = self._QCheckBox()
        cb.setChecked(bool(barline))
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(cb, 0, Qt.AlignCenter)
        w._cb = cb
        self.table.setCellWidget(r, 3, w)
        self.table.setCellWidget(r, 4, self._QLineEdit(name or ""))

    def _add_new(self):
        used = set()
        for a, b, *_ in self._rows():
            used.update(range(a, b + 1))
        free = [k for k in range(len(self.parts)) if k not in used]
        a = free[0] if free else 0
        b = a
        while b + 1 < len(self.parts) and b + 1 in free and b - a < 1:
            b += 1
        self._add_row(a, b, "bracket", True, "")
        self.table.selectRow(self.table.rowCount() - 1)

    def _remove(self):
        r = self.table.currentRow()
        if r >= 0:
            self.table.removeRow(r)

    def _rows(self):
        out = []
        for r in range(self.table.rowCount()):
            a = self.table.cellWidget(r, 0).currentIndex()
            b = self.table.cellWidget(r, 1).currentIndex()
            sym = self.table.cellWidget(r, 2).currentData()
            bar = self.table.cellWidget(r, 3)._cb.isChecked()
            name = self.table.cellWidget(r, 4).text().strip()
            out.append((min(a, b), max(a, b), sym, bar, name))
        return out

    def _accept(self):
        rows = self._rows()
        for i, (a, b, *_) in enumerate(rows):
            for j, (x, y, *_) in enumerate(rows):
                if i < j and ((x < a <= y < b) or (a < x <= b < y)):
                    QMessageBox.warning(self, "Groupes de portées",
                                        f"Les groupes {i + 1} et {j + 1} se chevauchent : un groupe peut en contenir "
                                        "un autre, mais pas en recouvrir une partie.")
                    return
        self.accept()

    def groups(self):
        from ..model import StaffGroup
        return [StaffGroup(first=self.parts[a].id, last=self.parts[b].id, symbol=sym, barline=bar, name=name)
                for a, b, sym, bar, name in sorted(self._rows(), key=lambda t: (t[0], -t[1]))]
