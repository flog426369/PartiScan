"""Objects recognised depending on the instrument: settings table (families and
instruments) and confirmation when starting the recognition of a part."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
                               QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from .. import dictionaries as dic
from ..i18n import LANG, tr
from ..i18n_instruments import ui_family, ui_name
from ..instrument_rules import OBJECTS, UNKNOWN, Rules, default_allowed


def _n_modified(n: int) -> str:
    """"3 modifiés" in the interface language."""
    if LANG[0] == "fr":
        return f"{n} modifié{'s' if n > 1 else ''}"
    return tr(f"{n} modifié(s)")

FAMILY_ORDER = ["voices", "woodwinds", "brass", "strings", "keyboards", "percussion"]


TILE_ICONS = {"lyrics": "lyrics", "tremolos": "trem3", "slurs": "slur", "heads": "notehead", "gliss": "gliss",
              "ornaments": "short_trill"}
TILE_SHORT = {"heads": "Têtes spéciales", "slurs": "Liaisons", "ornaments": "Ornements baroques"}
ONE_LINE = ("one_line", "Portée à une ligne")


def _one_line_icon(color):
    from .icons import svg_icon
    return svg_icon('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 24" fill="none" '
                    f'stroke="{color}" stroke-width="1.6" stroke-linecap="round"><path d="M3 12h34"/>'
                    f'<ellipse cx="15" cy="12" rx="3.2" ry="2.4" fill="{color}" transform="rotate(-20 15 12)"/>'
                    '<path d="M18 11V2"/><path d="M27 7l4 4M31 7l-4 4"/></svg>', 64)


class InstrumentRulesDialog(QDialog):
    """Objects recognised per instrument: on the left the families and instruments (search,
    coloured dot on the modified instruments); on the right, the objects as tiles. With a
    family selected, a click on a tile applies to all its instruments."""

    def __init__(self, parent, rules: Rules):
        super().__init__(parent)
        from PySide6.QtCore import QSize
        from PySide6.QtWidgets import QFrame, QGridLayout, QLineEdit, QSplitter, QToolButton, QWidget
        from ..theme import accent, colors
        from .icons import icon
        self.setWindowTitle("Objets reconnus par instrument")
        self.resize(1060, 700)
        self.rules = Rules(dict(rules.overrides))
        c = colors()
        self._c, self._acc = c, accent()
        instruments = dic.load().get("instruments", [])
        self.entries = {ins["name"]: ins for ins in instruments}
        self.entries[UNKNOWN] = None
        self.state = {n: set(self.rules.allowed(e)) for n, e in self.entries.items()}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        split = QSplitter()
        split.setChildrenCollapsible(False)
        lay.addWidget(split, 1)
        # ---------------------------------------------- left: instruments
        left = QFrame()
        left.setObjectName("rleft")
        left.setStyleSheet(f"QFrame#rleft{{background:{c['panel']};border-right:1px solid {c['border']};}}")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(10, 10, 10, 10)
        ll.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Rechercher un instrument…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        ll.addWidget(self.search)
        self.only_mod = QCheckBox("Seulement les instruments modifiés")
        self.only_mod.toggled.connect(lambda _on: self._filter())
        ll.addWidget(self.only_mod)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setColumnCount(1)
        self.tree.setIndentation(14)
        self.tree.setStyleSheet("QTreeWidget{border:0;background:transparent;font-size:13px;}"
                                "QTreeWidget::item{padding:3px 2px;}")
        ll.addWidget(self.tree, 1)
        self.count_lbl = QLabel("")
        self.count_lbl.setStyleSheet(f"color:{c['dim']};font-size:12px;")
        ll.addWidget(self.count_lbl)
        fams = {}
        for ins in instruments:
            fams.setdefault(ins.get("family") or "Autres", []).append(ins)
        order = [f for f in FAMILY_ORDER if f in fams] + sorted(f for f in fams if f not in FAMILY_ORDER)
        self.fam_items = {}
        self.ins_items = {}
        bold = self.tree.font()
        bold.setBold(True)
        for fam in order:
            top = QTreeWidgetItem([ui_family(fam)])
            top.setData(0, Qt.UserRole, ("fam", fam, [i["name"] for i in fams[fam]]))
            top.setFont(0, bold)
            self.tree.addTopLevelItem(top)
            self.fam_items[fam] = top
            for ins in fams[fam]:
                it = QTreeWidgetItem([ui_name(ins["name"])])
                it.setData(0, Qt.UserRole, ("ins", ins["name"], [ins["name"]]))
                top.addChild(it)
                self.ins_items[ins["name"]] = it
        unk = QTreeWidgetItem([tr("Instrument non identifié")])
        unk.setData(0, Qt.UserRole, ("ins", UNKNOWN, [UNKNOWN]))
        unk.setFont(0, bold)
        self.tree.addTopLevelItem(unk)
        self.ins_items[UNKNOWN] = unk
        split.addWidget(left)
        # ---------------------------------------------- right: objects
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(28, 22, 28, 16)
        rl.setSpacing(10)
        hrow = QHBoxLayout()
        self.title = QLabel("")
        self.title.setStyleSheet("font-size:22px;font-weight:700;")
        hrow.addWidget(self.title)
        self.badge = QLabel("Modifié")
        self.badge.setStyleSheet(f"background:{self._acc};color:white;border-radius:9px;padding:2px 10px;"
                                 "font-size:11px;font-weight:700;")
        hrow.addWidget(self.badge)
        hrow.addStretch(1)
        rl.addLayout(hrow)
        self.sub = QLabel("")
        self.sub.setWordWrap(True)
        self.sub.setStyleSheet(f"color:{c['dim']};")
        rl.addWidget(self.sub)
        grid_w = QWidget()
        grid = QGridLayout(grid_w)
        grid.setContentsMargins(0, 8, 0, 8)
        grid.setSpacing(12)
        self.tiles = {}
        for k, (key, label) in enumerate(list(OBJECTS) + [ONE_LINE]):
            b = QToolButton()
            b.setCheckable(True)
            b.setText(TILE_SHORT.get(key, label))
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            ic = _one_line_icon(c["text"]) if key == "one_line" else icon(TILE_ICONS.get(key, "tb_text"), c["text"])
            if ic is not None:
                b.setIcon(ic)
            b.setIconSize(QSize(58, 42))
            b.setFixedSize(168, 116)
            tip = label if key != "one_line" else ("Portée de percussion à une ligne (triangle, caisse claire…) : "
                                                     "proposée d'office pour cet instrument")
            b.setToolTip(tip)
            b.setProperty("tip0", tip)
            b.setStyleSheet(
                f"QToolButton{{border:1px dashed {c['border']};border-radius:12px;background:{c['alt']};"
                f"color:{c['dim']};padding:8px;font-weight:600;}}"
                f"QToolButton:checked{{border:2px solid {self._acc};background:{c['base']};color:{c['text']};}}"
                f"QToolButton:hover{{border-color:{self._acc};}}"
                f"QToolButton[partial=\"true\"]{{border:2px dashed {self._acc};color:{c['text']};}}")
            b.clicked.connect(lambda on, key=key: self._tile_clicked(key, on))
            grid.addWidget(b, k // 4, k % 4, Qt.AlignLeft)
            self.tiles[key] = b
        grid.setColumnStretch(4, 1)
        rl.addWidget(grid_w)
        self.legend = QLabel("Tuile pleine : objet reconnu · pointillés gris : ignoré · pointillés de couleur "
                             "(famille) : reconnu pour une partie des instruments seulement.")
        self.legend.setWordWrap(True)
        self.legend.setStyleSheet(f"color:{c['dim']};font-size:12px;")
        rl.addWidget(self.legend)
        arow = QHBoxLayout()
        self.reset_b = QPushButton("Rétablir les réglages par défaut")
        self.reset_b.clicked.connect(self._reset_current)
        arow.addWidget(self.reset_b)
        self.copy_b = QPushButton("Copier vers la famille")
        self.copy_b.setToolTip("Appliquer ces objets à tous les instruments de la même famille")
        self.copy_b.clicked.connect(self._copy_to_family)
        arow.addWidget(self.copy_b)
        arow.addStretch(1)
        rl.addLayout(arow)
        rl.addStretch(1)
        note = QLabel("Les objets ignorés ne sont pas gardés dans la partition reconnue pour cet instrument (ils "
                      "produiraient surtout des erreurs). L'instrument d'une partie est celui choisi dans le mode "
                      "« 2. Reconnaissance », sinon celui reconnu d'après son nom. Réglages pris en compte aux "
                      "prochaines lectures.")
        note.setWordWrap(True)
        note.setStyleSheet(f"color:{c['dim']};font-size:12px;")
        rl.addWidget(note)
        split.addWidget(right)
        split.setSizes([300, 760])
        bottom = QHBoxLayout()
        bottom.setContentsMargins(12, 8, 12, 10)
        all_b = QPushButton("Tout rétablir par défaut")
        all_b.setToolTip("Tous les instruments reviennent aux réglages par défaut")
        all_b.clicked.connect(self._reset_all)
        bottom.addWidget(all_b)
        bottom.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        bottom.addWidget(bb)
        lay.addLayout(bottom)
        self.tree.currentItemChanged.connect(lambda cur, _p: self._show(cur))
        self._mark_all()
        first = self.fam_items.get(order[0]) if order else unk
        self.tree.setCurrentItem(first)
        first.setExpanded(True)

    # ------------------------------------------------------------ state
    def _names(self):
        it = self.tree.currentItem()
        return it.data(0, Qt.UserRole) if it is not None else None

    def _modified(self, name) -> bool:
        return self.state[name] != default_allowed(self.entries[name])

    def _mark_all(self):
        for name, it in self.ins_items.items():
            mod = self._modified(name)
            label = tr("Instrument non identifié") if name == UNKNOWN else ui_name(name)
            it.setText(0, ("●  " if mod else "") + label)
            it.setForeground(0, self.palette().text() if not mod else __import__("PySide6.QtGui", fromlist=["x"]
                                                                                  ).QColor(self._acc))
            objs = [tr(lbl) for k, lbl in OBJECTS if k in self.state[name]]
            it.setToolTip(0, (", ".join(objs) or tr("aucun objet particulier")) + ((" — " + tr("modifié")) if mod else ""))
        for fam, top in self.fam_items.items():
            n = sum(1 for nm in top.data(0, Qt.UserRole)[2] if self._modified(nm))
            fl = ui_family(fam)
            top.setText(0, f"{fl}  ({_n_modified(n)})" if n else fl)
        n = sum(1 for nm in self.state if self._modified(nm))
        self.count_lbl.setText(f"{n} instrument(s) modifié(s)" if n else "Tous les instruments : réglages par défaut")
        self._filter()

    def _show(self, it):
        d = it.data(0, Qt.UserRole) if it is not None else None
        if not d:
            return
        kind, key, names = d
        if kind == "fam":
            self.title.setText(ui_family(key))
            self.sub.setText(f"Famille de {len(names)} instrument(s) : un clic sur un objet le règle pour tous.")
            mod = any(self._modified(n) for n in names)
        else:
            e = self.entries[key]
            self.title.setText(tr("Instrument non identifié") if key == UNKNOWN else ui_name(key))
            self.sub.setText("Partie dont l'instrument n'a pas été reconnu." if e is None else
                             f"Famille : {ui_family(e.get('family') or 'Autres')}. Cliquez sur un objet pour le reconnaître ou "
                             "l'ignorer.")
            mod = self._modified(key)
        self.badge.setVisible(mod)
        self.reset_b.setEnabled(mod)
        self.copy_b.setVisible(kind == "ins" and key != UNKNOWN)
        for k, b in self.tiles.items():
            n_on = sum(1 for n in names if k in self.state[n])
            partial = 0 < n_on < len(names)
            b.blockSignals(True)
            b.setChecked(n_on == len(names) and n_on > 0)
            b.blockSignals(False)
            if bool(b.property("partial")) != partial:
                b.setProperty("partial", partial)
                b.style().unpolish(b)
                b.style().polish(b)
            b.setToolTip(f"Reconnu pour {n_on} instrument(s) sur {len(names)}" if partial else b.property("tip0"))
        self.legend.setVisible(kind == "fam")

    def _tile_clicked(self, key, on):
        d = self._names()
        if not d:
            return
        for n in d[2]:
            (self.state[n].add if on else self.state[n].discard)(key)
        self._mark_all()
        self._show(self.tree.currentItem())

    def _reset_current(self):
        d = self._names()
        if not d:
            return
        for n in d[2]:
            self.state[n] = set(default_allowed(self.entries[n]))
        self._mark_all()
        self._show(self.tree.currentItem())

    def _copy_to_family(self):
        d = self._names()
        if not d or d[0] != "ins":
            return
        e = self.entries[d[1]]
        fam = (e or {}).get("family") or "Autres"
        top = self.fam_items.get(fam)
        if top is None:
            return
        for n in top.data(0, Qt.UserRole)[2]:
            self.state[n] = set(self.state[d[1]])
        self._mark_all()
        self._show(self.tree.currentItem())

    def _reset_all(self):
        self.state = {n: set(default_allowed(e)) for n, e in self.entries.items()}
        self._mark_all()
        self._show(self.tree.currentItem())

    def _filter(self, _t=None):
        q = self.search.text().strip().lower()
        only = self.only_mod.isChecked()
        for fam, top in self.fam_items.items():
            any_ = False
            for i in range(top.childCount()):
                ch = top.child(i)
                name = ch.data(0, Qt.UserRole)[1]
                ok = (not q or q in name.lower() or q in fam.lower() or q in ui_name(name).lower()
                      or q in ui_family(fam).lower()) and (not only or self._modified(name))
                ch.setHidden(not ok)
                any_ = any_ or ok
            top.setHidden(not any_)
            if (q or only) and any_:
                top.setExpanded(True)
        u = self.ins_items[UNKNOWN]
        u.setHidden(bool(only and not self._modified(UNKNOWN)) or bool(q and q not in "instrument non identifié"
                                                                              and q not in tr("Instrument non identifié").lower()))

    def _fill(self, rules: Rules):
        self.state = {n: set(rules.allowed(e)) for n, e in self.entries.items()}
        self._mark_all()
        self._show(self.tree.currentItem())

    def result_rules(self) -> Rules:
        out = Rules()
        for name, e in self.entries.items():
            out.set_allowed(name, set(self.state[name]), default_allowed(e))
        return out


def ask_objects(parent, part_name: str, rules: Rules, staves: int | None = None):
    """Separate part, when starting the recognition: instrument and objects to recognise.
    Returns (objects, entry, remember, do not ask again, one line, staves per system) or None
    (cancelled). staves: number of staves per system detected (first reading); the window then
    also offers to switch to a full score, and returns "score" if chosen."""
    instruments = dic.load().get("instruments", [])
    entry, _, _ = dic.match_instrument(part_name or "", instruments) if part_name else (None, "", [])
    dlg = QDialog(parent)
    dlg.setWindowTitle("Objets à reconnaître")
    form = QFormLayout(dlg)
    lab = QLabel(f"Partie séparée{' : « ' + part_name + ' »' if part_name else ''}. Choisissez l'instrument "
                 "et les objets à reconnaître (les autres sont ignorés : ils ne produiraient que des erreurs).")
    lab.setWordWrap(True)
    form.addRow(lab)
    from .instrument_picker import InstrumentCombo
    combo = InstrumentCombo()
    combo.addItem("(" + tr("instrument non identifié") + ")", None)
    for ins in instruments:
        combo.addItem(f"{ui_name(ins['name'])}  ({ui_family(ins.get('family', ''))})", ins["name"])
    if entry is not None:
        combo.setCurrentIndex(max(0, combo.findData(entry["name"])))
    form.addRow("Instrument :", combo)
    boxes = {}
    for key, lbl in OBJECTS:
        cb = QCheckBox(lbl)
        boxes[key] = cb
        form.addRow(cb)

    def entry_of():
        name = combo.currentData()
        return next((i for i in instruments if i["name"] == name), None)

    def refresh():
        allowed = rules.allowed(entry_of())
        for key, cb in boxes.items():
            cb.setChecked(key in allowed)
    combo.currentIndexChanged.connect(lambda _i: (refresh(), one_line.setChecked(bool(rules.one_line_default(entry_of())))))
    refresh()
    one_line = QCheckBox("Portée de percussion à une ligne")
    one_line.setToolTip("Une seule ligne par portée (triangle, caisse claire, grosse caisse…) : les portées "
                        "sont cherchées comme des lignes isolées.")
    one_line.setChecked(bool(rules.one_line_default(entry)))
    form.addRow(one_line)
    remember = QCheckBox("Mémoriser ce choix pour cet instrument")
    form.addRow(remember)
    noask = QCheckBox("Ne plus demander (réglages par instrument : Reconnaissance ▸ Objets reconnus par instrument)")
    form.addRow(noask)
    spin = None
    if staves is not None:
        from PySide6.QtWidgets import QSpinBox
        spin = QSpinBox()
        spin.setRange(1, 4)
        spin.setValue(max(1, min(4, int(staves or 1))))
        spin.setToolTip("1 pour la plupart des instruments ; 2 pour piano, harpe, orgue manuel…")
        form.addRow("Portées de l'instrument par système :", spin)
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    bb.button(QDialogButtonBox.Ok).setText("Lancer la reconnaissance")
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    if staves is not None:
        # wrong detection: the score has several instruments
        sb = bb.addButton("Plusieurs instruments (conducteur)…", QDialogButtonBox.ActionRole)
        sb.setToolTip("Ouvre le choix du type de partition et des instruments du conducteur.")
        sb.clicked.connect(lambda: dlg.done(2))
    form.addRow(bb)
    res = dlg.exec()
    if res == 2:
        return "score"
    if res != QDialog.Accepted:
        return None
    allowed = {k for k, cb in boxes.items() if cb.isChecked()}
    return (allowed, entry_of(), remember.isChecked(), noask.isChecked(), one_line.isChecked(),
            spin.value() if spin is not None else None)
