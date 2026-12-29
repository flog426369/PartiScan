"""Interface language (French, English, German, Spanish).

The interface text is written in French in the code; for another language, the texts of
the menus, buttons, labels, tabs and tooltips are translated when each window is shown,
from i18n_catalog (and its complements). Qt's standard boxes (Save / Cancel…, file
picker) are translated by the translation files shipped with Qt.
"""
from __future__ import annotations

import re

from .plurals import plurals

LANGS = [("fr", "Français"), ("en", "English (US)"), ("en_GB", "English (UK)"), ("de", "Deutsch"),
         ("es", "Español")]
_COL = {"en": 1, "en_GB": 1, "de": 2, "es": 3}
LANG = ["fr"]   # "en" for both English variants (same tables); GB[0] tells British from American
GB = [False]
_GB_REGIONS = ("GB", "IE", "AU", "NZ", "ZA", "IN")
_table: dict = {}
_NUM = re.compile(r"\d+(?:[.,]\d+)?")
_translators: list = []
_patterns: list = []   # (expression, translation) of the "#" templates
_cache: dict = {}


def system_language() -> str:
    """Language of the system interface. On macOS (and Windows), the first of the user's preferred
    languages (uiLanguages) is the interface language; QLocale.system().name() follows the region
    setting, which may differ (English interface, region France). On macOS the user's own list comes first
    (mac_language). Unknown or unsupported: English."""
    from PySide6.QtCore import QLocale
    from .mac_language import preferred_languages
    loc = QLocale.system()
    names = []
    try:
        names = [str(n).replace("-", "_") for n in loc.uiLanguages()]
    except Exception:  # noqa: BLE001
        names = []
    names = [n.replace("-", "_") for n in preferred_languages()] + names
    names.append(loc.name())   # "fr_FR", "en_GB"…
    for name in names:
        code = name[:2].lower()
        if code not in dict(LANGS):
            continue
        if code == "en":
            region = name.split("_")[-1].upper() if "_" in name else loc.name()[3:5].upper()
            return "en_GB" if region in _GB_REGIONS else "en"
        return code
    return "en"


def resolve(setting: str | None) -> str:
    """Interface language: PS_LANG (environment) first, then the setting, else the system language."""
    import os
    codes = {c.lower(): c for c in dict(LANGS)}
    env = (os.environ.get("PS_LANG") or "").strip().replace("-", "_").lower()
    if env in codes:
        return codes[env]
    s = (setting or "auto").strip()
    return codes.get(s.lower()) or system_language()


def english_variant(text: str) -> str:
    """English text in the chosen variant (British or American spelling and terms)."""
    if LANG[0] != "en" or not text:
        return text
    from .i18n_en_gb import american, british
    return british(text) if GB[0] else american(text)


def _load(lang: str) -> None:
    _table.clear()
    _patterns.clear()
    _cache.clear()
    if lang == "fr":
        return
    from .i18n_catalog import CATALOG
    col = _COL[lang]
    # plain imports (not importlib): PyInstaller only bundles the modules it sees imported, so the
    # application builds (macOS, Windows, Linux) were missing these tables and stayed largely in French
    from .i18n_complements import COMPLEMENTS
    from .i18n_extra import EXTRA
    from .i18n_runtime import RUNTIME
    for extra in (RUNTIME, COMPLEMENTS, EXTRA):
        for fr, tr_ in extra.items():
            if tr_[col - 1]:
                _table[fr] = tr_[col - 1]
    for line in CATALOG.strip().splitlines():
        parts = line.split("|")
        if len(parts) == 4 and parts[col]:
            _table[parts[0]] = parts[col]
    if lang in ("en", "en_GB"):
        from .i18n_en_gb import american, british
        conv = british if lang == "en_GB" else american
        for k, v in _table.items():
            _table[k] = conv(v)
    # "#" templates: a number or a name (file, instrument, profile…) at that spot
    for fr, t in _table.items():
        if "#" in fr and t.count("#") == fr.count("#") and len(re.findall(r"[A-Za-zÀ-ÿ]", fr)) >= 2:
            bits = fr.split("#")
            rx = "^" + "(.+?)".join(re.escape(x) for x in bits) + "$"
            # value between quotes ("« # »"): a name, which may contain "—"
            quoted = [bits[i].endswith("« ") and bits[i + 1].startswith(" »") for i in range(len(bits) - 1)]
            try:
                _patterns.append((re.compile(rx, re.S), t, quoted))
            except re.error:
                pass
    _patterns.sort(key=lambda p: -len(p[0].pattern))


