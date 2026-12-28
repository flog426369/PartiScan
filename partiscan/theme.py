"""Application theme: the system one, light or dark.

Colours inspired by MuseScore 4 (neutral grey backgrounds, blue accent, flat controls with
rounded corners). The Fusion style gets an explicit palette and a common style sheet
(check boxes, input fields, menus, tabs…): both themes stay readable, and switching from
one to the other is complete.
"""
from __future__ import annotations

import os
import tempfile

ACCENT = "#2093fe"   # main colour (adjustable: Preferences ▸ Appearance)
ACCENTS = [("Bleu", "#2093fe"), ("Turquoise", "#14a3a3"), ("Vert", "#2e9d55"), ("Violet", "#7b5cd6"),
           ("Rose", "#d6489a"), ("Rouge", "#d64545"), ("Orange", "#e07a1f"), ("Graphite", "#5f6b7a")]
_ACC = [ACCENT]


def accent() -> str:
    return _ACC[0]


def accent_hover() -> str:
    from PySide6.QtGui import QColor
    return QColor(_ACC[0]).lighter(115).name()


def accent_pressed() -> str:
    from PySide6.QtGui import QColor
    return QColor(_ACC[0]).darker(115).name()

COLORS = {
    "dark": {"window": "#2d2d30", "panel": "#363638", "base": "#242427", "alt": "#2f2f33", "text": "#ebebeb",
             "dim": "#a0a0a6", "border": "#4a4a50", "button": "#46464b", "button_hover": "#55555b",
             "menu": "#323236", "select": "#2f5d8f", "disabled": "#76767c", "indicator": "#2b2b2e",
             # barres d'outils
             "bar": "#262b33", "bar_fg": "#e8eaed", "bar_hover": "#3a414d", "bar_hover_border": "#4b5563",
             "bar_sep": "#3d4450", "label_bg": "#3c3c3c", "label_fg": "#eeeeee"},
    "light": {"window": "#f5f5f6", "panel": "#e6e9ed", "base": "#ffffff", "alt": "#f3f4f6", "text": "#111132",
              "dim": "#5e6370", "border": "#c3c8d0", "button": "#dde1e7", "button_hover": "#cfd5dd",
              "menu": "#ffffff", "select": "#cfe4fb", "disabled": "#9aa0aa", "indicator": "#ffffff",
              "bar": "#e6e9ed", "bar_fg": "#1f2430", "bar_hover": "#d3d8df", "bar_hover_border": "#bcc3cc",
              "bar_sep": "#c3c8d0", "label_bg": "#dde1e7", "label_fg": "#1f2430"},
}
CURRENT = ["dark"]

# Status colours (same meaning everywhere, readable in both themes):
#   solid: dots, badges, filled buttons (white text on it); bg / fg / border: pills and banners
# type scale of the interface, in px (Qt's px are logical pixels: they follow the Windows / macOS
# display scaling). Every "font-size" of the windows takes one of these sizes (tests/test_theme_fonts.py).
FONT_SIZES = {"small": 11, "caption": 12, "text": 13, "subtitle": 15, "title": 17, "heading": 20}


STATUS = {
    "light": {
        "ok": {"solid": "#1a7f37", "bg": "#e3f4e8", "fg": "#1a6b32", "border": "#9fd8b0"},
        "warn": {"solid": "#d9730d", "bg": "#fff1dc", "fg": "#7a4100", "border": "#f0c48a"},
        "error": {"solid": "#e5484d", "bg": "#fdeaea", "fg": "#a3262a", "border": "#f3b0b2"},
        "info": {"solid": "#2093fe", "bg": "#e8f1ff", "fg": "#0b3a75", "border": "#9cc0f5"},
    },
    "dark": {
        "ok": {"solid": "#2e9d55", "bg": "#1d3326", "fg": "#86d9a2", "border": "#2f5a3d"},
        "warn": {"solid": "#e0841f", "bg": "#3a2a17", "fg": "#f5b971", "border": "#6b4a22"},
        "error": {"solid": "#e5484d", "bg": "#3d1f21", "fg": "#f19a9d", "border": "#6e2f33"},
        "info": {"solid": "#2093fe", "bg": "#1d2b40", "fg": "#9cc5ff", "border": "#2f4d78"},
    },
}


def status(kind: str) -> dict:
    """Colours of a status ("ok", "warn", "error", "info") in the current theme."""
    return STATUS[CURRENT[0]][kind]


def pill_css(kind: str) -> str:
    """Style sheet of a status pill (rounded label)."""
    s = status(kind)
    return f"background:{s['bg']};color:{s['fg']};"


def colors() -> dict:
    return COLORS[CURRENT[0]]


