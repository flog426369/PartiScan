"""Dialog boxes: clef, key signature, time signature, transposition, information."""
from __future__ import annotations

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLineEdit, QSpinBox,
                               QVBoxLayout)

from ..model import Clef

CLEFS = [("Sol", Clef("G", 2)), ("Sol 8vb (ténor)", Clef("G", 2, -1)), ("Fa 4e ligne", Clef("F", 4)),
         ("Fa 3e ligne", Clef("F", 3)), ("Ut 3e ligne (alto)", Clef("C", 3)), ("Ut 4e ligne (ténor)", Clef("C", 4)),
         ("Ut 1re ligne", Clef("C", 1)), ("Sol 8va", Clef("G", 2, 1)), ("Percussion", Clef("percussion", 3))]

KEYS = [(-7, "7 bémols (Do♭ M / La♭ m)"), (-6, "6 bémols (Sol♭ M / Mi♭ m)"), (-5, "5 bémols (Ré♭ M / Si♭ m)"),
        (-4, "4 bémols (La♭ M / Fa m)"), (-3, "3 bémols (Mi♭ M / Do m)"), (-2, "2 bémols (Si♭ M / Sol m)"),
        (-1, "1 bémol (Fa M / Ré m)"), (0, "Aucune altération (Do M / La m)"), (1, "1 dièse (Sol M / Mi m)"),
        (2, "2 dièses (Ré M / Si m)"), (3, "3 dièses (La M / Fa♯ m)"), (4, "4 dièses (Mi M / Do♯ m)"),
        (5, "5 dièses (Si M / Sol♯ m)"), (6, "6 dièses (Fa♯ M / Ré♯ m)"), (7, "7 dièses (Do♯ M / La♯ m)")]

INTERVALS = [  # (label, diatonic steps, semitones)
    ("Seconde mineure", 1, 1), ("Seconde majeure", 1, 2), ("Tierce mineure", 2, 3), ("Tierce majeure", 2, 4),
    ("Quarte juste", 3, 5), ("Quarte augmentée", 3, 6), ("Quinte diminuée", 4, 6), ("Quinte juste", 4, 7),
    ("Sixte mineure", 5, 8), ("Sixte majeure", 5, 9), ("Septième mineure", 6, 10), ("Septième majeure", 6, 11),
    ("Octave", 7, 12),
]


def _tr_ui(text: str) -> str:
    from ..i18n import tr
    return tr(text)


def _buttons(dlg):
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    return bb


def ask_key(parent, current: int = 0):
    dlg = QDialog(parent)
    dlg.setWindowTitle("Armure")
    lay = QVBoxLayout(dlg)
    cb = QComboBox()
    for f, name in KEYS:
        cb.addItem(name, f)
    cb.setCurrentIndex(current + 7)
    allp = QCheckBox("Appliquer à toutes les parties")
    allp.setChecked(True)
    lay.addWidget(cb)
    lay.addWidget(allp)
    lay.addWidget(_buttons(dlg))
    if dlg.exec() == QDialog.Accepted:
        return cb.currentData(), allp.isChecked()
    return None


def ask_time(parent, current=(4, 4), pickup=None, pickup_note: str = ""):
    """Time signature. pickup (first measure only): None = no option; otherwise the initial
    state of the "pickup" box. Returns (beats, unit) or (beats, unit, pickup)."""
    dlg = QDialog(parent)
    dlg.setWindowTitle("Chiffrage")
    form = QFormLayout(dlg)
    b = QSpinBox()
    b.setRange(1, 32)
    b.setValue(current[0])
    bt = QComboBox()
    for v in (1, 2, 4, 8, 16, 32):
        bt.addItem(str(v), v)
    bt.setCurrentText(str(current[1]))
    form.addRow("Nombre de temps :", b)
    form.addRow("Unité :", bt)
    pk = None
    if pickup is not None:
        from PySide6.QtWidgets import QLabel
        pk = QCheckBox("Anacrouse : la première mesure est incomplète (numérotée 0)")
        pk.setChecked(bool(pickup))
        form.addRow(pk)
        if pickup_note:
            lab = QLabel(pickup_note)
            lab.setWordWrap(True)
            lab.setStyleSheet("color:#555;")
            form.addRow(lab)
    form.addRow(_buttons(dlg))
    if dlg.exec() == QDialog.Accepted:
        if pk is not None:
            return b.value(), bt.currentData(), pk.isChecked()
        return b.value(), bt.currentData()
    return None


NOTE_NAMES = ["Do", "Ré", "Mi", "Fa", "Sol", "La", "Si"]       # steps C D E F G A B
ALTERS = [(-2, "♭♭"), (-1, "♭"), (0, "♮"), (1, "♯"), (2, "♯♯")]


def interval_between(a, b) -> tuple[int, int]:
    """(diatonic steps, semitones) from pitch a to pitch b (octave included, signed)."""
    return b.diatonic() - a.diatonic(), b.midi() - a.midi()


