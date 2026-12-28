"""Help ▸ Keyboard shortcuts: list built from the shortcuts in force.

Three sources, always up to date:
- the editor's shortcut model (Dorico, MuseScore, Sibelius, modified or not in the
  Preferences), sorted by theme;
- the menu entries that have a shortcut (including those set by right-click);
- the editor's fixed keys (arrows, note letters, mouse).
A search field filters the list (by command or by key)."""
from __future__ import annotations

import html

from PySide6.QtGui import QKeySequence, QPalette
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QPushButton, QSplitter, QTextBrowser, QVBoxLayout)

# themes of the editor commands (ids of the shortcut model)
GROUPS = [
    ("Saisie des notes", ["insert_mode", "dur_whole", "dur_half", "dur_quarter", "dur_eighth", "dur_16th",
                          "dur_32nd", "dot", "ddot", "rest", "repeat"]),
    ("Altérations", ["sharp", "flat", "natural", "dsharp", "dflat"]),
    ("Intervalles", [f"int_up{n}" for n in range(2, 9)] + [f"int_dn{n}" for n in range(2, 9)] + ["int_custom"]),
    ("N-olets", ["tuplet", "tup2", "tup3", "tup4", "tup5", "tup6", "tup7", "tup9"]),
    ("Liaisons, ornements, paroles", ["tie", "slur", "grace", "grace_appo", "gliss", "lyrics"]),
    ("Articulations et nuances", ["accent", "staccato", "tenuto", "marcato", "staccatissimo", "cresc", "dim"]),
    ("Voix", ["voice1", "voice2", "voice3", "voice4", "input_voice2", "swap_voices", "align_voices"]),
    ("Modification", ["octave_up", "octave_down", "edit", "flip", "note_left", "note_right", "rebeam", "copy", "cut", "paste", "delete",
                      "delete_rest"]),
    ("Mesures", ["mrepeat1", "mrepeat2", "line_break", "rehearsal"]),
    ("Navigation", ["jump_bar"]),
    ("Portées et instruments", ["staff_up", "staff_down", "toggle_view", "dup_next", "dup_prev", "move_next",
                                "move_prev"]),
]

# fixed editor keys (not modifiable)
FIXED = [
    ("Clic", "sélectionner une note, un silence, un n-olet, une armure, un chiffrage, une clé, un texte, une barre"),
    ("Ctrl+clic", "ajouter / retirer un élément de la sélection"),
    ("Maj+clic, Maj+← →", "étendre la sélection (même voix ; vers une autre portée : plage de mesures)"),
    ("Double-clic", "sélectionner la mesure ; sur une note : mode insertion ; sur un texte, une armure, un chiffrage : "
                    "le modifier"),
    ("Alt+clic", "copier l'élément sélectionné à l'endroit cliqué"),
    ("Clic droit", "menu de l'élément (durée, altération, nuance, texte, voix…) ; sur une entrée de menu : "
                   "définir son raccourci"),
    ("← →", "élément précédent / suivant"),
    ("↑ ↓", "note suivante / précédente de l'accord"),
    ("Alt+↑ ↓", "monter / descendre la note d'un degré"),
    ("Alt+Maj+↑ ↓", "monter / descendre d'un demi-ton"),
    ("Ctrl+↑ ↓, Ctrl+Alt+↑ ↓", "monter / descendre d'une octave (aussi un passage sélectionné)"),
    ("Maj+↑ ↓", "portée au-dessus / au-dessous"),
    ("A … G", "insérer la note la, si, do, ré, mi, fa, sol après la sélection"),
    ("Maj+A … G", "ajouter cette note à l'accord"),
    ("Espace", "écouter / arrêter"),
    ("Maj+Espace", "écouter depuis le début"),
    ("Échap", "désélectionner, quitter le mode insertion"),
    ("F8 / Maj+F8", "page à traiter ou erreur suivante / précédente"),
    ("Ctrl+Maj+1 … 4", "modes Source, Reconnaissance, Corrections, Export"),
    ("Ctrl+Entrée", "mode suivant"),
]

# key and mouse words, per language (the names Maj, Échap…: i18n_catalog.KEYS)
_KEY_WORDS = {
    "en": [("Clic droit", "Right-click"), ("Double-clic", "Double-click"), ("Clic", "Click"), ("clic", "click"),
           ("Retour arr.", "Backspace"), ("Inser", "Ins"), ("pavé ", "Num ")],
    "de": [("Clic droit", "Rechtsklick"), ("Double-clic", "Doppelklick"), ("Clic", "Klick"), ("clic", "Klick"),
           ("Retour arr.", "Rücktaste"), ("Inser", "Einfg"), ("pavé ", "Num ")],
    "es": [("Clic droit", "Clic derecho"), ("Double-clic", "Doble clic"), ("Retour arr.", "Retroceso"),
           ("Inser", "Insert"), ("pavé ", "Num ")],
}
_THEN = {"fr": "puis", "en": "then", "de": "dann", "es": "luego"}