def decimal(text: str) -> str:
    """Number written with a decimal point ("85.1 %") in the interface language: a comma, except in English."""
    return text if LANG[0] == "en" else re.sub(r"(?<=\d)\.(?=\d)", ",", text)


def tr(text: str) -> str:
    """Translates a French interface text (unchanged if unknown)."""
    if LANG[0] == "fr" or not text:
        return text
    return _translate(text)


def _translate(text: str) -> str:
    if text in _table:
        return _table[text]
    t = _cache.get(text)
    if t is None:
        t = _translate_new(text)
        if len(_cache) > 20000:
            _cache.clear()
        _cache[text] = t
    return t


def _translate_new(text: str) -> str:
    # shortcut after a tab
    if "\t" in text:
        head, tail = text.split("\t", 1)
        from .i18n_catalog import KEYS
        keys = KEYS.get(LANG[0], {})
        for k, v in keys.items():
            tail = re.sub(rf"\b{re.escape(k)}\b", v, tail)
        return _translate(head) + "\t" + tail
    # "&" of menus
    if "&" in text and "&&" not in text:
        plain = text.replace("&", "")
        t = _table.get(plain)
        if t:
            return t  # without "&": the chosen letters could take Alt+M / Alt+N
    # espaces autour
    s = text.strip()
    if s != text and s in _table:
        return text.replace(s, _table[s])
    if s != text and s:
        t = _translate(s)
        if t != s:
            return text.replace(s, t)
    # text with numbers ("41 à vérifier"): template "# à vérifier"
    nums = _NUM.findall(text)
    if nums:
        t = _table.get(_NUM.sub("#", text))
        if t is not None:
            it = iter(nums)
            return re.sub("#", lambda _m: next(it, "#"), t)
    t = _translate_pattern(text)
    if t is not None:
        return t
    t = _note_name(text)
    if t is not None:
        return t
    t = _key_names(text)
    if t is not None:
        return t
    # dictionary instrument name ("Clarinette en Si♭ 1.2"): shown translated
    from .i18n_instruments import translate as _instrument
    t = _instrument(text, LANG[0])
    if t is not None:
        return t
    # extra staff of an instrument ("Harpe portée 2", "Contrebasse div. 2", layout.extra_staff_name)
    m = _EXTRA_STAFF.match(text)
    if m:
        root = _translate(m.group(1))
        if root != m.group(1) or m.group(2) == "portée":
            return f"{root} {_translate(m.group(2))} {m.group(3)}"
    return _translate_parts(text)


_EXTRA_STAFF = re.compile(r"^(.+) (portée|div\.) (\d+)$")


_NOTE_RX = re.compile(r"^(Do|Ré|Mi|Fa|Sol|La|Si)([♯♭𝄪𝄫#b]*)(-?\d)?$")
_NOTE_NAMES = {"en": dict(zip(("Do", "Ré", "Mi", "Fa", "Sol", "La", "Si"), "CDEFGAB")),
               "de": dict(zip(("Do", "Ré", "Mi", "Fa", "Sol", "La", "Si"), "CDEFGAH")),
               "es": {"Do": "Do", "Ré": "Re", "Mi": "Mi", "Fa": "Fa", "Sol": "Sol", "La": "La", "Si": "Si"}}


def _note_name(text: str):
    """Note name ("Si♭3", "Fa♯"): letter names in English and German (Si♭ = B in German)."""
    m = _NOTE_RX.match(text)
    names = _NOTE_NAMES.get(LANG[0])
    if m is None or names is None:
        return None
    step, acc, octave = m.group(1), m.group(2) or "", m.group(3) or ""
    if LANG[0] == "de" and step == "Si" and acc == "♭":
        return "B" + octave
    return names[step] + acc + octave


def _translate_pattern(text: str):
    """Catalogue "#" template ("Instrument « # » ajouté."): values are carried over as is,
    except a catalogue text ("Voix 1"…), which is translated."""
    for rx, t, quoted in _patterns:
        m = rx.match(text)
        if m and all(_simple_value(g, q) for g, q in zip(m.groups(), quoted)):
            it = iter(_table.get(g, g) if q else _value(g) for g, q in zip(m.groups(), quoted))
            return re.sub("#", lambda _m: next(it, "#"), t)
    return None