def describe_interval(steps: int, semis: int) -> str:
    """"Tierce majeure ascendante", "Octave + quinte juste descendante"… (or the semitones)."""
    if steps == 0 and semis == 0:
        return _tr_ui("Unisson (aucun changement)")
    sign = 1 if (steps > 0 or (steps == 0 and semis > 0)) else -1
    st, se = abs(steps), abs(semis)
    octs, rest = divmod(st, 7)
    se_rest = se - 12 * octs
    name = next((_tr_ui(n) for n, s_, m_ in INTERVALS if s_ == rest and m_ == se_rest and rest), None)
    if rest == 0 and se_rest == 0:
        name = ""
    elif name is None:
        name = _tr_ui(f"{se_rest} demi-ton(s)")
    if octs and name:
        name = name[:1].lower() + name[1:]
    parts = ([_tr_ui(f"{octs} octave(s)")] if octs else []) + ([name] if name else [])
    return " + ".join(parts) + " " + (_tr_ui("ascendante") if sign > 0 else _tr_ui("descendante"))


def ask_transpose(parent, part_names: list[str], selection: bool = False, start_pitch=None):
    """selection: the score has a selection, "Sélection en cours" offered (and chosen by default);
    the returned target is then "sel". start_pitch: pitch of the selected note (start note of the
    "from a note to another" mode). Returns (steps, semitones, target) or None."""
    from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QLabel, QRadioButton, QWidget
    from ..model import STEPS, Pitch
    dlg = QDialog(parent)
    dlg.setWindowTitle("Transposer")
    form = QFormLayout(dlg)
    by_iv = QRadioButton(_tr_ui("Par intervalle"))
    by_notes = QRadioButton(_tr_ui("D'une note de départ à une note d'arrivée"))
    by_iv.setChecked(True)
    grp = QButtonGroup(dlg)
    grp.addButton(by_iv)
    grp.addButton(by_notes)
    form.addRow(by_iv)
    iv = QComboBox()
    for name, _, _ in INTERVALS:
        iv.addItem(_tr_ui(name))
    iv.setCurrentIndex(1)
    direction = QComboBox()
    direction.addItems([_tr_ui("Vers le haut"), _tr_ui("Vers le bas")])
    form.addRow("Intervalle :", iv)
    form.addRow("Sens :", direction)
    form.addRow(by_notes)

    def note_row(p):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        name = QComboBox()
        name.addItems([_tr_ui(n) for n in NOTE_NAMES])
        alt = QComboBox()
        for _, a in ALTERS:
            alt.addItem(a)
        octv = QSpinBox()
        octv.setRange(0, 8)
        octv.setPrefix(_tr_ui("octave "))
        name.setCurrentIndex(STEPS.index(p.step))
        alt.setCurrentIndex([a for a, _ in ALTERS].index(max(-2, min(2, p.alter or 0))))
        octv.setValue(p.octave)
        for x in (name, alt, octv):
            h.addWidget(x)
        h.addStretch(1)
        return w, (lambda: Pitch(STEPS[name.currentIndex()], octv.value(), ALTERS[alt.currentIndex()][0])), \
            (name, alt, octv)
    p0 = start_pitch or Pitch("C", 4)
    row_a, get_a, wa = note_row(p0)
    row_b, get_b, wb = note_row(p0)
    form.addRow(_tr_ui("Note de départ :"), row_a)
    form.addRow(_tr_ui("Note d'arrivée :"), row_b)
    result = QLabel()
    result.setStyleSheet("color:gray;")
    result.setWordWrap(True)
    dlg.setMinimumWidth(420)
    form.addRow("", result)

    def refresh(*_):
        notes = by_notes.isChecked()
        for w_ in (iv, direction):
            w_.setEnabled(not notes)
        for w_ in wa + wb:
            w_.setEnabled(notes)
        result.setText(describe_interval(*interval_between(get_a(), get_b())) if notes else "")
    for w_ in wa + wb:
        (w_.valueChanged if isinstance(w_, QSpinBox) else w_.currentIndexChanged).connect(refresh)
    by_notes.toggled.connect(refresh)
    refresh()
    target = QComboBox()
    if selection:
        target.addItem(_tr_ui("Sélection en cours"), "sel")
    target.addItem(_tr_ui("Toute la partition"), None)
    for i, n in enumerate(part_names):
        target.addItem(n, i)
    form.addRow("Appliquer à :", target)
    form.addRow(_buttons(dlg))
    if dlg.exec() == QDialog.Accepted:
        if by_notes.isChecked():
            steps, semis = interval_between(get_a(), get_b())
            return steps, semis, target.currentData()
        _, steps, semis = INTERVALS[iv.currentIndex()]
        sign = 1 if direction.currentIndex() == 0 else -1
        return steps * sign, semis * sign, target.currentData()
    return None


