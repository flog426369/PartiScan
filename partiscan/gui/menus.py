"""Menu construction: one function per submenu, shared by the menu bar and the context menu
(right-click), so that both always offer the same thing.

Each function receives the main window ``w`` and the menu to fill. With ``e`` (clicked
element), the menu is a context menu: the entries reflect the state of the element
(checked boxes) and their shortcuts are displayed without being registered. Without
``e``, it is the menu bar: the displayed shortcuts follow the chosen shortcut model.
"""
from __future__ import annotations

from ..model import TYPE_LABELS_FR

DURATIONS = ("whole", "half", "quarter", "eighth", "16th", "32nd")


def entry(w, menu, key, text, slot, ctx=False, checked=None, enabled=True):
    """Menu entry; key: shortcut model action (shortcut displayed)."""
    if key and not ctx:
        a = w._kact(menu, key, text, slot)
    elif key:
        a = w._lact(menu, key, text, slot)
    else:
        a = w._act(menu, text, slot)
    if checked is not None:
        a.setCheckable(True)
        a.setChecked(bool(checked))
    a.setEnabled(enabled)
    return a


def header(menu, text):
    """Section title, readable whatever the Windows style (addSection does not show its text
    with the native style)."""
    if menu.actions():
        menu.addSeparator()
    a = menu.addAction(text)
    a.setEnabled(False)
    f = a.font()
    f.setBold(True)
    a.setFont(f)
    a.setData("header")
    return a


def sym(a, kind, value=None):
    """Music symbol (same drawings as the palettes of the right-hand bar) on a menu entry."""
    try:
        from .icons import icon, palette_icon
        from ..theme import colors
        from PySide6.QtWidgets import QMenu
        col = colors()["text"]
        ico = icon(kind, col) if value is None else palette_icon(kind, value, col)
        if ico is not None:
            a.setIcon(ico)
        # the menu that receives the entry (style sheet set only once: costly)
        for mw in a.associatedObjects() if hasattr(a, "associatedObjects") else []:
            if isinstance(mw, QMenu) and not mw.property("sym_css"):
                mw.setProperty("sym_css", True)
                mw.setStyleSheet("QMenu{icon-size:26px;}")
    except Exception:  # noqa: BLE001
        pass
    return a


# ------------------------------------------------------------------ notes
def fill_pitch(w, m, e=None):
    ed = w.editor
    for text, fn, arg in (("Monter d'un degré\tAlt+↑", ed.move_pitch, 1),
                          ("Descendre d'un degré\tAlt+↓", ed.move_pitch, -1),
                          ("Monter d'un demi-ton\tAlt+Maj+↑", ed.move_chromatic, 1),
                          ("Descendre d'un demi-ton\tAlt+Maj+↓", ed.move_chromatic, -1)):
        w._act(m, text, lambda _=False, f=fn, a=arg: w.run(f, a))
    # octave: shortcut of the chosen model (Ctrl+↑ ↓ MuseScore and Sibelius, Ctrl+Alt+↑ ↓ Dorico)
    entry(w, m, "octave_up", "Monter d'une octave", lambda: w._key_action("octave_up"))
    entry(w, m, "octave_down", "Descendre d'une octave", lambda: w._key_action("octave_down"))


def fill_accidentals(w, m, e=None):
    ctx = e is not None
    for key, text, acc in (("sharp", "Dièse", "sharp"), ("flat", "Bémol", "flat"), ("natural", "Bécarre", "natural"),
                           ("dsharp", "Double dièse", "double-sharp"), ("dflat", "Double bémol", "flat-flat"),
                           (None, "Aucune", None)):
        entry(w, m, key, text, lambda _=False, a=acc: w.run(w.editor.set_accidental, a), ctx)


def fill_durations(w, m, e=None):
    ctx = e is not None
    ed = w.editor
    for t in DURATIONS:
        if ctx:
            entry(w, m, "dur_" + t, TYPE_LABELS_FR[t], lambda _=False, t=t: w.run(ed.set_duration, t), True,
                  checked=e.duration_type == t)
        else:
            entry(w, m, "dur_" + t, TYPE_LABELS_FR[t], lambda _=False, t=t: w._key_action("dur_" + t))
    m.addSeparator()
    if ctx:
        entry(w, m, "dot", "Point d'augmentation", lambda: w.run(ed.toggle_dot, 1), True, checked=e.dots >= 1)
        entry(w, m, "tup3", "Triolet", lambda: w.run(ed.toggle_tuplet, 3, 2), True)
    else:
        entry(w, m, "dot", "Point d'augmentation", lambda: w._key_action("dot"))
        entry(w, m, "tup3", "Triolet", lambda: w.apply_tuplet(3))
    entry(w, m, "tuplet", "N-olet…", w._tuplet_menu, ctx)