def _system_is_dark(app) -> bool:
    from PySide6.QtCore import Qt
    try:
        cs = app.styleHints().colorScheme()
        if cs == Qt.ColorScheme.Dark:
            return True
        if cs == Qt.ColorScheme.Light:
            return False
    except Exception:  # noqa: BLE001
        pass
    w = app.palette().window().color()
    return w.lightness() < 128


def _palette(c: dict):
    from PySide6.QtGui import QColor, QPalette
    p = QPalette()
    R, G = QPalette.ColorRole, QPalette.ColorGroup
    for role, key in ((R.Window, "window"), (R.WindowText, "text"), (R.Base, "base"), (R.AlternateBase, "alt"),
                      (R.ToolTipBase, "menu"), (R.ToolTipText, "text"), (R.Text, "text"), (R.Button, "button"),
                      (R.ButtonText, "text"), (R.PlaceholderText, "dim"), (R.Light, "button_hover"),
                      (R.Midlight, "button"), (R.Mid, "border"), (R.Dark, "border"), (R.Shadow, "border")):
        p.setColor(role, QColor(c[key]))
    p.setColor(R.Highlight, QColor(accent()))
    p.setColor(R.HighlightedText, QColor("#ffffff"))
    p.setColor(R.Link, QColor(accent()))
    p.setColor(R.BrightText, QColor("#ff5c5c"))
    for role in (R.WindowText, R.Text, R.ButtonText):
        p.setColor(G.Disabled, role, QColor(c["disabled"]))
    return p