PROJECT_TYPES = (
    ("part", "Une partie", "Un seul instrument (une ou plusieurs portées : flûte, piano…)."),
    ("parts", "Plusieurs parties à la suite", "Un document qui enchaîne les parties séparées de plusieurs "
                                              "instruments (flûte, puis clarinette, puis trompette…)."),
    ("score", "Conducteur / partition multi-instruments", "Tous les instruments sur chaque système."),
    ("score_parts", "Conducteur + parties", "Le conducteur suivi des parties séparées (même document, ou "
                                            "parties ajoutées par Ouvrir ▸ « Ajouter comme parties séparées ») : "
                                            "les parties sont lues pour corriger le conducteur, qui seul est "
                                            "corrigé et exporté."),
)


def ask_info(parent, score, project_type: str = "", detected: str = "", note: str = ""):
    """Project information: title, subtitle, composer, lyricist, copyright and project type.
    detected: type suggested by the detection (displayed); note: header text.
    Returns ({field: text}, type) or None."""
    from PySide6.QtWidgets import QButtonGroup, QGroupBox, QLabel, QRadioButton, QVBoxLayout
    dlg = QDialog(parent)
    dlg.setWindowTitle("Informations du projet")
    outer = QVBoxLayout(dlg)
    if note:
        n = QLabel(note)
        n.setWordWrap(True)
        n.setStyleSheet("color:gray;")
        outer.addWidget(n)
    form = QFormLayout()
    fields = {}
    for key, label in (("title", "Titre"), ("subtitle", "Sous-titre"), ("composer", "Compositeur"),
                       ("lyricist", "Parolier / arrangeur"), ("copyright", "Copyright")):
        le = QLineEdit(getattr(score, key))
        le.setMinimumWidth(380)
        form.addRow(label + " :", le)
        fields[key] = le
    outer.addLayout(form)
    box = QGroupBox("Type de projet")
    bl = QVBoxLayout(box)
    grp = QButtonGroup(dlg)
    radios = {}
    cur = project_type or detected or "part"
    read = bool(score.parts)
    for key, label, tip in PROJECT_TYPES:
        rb = QRadioButton(label + ("   (détecté)" if key == detected else ""))
        rb.setToolTip(tip)
        rb.setChecked(key == cur)
        rb.setEnabled(not read)
        grp.addButton(rb)
        radios[key] = rb
        bl.addWidget(rb)
        d = QLabel(tip)
        d.setWordWrap(True)
        d.setStyleSheet("color:gray;margin-left:24px;font-size:12px;")
        bl.addWidget(d)
        if key == "parts":
            from PySide6.QtWidgets import QCheckBox
            rebuild = QCheckBox("Reconstituer le conducteur à partir des parties")
            rebuild.setToolTip("Une fois lues, les parties sont réunies en un conducteur affiché en continu "
                               "(défilement horizontal, sans pages) ; un clic sur une note montre la page de sa "
                               "partie. Sans cette option, chaque partie s'affiche seule.")
            rebuild.setChecked(bool(getattr(score, "rebuild_conductor", False)))
            rebuild.setStyleSheet("margin-left:24px;")
            rebuild.setEnabled(cur == "parts")
            rb.toggled.connect(rebuild.setEnabled)
            bl.addWidget(rebuild)
            dlg._rebuild = rebuild
    if read:
        t = QLabel("Partition lue : le type ne change qu'en relisant tout (mode 2. Reconnaissance ▸ Lire ▾ ▸ "
                   "Tout relire depuis le début).")
        t.setWordWrap(True)
        t.setStyleSheet("color:gray;")
        bl.addWidget(t)
    outer.addWidget(box)
    outer.addWidget(_buttons(dlg))
    if dlg.exec() == QDialog.Accepted:
        ptype = next((k for k, rb in radios.items() if rb.isChecked()), cur)
        out = {k: v.text().strip() for k, v in fields.items()}
        if ptype == "parts" and getattr(dlg, "_rebuild", None) is not None:
            out["rebuild_conductor"] = dlg._rebuild.isChecked()
        return out, ptype
    return None


def _tone_text(key: str, octave: int) -> str:
    from ..i18n_instruments import ui_key
    from ..i18n import tr as _tr_
    return ui_key(key) + (f" ({_tr_('octave')} {int(octave):+d})" if octave else "")


def _pick_tone(parent, key: str = "F", octave: int = 0):
    """Key and octave of transposition of an instrument (horn in F, in E…). Returns (key, octave) or
    None."""
    from PySide6.QtWidgets import QComboBox, QSpinBox
    from .. import dictionaries as dic
    from ..i18n_instruments import ui_key
    dlg = QDialog(parent)
    dlg.setWindowTitle("Ton de l'instrument")
    form = QFormLayout(dlg)
    ton = QComboBox()
    for t_ in dic.TRANSPOSING_KEYS:
        ton.addItem(ui_key(t_), t_)
    ton.setCurrentIndex(max(0, ton.findData(key)))
    octv = QSpinBox()
    octv.setRange(-3, 3)
    octv.setValue(int(octave))
    form.addRow("Instrument en :", ton)
    form.addRow("Octave de transposition :", octv)
    form.addRow(_buttons(dlg))
    if dlg.exec() != QDialog.Accepted:
        return None
    return ton.currentData() or "C", octv.value()