def _value(g: str) -> str:
    """Value carried over in a template: translated when it is itself an interface text
    (possibly without its final full stop, kept by the template)."""
    if g in _table:
        return _table[g]
    if _NUM.fullmatch(g):
        return g
    t = _translate(g)
    if t == g and (g + ".") in _table:
        t = _table[g + "."].rstrip(".")
    return t


_NOT_VALUE = re.compile(r"\n|\s—\s|\s·\s|[()]")


def _simple_value(g: str, quoted: bool = False) -> bool:
    """Value carried over in a "#" template: a number or a name, not a piece of sentence."""
    if quoted:
        return 0 < len(g) <= 120 and "\n" not in g and "»" not in g
    return 0 < len(g) <= 80 and not _NOT_VALUE.search(g)


def _known(src: str, t: str) -> bool:
    """Is the piece known (translated, or identical in the chosen language: "Original")?"""
    return t != src or src in _table or src.strip() in _table or \
        (bool(_NUM.search(src)) and _NUM.sub("#", src) in _table)


_NOTE_FR = ("Do", "Ré", "Mi", "Fa", "Sol", "La", "Si")
_NOTE = {"en": ("C", "D", "E", "F", "G", "A", "B"), "de": ("C", "D", "E", "F", "G", "A", "H"),
         "es": ("Do", "Re", "Mi", "Fa", "Sol", "La", "Si")}
_KEY_RX = re.compile(r"^(Do|Ré|Mi|Fa|Sol|La|Si)([♯♭]?) (M|m)$")


def _key_name(m) -> str:
    i = _NOTE_FR.index(m.group(1))
    acc, mode = m.group(2), m.group(3)
    lang = LANG[0]
    if lang == "de":
        name = _NOTE["de"][i]
        if acc == "♯":
            name += "is"
        elif acc == "♭":
            name = {"H": "B", "E": "Es", "A": "As"}.get(name, name + "es")
        return f"{name}-Dur" if mode == "M" else f"{name.lower()}-Moll"
    if lang == "en":
        return f"{_NOTE['en'][i]}{acc} {'major' if mode == 'M' else 'minor'}"
    return f"{_NOTE['es'][i]}{acc} {'M' if mode == 'M' else 'm'}"


def _key_names(text: str):
    """Keys written with French note names ("Sol M / Mi m"): name in the chosen language."""
    parts = text.split(" / ")
    ms = [_KEY_RX.match(p.strip()) for p in parts]
    if parts and all(ms):
        return " / ".join(_key_name(m) for m in ms)
    return None


_DECO_HEAD = re.compile(r"^([▸▾ⓘ•✓✔✕✗⚠◀▶←→↑↓+\-–\s]+)(?=\w|«|\()(.+)$", re.S)
_DECO_TAIL = re.compile(r"^(.+?)(\s*(?:[▾…·]|\.\.\.)+\s*)$", re.S)
_COLON = re.compile(r"^(.+?)\s+:\s*$", re.S)
_PAREN = re.compile(r"^(.+?)(\s+)\(([^()]*)\)(\s*)$", re.S)
_SPLIT_LINES = re.compile(r"(\n+)")
_SPLIT = re.compile(r"(\s+—\s+|\s+·\s+)")


def _keys(t: str) -> str:
    """Key names of a shortcut ("Ctrl+Maj+V") in the chosen language."""
    from .i18n_catalog import KEYS
    for k, v in KEYS.get(LANG[0], {}).items():
        t = re.sub(rf"\b{re.escape(k)}\b", v, t)
    return t