def fill_intervals(w, m, e=None):
    from ..keymap import INTERVAL_NAMES
    ctx = e is not None
    for n in range(2, 9):
        entry(w, m, f"int_up{n}", f"+{n}  {INTERVAL_NAMES[n]} au-dessus",
              lambda _=False, a=f"int_up{n}": w._interval_action(a), ctx)
    m.addSeparator()
    for n in range(2, 9):
        entry(w, m, f"int_dn{n}", f"−{n}  {INTERVAL_NAMES[n]} au-dessous",
              lambda _=False, a=f"int_dn{n}": w._interval_action(a), ctx)
    m.addSeparator()
    entry(w, m, "int_custom", "Intervalle personnalisé…", w.custom_interval, ctx)


def fill_voices(w, m, e=None):
    ctx = e is not None
    for v in (1, 2, 3, 4):
        entry(w, m, f"voice{v}", f"Voix {v}", lambda _=False, v=v: w.run(w.editor.set_voice, v), ctx,
              checked=(e.voice == v) if ctx else None)
    m.addSeparator()
    entry(w, m, "input_voice2", "Saisie dans la voix 2 (mode saisie)", w.toggle_input_voice, ctx)
    entry(w, m, "swap_voices", "Inverser les voix 1 et 2", w.swap_voices, ctx)
    entry(w, m, "align_voices", "Aligner deux notes de voix différentes", w.align_voices, ctx)
    entry(w, m, "flip", "Inverser (hampe, position d'une indication)", lambda: w._edit_op(w.editor.flip), ctx)


def fill_neighbour(w, m, ctx=False):
    """Selection duplicated or moved to the instrument next to it."""
    entry(w, m, "dup_next", "Dupliquer sur l'instrument suivant", lambda: w.to_neighbour(1), ctx)
    entry(w, m, "dup_prev", "Dupliquer sur l'instrument précédent", lambda: w.to_neighbour(-1), ctx)
    entry(w, m, "move_next", "Déplacer sur l'instrument suivant", lambda: w.to_neighbour(1, True), ctx)
    entry(w, m, "move_prev", "Déplacer sur l'instrument précédent", lambda: w.to_neighbour(-1, True), ctx)


def fill_move(w, m, ctx=False):
    entry(w, m, "note_left", "Déplacer la note vers la gauche", lambda: w.move_note(-1), ctx)
    entry(w, m, "note_right", "Déplacer la note vers la droite", lambda: w.move_note(1), ctx)
    entry(w, m, "rebeam", "Recalculer les ligatures", w.rebeam, ctx)


def fill_grace(w, m, e=None):
    ed = w.editor
    if e is None:
        entry(w, m, "grace", "Petite note barrée (saisie ou conversion)", lambda: w._key_action("grace"))
        entry(w, m, "grace_appo", "Appoggiature (saisie ou conversion)", lambda: w._key_action("grace_appo"))
        entry(w, m, None, "Note normale", lambda: w.run(ed.set_grace, ""))
        return
    for key, kind, text in (("grace", "slash", "Petite note barrée"), ("grace_appo", "appo", "Appoggiature"),
                            (None, "", "Note normale")):
        on = (e.grace and e.grace_slash == (kind == "slash")) if kind else not e.grace
        entry(w, m, key, text, lambda _=False, k=kind: w.run(ed.set_grace, k), True, checked=on)


def fill_noteheads(w, m, e=None):
    from .main_window import NOTEHEAD_MENU
    for shape, text in NOTEHEAD_MENU:
        entry(w, m, None, text, lambda _=False, sh=shape: w.run(w.editor.set_notehead, sh),
              checked=((e.notehead or "") == shape) if e is not None else None)