def ask_tone(parent, tones: list, current: dict, always_no_key: bool = False):
    """Change of key of the instrument at the selected measure: one of the keys of the instrument
    (or another one), written with or without a key signature. tones: [{"key", "octave",
    "no_key"}] (the starting key first). Returns (key, octave, no_key) or None."""
    from PySide6.QtWidgets import QComboBox, QLabel, QPushButton
    dlg = QDialog(parent)
    dlg.setWindowTitle("Changement de ton d'instrument")
    form = QFormLayout(dlg)
    intro = QLabel("À partir de cette mesure, l'instrument (et ses portées divisi) joue dans le ton choisi : "
                   "l'armure écrite suit (même tonalité réelle), et « in Fa »… s'inscrit au-dessus de la portée.")
    intro.setWordWrap(True)
    form.addRow(intro)
    box = QComboBox()
    items = [dict(t) for t in tones]

    def fill(sel=None):
        box.blockSignals(True)
        box.clear()
        for k, t in enumerate(items):
            txt = _tone_text(t["key"], t["octave"])
            if k == 0:
                from ..i18n import tr as _tr_
                txt += f" — {_tr_('ton de départ')}"
            box.addItem(txt, k)
        box.blockSignals(False)
        if sel is not None:
            box.setCurrentIndex(sel)
    fill()
    cur = next((k for k, t in enumerate(items) if t["key"] == current.get("key")
                and int(t["octave"]) == int(current.get("octave", 0))), 0)
    # proposed: the next key after the one in force
    box.setCurrentIndex((cur + 1) % len(items) if len(items) > 1 else 0)
    form.addRow("Ton :", box)
    other = QPushButton("Autre ton…")
    form.addRow("", other)
    nk = QCheckBox("Écrit sans armure (altérations devant les notes)")
    nk.setToolTip("Cors et trompettes naturels : souvent écrits sans altération à la clé, selon le contexte. "
                  "Le réglage vaut pour ce ton dans toute la pièce.")
    form.addRow("", nk)

    if always_no_key:
        # instrument always written without a key signature (Instrument window)
        nk.setChecked(True)
        nk.setEnabled(False)

    def sync(_=None):
        k = box.currentData()
        if k is not None and 0 <= k < len(items) and not always_no_key:
            nk.setChecked(bool(items[k].get("no_key")))
    box.currentIndexChanged.connect(sync)
    sync()

    def add_other():
        r = _pick_tone(dlg)
        if not r:
            return
        for k, t in enumerate(items):
            if t["key"] == r[0] and int(t["octave"]) == r[1]:
                box.setCurrentIndex(k)
                return
        items.append({"key": r[0], "octave": r[1], "no_key": False})
        fill(len(items) - 1)
        sync()
    other.clicked.connect(add_other)
    form.addRow(_buttons(dlg))
    if dlg.exec() != QDialog.Accepted:
        return None
    t = items[box.currentData() or 0]
    return t["key"], int(t["octave"]), (None if always_no_key else nk.isChecked())