def _translate_parts(text: str) -> str:
    """Composed text missing from the catalogue: decorations ("▸", "…", "▾"), final colon,
    shortcut or number in parentheses, pieces separated by "—", "·" or a line break. Each
    piece is translated separately; the text is returned translated only if one of them is."""
    m = _DECO_HEAD.match(text)
    if m and m.group(2) != text:
        t = _translate(m.group(2))
        if _known(m.group(2), t):
            return m.group(1) + t
    m = _DECO_TAIL.match(text)
    if m and m.group(1).strip() and m.group(1) != text:
        t = _translate(m.group(1))
        if _known(m.group(1), t):
            return t + m.group(2)
    m = _COLON.match(text)
    if m:
        t = _translate(m.group(1))
        if _known(m.group(1), t):
            return t + ":"
    m = _PAREN.match(text)
    if m:
        head, sp, inner, tail = m.groups()
        t = _translate(head)
        if _known(head, t):
            ti = _translate(inner)
            if ti == inner:
                ti = _keys(inner)
            return t + sp + "(" + ti + ")" + tail
    # lines first, then the pieces of a line (a name may contain "—")
    parts = (_SPLIT_LINES if "\n" in text else _SPLIT).split(text)
    if len(parts) > 1:
        out, changed, known = [], False, True
        for i, p in enumerate(parts):
            if i % 2 == 1 or not p.strip():
                out.append(p)
                continue
            t = _translate(p)
            k = _known(p, t)
            changed |= t != p and k
            known &= k
            out.append(t)
        if changed or known:
            return "".join(out)
    # list of objects ("Paroles, Liaisons de phrasé"): only if each element is known
    items = text.split(", ")
    if len(items) > 1:
        tr_ = [_translate(x) for x in items]
        if all(_known(x, t) for x, t in zip(items, tr_)):
            return ", ".join(tr_)
    return text


def action_text(a) -> str:
    """Original French text of a menu entry (even when translated)."""
    t = a.property("fr_text") if a is not None else None
    return str(t) if t else (a.text() if a is not None else "")


def is_text(text: str, *french: str) -> bool:
    """Is the displayed text one of these French texts (translated or not)?"""
    return text in french or any(text == tr(f) for f in french)


def _translate_rich(html: str) -> str:
    """Rich text: each piece between two tags is translated separately."""
    parts = re.split(r"(<[^>]+>)", html)
    out = []
    for p in parts:
        if p.startswith("<") or not p.strip():
            out.append(p)
            continue
        core = p.strip()
        t = _table.get(core)
        if t is None:
            t2 = _translate(core)
            t = t2 if t2 != core else None
        if t is None and core.startswith("— "):
            t2 = _table.get(core[2:])
            t = ("— " + t2) if t2 else None
        out.append(p.replace(core, t) if t else p)
    return "".join(out)


def install(app, setting: str | None) -> str:
    """At startup: chosen language (or the system one), Qt translations and translation of
    each window, menu or dialog box when the code shows it (see _hook_entry_points)."""
    lang = resolve(setting)
    LANG[0] = "en" if lang == "en_GB" else lang
    GB[0] = lang == "en_GB"
    _load(lang)
    from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator
    path = QLibraryInfo.path(QLibraryInfo.TranslationsPath)
    for name in ("qtbase", "qt"):
        t = QTranslator(app)
        if t.load(f"{name}_{LANG[0]}", path):
            app.installTranslator(t)
            _translators.append(t)
    if GB[0]:
        QLocale.setDefault(QLocale(QLocale.English, QLocale.UnitedKingdom))
    else:
        QLocale.setDefault(QLocale({"fr": QLocale.French, "en": QLocale.English, "de": QLocale.German,
                                    "es": QLocale.Spanish}[lang]))
    if lang != "fr":
        # No event filter on the whole application: PySide then creates a Python object for every Qt object
        # that receives an event, including an object being destroyed, which made PartiScan crash (opening a
        # project, closing).
        _patch_setters()
        _hook_entry_points()
        _start_sweep(app)
    else:
        # French: no translation, only the plurals of counted texts ("3 page(s)" → "3 pages")
        _patch_setters()
        _hook_plurals_fr()
    _hook_message_boxes()
    return lang