def _icons_dir(c: dict) -> str:
    """Small SVG images of the checked boxes, radio buttons and arrows (Qt style sheets can only
    draw them from files)."""
    d = os.path.join(tempfile.gettempdir(), "partiscan_theme_" + CURRENT[0])
    # outside the temporary folder: a cleaner emptying it during the session took the arrows and boxes
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
    d2 = os.path.join(base, "PartiScan", "theme_" + CURRENT[0])
    try:
        os.makedirs(d2, exist_ok=True)
        d = d2
    except OSError:
        pass
    os.makedirs(d, exist_ok=True)
    fg = c["text"]
    files = {
        "check.svg": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M3.5 8.5l3 3 6-7" '
                     'fill="none" stroke="#ffffff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
        "dot.svg": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><circle cx="8" cy="8" r="3.5" '
                   'fill="#ffffff"/></svg>',
        "up.svg": f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 6"><path d="M1 5l4-4 4 4" fill="none" '
                  f'stroke="{fg}" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/></svg>',
        "down.svg": f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 6"><path d="M1 1l4 4 4-4" fill="none" '
                    f'stroke="{fg}" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    }
    for name, svg in files.items():
        path = os.path.join(d, name)
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(svg)
        except OSError:
            pass
    return d.replace("\\", "/")


def stylesheet(c: dict) -> str:
    d = _icons_dir(c)
    ACCENT = accent()
    HOVER = accent_hover()
    return f"""
QToolTip {{ background:{c['menu']}; color:{c['text']}; border:1px solid {c['border']}; padding:4px 6px; }}
QMenuBar {{ background:{c['window']}; color:{c['text']}; }}
QMenuBar {{ padding:2px 4px; font-size:10.2pt; }}
QMenuBar::item {{ padding:6px 11px; background:transparent; border-radius:3px; }}
QMenuBar::item:selected {{ background:{c['button']}; }}
QMenu {{ background:{c['menu']}; color:{c['text']}; border:1px solid {c['border']}; padding:4px; font-size:10.2pt; }}
QMenu::item {{ padding:6px 26px 6px 24px; border-radius:3px; }}
QMenu::item:selected {{ background:{ACCENT}; color:#ffffff; }}
QMenu::item:disabled {{ color:{c['disabled']}; }}
QMenu::separator {{ height:1px; background:{c['border']}; margin:4px 8px; }}
QDialog, QMainWindow {{ background:{c['window']}; }}
QDockWidget {{ color:{c['text']}; }}
QDockWidget::title {{ background:{c['panel']}; padding:4px 6px; }}
QTabWidget::pane {{ border:1px solid {c['border']}; border-radius:4px; top:-1px; background:{c['window']}; }}
QTabBar::tab {{ background:transparent; color:{c['dim']}; padding:6px 12px; border:0;
               border-bottom:2px solid transparent; }}
QTabBar::tab:selected {{ color:{c['text']}; border-bottom:2px solid {ACCENT}; }}
QTabBar::tab:hover {{ color:{c['text']}; }}
QPushButton {{ background:{c['button']}; color:{c['text']}; border:1px solid {c['border']}; border-radius:4px;
              padding:5px 14px; min-height:18px; }}
QPushButton:hover {{ background:{c['button_hover']}; }}
QPushButton:disabled {{ color:{c['disabled']}; }}
QPushButton:default, QPushButton#primary {{ background:{ACCENT}; border-color:{ACCENT}; color:#ffffff; }}
QPushButton:default:hover, QPushButton#primary:hover {{ background:{HOVER}; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{
    background:{c['base']}; color:{c['text']}; border:1px solid {c['border']}; border-radius:4px;
    padding:3px 6px; selection-background-color:{ACCENT}; selection-color:#ffffff; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus,
QTextEdit:focus {{ border-color:{ACCENT}; }}
QSpinBox, QDoubleSpinBox {{ padding-right:18px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button {{ subcontrol-origin:border; subcontrol-position:top right;
    width:16px; border:0; border-left:1px solid {c['border']}; border-top-right-radius:4px; }}
QSpinBox::down-button, QDoubleSpinBox::down-button {{ subcontrol-origin:border; subcontrol-position:bottom right;
    width:16px; border:0; border-left:1px solid {c['border']}; border-bottom-right-radius:4px; }}
QSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::up-button:hover,
QDoubleSpinBox::down-button:hover {{ background:{c['button']}; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image:url({d}/up.svg); width:8px; height:5px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image:url({d}/down.svg); width:8px; height:5px; }}
QComboBox {{ padding-right:22px; }}
QComboBox::drop-down {{ border:0; width:20px; }}
QComboBox::down-arrow {{ image:url({d}/down.svg); width:9px; height:6px; }}
QComboBox QAbstractItemView {{ background:{c['menu']}; color:{c['text']}; border:1px solid {c['border']};
    selection-background-color:{ACCENT}; selection-color:#ffffff; outline:0; }}
QCheckBox, QRadioButton {{ color:{c['text']}; spacing:7px; }}
QCheckBox::indicator, QRadioButton::indicator {{ width:15px; height:15px; background:{c['indicator']};
    border:1px solid {c['border']}; }}
QCheckBox::indicator {{ border-radius:3px; }}
QRadioButton::indicator {{ border-radius:8px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color:{ACCENT}; }}
QCheckBox::indicator:checked {{ background:{ACCENT}; border-color:{ACCENT}; image:url({d}/check.svg); }}
QRadioButton::indicator:checked {{ background:{ACCENT}; border-color:{ACCENT}; image:url({d}/dot.svg); }}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{ background:{c['panel']}; }}
QListWidget, QTreeWidget, QTableWidget, QListView, QTreeView, QTableView {{ background:{c['base']};
    color:{c['text']}; border:1px solid {c['border']}; border-radius:4px; alternate-background-color:{c['alt']}; }}
QListWidget::item:selected, QTableWidget::item:selected, QTreeWidget::item:selected {{ background:{c['select']};
    color:{c['text']}; }}
QHeaderView::section {{ background:{c['panel']}; color:{c['text']}; border:0; border-right:1px solid {c['border']};
    padding:4px 6px; }}
QScrollBar:vertical {{ background:transparent; width:10px; margin:0; }}
QScrollBar:horizontal {{ background:transparent; height:10px; margin:0; }}
QScrollBar::handle {{ background:{c['button_hover']}; border-radius:4px; min-height:24px; min-width:24px; }}
QScrollBar::handle:hover {{ background:{c['dim']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width:0; height:0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background:transparent; }}
QGroupBox {{ border:1px solid {c['border']}; border-radius:4px; margin-top:10px; padding-top:6px; }}
QGroupBox::title {{ subcontrol-origin:margin; left:8px; padding:0 4px; color:{c['text']}; }}
QLabel#hint {{ color:{c['dim']}; }}
QSplitter::handle {{ background:{c['panel']}; }}
QStatusBar {{ background:{c['panel']}; color:{c['dim']}; }}
"""


def resolve(app, mode: str) -> str:
    if mode in ("light", "dark"):
        return mode
    return "dark" if _system_is_dark(app) else "light"


def apply(app, mode: str, color: str | None = None) -> None:
    """mode: "system", "light" or "dark"; color: main colour (#rrggbb)."""
    from PySide6.QtGui import QColor
    if color and QColor(color).isValid():
        _ACC[0] = QColor(color).name()
    from PySide6.QtCore import Qt
    try:  # Windows title bar and native boxes
        app.styleHints().setColorScheme({"light": Qt.ColorScheme.Light, "dark": Qt.ColorScheme.Dark}.get(
            mode, Qt.ColorScheme.Unknown))
    except Exception:  # noqa: BLE001
        pass
    CURRENT[0] = resolve(app, mode)
    c = colors()
    # slightly larger interface (look close to Dorico): text at least 10 pt
    try:
        f = app.font()
        if 0 < f.pointSizeF() < 10:
            f.setPointSizeF(10)
            app.setFont(f)
    except Exception:  # noqa: BLE001
        pass
    app.setPalette(_palette(c))
    app.setStyleSheet(stylesheet(c))