def ask_part(parent, name: str, chromatic: int, diatonic: int, label: str = "", tones: list | None = None,
             no_key: bool = False):
    """Instrument of a staff: displayed name, dictionary instrument (which gives the
    transposition), key and octave, a free label (opera character…), the keys of the instrument in
    the piece (natural horns…) and whether it is always written without a key signature. Returns
    (name, semitones, steps, label, tones, no_key) or None."""
    from PySide6.QtWidgets import QComboBox, QLabel, QSpinBox
    from .. import dictionaries as dic
    from .layout_dialogs import describe_transposition
    dlg = QDialog(parent)
    dlg.setWindowTitle("Instrument")
    form = QFormLayout(dlg)
    le = QLineEdit(name)
    le.setMinimumWidth(300)
    form.addRow("Nom affiché :", le)
    lab = QLineEdit(label or "")
    lab.setPlaceholderText("vide : nom de l'instrument")
    lab.setToolTip("Libellé affiché devant la portée et exporté à la place du nom de l'instrument "
                   "(personnage d'opéra, rôle, soliste…). L'instrument reste celui du nom ci-dessus "
                   "(transposition, tessiture, règles).")
    form.addRow("Libellé personnalisé :", lab)
    instruments = dic.load().get("instruments", [])
    from .instrument_picker import InstrumentCombo
    ins_box = InstrumentCombo()
    ins_box.addItem("(inchangé)", None)
    from ..i18n_instruments import ui_key, ui_name
    for ins in instruments:
        ins_box.addItem(ui_name(ins["name"]), ins)   # data: the dictionary entry
    form.addRow("Instrument :", ins_box)
    ton = QComboBox()
    for t_ in dic.TRANSPOSING_KEYS:
        ton.addItem(ui_key(t_), t_)
    octv = QSpinBox()
    octv.setRange(-3, 3)
    # current key / octave deduced from the transposition
    cur = next(((t, o) for t in dic.TRANSPOSING_KEYS for o in range(-3, 4)
                if dic.transposition_of(t, o) == (chromatic, diatonic)), ("C", 0))
    ton.setCurrentIndex(max(0, ton.findData(cur[0])))
    octv.setValue(cur[1])
    form.addRow("Instrument en :", ton)
    form.addRow("Octave de transposition :", octv)
    info = QLabel()
    info.setStyleSheet("color:#555;")
    form.addRow("", info)
    nk_all = QCheckBox("Toujours écrit sans armure (altérations devant les notes)")
    nk_all.setToolTip("Cors, trompettes et autres cuivres écrits sans altération à la clé : la tonalité reste "
                      "prise en compte, mais toutes les altérations sont écrites devant les notes, sur toute la pièce.")
    nk_all.setChecked(bool(no_key))
    form.addRow("", nk_all)
    # keys of the instrument in the piece (natural horns, trumpets: in E, then in F…)
    from PySide6.QtWidgets import QHBoxLayout, QListWidget, QListWidgetItem, QPushButton, QWidget
    from PySide6.QtCore import Qt as _Qt
    tl = QListWidget()
    tl.setMaximumHeight(110)
    tl.setToolTip("Tons dans lesquels l'instrument joue au cours de la pièce (le premier : ton de départ, "
                  "réglé ci-dessus). Case cochée : ce ton est écrit sans armure. Le changement se place "
                  "sur une mesure avec « Changement de ton d'instrument » (palette des armures).")
    start = (tones or [{}])[0] if tones else {}

    def add_item(key_, octv_, no_key_):
        it = QListWidgetItem(_tone_text(key_, octv_))
        it.setData(_Qt.UserRole, (key_, int(octv_)))
        it.setFlags(it.flags() | _Qt.ItemIsUserCheckable)
        it.setCheckState(_Qt.Checked if no_key_ else _Qt.Unchecked)
        tl.addItem(it)
        return it
    add_item(cur[0], cur[1], bool(start.get("no_key")))
    for t in (tones or [])[1:]:
        add_item(t.get("key", "C"), int(t.get("octave", 0) or 0), bool(t.get("no_key")))
    row = QWidget()
    rl = QHBoxLayout(row)
    rl.setContentsMargins(0, 0, 0, 0)
    b_add = QPushButton("Ajouter un ton…")
    b_del = QPushButton("Retirer")
    rl.addWidget(b_add)
    rl.addWidget(b_del)
    rl.addStretch(1)
    form.addRow("Tons dans la pièce :", tl)
    form.addRow("", row)
    hint = QLabel("Case cochée : ton écrit sans armure.")
    hint.setStyleSheet("color:#555;")
    form.addRow("", hint)

    def on_all(_=None):
        # always without a key signature: the setting of each key no longer matters
        hint.setVisible(not nk_all.isChecked())
        for k in range(tl.count()):
            it = tl.item(k)
            fl = it.flags()
            it.setFlags(fl & ~_Qt.ItemIsUserCheckable if nk_all.isChecked() else fl | _Qt.ItemIsUserCheckable)
    nk_all.toggled.connect(on_all)
    on_all()

    def on_add():
        r = _pick_tone(dlg)
        if not r:
            return
        if any(tl.item(k).data(_Qt.UserRole) == (r[0], r[1]) for k in range(tl.count())):
            return
        add_item(r[0], r[1], False)
        on_all()
    b_add.clicked.connect(on_add)

    def on_del():
        k = tl.currentRow()
        if k > 0:   # the starting key stays (it is chosen above)
            tl.takeItem(k)
    b_del.clicked.connect(on_del)

    def sync_start():
        it = tl.item(0)
        key_, octv_ = ton.currentData() or "C", octv.value()
        it.setData(_Qt.UserRole, (key_, octv_))
        it.setText(_tone_text(key_, octv_))

    def upd():
        c, _ = dic.transposition_of(ton.currentData() or "C", octv.value())
        from ..i18n import tr as _tr_
        # (sentence put together: each piece translated, the whole is not in the catalogue)
        info.setText(f"{_tr_("L'écrit")} {_tr_(describe_transposition(c))} "
                     f"{_tr_('(les notes écrites ne changent pas).')}")

    def on_ins(_):
        ins = ins_box.currentData()
        if ins:
            ton.setCurrentIndex(max(0, ton.findData(ins.get("key", "C"))))
            octv.setValue(int(ins.get("octave", 0)))
            if not le.text().strip() or le.text().strip() == name:
                num = " ".join(str(n) for n in dic.parse_label(name)[2]) if name else ""
                le.setText(f"{dic.display_name(ins['name'])} {num}".strip())
    ins_box.currentIndexChanged.connect(on_ins)
    ton.currentIndexChanged.connect(lambda _: (upd(), sync_start()))
    octv.valueChanged.connect(lambda _: (upd(), sync_start()))
    match = dic.match_instrument(name)[0] if name else None
    if match is not None:
        i = next((k for k in range(ins_box.count()) if (ins_box.itemData(k) or {}).get("name") == match["name"]), -1)
        if i >= 0:
            ins_box.blockSignals(True)
            ins_box.setCurrentIndex(i)
            ins_box.blockSignals(False)
    upd()
    form.addRow(_buttons(dlg))
    if dlg.exec() != QDialog.Accepted:
        return None
    c, d = dic.transposition_of(ton.currentData() or "C", octv.value())
    sync_start()
    out_tones = []
    for k in range(tl.count()):
        key_, octv_ = tl.item(k).data(_Qt.UserRole)
        out_tones.append({"key": key_, "octave": int(octv_), "no_key": tl.item(k).checkState() == _Qt.Checked})
    if len(out_tones) == 1 and not out_tones[0]["no_key"]:
        out_tones = []   # a single key, with a key signature: nothing to keep
    return le.text().strip() or name, c, d, lab.text().strip(), out_tones, nk_all.isChecked()