def ui_keys(text: str) -> str:
    """Keys written in French ("Maj+clic", "Échap"): in the interface language."""
    from .. import i18n
    lang = i18n.LANG[0]
    if lang == "fr" or not text:
        return text
    for fr, t in _KEY_WORDS.get(lang, []):
        text = text.replace(fr, t)
    return i18n._keys(text)


def then_word() -> str:
    from .. import i18n
    return _THEN.get(i18n.LANG[0], "then")


_KEYS = {"Shift": "Maj", "Delete": "Suppr", "Del": "Suppr", "Enter": "Entrée", "Return": "Entrée",
         "Escape": "Échap", "Esc": "Échap", "Space": "Espace", "Left": "←", "Right": "→", "Up": "↑",
         "Down": "↓", "PgUp": "Page↑", "PgDown": "Page↓", "PageUp": "Page↑", "PageDown": "Page↓",
         "Backspace": "Retour arr.", "Ins": "Inser", "Insert": "Inser"}


def readable_key(seq: str) -> str:
    """"Shift+Num+8, 3" → "Maj+pavé 8 puis 3"."""
    if not seq:
        return ""
    from ..keymap import split_steps
    steps = []
    for st in split_steps(seq):
        parts = st.split("+") if st not in ("+",) else ["+"]
        if st.endswith("++"):
            parts = st[:-2].split("+") + ["+"]
        out = []
        num = False
        for p in parts:
            if p == "Num":
                num = True
                continue
            p = _KEYS.get(p, p)
            out.append(("pavé " + p) if num and p not in ("Ctrl", "Alt", "Maj") else p)
        steps.append("+".join(out))
    return " puis ".join(steps)


def display_key(seq: str) -> str:
    """Shortcut to display, in the interface language ("Shift+R, 3" → "Shift+R then 3")."""
    if not seq:
        return ""
    return f" {then_word()} ".join(ui_keys(p) for p in readable_key(seq).split(" puis "))


def _norm(text: str, sc: str) -> tuple:
    """Duplicate key: same command and same shortcut ("Maj" or "Shift")."""
    k = (sc or "").replace("Maj+", "Shift+").replace(" ", "").upper()
    return (text.split("\t")[0].rstrip("…").strip().lower(), k)


def _menu_entries(win) -> list:
    """[(menu, command, shortcut)] of the menu entries that have a shortcut."""
    from ..i18n import tr
    out, seen = [], set()
    texts = set()

    def walk(menu, path):
        for a in menu.actions():
            if a.isSeparator():
                continue
            if a.menu() is not None:
                walk(a.menu(), path + [tr(a.text().replace("&", ""))])
                continue
            text = a.text().replace("&", "")
            if "\t" in text:
                head_, tail_ = text.split("\t", 1)
                text = tr(head_) + "\t" + tail_
            else:
                text = tr(text)
            sc = a.shortcut().toString(QKeySequence.PortableText) if not a.shortcut().isEmpty() else ""
            if "\t" in text:
                text, shown = text.split("\t", 1)
                sc = sc or shown
            if not sc or a.property("km"):
                continue   # no shortcut, or a model command (listed above)
            key = _norm(text, sc)
            if key in seen:
                continue
            seen.add(key)
            texts.add(key[0])
            out.append((" ▸ ".join(path), text.rstrip("…").strip() + ("…" if text.endswith("…") else ""), sc))
    for top in win.menuBar().actions():
        if top.menu() is not None:
            walk(top.menu(), [tr(top.text().replace("&", ""))])
    for a in win.actions():   # commands without a menu (window shortcuts)
        if a.menu() is None and a.text() and not a.shortcut().isEmpty():
            sc = a.shortcut().toString(QKeySequence.PortableText)
            key = _norm(a.text(), sc)
            if key not in seen and key[0] not in texts:
                seen.add(key)
                out.append((tr("Sans menu"), tr(a.text()), sc))
    return out