def _hook_plurals_fr() -> None:
    """French interface: the counted texts given to a constructor (QLabel("3 page(s)")) or to a
    standard box (QMessageBox.question…) get their plurals; the other languages do this when
    translating (_tx)."""
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QCheckBox, QLabel, QMessageBox, QPushButton, QRadioButton

    def ctor(cls, getter="text", setter="setText"):
        orig = cls.__init__
        if getattr(orig, "_i18n", False):
            return

        def f(self, *a, **k):
            orig(self, *a, **k)
            try:
                t = getattr(self, getter)()
                if "(" in t:
                    fixed = plurals(t, "fr")
                    if fixed != t:
                        getattr(self, setter)(fixed)
            except Exception:  # noqa: BLE001
                pass
        f._i18n = True
        cls.__init__ = f
    for cls in (QLabel, QPushButton, QCheckBox, QRadioButton, QAction, QMessageBox):
        try:
            ctor(cls)
        except Exception:  # noqa: BLE001
            pass
    try:
        orig_set = QAction.setText
        if not getattr(orig_set, "_i18n", False):
            def set_text(self, t, _o=orig_set):
                return _o(self, _tx(t))
            set_text._i18n = True
            QAction.setText = set_text
    except Exception:  # noqa: BLE001
        pass

    def static(name):
        orig = getattr(QMessageBox, name)
        if getattr(orig, "_i18n", False):
            return

        def f(*a, **k):
            a = [_tx(v) if i in (1, 2) and isinstance(v, str) else v for i, v in enumerate(a)]
            for key in ("title", "text"):
                if isinstance(k.get(key), str):
                    k[key] = _tx(k[key])
            return orig(*a, **k)
        f._i18n = True
        setattr(QMessageBox, name, staticmethod(f))
    for name in ("information", "warning", "question", "critical"):
        try:
            static(name)
        except Exception:  # noqa: BLE001
            pass


def _hook_message_boxes() -> None:
    """Text of a message box built by the code (QMessageBox(…); box.setText(…)): plurals, and
    translation outside French."""
    from PySide6.QtWidgets import QMessageBox
    for name in ("setText", "setInformativeText"):
        orig = getattr(QMessageBox, name)
        if getattr(orig, "_i18n", False):
            continue

        def f(self, t, _o=orig):
            return _o(self, _tx(t))
        f._i18n = True
        setattr(QMessageBox, name, f)


def _tx(t):
    if not isinstance(t, str) or not t:
        return t
    if LANG[0] != "fr":
        t = _translate(t) if "<" not in t else _translate_rich(t)
    return plurals(t, LANG[0]) if "(" in t else t


def _patch_setters() -> None:
    """Texts set after display (status bar messages, updated labels, tooltips…): translated on
    the fly."""
    from PySide6.QtWidgets import (QAbstractButton, QGroupBox, QLabel, QLineEdit, QStatusBar, QWidget)

    def wrap(cls, name, arg=0):
        orig = getattr(cls, name)
        if getattr(orig, "_i18n", False):
            return

        def f(self, *a, **k):
            if len(a) > arg:
                a = list(a)
                a[arg] = _tx(a[arg])
            return orig(self, *a, **k)
        f._i18n = True
        setattr(cls, name, f)
    for cls, name in ((QStatusBar, "showMessage"), (QLabel, "setText"), (QAbstractButton, "setText"),
                      (QWidget, "setToolTip"), (QWidget, "setWindowTitle"), (QLineEdit, "setPlaceholderText"),
                      (QGroupBox, "setTitle")):
        try:
            wrap(cls, name)
        except Exception:  # noqa: BLE001
            pass
    # drop-down lists filled after display: entries that carry data (the code relies on the data,
    # not on the text, as for the sweep in translate_tree)
    from PySide6.QtWidgets import QComboBox

    def wrap_combo(name):
        orig = getattr(QComboBox, name)
        if getattr(orig, "_i18n", False):
            return

        def f(self, *a, **k):
            a = list(a)
            if name == "setItemText":
                if len(a) == 2 and self.itemData(a[0]) is not None:
                    a[1] = _tx(a[1])
            else:
                i = next((j for j, v in enumerate(a[:3]) if isinstance(v, str)), None)
                if i is not None and (len(a) > i + 1 and a[i + 1] is not None or k.get("userData") is not None):
                    a[i] = _tx(a[i])
            return orig(self, *a, **k)
        f._i18n = True
        setattr(QComboBox, name, f)
    for name in ("addItem", "insertItem", "setItemText"):
        try:
            wrap_combo(name)
        except Exception:  # noqa: BLE001
            pass
    # waiting windows (label changed while they are shown) and rich text set afterwards
    from PySide6.QtWidgets import QProgressDialog, QTextEdit
    for cls, name in ((QProgressDialog, "setLabelText"), (QTextEdit, "setHtml")):
        try:
            wrap(cls, name)
        except Exception:  # noqa: BLE001
            pass