def ask_start(parent, time, pickup, time_missing: bool, first_q: str = "", expected_q: str = ""):
    """Start of the score: initial time signature (to be confirmed when it was not read) and
    pickup (anacrusis). Returns (beats, unit, pickup) or None."""
    from PySide6.QtWidgets import QLabel
    dlg = QDialog(parent)
    dlg.setWindowTitle("Début de la partition")
    form = QFormLayout(dlg)
    if time_missing:
        lab = QLabel("<b>Le chiffrage de la première mesure n'a pas été reconnu.</b> Indiquez-le :")
        lab.setWordWrap(True)
        form.addRow(lab)
    num = QSpinBox()
    num.setRange(1, 32)
    num.setValue(int(time[0]))
    den = QComboBox()
    for v in ("1", "2", "4", "8", "16", "32"):
        den.addItem(v)
    den.setCurrentText(str(time[1]))
    form.addRow("Temps par mesure :", num)
    form.addRow("Unité :", den)
    pk = QCheckBox("La première mesure est une anacrouse (mesure incomplète numérotée 0)")
    pk.setChecked(bool(pickup))
    form.addRow(pk)
    if first_q:
        info = QLabel(f"Durée lue dans la première mesure : {first_q} (une mesure complète : {expected_q}).")
        info.setStyleSheet("color:#555;")
        info.setWordWrap(True)
        form.addRow(info)
    form.addRow(_buttons(dlg))
    if dlg.exec() != QDialog.Accepted:
        return None
    return num.value(), int(den.currentText()), pk.isChecked()


def ask_page_range(parent, n: int, label: str = "", heading: str = "Pages à reconnaître"):
    """Pages to recognise (or open) in a multi-page document.
    Returns (first, last) starting from 1, or None (cancelled)."""
    from PySide6.QtWidgets import (QButtonGroup, QDialogButtonBox, QHBoxLayout, QLabel, QRadioButton,
                                   QVBoxLayout, QWidget)
    dlg = QDialog(parent)
    dlg.setWindowTitle(heading)
    dlg.setMinimumWidth(380)
    lay = QVBoxLayout(dlg)
    lay.setContentsMargins(20, 18, 20, 14)
    lay.setSpacing(10)
    title = QLabel(heading)
    title.setStyleSheet("font-size:15px;font-weight:600;")
    lay.addWidget(title)
    if label:
        lab = QLabel(label)
        lab.setWordWrap(True)
        lab.setObjectName("hint")
        lay.addWidget(lab)
    allb = QRadioButton(f"Document complet (pages 1 à {n})" if heading != "Pages à reconnaître"
                        else f"Toutes les pages (1 à {n})")
    rng = QRadioButton("Pages")
    grp = QButtonGroup(dlg)
    grp.addButton(allb)
    grp.addButton(rng)
    allb.setChecked(True)
    a, b = QSpinBox(), QSpinBox()
    for sp in (a, b):
        sp.setRange(1, n)
        sp.setMinimumWidth(70)
        # typing a value ticks "Pages"; the two bounds stay independent (the order is restored on validation)
        sp.valueChanged.connect(lambda _v: rng.setChecked(True))
    a.setValue(1)
    b.setValue(n)
    allb.setChecked(True)
    row = QWidget()
    h = QHBoxLayout(row)
    h.setContentsMargins(0, 0, 0, 0)
    h.addWidget(rng)
    h.addWidget(QLabel("de"))
    h.addWidget(a)
    h.addWidget(QLabel("à"))
    h.addWidget(b)
    h.addStretch(1)
    lay.addWidget(allb)
    lay.addWidget(row)
    lay.addSpacing(4)
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    ok = bb.button(QDialogButtonBox.Ok)
    ok.setText("Lancer la reconnaissance" if heading == "Pages à reconnaître" else "Ouvrir")
    ok.setObjectName("primary")
    ok.setDefault(True)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    lay.addWidget(bb)
    if dlg.exec() != QDialog.Accepted:
        return None
    if allb.isChecked():
        return 1, n
    lo, hi = sorted((a.value(), b.value()))
    return lo, hi


