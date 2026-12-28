"""Dialog boxes: clef, key signature, time signature, transposition, information."""
from __future__ import annotations

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLineEdit, QSpinBox,
                               QVBoxLayout)

from ..model import FREE_TIME, Clef, is_free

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
    free = QCheckBox("X : mesures de longueur libre, jusqu'au chiffrage suivant")
    free.setToolTip("Cadence, récitatif… : ces mesures n'ont plus de longueur prévue. Une voix plus courte que les "
                    "autres y reste signalée.")
    free.toggled.connect(lambda on: (b.setEnabled(not on), bt.setEnabled(not on)))
    free.setChecked(is_free(current))
    if is_free(current):
        b.setValue(4)
    form.addRow(free)
    pk = None
    if pickup is not None:
        from PySide6.QtWidgets import QLabel
        pk = QCheckBox("Anacrouse : la première mesure est incomplète (numérotée 0)")
        pk.setChecked(bool(pickup))
        form.addRow(pk)
        if pickup_note:
            lab = QLabel(pickup_note)
            lab.setWordWrap(True)
            lab.setStyleSheet("color:palette(placeholder-text);")
            form.addRow(lab)
    form.addRow(_buttons(dlg))
    if dlg.exec() == QDialog.Accepted:
        t = FREE_TIME if free.isChecked() else (b.value(), bt.currentData())
        return (*t, pk.isChecked()) if pk is not None else t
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
    ("part", "Une partie", "Un seul instrument, sur une ou plusieurs portées (flûte, piano…)."),
    ("score", "Un conducteur ou une partition multi-instruments", "Tous les instruments sur chaque système."),
    ("parts", "Un conducteur reconstitué depuis des parties",
     "Les parties séparées sont réunies, mesure par mesure, en un conducteur."),
    ("score_parts", "Un conducteur amélioré avec des parties",
     "Les parties séparées corrigent la lecture du conducteur, seul corrigé et exporté."),
)
BETA_TYPES = ("parts", "score_parts")


def project_type_label(key: str) -> str:
    """Name of a project type, with "(beta)" for the types still in test (translated)."""
    from ..i18n import tr as _tr_
    label = next((lb for k, lb, _ in PROJECT_TYPES if k == key), "")
    if not label:
        return ""
    return _tr_(label) + (" (beta)" if key in BETA_TYPES else "")


def ask_info(parent, score, project_type: str = "", detected: str = "", note: str = ""):
    """Project information: title, subtitle, composer, lyricist, copyright and project type.
    detected: type suggested by the detection (displayed); note: header text.
    Returns ({field: text}, type) or None."""
    from PySide6.QtWidgets import QButtonGroup, QGroupBox, QLabel, QRadioButton, QVBoxLayout
    dlg = QDialog(parent)
    dlg.setWindowTitle("Informations sur la partition")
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
    for key, _label, tip in PROJECT_TYPES:
        rb = QRadioButton(project_type_label(key) + ("   (détecté)" if key == detected else ""))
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
    if read:
        t = QLabel("Partition lue : le type ne change qu'en relisant tout (mode 2. Reconnaissance ▸ "
                   "Relire toute la partition…, puis Tout recommencer).")
        t.setWordWrap(True)
        t.setStyleSheet("color:gray;")
        bl.addWidget(t)
    outer.addWidget(box)
    outer.addWidget(_buttons(dlg))
    if dlg.exec() == QDialog.Accepted:
        ptype = next((k for k, rb in radios.items() if rb.isChecked()), cur)
        out = {k: v.text().strip() for k, v in fields.items()}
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


def ask_tone(parent, tones: list, current: dict, always_no_key: bool = False, chosen: dict | None = None):
    """Change of key of the instrument at the selected measure: one of the keys of the instrument
    (or another one). tones: [{"key", "octave",
    "no_key"}] (the starting key first). chosen: key of the change being edited. Returns (key, octave, None) or None: being written with or
    without a key signature is set for the whole instrument, in the Instrument window."""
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
    # proposed: the key of the change edited, otherwise the next key after the one in force
    now = next((k for k, t in enumerate(items) if chosen and t["key"] == chosen.get("key")
                and int(t["octave"]) == int(chosen.get("octave", 0))), None)
    box.setCurrentIndex(now if now is not None else (cur + 1) % len(items) if len(items) > 1 else 0)
    form.addRow("Ton :", box)
    other = QPushButton("Autre ton…")
    form.addRow("", other)
    if always_no_key:
        note = QLabel("L'instrument est écrit sans armure dans toute la pièce (fenêtre Instrument).")
        note.setWordWrap(True)
        form.addRow("", note)

    def sync(_=None):
        pass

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
    return t["key"], int(t["octave"]), None   # (with or without a key signature: Instrument window, global)


def ask_part(parent, name: str, chromatic: int, diatonic: int, label: str = "", tones: list | None = None,
             no_key: bool = False, **sound_kw):
    """Instrument of a staff (Instrument window, see instrument_dialog). Returns (name, semitones,
    steps, label, tones, no_key) or None. sound_kw: sound, part, preview, preset_names (Sound card)."""
    from .instrument_dialog import ask_part as _ask
    return _ask(parent, name, chromatic, diatonic, label, tones, no_key, **sound_kw)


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
    num.setValue(int(time[0]) or 4)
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
        info.setStyleSheet("color:palette(placeholder-text);")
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
    ok.setText("Lire" if heading == "Pages à reconnaître" else "Ouvrir")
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