def translate_tree(root) -> None:
    """Translates the texts of a window and of everything it contains."""
    if LANG[0] == "fr" or root is None:
        return
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import (QAbstractButton, QDockWidget, QGroupBox, QLabel, QLineEdit, QListWidget,
                                   QMenu, QTabBar, QTabWidget, QTableWidget, QTreeWidget, QWidget, QComboBox)
    widgets = [root] + root.findChildren(QWidget)
    seen = set(map(id, widgets))
    for w in widgets:   # submenus created on the window: reached through their menu entry
        if isinstance(w, QMenu):
            for a in w.actions():
                m = a.menu()
                if m is not None and id(m) not in seen:
                    seen.add(id(m))
                    widgets.append(m)
    for w in widgets:
        if w.isWindow() or isinstance(w, QDockWidget):
            t = w.windowTitle()
            if t:
                w.setWindowTitle(_translate(t))
        if isinstance(w, QLabel):
            t = w.text()
            if t:
                n = _translate(t) if "<" not in t else _translate_rich(t)
                if n != t:
                    w.setText(n)
        elif isinstance(w, QAbstractButton):
            t = w.text()
            if t:
                n = _translate(t)
                if n != t:
                    w.setText(n)
        elif isinstance(w, QGroupBox):
            w.setTitle(_translate(w.title()))
        elif isinstance(w, QTabWidget):
            for i in range(w.count()):
                w.setTabText(i, _translate(w.tabText(i)))
        elif isinstance(w, QTableWidget):
            for i in range(w.columnCount()):
                it = w.horizontalHeaderItem(i)
                if it is not None:
                    it.setText(_translate(it.text()))
            for r in range(w.rowCount()):
                it = w.item(r, 0)
                if it is not None and it.text():
                    it.setText(_translate(it.text()))
        elif isinstance(w, QMenu):
            if not w.property("i18n_hook"):
                # menu shown by Qt (menu bar, submenu) or filled just before it is shown: translated each time
                # it opens
                w.setProperty("i18n_hook", True)
                w.aboutToShow.connect(lambda m=w: _translate_shown(m))
            t = w.title()
            n = _translate(t)
            if n != t:
                ma = w.menuAction()
                if ma.property("fr_text") is None:
                    ma.setProperty("fr_text", t)
                w.setTitle(n)
        elif isinstance(w, QLineEdit):
            t = w.placeholderText()
            if t:
                w.setPlaceholderText(_translate(t))
        elif isinstance(w, QListWidget):
            for i in range(w.count()):
                it = w.item(i)
                if it is not None and it.text():
                    it.setText(_translate(it.text()))
        elif isinstance(w, QTabBar):
            for i in range(w.count()):
                w.setTabText(i, _translate(w.tabText(i)))
        elif isinstance(w, QComboBox):
            # entries with associated data: the code relies on the data, not on the text
            n_ = w.count()
            if n_ and all(w.itemData(i) is not None for i in range(n_)):
                for i in range(n_):
                    t = w.itemText(i)
                    n = _translate(t)
                    if n != t:
                        w.setItemText(i, n)
        elif isinstance(w, QTreeWidget):
            h = w.headerItem()
            for i in range(w.columnCount()):
                if h is not None and h.text(i):
                    h.setText(i, _translate(h.text(i)))
        tip = w.toolTip()
        if tip and "<" not in tip:
            w.setToolTip(_translate(tip))
    actions = list(root.findChildren(QAction))
    known = set(map(id, actions))
    for w in widgets:   # menu entries created on the window: not children of the menu
        if isinstance(w, QMenu):
            for a in w.actions():
                if id(a) not in known:
                    known.add(id(a))
                    actions.append(a)
    for a in actions:
        t = a.text()
        if t:
            n = _translate(t)
            if n != t:
                if a.property("fr_text") is None:
                    a.setProperty("fr_text", t)   # identifiant stable (palettes, raccourcis)
                a.setText(n)
        tip = a.toolTip()
        if tip and "<" not in tip:
            n = _translate(tip)
            if n == tip and " (" in tip:  # "Préférences (Ctrl+,)"
                h, rest = tip.split(" (", 1)
                n = _translate(h) + " (" + rest
            a.setToolTip(n)