def _tr_stage(part: str) -> str:
    """"portée 5/24" → "staff 5/24"; the other stages: catalogue."""
    from ..i18n import tr
    if part.startswith("portée"):
        return tr("portée") + part[len("portée"):]
    return tr(part)


class ScanAnimation:
    """Builds (on call) the small animation of the recognition window: a stylised staff
    ("flat" style) swept by a reading line; the notes appear as it passes, in the accent
    colour, then the cycle starts again."""

    @staticmethod
    def make(parent=None):
        import math
        from PySide6.QtCore import QRectF, Qt, QTimer
        from PySide6.QtGui import QColor, QPainter, QPen
        from PySide6.QtWidgets import QWidget

        class _W(QWidget):
            NOTES = [(0.10, 2), (0.19, 4), (0.28, 3), (0.37, 6), (0.46, 5), (0.55, 7),
                     (0.64, 4), (0.73, 2), (0.82, 3), (0.91, 5)]  # (abscisse, position)

            def __init__(self, parent=None):
                super().__init__(parent)
                self.setMinimumHeight(96)
                self.t = 0.0
                self.timer = QTimer(self)
                self.timer.timeout.connect(self._tick)
                self.timer.start(33)

            def _tick(self):
                self.t = (self.t + 0.006) % 1.25  # sweep, then short pause
                self.update()

            def paintEvent(self, _ev):  # noqa: N802
                p = QPainter(self)
                p.setRenderHint(QPainter.Antialiasing)
                pal = self.palette()
                txt = pal.color(pal.ColorRole.WindowText)
                acc = pal.color(pal.ColorRole.Highlight)
                w, h = self.width(), self.height()
                card = QRectF(1, 1, w - 2, h - 2)
                bg = QColor(acc)
                bg.setAlpha(18)
                p.setPen(Qt.NoPen)
                p.setBrush(bg)
                p.drawRoundedRect(card, 12, 12)
                sp = min(10.0, (h - 36) / 4)
                y0 = (h - 4 * sp) / 2
                x0, x1 = 28.0, w - 28.0
                line = QColor(txt)
                line.setAlpha(70)
                p.setPen(QPen(line, 1.4, Qt.SolidLine, Qt.RoundCap))
                for k in range(5):
                    y = y0 + k * sp
                    p.drawLine(int(x0), int(y), int(x1), int(y))
                scan = x0 + (x1 - x0) * min(1.0, self.t)
                for fx, pos in self.NOTES:
                    x = x0 + (x1 - x0) * fx
                    y = y0 + 4 * sp - pos * sp / 2
                    seen = x <= scan
                    c = QColor(acc if seen else txt)
                    c.setAlpha(255 if seen else 45)
                    p.setPen(Qt.NoPen)
                    p.setBrush(c)
                    if seen and scan - x < 40:  # small bounce when appearing
                        k = 1.0 + 0.35 * math.sin(math.pi * (scan - x) / 40)
                    else:
                        k = 1.0
                    rw, rh = sp * 0.68 * k, sp * 0.5 * k
                    p.save()
                    p.translate(x, y)
                    p.rotate(-20)
                    p.drawEllipse(QRectF(-rw, -rh, 2 * rw, 2 * rh))
                    p.restore()
                    p.setPen(QPen(c, 1.6, Qt.SolidLine, Qt.RoundCap))
                    p.drawLine(int(x + rw * 0.9), int(y), int(x + rw * 0.9), int(y - 3.2 * sp))
                if self.t <= 1.0:
                    glow = QColor(acc)
                    for k, a in ((10, 25), (5, 50), (1.5, 230)):
                        glow.setAlpha(a)
                        p.setPen(Qt.NoPen)
                        p.setBrush(glow)
                        p.drawRoundedRect(QRectF(scan - k, y0 - 12, 2 * k, 4 * sp + 24), k, k)
                p.end()

        return _W(parent)