class ShortcutsDialog(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Raccourcis clavier")
        self.resize(940, 720)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        km = win.keymap
        from ..i18n import tr
        head = html.escape(tr("Modèle de raccourcis : #")).replace("#", f"<b>{html.escape(km.preset)}</b>", 1)
        self.model_lbl = QLabel(head + (f" ({html.escape(tr('modifié'))})" if self._customised() else ""))
        top.addWidget(self.model_lbl)
        top.addStretch(1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Rechercher une commande ou une touche…")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(280)
        self.search.textChanged.connect(self._render)
        top.addWidget(self.search)
        lay.addLayout(top)
        split = QSplitter()
        self.nav = QListWidget()   # themes: click → the list scrolls to the theme
        self.nav.setMaximumWidth(260)
        self.nav.currentRowChanged.connect(self._goto)
        split.addWidget(self.nav)
        self.view = QTextBrowser()
        self.view.setOpenLinks(False)
        split.addWidget(self.view)
        split.setStretchFactor(1, 1)
        split.setSizes([220, 600])
        lay.addWidget(split, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        prefs = QPushButton("Modifier les raccourcis…")
        prefs.clicked.connect(self._prefs)
        bb.addButton(prefs, QDialogButtonBox.ActionRole)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._render()
        self.search.setFocus()

    def _customised(self) -> bool:
        from ..keymap import PRESETS
        km = self.win.keymap
        base = PRESETS.get(km.preset, {})
        return any((km.mapping.get(k) or "") != (base.get(k) or "") for k in base)

    def _prefs(self):
        self.accept()
        try:
            self.win.edit_preferences()
        except Exception:  # noqa: BLE001
            pass

    def _sections(self):
        from ..i18n import tr
        from ..keymap import LABELS
        km = self.win.keymap
        secs = []
        done = set()
        for title, acts in GROUPS:
            rows = []
            for a in acts:
                if a in LABELS:
                    rows.append((tr(LABELS[a]), km.shortcut(a)))
                    done.add(a)
            secs.append((tr("Éditeur") + " — " + tr(title), rows))
        rest = [(tr(LABELS[a]), km.shortcut(a)) for a in LABELS if a not in done]
        if rest:
            secs.append((tr("Éditeur") + " — " + tr("Autres"), rest))
        secs.append((tr("Touches fixes et souris"), [(tr(d), "\x00" + k) for k, d in FIXED]))
        by_menu: dict = {}
        for menu, text, sc in _menu_entries(self.win):
            by_menu.setdefault(menu.split(" ▸ ")[0], []).append((text, sc))
        for menu, rows in by_menu.items():
            secs.append((menu if menu == tr("Sans menu") else tr("Menu") + " " + menu, rows))
        return secs

    def _render(self):
        q = self.search.text().strip().lower()
        pal = self.palette()
        chip = pal.color(QPalette.Button).name()
        mid = pal.color(QPalette.Mid).name()
        dim = pal.color(QPalette.PlaceholderText).name()
        alt = pal.color(QPalette.AlternateBase).name()
        out = []
        n = 0
        titles = []
        for title, rows in self._sections():
            sel = []
            for text, sc in rows:
                if (sc or "").startswith("\x00"):
                    shown = sc[1:]   # fixed keys: written as they are
                else:
                    shown = readable_key(sc) if "+" in (sc or "") or sc in _KEYS or "," in (sc or "") \
                        or (sc or "").startswith("Num") else (sc or "")
                if q and q not in text.lower() and q not in shown.lower() and q not in ui_keys(shown).lower() \
                        and q not in (sc or "").lower():
                    continue
                sel.append((text, shown))
            sel = [(t_, " puis ".join(ui_keys(p_) for p_ in sh_.split(" puis ")) if sh_ else sh_)
                   for t_, sh_ in sel]
            if not sel:
                continue
            n += len(sel)
            titles.append(title)
            out.append(f"<a name='s{len(titles)}'></a><h3 style='margin:14px 0 4px 0'>{html.escape(title)} "
                       f"<span style='color:{dim};font-weight:normal;font-size:small'>({len(sel)})</span></h3>"
                       f"<table width='100%' cellspacing='0' cellpadding='5'>")
            for i, (text, shown) in enumerate(sel):
                keys = ("<span style='color:%s'>—</span>" % dim) if not shown else " ".join(
                    f"<span style='background:{chip};border:1px solid {mid};font-family:Consolas,monospace;"
                    f"font-weight:600'>&nbsp;{html.escape(part)}&nbsp;</span>"
                    for part in shown.split(" puis "))
                if shown and " puis " in shown:
                    keys = keys.replace("</span> <span", f"</span> {then_word()} <span")
                bg = f" bgcolor='{alt}'" if i % 2 else ""
                out.append(f"<tr{bg}><td width='30%' style='white-space:nowrap'>{keys}</td>"
                           f"<td>{html.escape(text)}</td></tr>")
            out.append("</table>")
        if not n:
            from ..i18n import tr
            out.append(f"<p style='color:{dim}'>"
                       f"{html.escape(tr(f'Aucune commande ne correspond à « {q} ».'))}</p>")
        self.view.setHtml("".join(out))
        self.nav.blockSignals(True)
        self.nav.clear()
        self.nav.addItems(titles)
        self.nav.blockSignals(False)

    def _goto(self, row: int):
        if row >= 0:
            self.view.scrollToAnchor(f"s{row + 1}")