def _translate_shown(w) -> None:
    """Window, menu or element about to be shown: translated with its contents."""
    try:
        if w is not None:
            translate_tree(w)
    except Exception:  # noqa: BLE001 — translation must never block
        pass


def _hook_entry_points() -> None:
    """Translation when the code shows a window, a menu or a dialog box (show, exec, open,
    popup), and in Qt's standard boxes called directly (QMessageBox.information…,
    QInputDialog.getText…, QFileDialog…)."""
    from PySide6.QtWidgets import QDialog, QFileDialog, QInputDialog, QMenu, QMessageBox, QWidget

    def before(cls, name):
        orig = getattr(cls, name)
        if getattr(orig, "_i18n", False):
            return

        def f(self, *a, **k):
            _translate_shown(self)
            return orig(self, *a, **k)
        f._i18n = True
        setattr(cls, name, f)
    for cls, name in ((QWidget, "show"), (QDialog, "exec"), (QDialog, "open"), (QMenu, "exec"),
                      (QMenu, "popup")):
        try:
            before(cls, name)
        except Exception:  # noqa: BLE001
            pass

    # QMenu.exec: PySide resolves it to the C++ method (static overload), the wrapper above is not
    # called: menus are translated through aboutToShow, connected when their first entry is added
    def hook_menu(m):
        try:
            if not m.property("i18n_hook"):
                m.setProperty("i18n_hook", True)
                m.aboutToShow.connect(lambda m=m: _translate_shown(m))
        except Exception:  # noqa: BLE001
            pass

    for name in ("addAction", "addMenu", "addActions", "insertAction"):
        orig_m = getattr(QMenu, name, None)
        if orig_m is None or getattr(orig_m, "_i18n", False):
            continue

        def add(self, *a, _o=orig_m, **k):
            hook_menu(self)
            return _o(self, *a, **k)
        add._i18n = True
        try:
            setattr(QMenu, name, add)
        except Exception:  # noqa: BLE001
            pass

    def static(cls, name, idx):
        """Static function: the text arguments at indices idx are translated."""
        orig = getattr(cls, name)
        if getattr(orig, "_i18n", False):
            return

        def f(*a, **k):
            a = list(a)
            for i in idx:
                if i < len(a) and isinstance(a[i], str):
                    a[i] = _tx(a[i])
            for key in ("title", "text", "label", "caption", "filter"):
                if isinstance(k.get(key), str):
                    k[key] = _tx(k[key])
            return orig(*a, **k)
        f._i18n = True
        setattr(cls, name, staticmethod(f))
    for name in ("information", "warning", "question", "critical", "about"):
        static(QMessageBox, name, (1, 2))
    for name in ("getText", "getInt", "getDouble", "getMultiLineText"):
        static(QInputDialog, name, (1, 2))
    static(QInputDialog, "getItem", (1, 2))   # the choices (returned as is) are not translated
    for name in ("getOpenFileName", "getOpenFileNames", "getSaveFileName"):
        static(QFileDialog, name, (1, 3))
    static(QFileDialog, "getExistingDirectory", (1,))
    # texts drawn by custom-made elements (errors panel, pages, home…)
    try:
        from PySide6.QtGui import QPainter
        orig_draw = QPainter.drawText
        if not getattr(orig_draw, "_i18n", False):
            def draw(self, *a):
                if a and isinstance(a[-1], str) and a[-1]:
                    a = a[:-1] + (_tx(a[-1]),)
                elif len(a) >= 3 and isinstance(a[2], str):   # drawText(rect, flags, text, …)
                    a = a[:2] + (_tx(a[2]),) + a[3:]
                return orig_draw(self, *a)
            draw._i18n = True
            QPainter.drawText = draw
    except Exception:  # noqa: BLE001
        pass


def _start_sweep(app) -> None:
    """Elements created or shown later in an already open window (rebuilt panels, labels shown
    later): the visible windows are swept regularly; only the texts still in French change."""
    from PySide6.QtCore import QTimer
    t = QTimer(app)
    t.setInterval(700)

    def sweep():
        try:
            for w in app.topLevelWidgets():
                if w.isVisible() and not getattr(w, "_i18n_skip", False):
                    translate_tree(w)
        except Exception:  # noqa: BLE001
            pass
    t.timeout.connect(sweep)
    t.start()
    _translators.append(t)