class ReadProgressDialog(QDialog):
    """Recognition progress: an overall gauge and one gauge per page being read (several pages
    at once with parallel reading)."""
    from PySide6.QtCore import Signal as _Signal
    canceled = _Signal()

    def __init__(self, parent, n_pages: int):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QLabel, QProgressBar, QPushButton, QVBoxLayout
        super().__init__(parent)
        self.setWindowTitle("Reconnaissance des pages")
        self.setWindowModality(Qt.WindowModal)
        self.setMinimumWidth(560)
        # application theme colours (light or dark): palette roles
        pal = self.palette()
        txt = pal.color(pal.ColorRole.WindowText)
        dim = f"rgba({txt.red()},{txt.green()},{txt.blue()},150)"
        track = f"rgba({txt.red()},{txt.green()},{txt.blue()},28)"
        self.setStyleSheet(
            "QLabel{font-size:13px;}"
            "QLabel#title{font-size:16px;font-weight:600;}"
            f"QLabel#sub{{color:{dim};font-size:12px;}}"
            f"QLabel#pct{{color:{dim};font-size:12px;}}"
            f"QLabel#pageLabel{{color:{dim};font-size:11px;padding-top:2px;}}"
            f"QProgressBar{{border:0;border-radius:3px;background:{track};max-height:6px;min-height:6px;}}"
            "QProgressBar::chunk{border-radius:3px;background:palette(highlight);}"
            "QProgressBar#total{max-height:10px;min-height:10px;border-radius:5px;}"
            "QProgressBar#total::chunk{border-radius:5px;background:palette(highlight);}"
            "QPushButton{padding:6px 18px;border-radius:6px;}")
        self.n = max(1, n_pages)
        self.done_pages = 0
        self._finished = False
        self.fracs: dict = {}
        self.rows: dict = {}
        from PySide6.QtWidgets import QHBoxLayout
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 22)
        lay.setSpacing(12)
        title = QLabel("Reconnaissance en cours")
        title.setObjectName("title")
        lay.addWidget(title)
        self.anim = ScanAnimation.make(self)
        lay.addWidget(self.anim)
        lay.addSpacing(4)
        self.label = QLabel("Reconnaissance…")
        self.label.setObjectName("sub")
        self.label.setWordWrap(True)
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(self.label, 1)
        self.pct = QLabel("0 %")
        self.pct.setObjectName("pct")
        row.addWidget(self.pct, 0, Qt.AlignRight)
        lay.addLayout(row)
        self.total = QProgressBar()
        self.total.setObjectName("total")
        self.total.setTextVisible(False)
        self.total.setRange(0, 100 * self.n)
        lay.addWidget(self.total)
        lay.addSpacing(10)
        self.pages_box = QVBoxLayout()
        self.pages_box.setSpacing(6)
        lay.addLayout(self.pages_box)
        lay.addSpacing(10)
        self.cancel_btn = QPushButton("Annuler")
        self.cancel_btn.clicked.connect(self._cancel)
        lay.addWidget(self.cancel_btn, 0, Qt.AlignRight)
        self._QLabel, self._QProgressBar = QLabel, QProgressBar

    def _cancel(self):
        self.cancel_btn.setEnabled(False)
        self.label.setText("Annulation…")
        self.canceled.emit()

    def reject(self):  # Escape or closing the window (QDialog.close also goes through here)
        if self._finished:
            super().reject()
        else:
            self._cancel()

    def finish(self):
        """Closing at the end of the reading (without asking for cancellation)."""
        self._finished = True
        try:
            self.anim.timer.stop()
        except Exception:  # noqa: BLE001
            pass
        self.close()

    # QProgressDialog interface used by the main window
    def setMaximum(self, b):
        if b and b != self.n:
            self.n = b
            self.total.setRange(0, 100 * b)

    def setValue(self, a):
        self.done_pages = a
        self._update_total()

    def setLabelText(self, msg):
        self.label.setText(msg)

    def set_page(self, idx: int, frac: float, stage: str = ""):
        self.fracs[idx] = frac
        if frac >= 1.0:
            row = self.rows.pop(idx, None)
            if row is not None:
                for w in row:
                    self.pages_box.removeWidget(w)
                    w.deleteLater()
        else:
            row = self.rows.get(idx)
            if row is None:
                lab, bar = self._QLabel(), self._QProgressBar()
                lab.setObjectName("pageLabel")
                bar.setRange(0, 100)
                bar.setTextVisible(False)
                self.pages_box.addWidget(lab)
                self.pages_box.addWidget(bar)
                row = self.rows[idx] = (lab, bar)
            from ..i18n import tr
            st = ", ".join(_tr_stage(part.strip()) for part in stage.split(",")) if stage else ""
            row[0].setText(f"{tr('Page')} {idx + 1}" + (f"  ·  {st}" if st else "") + f"  —  {int(100 * frac)} %")
            row[1].setValue(int(100 * frac))
        self._update_total()

    def _update_total(self):
        v = max(100 * self.done_pages, int(100 * sum(self.fracs.values())))
        self.total.setValue(min(v, 100 * self.n))
        if hasattr(self, "pct"):
            self.pct.setText(f"{min(100, int(v / max(1, self.n)))} %")