def fill_notes_menu(w, m, e=None):
    """Contents of the Notes menu (and of the "note" part of the context menu)."""
    ctx = e is not None
    note = not (ctx and e.is_rest)
    if not ctx:
        fill_pitch(w, m.addMenu("Hauteur"))
    if note:
        fill_accidentals(w, m.addMenu("Altération"), e)
    fill_durations(w, m.addMenu("Durée"), e)
    entry(w, m, "rest", "Note ou silence",
          (lambda: w.run(w.editor.toggle_rest)) if ctx else (lambda: w._key_action("rest")), ctx)
    if note:
        fill_intervals(w, m.addMenu("Ajouter un intervalle"), e)
    fill_voices(w, m.addMenu("Voix et hampes"), e)
    if not ctx:   # (right-click: in its Edit submenu)
        fill_neighbour(w, m.addMenu("Vers un autre instrument"))
        m.addSeparator()
        fill_move(w, m)
    if note:
        m.addSeparator()
        fill_grace(w, m.addMenu("Note ornementale"), e)
        fill_noteheads(w, m.addMenu("Forme de tête"), e)
        entry(w, m, None, "Petites notes de réplique", lambda: w.run(w.editor.toggle_cue),
              checked=e.cue if ctx else None)


# ------------------------------------------------------------------ indications
def fill_articulations(w, m, e=None):
    ctx = e is not None
    for key, name, text in (("staccato", "staccato", "Staccato"), ("accent", "accent", "Accent"),
                            ("tenuto", "tenuto", "Tenuto"), ("marcato", "marcato", "Marcato"),
                            ("staccatissimo", "staccatissimo", "Staccatissimo"),
                            (None, "fermata", "Point d'orgue")):
        sym(entry(w, m, key, text, lambda _=False, nm=name: w.run(w.editor.toggle_articulation, nm), ctx,
                  checked=getattr(e, name, False) if ctx else None), name)


def fill_ornaments(w, m, e=None):
    for name, text in (("trill", "Trille (tr)"), ("short_trill", "Trille courte (pralltriller)")):
        sym(entry(w, m, None, text, lambda _=False, nm=name: w.run(w.editor.toggle_articulation, nm),
                  checked=getattr(e, name, False) if e is not None else None), name)


def fill_tremolo(w, m, e=None):
    ctx = e is not None
    m.setToolTipsVisible(True)
    header(m, "Sur la note")
    for k, text in ((1, "1 barre (croches)"), (2, "2 barres (doubles croches)"), (3, "3 barres (triples croches)")):
        sym(entry(w, m, None, text, lambda _=False, k=k: w.run(w.editor.set_tremolo, k),
                  checked=(int(e.tremolo or 0) == k and not e.tremolo_pair) if ctx else None), f"trem{k}")
    header(m, "Entre deux notes")
    for k in (1, 2, 3):
        a = entry(w, m, None, f"{k} barre{'s' if k > 1 else ''}", lambda _=False, k=k: w._tremolo_pair(k),
                  checked=(bool(e.tremolo_pair) and int(e.tremolo or 0) == k) if ctx else None)
        a.setToolTip("Saisir deux notes de même valeur (deux noires pour un trémolo d'une blanche), "
                     "sélectionner la première, puis choisir le nombre de barres.")
    m.addSeparator()
    entry(w, m, None, "Retirer le trémolo", w.remove_tremolo)


def fill_slurs(w, m, e=None):
    ctx = e is not None
    entry(w, m, "tie", "Prolongation (notes identiques)", lambda: w.run(w.editor.toggle_tie), ctx)
    entry(w, m, "slur", "Phrasé (vers la note suivante / sur la sélection)", w.slur, ctx)
    entry(w, m, "gliss", "Glissando vers la note suivante", lambda: w.run(w.editor.toggle_gliss), ctx,
          checked=bool(e.gliss_start) if ctx else None)


def fill_dynamics(w, m, e=None):
    """Dictionary dynamics and hairpins (filled on opening: follows the dictionary)."""
    from .. import dictionaries as dic
    m.clear()
    for v in dic.load().get("dynamics", []):
        sym(w._act(m, v, lambda _=False, v=v: w.run(w.editor.set_dynamic, v)), "dyn", v)
    m.addSeparator()
    sym(entry(w, m, "cresc", "Soufflet crescendo (début / fin)", lambda: w.wedge("crescendo"), True), "cresc")
    sym(entry(w, m, "dim", "Soufflet diminuendo (début / fin)", lambda: w.wedge("diminuendo"), True), "dim")
    m.addSeparator()
    w._act(m, "Retirer les nuances et soufflets", lambda: w.run(w.editor.set_dynamic, None))


def fill_words(w, m, e=None):
    """Texts (one window with a search field instead of lists of terms) and lyrics."""
    entry(w, m, None, "Texte…", w.add_text_window)
    if e is None or not e.is_rest:
        entry(w, m, "lyrics", "Paroles…", w.edit_lyrics, e is not None)


def lazy(m, fill, w, e=None):
    """Submenu filled each time it opens (modifiable dictionaries)."""
    m.setProperty("lazy", True)  # entries recreated each time it opens
    m.aboutToShow.connect(lambda: fill(w, m, e))
    if e is None:
        fill(w, m, e)  # menu bar: filled in advance (shortcuts displayed)
    else:
        m.addAction("…").setEnabled(False)  # context menu: filled on opening only
    return m


def fill_indications(w, m, e=None):
    """Markings placed on notes (Notation menu and context menu)."""
    note = e is None or not e.is_rest
    fill_words(w, m, e)
    m.addSeparator()
    fill_articulations(w, m.addMenu("Articulations"), e)
    if note:
        fill_ornaments(w, m.addMenu("Ornements"), e)
        fill_tremolo(w, m.addMenu("Trémolo"), e)
        fill_slurs(w, m.addMenu("Liaisons"), e)
    lazy(m.addMenu("Nuances et soufflets"), fill_dynamics, w, e)


# ------------------------------------------------------------------ measures
BARLINE_STYLES = (("Simple", "regular"), ("Double", "light-light"), ("Finale", "light-heavy"),
                  ("Reprise (fin)", "repeat-end"), ("Reprise (début de mesure)", "repeat-start"))


def fill_barline(w, m):
    ed = w.editor
    w._act(m, "Insérer une barre après la sélection", lambda: w.run(ed.split_measure_after), "Ctrl+B")
    w._act(m, "Supprimer la barre de fin de mesure",
           lambda: w.remove_selected_barline() if ed.selected_barline() is not None else w.run(ed.merge_with_next),
           "Ctrl+Shift+B")
    header(m, "Style de la barre de fin")
    for text, style in BARLINE_STYLES:
        sym(w._act(m, text, lambda _=False, s=style: w.run(ed.set_barline, s)), "bar", style)
    header(m, "Mouvements")
    w._act(m, "Changement de mouvement ici…", w.insert_movement)
    w._act(m, "Supprimer le changement de mouvement", w.remove_movement)


def fill_staff_groups(w, m):
    for text, sym in (("Grouper par un crochet", "bracket"), ("Grouper par une accolade", "brace"),
                      ("Grouper par un crochet secondaire", "square"), ("Grouper par un trait", "line"),
                      ("Grouper sans signe (barres jointes seulement)", "none")):
        w._act(m, text, lambda _=False, s=sym: w._group_staves(s))
    w._act(m, "Dégrouper", w._ungroup_staves)
    m.addSeparator()
    w._act(m, "Modifier les groupes…", w.edit_staff_groups)


def fill_measures(w, m):
    ed = w.editor
    w._act(m, "Insérer une mesure vide après", lambda: w.run(ed.insert_measure, True))
    w._act(m, "Supprimer la mesure (toutes les portées)", lambda: w.run(ed.delete_measure))
    m.addSeparator()
    w._act(m, "Remplacer par une pause de mesure", lambda: w.run(ed.set_measure_rest))
    w._act(m, "Pause de plusieurs mesures…", w.change_multirest, "Ctrl+M")
    m.addSeparator()
    w._kact(m, "mrepeat1", "Mesure répétée (répète la mesure précédente)", lambda: w._measure_repeat(1))
    w._kact(m, "mrepeat2", "Mesure répétée (répète les deux mesures précédentes)", lambda: w._measure_repeat(2))


def fill_signatures(w, m):
    sym(w._act(m, "Clé…", lambda: w._object_panel("tb_clef", None)), "tb_clef")
    sym(w._act(m, "Armure…", lambda: w._object_panel("tb_key", None)), "tb_key")
    sym(w._act(m, "Chiffrage…", lambda: w._object_panel("tb_time", None)), "tb_time")
    m.addSeparator()
    w._act(m, "Chiffrage initial et anacrouse…", lambda: w._confirm_start(force=True))


def fill_notation_menu(w, m):
    fill_indications(w, m)
    m.addSeparator()
    fill_measures(w, m.addMenu("Mesures"))
    bars = m.addMenu("Barres et reprises")
    fill_barline(w, bars)
    bars.addSeparator()
    w._volta_actions(bars.addMenu("Volta (mesures de 1re, 2e fois…)"))
    w._kact(bars, "line_break", "Saut de ligne avant la mesure (poser / retirer)", w.toggle_line_break)
    fill_signatures(w, m.addMenu("Clé, armure, chiffrage"))
    w._kact(m, "rehearsal", "Repère (lettre, chiffre, numéro de mesure)…", w.edit_rehearsal)
    fill_staff_groups(w, m.addMenu("Groupes de portées (conducteur)"))
