"""PartiScan main window."""
from __future__ import annotations

import copy
import json
import os
from fractions import Fraction
import time
import traceback

import numpy as np

from ..platform_keys import for_os
from PySide6.QtCore import QItemSelectionModel, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QColor, QCursor, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QListView, QApplication, QDialog, QDockWidget, QFileDialog, QHBoxLayout,
                               QComboBox, QDialogButtonBox, QFrame, QInputDialog, QToolButton,
                               QLabel, QListWidgetItem, QMainWindow, QMenu, QMessageBox,
                               QProgressDialog, QSplitter, QStackedWidget, QVBoxLayout, QWidget)

from .. import __version__
from .. import collection, crashlog
from ..editing import Editor
from ..midi_export import export_midi
from ..model import FREE_TIME, TYPE_LABELS_FR, renumber, time_text
from ..musicxml_export import save_musicxml
from ..musicxml_import import load_musicxml
from ..omr.image import IMAGE_EXTS
from ..project import PROJECT_EXT, Project
from . import dialogs, project_start
from .icons import icon
from .toolbars import OBJECT_TOOLS as OBJECT_TOOLS_LABELS, NoteToolbar, ObjectToolbar, SelectionBar
from .layout_dialogs import DictionariesDialog, InstrumentsDialog
from .page_view import PageView
from .player import Player
from . import score_view as sv
from .score_view import ScoreView
from ..keymap import Keymap
from .ask import ask

ZOOM_MAX = 120  # Verovio scale of the recognised score displayed at "200%" (100% = 60)
# operations applied to each element of a multiple selection
MULTI_OPS = {"set_duration", "toggle_dot", "toggle_rest", "set_accidental", "move_pitch", "toggle_articulation",
             "set_tremolo", "set_voice", "delete", "set_dynamic", "toggle_tie", "move_chromatic", "set_grace",
             "set_notehead"}
NOTEHEAD_MENU = [("", "Normale"), ("x", "Croix"), ("diamond", "Losange"), ("square", "Carrée"),
                 ("triangle", "Triangle"), ("slash", "Barre oblique")]
ARTICULATIONS = ("accent", "staccato", "tenuto", "marcato", "staccatissimo")
TUPLETS = [(3, 2, "Triolet (3:2)"), (2, 3, "Duolet (2:3)"), (4, 3, "Quartolet (4:3)"), (5, 4, "Quintolet (5:4)"),
           (6, 4, "Sextolet (6:4)"), (7, 4, "Septolet (7:4)"), (9, 8, "Nonolet (9:8)")]


def _tr(text: str) -> str:
    """Interface text in the chosen language (texts given to Qt constructors, not hooked)."""
    from ..i18n import tr
    return tr(text)


def _tr_issue(text: str) -> str:
    """Error description "Flûte — mesure 3, voix 1 : trop longue (…)": both halves translated."""
    head, sep, body = text.partition(" : ")
    if not sep or _tr(head) == head:
        return _tr(text)
    return f"{_tr(head)}: {_tr(body)}"


def qimage_to_gray(img):
    """QImage → greyscale numpy array (uint8)."""
    from PySide6.QtGui import QImage
    g = img.convertToFormat(QImage.Format_Grayscale8)
    w, h, bpl = g.width(), g.height(), g.bytesPerLine()
    arr = np.frombuffer(g.constBits(), np.uint8, count=bpl * h).reshape(h, bpl)[:, :w]
    return arr.copy()


# (display order; "homr": HOMR reads everything, PartiScan takes the measures it does not read; "mixte":
# PartiScan reads everything, HOMR re-reads the wrong measures)
# entries of the menus moved in 0.60.1 (shortcuts chosen by right-click follow them): (former path, new path)
MOVED_ENTRIES = tuple(
    [(f"menu:Notation/{t}", f"menu:Notation/Mesures/{t}") for t in
     ("Insérer une mesure vide après", "Supprimer la mesure (toutes les portées)", "Remplacer par une pause de mesure",
      "Pause de plusieurs mesures…")]
    + [(f"menu:Notation/{t}", f"menu:Notation/Clé, armure, chiffrage/{t}") for t in
       ("Clé…", "Armure…", "Chiffrage…", "Chiffrage initial et anacrouse…")]
    + [("menu:Notation/Barre de mesure/", "menu:Notation/Barres et reprises/"),
       ("menu:Notation/Volta (", "menu:Notation/Barres et reprises/Volta (")]
    + [(f"menu:Édition/{t}", f"menu:Édition/Portées/{t}") for t in
       ("Réaligner les parties sur les systèmes", "Réaligner les parties sur les notes sélectionnées…",
        "Aligner les parties sur les repères…", "Décaler les mesures…", "Séparer 2 instruments…")]
    + [(f"menu:Affichage/{t}", f"menu:Affichage/Zoom/{t}") for t in
       ("Agrandir la partition", "Réduire la partition", "Afficher toute la page reconnue",
        "Ajuster l'original à la largeur", "Même zoom pour l'original et la partition reconnue")]
    + [(f"menu:Affichage/{t}", f"menu:Affichage/Disposition/{t}") for t in
       ("Conserver la mise en page d'origine", "Partition reconnue sur une seule ligne (défilement horizontal)",
        "Mesures alignées sur l'original (même largeur)", "Partition reconnue agrandie")]
    + [("menu:Édition/Parties/", "menu:Édition/Portées/"),
       ("menu:Affichage/Volet Partition à droite", "menu:Affichage/Volet Partition/Volet Partition à droite"),
       ("menu:Affichage/Afficher l'image restaurée par le réseau", "menu:Affichage/Image restaurée"),
       ("menu:Affichage/Afficher la reconnaissance sur l'original", "menu:Affichage/Reconnaissance sur l'original"),
       ("menu:Notes/Réplique (petites notes)", "menu:Notes/Petites notes de réplique"),
       ("menu:Reconnaissance/Statistiques de reconnaissance…", "menu:Fichier/Statistiques…"),
       ("menu:Export/Enregistrer le projet", "menu:Fichier/Enregistrer le projet"),
       ("menu:Fichier/Coller une copie d'écran", "menu:Source/Coller une copie d'écran")])

ENGINE_CHOICES = (("homr", "HOMR/PS — gravures anciennes ou de moindre qualité (par défaut)"),
                  ("mixte", "PS/HOMR — gravure moderne"),
                  ("partiscan", "PS seulement — rapide"),
                  ("homr_pure", "HOMR seul — parties séparées uniquement (essai)"))
ENGINE_SHORT = {"homr": "HOMR/PS", "mixte": "PS/HOMR", "partiscan": "PS seulement", "homr_pure": "HOMR seul"}
# "homr_pure": every staff line as HOMR reads it, without PartiScan's safeguards and rules (separate parts;
# a full score is read as HOMR/PS)


def SP_auto_page_job():
    from .. import source_prep as SP
    return SP.auto_page_job



def _sc_readable(seq: str) -> str:
    """Readable shortcut ("Shift+R then 3") in the interface language, or "none"."""
    from .shortcut_dialog import readable
    return readable(seq)


def i18n_is_text(text: str, *french: str) -> bool:
    from ..i18n import is_text
    return is_text(text, *french)


def _atext(a) -> str:
    """Original (French) text of a menu entry, even when displayed translated."""
    from ..i18n import action_text
    return action_text(a)

class _ModeStack(QStackedWidget):
    """Modes of the window: the smallest width is that of the displayed mode (a plain stack takes that of
    the widest one, the home page, and leaves no room for the Score panel in a small window)."""

    def minimumSizeHint(self):  # noqa: N802
        w = self.currentWidget()
        return w.minimumSizeHint() if w is not None else super().minimumSizeHint()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings("PartiScan", "PartiScan")
        from .toasts import install as _toasts
        _toasts(self)   # status bar messages: bubbles that fade away
        try:
            from .. import parallel_read
            parallel_read.USER_MAX[0] = int(self.settings.value("parallel_pages", 0) or 0) or None
        except (TypeError, ValueError):
            pass
        from .. import accel as _AC
        _AC.set_gpu(str(self.settings.value("use_gpu", "true")).lower() in ("true", "1"))
        try:
            from ..omr import homr_reader as _HRG
            _HRG.set_gpu_homr(str(self.settings.value("homr_gpu", "false")).lower() in ("true", "1"))
        except Exception:  # noqa: BLE001
            pass
        from ..omr import symbol_net as _SN
        _SN.set_model(str(self.settings.value("net_file", "") or ""))
        from ..omr import homr_reader as _HR
        _HR.set_enabled(str(self.settings.value("homr_reread", "true")).lower() in ("true", "1"))
        from .. import musicxml_export as _MX
        _MX.set_export_options(*(str(self.settings.value(k, "true")).lower() in ("true", "1")
                                 for k in ("export_pad", "export_trim", "export_staves", "export_hide")))
        _MX.set_names_language(str(self.settings.value("export_names_lang", "fr") or "fr"))
        from ..omr import restore as _R
        _R.set_lowres_model(str(self.settings.value("lowres_file", "") or ""))
        self._load_rules_off()
        self.project = Project()
        self.editor = Editor(self.project.score)
        self.issues = []
        self._all_suspects = []
        from ..live_checks import LiveChecks
        self._live_checks = LiveChecks()
        self.suspects = []
        self.all_issues = []
        self.current_page = None
        self.bg = None  # background recognition
        self.player = Player(self, str(self.settings.value("playback/soundfont", "") or ""))
        self.player.position.connect(self._on_play_position)
        self.player.finished.connect(lambda: self.statusBar().showMessage("Lecture terminée", 3000))
        self.player.error.connect(lambda m: QMessageBox.warning(self, "Écoute", m))
        try:
            self.player.master = max(0.0, min(1.5, int(self.settings.value("playback/master", 100)) / 100))
        except (TypeError, ValueError):
            pass
        try:
            from ..playback import set_dynamic_range
            set_dynamic_range(int(self.settings.value("playback/dynamics", 100)) / 100)
        except (TypeError, ValueError):
            pass
        self.tempo = 100
        self._mixer = None

        self.setWindowIcon(_app_icon())
        self.resize(1500, 950)
        self.setAcceptDrops(True)
        self.keymap = Keymap.from_json(self.settings.value("keymap"))
        from ..instrument_rules import Rules
        self.instrument_rules = Rules.from_json(self.settings.value("instrument_rules"))
        self._key_actions = {}
        self.pending = None          # object to place at the next click (nothing was selected)
        self.rest_input = False      # insert mode: entering rests
        self.grace_input = ""        # insert mode: grace notes ("slash" slashed, "appo")
        self._build_ui()
        self._build_actions()
        self._install_titlebar()
        self._build_toolbar()
        self._build_modes()
        from .tour import Tours
        self.tours = Tours(self)   # guided tours (first launch, first opening of each mode)
        self._install_shortcut_editing()
        self._restore_settings()
        self._update_title()
        self.refresh()
        self.set_mode("edition" if self.project.score.parts else ("source" if self.project.pages else "home"),
                      force=True)

    # ================================================================ interface
    def menuBar(self):  # noqa: N802
        """Menu bar: placed in the title bar (setMenuWidget), kept here."""
        mb = self.__dict__.get("_menubar_w")
        if mb is None:
            from PySide6.QtWidgets import QMenuBar
            mb = self._menubar_w = QMenuBar()
            mb.setNativeMenuBar(False)
        return mb

    def _install_titlebar(self):
        """Menus in the title bar, like MuseScore: frameless window (custom bar), unless Preferences ▸
        Display ▸ "Windows title bar"."""
        from .titlebar import TitleBar
        custom = str(self.settings.value("native_titlebar", "false")).lower() not in ("true", "1")
        self.titlebar = TitleBar(self, self.menuBar(), custom)
        self.setMenuWidget(self.titlebar)
        if custom:
            self.setWindowFlags(self.windowFlags() | Qt.FramelessWindowHint)
            from .titlebar import make_grips
            self._grips = make_grips(self)   # resize borders (frameless window)

    def _build_ui(self):
        self.page_view = PageView()
        self.page_view.setToolTip("Original : Ctrl+molette pour zoomer, glisser pour déplacer, clic pour sélectionner")
        self.page_view.zoom_limit = self._page_zoom_limit
        self.page_view.element_clicked.connect(lambda eid: (self.select(eid, scroll_score=True, from_page=True),
                                                            self._clicked_for_sound(eid)))
        self.page_view.context_requested.connect(self._page_context)
        self.page_view.alt_clicked.connect(self._page_alt_click)
        self.page_view.ctrl_clicked.connect(lambda eid: (self.editor.toggle_in_selection(eid),
                                                         self._show_selection(True, True)))
        self.page_view.shift_clicked.connect(lambda eid: (self.editor.extend_to(eid), self._show_selection(True, True)))
        self.page_view.double_clicked.connect(self._page_double_click)
        self.score_view = ScoreView()
        # queue: processed after the web engine returns (a dialog or a menu opened during its internal call
        # crashed Qt)
        self.score_view.command.connect(self._on_score_command, Qt.QueuedConnection)
        self.score_view.resized.connect(self._score_resized)
        top = QWidget()
        tl = QVBoxLayout(top)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(0)
        self.page_label = QLabel("  Original")
        from ..theme import colors as _tc
        self.page_label.setStyleSheet(f"background:{_tc()['label_bg']};color:{_tc()['label_fg']};padding:3px;")
        hrow = QHBoxLayout()
        hrow.setContentsMargins(0, 0, 0, 0)
        hrow.setSpacing(0)
        hrow.addWidget(self.page_label, 1)
        self._orig_header = QWidget()
        self._orig_header.setLayout(hrow)
        self._orig_header.hide()   # page and help: mode bar and tooltip ("Restored image": Display panel)
        tl.addWidget(self._orig_header)
        tl.addWidget(self.page_view)
        bottom = QWidget()
        bl = QVBoxLayout(bottom)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(0)
        # [note tools | score | other objects], then the selection bar at the bottom
        self.selection_bar = SelectionBar()
        self.selection_bar.set_grid(str(self.settings.value("rhythm_grid", "eighth")))
        self.selection_bar.grid_changed.connect(lambda g: self.settings.setValue("rhythm_grid", g))
        self.selection_bar.zoom_changed.connect(self._zoom_slider)
        self.selection_bar.zoom_button.connect(lambda k: {"in": self.zoom_in_act, "out": self.zoom_out_act,
                                                   "fit": self.zoom_fit_act}[k].trigger())
        self.selection_bar.zoom_button_right.connect(lambda k: self._menu_entry_shortcut(
            {"in": self.zoom_in_act, "out": self.zoom_out_act, "fit": self.zoom_fit_act}[k], self._view_menu))
        from .lyrics_bar import LyricsBar
        self.lyrics_bar = LyricsBar()
        self.lyrics_bar.commit.connect(self._lyric_commit)
        self.lyrics_bar.closed.connect(self._lyrics_close)
        self.lyrics_bar.verse.valueChanged.connect(lambda _v: self._lyric_show())
        self._lyric_target = None
        bl.addWidget(self.lyrics_bar)
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        self.note_bar = NoteToolbar()
        self.note_bar.action.connect(self._note_tool)
        self.note_bar.set_shortcuts(self.keymap)
        self.note_bar.shortcut_request.connect(self._button_shortcut)
        self.object_bar = ObjectToolbar()
        self.object_bar.shortcut_request.connect(lambda n: self._edit_user_shortcut(
            "panelopen:" + n, dict(OBJECT_TOOLS_LABELS).get(n, n) + " (ouvrir le menu)"))
        self.object_bar.panel.connect(self._object_panel)
        # side bars in a scrolling area: the editing area can shrink (more room for the original above)
        # without the bars imposing their height
        def _vscroll(bar):
            from PySide6.QtWidgets import QFrame as _QF, QScrollArea as _QSA
            sa = _QSA()
            sa.setWidget(bar)
            sa.setWidgetResizable(True)
            sa.setFrameShape(_QF.NoFrame)
            sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            sa.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            sa.verticalScrollBar().setStyleSheet("QScrollBar:vertical{width:6px;}")
            sa.setFixedWidth(bar.sizeHint().width() + 6)
            sa.setMinimumHeight(120)
            return sa
        rl.addWidget(_vscroll(self.note_bar))
        rl.addWidget(self.score_view, 1)
        rl.addWidget(_vscroll(self.object_bar))
        # veil over the recognised score: page being recognised / not transcribed
        from .background_read import PageOverlay
        self.page_overlay = PageOverlay(row)
        self.page_overlay.target = self.score_view
        self.page_overlay.stop_clicked.connect(self.stop_background_read)
        self.page_overlay.read_clicked.connect(lambda: self.current_page is not None
                                               and self.read_command([self.current_page]))
        self.score_view.installEventFilter(self)
        bl.addWidget(row, 1)
        bl.addWidget(self.selection_bar)
        # playback: play, stop, from the start, speed, mixer
        from .transport import TransportBar
        from ..theme import colors as _colors
        self.transport = TransportBar(color=_colors()["text"])
        # (Play does nothing during playback: a second click on it, made while the first one is being answered,
        # must not stop it)
        self.transport.play_clicked.connect(lambda: self.player.playing or self.play())
        self.transport.stop_clicked.connect(self.player.stop)
        self.player.stop_click.buttons.append(self.transport.stop_b)
        self.transport.start_clicked.connect(lambda: self.play(from_start=True))
        self.transport.mixer_clicked.connect(self.show_mixer)
        try:
            self.transport.speed.setValue(int(self.settings.value("playback/speed", 100)))
        except (TypeError, ValueError):
            pass
        self.transport.speed_changed.connect(self._play_speed)
        try:
            fx_ = int(self.settings.value("playback/fixed", 0) or 0)
        except (TypeError, ValueError):
            fx_ = 0
        if fx_:
            self.transport.fixed.setValue(fx_)
            self.transport.fixed_box.setChecked(True)
            self.player.fixed_tempo = fx_
        self.transport.fixed_changed.connect(self._play_fixed)
        self.player.clock.connect(lambda t: self.player.playing and getattr(self.player, "perf", None) is not None
                                  and self.transport.set_tempo(self.player.perf.bpm_at(t)))
        # (placed in the bar of Corrections mode, at the top right before the search)
        self.player.state.connect(self.transport.set_playing)
        self.player.clock.connect(self.transport.set_time)
        self.splitter = QSplitter(Qt.Vertical)
        self.splitter.addWidget(top)
        self.splitter.addWidget(bottom)
        self.splitter.setSizes([380, 560])
        self.splitter.splitterMoved.connect(lambda *_: self._save_split())
        self.setCentralWidget(self.splitter)
        self.selection_bar.layout_changed.connect(self.set_view_layout)
        self.set_view_layout(str(self.settings.value("view_layout", "stacked")), init=True)

        # pages
        from .page_list import PagesList
        self.pages_list = PagesList()
        self.pages_list.setIconSize(QSize(110, 150))
        self.pages_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.pages_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.pages_list.customContextMenuRequested.connect(self._pages_menu)
        self.pages_list.itemClicked.connect(self._page_clicked)
        self.pages_list.viewport().installEventFilter(self)   # click on an already selected page
        self.pages_list.installEventFilter(self)   # Delete key: delete the selected pages
        # pages reordered by drag and drop (the read measures follow their pages)
        self.pages_list.setDragDropMode(QAbstractItemView.InternalMove)
        self.pages_list.setDefaultDropAction(Qt.MoveAction)
        self.pages_list.model().rowsMoved.connect(lambda *a: QTimer.singleShot(0, self._pages_dragged))
        from .pages_panel import NotificationButton, PageDelegate, read_button
        from .score_panel import PagesSummary, PanelTitle
        self.page_delegate = PageDelegate(self.pages_list)
        self.pages_list.setItemDelegate(self.page_delegate)
        # reduced list, or thumbnails as cards on one or several columns depending on the panel width
        self.pages_list.set_rows(False)
        self.pages_list.setResizeMode(QListView.Adjust)
        self.pages_list.preview_of = self._page_preview
        self.pages_list.docked_right = self._panel_on_right
        self.pages_list.group_clicked.connect(self._toggle_group)
        self.pages_list.restore_clicked.connect(self._restore_aside)
        self.pages_list.opened.connect(self._open_page_no)
        self.pages_list.badge_clicked.connect(lambda i, key: self.open_state(key, i))
        self.pages_list.badge_tip = self._badge_tip
        self.pages_list.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.pages_list.setMouseTracking(True)
        self.pages_list.setFrameShape(QFrame.NoFrame)
        self.pages_list.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        pw = QWidget()
        pl = QVBoxLayout(pw)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(0)
        self.read_button = read_button(pw, [
            ("Lire toutes les pages", self.reread_all),
            ("Lire à partir de la page sélectionnée", self.read_from_selected),
            ("Lire les pages sélectionnées", self.read_selected),
            ("Lire les pages non lues", self.read_unread)], self.read_unread)
        self.read_button.hide()
        self.notif_button = NotificationButton(pw)   # (put in the top row by the mode bars)
        self.notif_button.hide()
        self.pages_summary = PagesSummary(self.page_delegate, pw)
        self.pages_summary.step_clicked.connect(self.panel_step)
        self.pages_summary.stop_clicked.connect(self.stop_background_read)
        self.pages_summary.aside_clicked.connect(self._show_aside)
        self.pages_summary.narrow_changed.connect(lambda: QTimer.singleShot(0, self._refresh_checks))
        top = QWidget()      # first tab: progress and pages
        tl_ = QVBoxLayout(top)
        tl_.setContentsMargins(0, 0, 0, 0)
        tl_.setSpacing(0)
        tl_.addWidget(self.pages_summary)
        tl_.addWidget(self.pages_list, 1)
        self.panel_stack = QStackedWidget()
        self.panel_stack.addWidget(top)
        pl.addWidget(self.panel_stack, 1)
        pl.addWidget(self.pages_summary.foot)       # (the same under both tabs)
        # Score panel: at the left or at the right of the score (a column of pages would not fit elsewhere)
        self.pages_dock = QDockWidget("Partition", self)
        self.pages_dock.setObjectName("pages")
        self.pages_dock.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)
        self.pages_dock.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetClosable)
        self.pages_title = PanelTitle(self.pages_dock)
        self.legend_button = self.pages_title.legend_b
        self.pages_title.tab_clicked.connect(self.show_panel_tab)
        self.pages_title.view_clicked.connect(self._toggle_pages_view)
        self.pages_title.legend_clicked.connect(self._show_legend)
        self.pages_title.info_clicked.connect(lambda: self.edit_info())
        self.pages_title.menu_asked.connect(self._panel_menu)
        self.pages_dock.setTitleBarWidget(self.pages_title)
        self.pages_dock.setWidget(pw)
        self._pages_hidden = str(self.settings.value("pages_hidden", "false")).lower() in ("true", "1")
        self.addDockWidget(Qt.LeftDockWidgetArea, self.pages_dock)
        self.pages_dock.dockLocationChanged.connect(lambda _a: self._panel_moved())
        self.pages_dock.topLevelChanged.connect(self._panel_dragged)
        self.pages_dock.visibilityChanged.connect(lambda _v: QTimer.singleShot(0, self._refresh_checks))

        # measures to correct: second tab of the Score panel in Corrections mode
        from .issues_panel import IssueList
        self.timing_list = IssueList()
        self.timing_list.itemActivated.connect(self._timing_activated)
        self.timing_list.itemClicked.connect(self._timing_activated)
        self.timing_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.timing_list.customContextMenuRequested.connect(self._issue_list_menu)
        tw = QWidget()
        tlay = QVBoxLayout(tw)
        tlay.setContentsMargins(0, 0, 0, 0)
        tlay.setSpacing(0)
        # sort (hidden) and filter
        self.timing_filter = QComboBox()
        self.timing_filter.setToolTip("Types d'erreurs affichés (nombre de mesures)")
        self.timing_filter.setStyleSheet("font-size:13px;")
        self.timing_filter.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.timing_filter.setMinimumContentsLength(8)
        from ..score_checks import KIND_LABELS   # (texts written again with their numbers: _fill_issue_list)
        for key in ("", "rhythm", "*", "repeated_accidental", "accidentals", "monophonic", "range", "length",
                    "time_signature"):
            self.timing_filter.addItem(KIND_LABELS.get(key, ""), key)
        self.timing_filter.setCurrentIndex(0)   # always "all" at launch (a kept filter hid errors)
        self.timing_filter.currentIndexChanged.connect(self._timing_filter_changed)
        fl_ = QHBoxLayout()
        fl_.setContentsMargins(8, 7, 8, 7)
        fl_.addWidget(self.timing_filter)
        tlay.addLayout(fl_)
        tlay.addWidget(self.timing_list, 1)
        self.timing_dock = QDockWidget("Erreurs", self)
        self.timing_dock.setObjectName("timing_left")  # new location: the old layout does not apply
        self.timing_dock.installEventFilter(self)       # (closed: the list goes back to its tab)
        self._issues_tw = tw
        self._issues_detached = False
        self.panel_stack.addWidget(tw)
        self.timing_dock.setWidget(QWidget())       # (empty while the list is in the panel)
        self.addDockWidget(Qt.LeftDockWidgetArea, self.timing_dock)
        self.splitDockWidget(self.pages_dock, self.timing_dock, Qt.Vertical)
        self.resizeDocks([self.pages_dock, self.timing_dock], [520, 260], Qt.Vertical)
        self.resizeDocks([self.pages_dock], [170], Qt.Horizontal)
        self.insert_mode = False
        self.input_dtype, self.input_dots = "quarter", 0
        self._tuplet_tid = None      # Verovio identifier of the clicked tuplet (highlighting)
        self._attr_display = None    # clicked clef / key signature / time signature (highlighting)
        self._dir_display = None     # clicked marking (highlighting)
        self.statusBar().showMessage("Prêt")

    def _kact(self, menu, action, text, slot):
        """Menu entry whose displayed shortcut follows the shortcut model."""
        a = self._act(menu, text, slot)
        a.setProperty("km", action)
        self._key_actions[action] = (a, text)
        self._refresh_key_labels(only=action)
        return a

    def show_shortcuts(self):
        """Help ▸ Keyboard shortcuts: shortcuts in force (model, menus, fixed keys)."""
        from .shortcuts_help import ShortcutsDialog
        ShortcutsDialog(self).exec()

    def createPopupMenu(self):  # noqa: N802
        """Right-click on a toolbar: no "Errors" entry (tab of the Score panel); the Score panel through its
        own command."""
        m = super().createPopupMenu()
        if m is not None:
            for a in list(m.actions()):
                if a is self.pages_dock.toggleViewAction():
                    m.insertAction(a, self.pages_act)
                    m.removeAction(a)
        if m is not None:
            ta = self.timing_dock.toggleViewAction()
            for a in list(m.actions()):
                if a is ta:
                    m.removeAction(a)
        return m

    def _win_act(self, text, slot, shortcut):
        """Command without a menu entry, active in all modes through its shortcut (listed in Help ▸
        Keyboard shortcuts)."""
        a = QAction(text, self)
        a.setShortcut(QKeySequence(shortcut))
        a.setShortcutContext(Qt.WindowShortcut)
        a.triggered.connect(lambda *_: slot())
        self.addAction(a)
        return a

    def _add_staff_button(self):
        """Tool of the page shown that draws an undetected staff, or None (its button in the left bar of the
        Page tab follows it)."""
        sp = getattr(self, "structure_pane", None)
        b = getattr(getattr(sp, "dialog", None), "add_staff", None)
        try:
            return b if b is not None and sp.isVisible() and b.isEnabled() else None
        except RuntimeError:   # page closed in the meantime
            return None

    def _sync_recognition_menu(self):
        """Recognition menu about to open: tools of the page and commands of the whole score."""
        self._sync_add_staff_act()
        self._sync_page_sys_acts()
        # separate parts: no systems to correct on the page, their tools would never be of use
        systems = self._systems_layer() is not None or (self.project.score.kind or "") == "score" \
            or self.project.is_score_parts()
        for a in (self.add_staff_act, *self.page_sys_acts.values()):
            a.setVisible(systems)
        self.staves_header.setText("Portées et systèmes de la page" if systems else "Portées de la page")
        self.add_staff_act.setEnabled(self._add_staff_button() is not None)
        self.detect_act.setEnabled(bool(self._target_pages()))
        self.rules_now_act.setEnabled(bool(self.project.score.parts) and self.bg is None)
        self.parts_merge_act.setVisible(self.project.is_score_parts())

    def _release_recognition_menu(self):
        """Menu closed: the shortcuts answer again (with a message if there is nothing to do)."""
        if self.mode == "structure":
            for a in (self.add_staff_act, self.detect_act, self.rules_now_act):
                a.setEnabled(True)
            self.add_staff_act.setVisible(True)

    def _sync_add_staff_act(self):
        b = self._add_staff_button()
        a = self.add_staff_act
        a.blockSignals(True)
        a.setChecked(bool(b is not None and b.isChecked()))
        a.blockSignals(False)

    def _systems_layer(self):
        """Systems of the page drawn on the Page tab (left bar tools), or None."""
        sp = getattr(self, "structure_pane", None)
        dlg = getattr(sp, "dialog", None) if sp is not None else None
        return getattr(dlg, "systems_layer", None) if dlg is not None else None

    def _sync_page_sys_acts(self):
        """Recognition menu: the systems tools greyed as the buttons of the left bar."""
        lay = self._systems_layer()
        for k, a in getattr(self, "page_sys_acts", {}).items():
            b = lay.buttons.get(k) if lay is not None else None
            try:
                ok = b is not None and b.isEnabled()
            except RuntimeError:   # bar rebuilt in the meantime
                ok = False
            a.setEnabled(ok)
            if a.isCheckable():
                a.blockSignals(True)
                a.setChecked(bool(ok and lay.drawing))
                a.blockSignals(False)

    def _page_systems_tool(self, key: str):
        """Recognition menu: a systems tool of the Page tab (like its button)."""
        lay = self._systems_layer()
        if lay is None:
            self.statusBar().showMessage("Systèmes de la page : ouvrir d'abord l'onglet Page du mode Reconnaissance.",
                                         6000)
            return
        if key == "draw_system":
            lay.set_drawing(not lay.drawing)
        else:
            lay.action(key)

    def _toggle_add_staff(self, on=None):
        """Recognition menu: draw an undetected staff (like the bar button)."""
        b = self._add_staff_button()
        if b is None:
            self.statusBar().showMessage("Ajouter une portée : ouvrir d'abord les instruments d'une page (mode "
                                         "Reconnaissance, conducteur).", 6000)
            return
        b.setChecked(not b.isChecked())

    def _toggle_fullscreen(self, on=None):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def _build_source_menu(self, m):
        """Source mode menu: the commands of the mode bar, with their shortcuts."""
        from .source_tools import fill_split_menu
        sp = lambda: self.source_pane   # noqa: E731 (the panel is created after the menus)

        def pages():
            return sp().pages()
        # same actions as the window shortcuts (shortcut shown by Qt, active in every mode)
        m.addAction(self.open_act)
        m.addAction(self.capture_act)
        self._act(m, "Coller une copie d'écran (remplacer la partition)", lambda: self.paste_capture(replace=True))
        m.addSeparator()
        rot = m.addMenu("Pivoter")
        self._act(rot, "90° à gauche", lambda: self._rotate_pages(pages(), 1), "Ctrl+Alt+Left")
        self._act(rot, "90° à droite", lambda: self._rotate_pages(pages(), -1), "Ctrl+Alt+Right")
        self._act(rot, "Retourner (180°)", lambda: self._rotate_pages(pages(), 2))
        cut = m.addMenu("Découper (feuille à plusieurs pages)")
        fill_split_menu(cut, lambda how: self._split_pages(pages(), how),
                        QApplication.palette().windowText().color().name())
        self._act(m, "Supprimer les pages sélectionnées…", lambda: pages() and self._delete_pages(pages()))
        m.addSeparator()
        self._act(m, "Optimiser automatiquement", lambda: pages() and self.auto_prep_now(pages()), "Ctrl+Alt+O")
        self._act(m, "Optimiser toutes les pages", lambda: self.auto_prep_now(list(self.project.pages)))
        self._act(m, "Rétablir l'image d'origine", lambda: pages() and self.reset_prep(pages()))
        self.compare_act = self._act(m, "Avant / après (image d'origine)", lambda on: sp().compare_b.setChecked(on),
                                     "Ctrl+Alt+A", checkable=True)
        m.addSeparator()
        tools = m.addMenu("Outils")
        self.tool_actions = {}
        for key, label, sc in (("hand", "Main (déplacer la page)", "H"), ("crop", "Recadrer", "C"),
                               ("deskew", "Redresser (tracer un trait le long d'une portée)", "R"),
                               ("erase", "Gomme", "E"), ("line", "Trait", "L")):
            a = self._act(tools, label, lambda _=False, k=key: sp().strip.set_tool(k), sc, checkable=True)
            self.tool_actions[key] = a
        m.addSeparator()
        self._act(m, "Étape suivante : 2. Reconnaissance\tCtrl+Entrée", lambda: self.source_next())
        m.aboutToShow.connect(self._sync_source_menu)

    def _sync_source_menu(self):
        sp = self.source_pane
        self.compare_act.blockSignals(True)
        self.compare_act.setChecked(sp.compare_b.isChecked())
        self.compare_act.blockSignals(False)
        cur = sp.strip.tool()
        for k, a in self.tool_actions.items():
            a.setChecked(k == cur)

    def _build_export_menu(self, m):
        """Export mode menu: the commands of the Export page."""
        ep = lambda: self.export_pane   # noqa: E731
        # same actions as the window shortcuts (shortcut shown by Qt, active in every mode)
        m.addAction(self.xml_act)
        self._act(m, "Exporter en MIDI…", self.export_midi)
        m.addSeparator()
        for a_ in (self.dorico_act, self.mscore_act, self.sibelius_act, self.ms_act):
            m.addAction(a_)
        m.addSeparator()
        self.exp_per_part_act = self._act(m, "Un fichier par partie", lambda on: ep().per_part.setChecked(on),
                                          checkable=True)
        self._act(m, "Ajouter un mouvement", lambda: ep()._add_section())
        parts = m.addMenu("Parties exportées")
        self._act(parts, "Tout cocher", lambda: ep()._check_all(True))
        self._act(parts, "Tout décocher", lambda: ep()._check_all(False))
        m.addSeparator()

        def sync():
            for a, cb in ((self.exp_per_part_act, ep().per_part),):
                a.blockSignals(True)
                a.setChecked(cb.isChecked())
                a.blockSignals(False)
        m.aboutToShow.connect(sync)

    def _fill_edit_menu(self, e, ctx: bool = False):
        """Edit menu (menu bar), repeated as a submenu of the right-click (ctx)."""
        k = self._lact if ctx else self._kact
        if ctx:
            self._act(e, "Annuler\tCtrl+Z", self.undo)
            self._act(e, "Rétablir\tCtrl+Y", self.redo)
        else:
            self.undo_act = self._act(e, "Annuler", self.undo, "Ctrl+Z")
            self.redo_act = self._act(e, "Rétablir", self.redo, "Ctrl+Y")
            # also Ctrl+Shift+Z (Cmd+Shift+Z on macOS), as in the Systems window and most applications
            self.redo_act.setShortcuts([QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")])
            self.undo_act.setProperty("modes", "*")
            self.redo_act.setProperty("modes", "*")
            e.addSeparator()
            # Source and Recognition modes: selection of the panel's pages
            a_ = self._act(e, "Sélectionner toutes les pages", lambda: self.pages_list.selectAll())
            a_.setProperty("modes", "source,structure")
            a_ = self._act(e, "Désélectionner les pages",
                           lambda: (self.pages_list.clearSelection(),
                                    self.current_page is not None and self.show_page(self.current_page)))
            a_.setProperty("modes", "source,structure")
        e.addSeparator()
        k(e, "cut", "Couper", self.cut_passage)
        k(e, "copy", "Copier", self.copy_passage)
        k(e, "paste", "Coller", self.paste_passage)
        k(e, "repeat", "Répéter après", lambda: self.run(self.editor.repeat_event))
        k(e, "delete", "Supprimer", self.delete_selection)
        k(e, "delete_rest", "Supprimer en gardant un silence", lambda: self.delete_selection(True))
        e.addSeparator()
        self._act(e, "Désélectionner\tÉchap", lambda: self.select(None))
        self._act(e, "Filtre de sélection…", self.edit_filter)
        self._act(e, "Transposer…", self.transpose_any)
        e.addSeparator()
        if ctx:   # (menu bar: Notes menu)
            from . import menus as M
            M.fill_neighbour(self, e.addMenu("Vers un autre instrument"), True)
            M.fill_move(self, e, True)
            e.addSeparator()
        pm = e.addMenu("Portées")
        self._act(pm, "Réaligner les parties sur les systèmes", self.realign_on_systems)
        self._act(pm, "Réaligner les parties sur les notes sélectionnées…", self.align_parts_on_selection)
        self._act(pm, "Aligner les parties sur les repères…", self.align_on_rehearsals)
        pm.addSeparator()
        self._act(pm, "Décaler les mesures…", self.shift_measures)
        self._act(pm, "Séparer 2 instruments…", self.split_staff)

    def _lact(self, menu, action, text, slot):
        """Entry of an ephemeral menu, with the model's shortcut (not stored)."""
        sc = self.keymap.shortcut(action)
        a = self._act(menu, f"{text}\t{sc.replace(', ', ' puis ')}" if sc else text, slot)
        a.setProperty("km", action)
        return a

    def _refresh_key_labels(self, only=None):
        from .shortcuts_help import display_key
        for act, (a, text) in self._key_actions.items():
            if only and act != only:
                continue
            sc = display_key(self.keymap.shortcut(act))
            try:
                a.setText(f"{text}\t{sc}" if sc else text)
            except RuntimeError:
                pass  # entry of a destroyed menu

    def _build_toolbar(self):
        """Command bar under the menus, dark with thin icons, like those of MuseScore Studio or
        Dorico."""
        from PySide6.QtWidgets import QSizePolicy, QToolBar, QWidget
        from .icons import flat_icon
        tb = QToolBar("Commandes", self)
        tb.setObjectName("main_toolbar")
        tb.setMovable(False)
        tb.setIconSize(QSize(20, 20))
        tb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        from ..theme import colors as _tc
        c_ = _tc()
        tb.setStyleSheet(
            f"QToolBar{{background:{c_['bar']};border:0;border-bottom:1px solid {c_['bar_sep']};padding:3px 6px;"
            "spacing:2px;}"
            f"QToolButton{{color:{c_['bar_fg']};background:transparent;border:1px solid transparent;"
            "border-radius:4px;padding:4px 9px;font-size:13px;}"
            f"QToolButton:hover{{background:{c_['bar_hover']};border-color:{c_['bar_hover_border']};}}"
            "QToolButton:pressed{background:#1565c0;}"
            f"QToolBar::separator{{background:{c_['bar_sep']};width:1px;margin:4px 6px;}}"
            # main button: start recognition, highlighted (MuseScore blue)
            f"QToolButton#primary{{background:{_tc_acc()};border-color:{_tc_acc()};color:#ffffff;font-weight:600;"
            "padding:3px 12px 3px 8px;margin:0 4px;}"
            f"QToolButton#primary:hover{{background:{_tc_acc(1)};border-color:{_tc_acc(1)};}}"
            f"QToolButton#primary:pressed{{background:{_tc_acc(2)};}}")
        # Paste screenshot, undo / redo, page navigation: toolbar of each mode
        self._page_num_labels = []
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self._tb_spacer_act = tb.addWidget(spacer)
        pref = QAction(flat_icon("settings", c_["bar_fg"]) or QIcon(), "", self)
        pref.setToolTip("Préférences (Ctrl+,)")
        pref.triggered.connect(self.edit_preferences)
        tb.addAction(pref)
        self.addToolBar(Qt.TopToolBarArea, tb)
        self.main_toolbar = tb

    def _mode_common(self, bl):
        """At the head of a mode's toolbar: undo / redo, previous page, page number, next page."""
        from ..theme import colors as _tc
        from .icons import flat_icon
        c_ = _tc()
        acts = ((self.undo_act, "undo"), (self.redo_act, "redo"),
                (self.prev_page_act, "page_prev"), (self.next_page_act, "page_next"))
        acts = acts[2:]   # undo / redo: Edit menu and keyboard (lighter single row)
        bl.addSpacing(10)   # page navigation: a little air on both sides
        for act, ic in acts:
            b = QToolButton()
            b.setIcon(flat_icon(ic, c_["text"]) or QIcon())
            b.setIconSize(QSize(22, 22) if ic.startswith("page") else QSize(20, 20))
            b.setAutoRaise(True)
            b.setStyleSheet("QToolButton{border:0;border-radius:5px;padding:2px;}"
                            "QToolButton:hover{background:rgba(128,128,128,45);}")
            sc = act.shortcut().toString(QKeySequence.NativeText)
            b.setToolTip(act.text().split(chr(9))[0] + (f" ({sc})" if sc else ""))
            b.clicked.connect(act.trigger)
            b.setEnabled(act.isEnabled())
            act.changed.connect(lambda b=b, a=act: b.setEnabled(a.isEnabled()))
            bl.addWidget(b)
            if ic == "redo":
                from .modes import vsep
                bl.addWidget(vsep())
            elif ic == "page_prev":
                lab = QLabel(" — ")
                lab.setStyleSheet("font-weight:600;padding:0 4px;")
                self._page_num_labels.append(lab)
                bl.addWidget(lab)
        from .modes import vsep
        bl.addSpacing(10)
        bl.addWidget(vsep())
        # "Applies to: 3 pages (2, 5, 7) ✕" chip: selection of several pages
        chip = QToolButton()
        chip.setStyleSheet("QToolButton{background:rgba(217,115,13,40);border:1px solid #d9730d;border-radius:11px;"
                           "padding:2px 10px;font-size:12px;font-weight:600;}"
                           "QToolButton:hover{background:rgba(217,115,13,80);}")
        chip.setToolTip("Les outils de ce mode s'appliquent à ces pages. Clic : ne garder que la page affichée.")
        chip.clicked.connect(self._clear_page_selection)
        chip.hide()
        bl.addWidget(chip)
        self.__dict__.setdefault("_sel_chips", []).append(chip)
        self._update_page_nav()

    def _update_sel_chips(self):
        sel = sorted(self._selected_pages(), key=lambda p: p.index)
        multi = len(sel) > 1
        txt = ""
        if multi:
            nums = ", ".join(str(p.index + 1) for p in sel[:6]) + ("…" if len(sel) > 6 else "")
            txt = f"S'applique à : {len(sel)} pages ({nums})  ✕"
        for c in getattr(self, "_sel_chips", []):
            c.setText(txt)
            c.setVisible(multi)
        if getattr(self, "mode", "") == "source" and hasattr(self, "source_pane"):
            self.source_pane.update_scope()   # (choice of the pages at the bottom of the settings panel)

    def _clear_page_selection(self):
        cur = self.current_page
        self.pages_list.blockSignals(True)
        for i in range(self.pages_list.count()):
            it = self.pages_list.item(i)
            it.setSelected(cur is not None and it.data(Qt.UserRole) == cur.index)
        self.pages_list.blockSignals(False)
        self._pages_selection_changed()


    def _target_pages(self):
        """Pages targeted by the tools: the panel selection, otherwise the displayed page."""
        return self._selected_pages() or ([self.current_page] if self.current_page else [])

    def read_label(self, pages=None) -> str:
        """"Read page 3", "Re-read the 4 pages"… for the selection."""
        pages = self._target_pages() if pages is None else pages
        if not pages:
            return "Lire"
        verb = "Relire" if all(p.read or getattr(p, "source_dirty", False) for p in pages) else "Lire"
        if len(pages) == 1:
            return f"{verb} la page {pages[0].index + 1}"
        return f"{verb} les {len(pages)} pages"

    def _goto_structure_for(self, pages):
        """Switch to Recognition mode before a reading requested elsewhere (menu, shortcut)."""
        self.set_mode("structure", force=True)
        if pages:
            self.show_page(pages[0])

    def read_command(self, pages=None, stay: bool = False, confirmed: bool = False):
        """Only reading command (bar, menus, right-click): reads the targeted pages; a single
        confirmation, and only if corrections will be lost (with their number). stay: the displayed mode is kept
        (re-read asked from the thumbnails in Corrections mode). confirmed: what is lost was already announced."""
        if not self.leave_settings():
            return
        chosen = pages is not None or len(self._selected_pages()) > 1
        pages = self._target_pages() if pages is None else list(pages)
        if not pages:
            return
        stay = stay and bool(self.project.score.parts)
        if getattr(self, "mode", "structure") in ("edition", "export") and not stay:
            # reading is done in Recognition mode (Corrections mode only corrects)
            self._goto_structure_for(pages)
        if self.bg is not None:
            # "Read" stays active during a reading: the unread pages join the queue
            todo_ = [p for p in pages if not p.read]
            if todo_:
                self.bg.add(todo_)
                self.statusBar().showMessage("Lecture en cours : les pages non lues rejoignent la file.", 5000)
            else:
                self.statusBar().showMessage("Lecture en cours : ces pages sont déjà lues ; relisez-les à la fin "
                                             "de la lecture.", 6000)
            return
        if not self.project.score.parts:
            if self.mode == "structure" and self.structure_pane.dialog is not None:
                # first reading, instruments already on the screen: it starts, for these pages (going through the
                # opening of the pages again only displayed the same panel: nothing happened)
                self.structure_launch(pages if chosen else None)
            else:
                self._route_first_read()
            return
        pages = self._ask_not_ready(pages)
        if not pages:
            return
        n = self._corrected_count([p for p in pages if p.read or p.source_dirty])   # (turned page: no longer "read")
        n_v = self._verified_count(pages)
        from .. import debug_mode as _DBG
        if confirmed:
            pass
        elif any(p.read for p in pages) and _DBG.on():
            # re-read: the engine of the project is only shown (it is a setting of the Recognition menu, the
            # re-read no longer changes it)
            if not self._ask_reread(pages, n, n_v):
                return
        elif n or n_v:
            # what the re-read replaces: corrected measures, checks of the staff assignment
            lines_ = [f"{self.read_label(pages)} ?"]
            if n:
                lines_.append(f"{n} mesure(s) corrigée(s) seront remplacées par la nouvelle lecture (Ctrl+Z pour "
                              "revenir en arrière).")
            if n_v:
                lines_.append(self._verified_text(n_v))
            if QMessageBox.warning(self, "Relire", "\n\n".join(lines_), QMessageBox.Yes | QMessageBox.No,
                                   QMessageBox.No) != QMessageBox.Yes:
                return
        if not stay:
            self.read_pages(pages)
            return
        self._part_objects = self._objects_without_panel()
        self.read_pages(pages)
        self.__dict__.pop("_part_objects", None)   # (reading refused)

    def _objects_without_panel(self):
        """Separate part read again without the panel of Recognition mode: what this panel would give for the
        instrument of the part (objects to recognise, percussion staff with a single line)."""
        pr = self.project
        if (pr.score.kind or "part") != "part" or pr.is_parts() or not pr.score.parts:
            return None
        from .. import dictionaries as dic
        instruments, name = dic.load().get("instruments", []), pr.score.parts[0].name
        entry = next((i for i in instruments if i["name"] == name), None) or \
            (dic.match_instrument(name, instruments)[0] if name else None)
        rules = self.instrument_rules
        return (rules.allowed(entry), entry, False, False, bool(rules.one_line_default(entry)), None)

    def _ask_not_ready(self, pages) -> list:
        """Pages about to be read, some of which wait for the user (instruments to confirm, image not
        accepted): a single message says so. Returns the pages to read ([]: cancelled). A page asked for alone
        is read without a question."""
        from ..page_state import not_ready
        pages = list(pages)
        if len(pages) < 2:
            return pages
        conf, img = not_ready(self.page_states(), [p.index for p in pages])
        if (self.project.score.kind or self.source_pane.chosen_kind() or "") == "part":
            img = []   # one part: read anyway, the state stays on the thumbnail
        if not conf and not img:
            return pages

        def nums(ii):
            return ", ".join(str(i + 1) for i in ii[:12]) + ("…" if len(ii) > 12 else "")
        ready = [p for p in pages if p.index not in conf and p.index not in img]
        lines = [_tr(f"{len(pages)} pages à lire, dont :")]
        if conf:
            lines.append("• " + _tr(f"{len(conf)} aux portées à vérifier") + f" ({nums(conf)})")
        if img:
            lines.append("• " + _tr(f"{len(img)} dont l'image est à vérifier") + f" ({nums(img)})")
        box = QMessageBox(QMessageBox.Question, "Lire", "\n".join(lines), parent=self)
        every = box.addButton("Tout lire", QMessageBox.AcceptRole)
        only = box.addButton(f"Lire seulement les pages prêtes ({len(ready)})", QMessageBox.AcceptRole) if ready else None
        stop = box.addButton("Annuler", QMessageBox.RejectRole)
        box.setDefaultButton(only or every)
        box.setEscapeButton(stop)
        box.exec()
        b = box.clickedButton()
        return pages if b is every else ready if only is not None and b is only else []

    @staticmethod
    def _verified_count(pages) -> int:
        """Read pages whose staff assignment was checked ("Page checked", cells checked in the overview):
        a re-read of the whole page sets these checks back to zero."""
        return sum(1 for p in pages or () if getattr(p, "read", False) and getattr(p, "checked_cells", None))

    @staticmethod
    def _verified_text(n_v: int) -> str:
        return (f"Les vérifications de {n_v} page(s) (« Page vérifiée », cases vérifiées) seront remises à zéro : "
                "la relecture refait l'attribution des portées.")

    def _ask_reread(self, pages, n_corrected: int, n_verified: int = 0) -> bool:
        """"Re-read" confirmation (debug mode): the recognition engine of the project, shown only (it is
        chosen in the Recognition menu), and the corrected measures lost. False: cancelled."""
        dlg = QDialog(self)
        dlg.setWindowTitle("Relire")
        lay = QVBoxLayout(dlg)
        t = QLabel(f"<b>{self.read_label(pages)}</b>")
        lay.addWidget(t)
        cur = str(getattr(self.project.score, "engine", "") or "") or self._engine_setting()
        lab_ = dict(ENGINE_CHOICES).get(cur, ENGINE_SHORT.get(cur, cur))
        from ..i18n import tr as _tr
        eng_ = QLabel(f"{_tr('Moteur de reconnaissance :')} <b>{_tr(lab_)}</b>")
        eng_.setWordWrap(True)
        lay.addWidget(eng_)
        note = QLabel("Le moteur se change dans le menu Reconnaissance ▸ Moteur de reconnaissance des notes.")
        note.setWordWrap(True)
        note.setStyleSheet("color:gray;")
        lay.addWidget(note)
        if n_corrected:
            w_ = QLabel(f"⚠ {n_corrected} mesure(s) corrigée(s) seront remplacées par la nouvelle lecture "
                        "(Ctrl+Z pour revenir en arrière).")
            w_.setWordWrap(True)
            from ..theme import status as _theme_status
            w_.setStyleSheet(f"color:{_theme_status('warn')['fg']};")
            lay.addWidget(w_)
        if n_verified:
            v_ = QLabel("⚠ " + self._verified_text(n_verified))
            v_.setWordWrap(True)
            from ..theme import status as _theme_status
            v_.setStyleSheet(f"color:{_theme_status('warn')['fg']};")
            lay.addWidget(v_)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(self.read_label(pages))
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        return dlg.exec() == QDialog.Accepted

    def _right_click_filter(self):
        """Filter (a single object) set on each menu receiving entries: right-click on an entry →
        define its shortcut. No filter on the whole application (with QtWebEngine, it crashes
        Qt)."""
        f = getattr(self, "_rc_filter", None)
        if f is None:
            from PySide6.QtCore import QEvent, QObject
            win = self

            class _RightClick(QObject):
                def eventFilter(self, obj, ev):  # noqa: N802
                    t = ev.type()
                    if t != QEvent.MouseButtonPress and t != QEvent.MouseButtonRelease:
                        return False
                    if ev.button() != Qt.RightButton:
                        return False
                    a = obj.actionAt(ev.position().toPoint())
                    if a is None or a.isSeparator() or a.menu() is not None or a.data() == "header":
                        return False
                    if t == QEvent.MouseButtonRelease:
                        QTimer.singleShot(0, lambda a=a, m=obj: win._menu_entry_shortcut(a, m))
                    return True  # the right-click does not trigger the entry
            f = self._rc_filter = _RightClick(self)
        return f

    def _act(self, menu, text, slot, shortcut=None, checkable=False):
        if isinstance(menu, QMenu) and not menu.property("rc_on"):
            menu.setProperty("rc_on", True)
            menu.installEventFilter(self._right_click_filter())
        a = QAction(text, self)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
            a.setShortcutContext(Qt.WindowShortcut)
        a.setCheckable(checkable)
        a.triggered.connect(lambda *_, t=text: crashlog.breadcrumb("menu : " + t.split("\t")[0]))
        a.triggered.connect(slot)
        menu.addAction(a)
        return a

    def _build_actions(self):
        from . import menus as M
        mb = self.menuBar()
        f = mb.addMenu("&Fichier")
        self.new_act = self._act(f, "Nouveau projet", self.new_project, "Ctrl+N")
        f.addSeparator()
        # ("Open PDFs or images": home page and Source mode; Ctrl+O stays)
        self.open_act = self._win_act("Ouvrir des PDF ou des images…", self.open_files, "Ctrl+O")
        self._act(f, "Ouvrir un projet…", self.open_project, "Ctrl+Shift+O")
        self._act(f, "Ouvrir un fichier MusicXML…", self.open_musicxml)
        self.recent_menu = f.addMenu("Projets récents")
        # in the Source menu; here only while no page is open (the shortcut is active everywhere)
        self.capture_act = self._win_act(for_os("Coller une copie d'écran (Win+Maj+S)"), self.paste_capture,
                                         "Ctrl+Shift+V")
        after_capture = f.addSeparator()
        f.aboutToShow.connect(lambda: f.removeAction(self.capture_act) if self.project.pages
                              else f.insertAction(after_capture, self.capture_act))
        self.save_act = self._act(f, "Enregistrer le projet", self.save_project, "Ctrl+S")
        self._act(f, "Enregistrer le projet sous…", self.save_project_as, "Ctrl+Shift+S")
        f.addSeparator()
        # (no more "Export" submenu: all export commands are in Export mode; their shortcuts stay active
        # everywhere)
        self.xml_act = self._win_act("Exporter en MusicXML…", self.export_musicxml, "Ctrl+E")
        self.dorico_act = self._win_act("Vers Dorico", lambda: self.export_to("dorico"), "Ctrl+Alt+D")
        self.mscore_act = self._win_act("Vers MuseScore", lambda: self.export_to("musescore"), "Ctrl+Shift+M")
        self.sibelius_act = self._win_act("Vers Sibelius", lambda: self.export_to("sibelius"), "Ctrl+Shift+L")
        self.ms_act = self._win_act("Copier pour MuseScore", self.copy_for_musescore, "Ctrl+Shift+C")
        # actions shared by a mode menu and the window: never disabled when their menu is hidden
        self._always_actions = {self.open_act, self.capture_act, self.save_act, self.xml_act, self.dorico_act,
                                self.mscore_act, self.sibelius_act, self.ms_act}
        self._act(f, "Informations sur la partition…", self.edit_info, "Ctrl+I")
        # (dashboard: no more button in the Corrections bar)
        self._act(f, "Statistiques…", self.show_stats)
        self._act(f, "Préférences…", self.edit_preferences, "Ctrl+,")
        f.addSeparator()
        self._act(f, "Quitter", self.close, "Ctrl+Q")

        e = mb.addMenu("&Édition")
        self._fill_edit_menu(e)
        self._build_source_menu(mb.addMenu("&Source"))
        self._build_export_menu(mb.addMenu("E&xport"))

        r = mb.addMenu("&Reconnaissance")
        # reading and checking: the same actions in the button of the bar and the right-click on the thumbnails
        from .reading_commands import ReadingCommands, keep_name
        self.reading = ReadingCommands(self)
        self.reading.fill(r)
        # tools of the left bar of the Page tab (systems corrected on the page itself), same state
        self.staves_header = M.header(r, "Portées et systèmes de la page")
        self.add_staff_act = keep_name(self._act(r, "Ajouter une portée", self._toggle_add_staff, "Ctrl+Alt+P",
                                                 checkable=True), "Ajouter une portée non détectée")
        self.add_staff_act.setToolTip("Tracer sur la page une portée que la détection a manquée")
        self.detect_act = keep_name(self._act(r, "Détecter les portées (sans lire les notes)",
                                              lambda: self.detect_staves()),
                                    "Détecter les portées des pages sélectionnées (sans lire les notes)")
        self.page_sys_acts = {}
        for key_, txt_, name_ in (("draw_system", "Créer un système\tD", ""),
                                  ("assign", "Affecter les portées choisies\tA",
                                   "Affecter les portées choisies au système"),
                                  ("ignore", "Ignorer la portée\tI", "Ignorer cette portée dans le système"),
                                  ("delete", "Supprimer le système\tSuppr", ""),
                                  ("reread", "Relire les systèmes modifiés", "")):
            a_ = self._act(r, txt_, lambda _=False, k=key_: self._page_systems_tool(k), checkable=key_ == "draw_system")
            if name_:
                keep_name(a_, name_)
            self.page_sys_acts[key_] = a_
        M.header(r, "Partition entière")
        self.rules_now_act = keep_name(self._act(r, "Appliquer les règles de cohérence", self.apply_rules_now),
                                       "Appliquer les règles de cohérence à la partition")
        self.parts_merge_act = self._act(r, "Corriger le conducteur avec les parties séparées",
                                         self.correct_with_parts_now)
        self.parts_merge_act.setToolTip("Conducteur amélioré avec des parties : comparer de nouveau tout le conducteur aux parties lues")
        r.aboutToShow.connect(self._sync_recognition_menu)
        r.aboutToHide.connect(self._release_recognition_menu)
        # (dictionaries, objects per instrument, restoration of the scans: Preferences ▸ Score reading only)
        n_before_engine = len(r.actions())
        M.header(r, "Moteur de reconnaissance des notes")
        from ..omr import homr_reader as _HRM
        em = r
        eg = QActionGroup(self)
        self.engine_actions = {}
        for key, label in ENGINE_CHOICES:
            a = QAction(label, self, checkable=True)
            a.setEnabled(_HRM.models_present() or key == "partiscan")
            a.triggered.connect(lambda _=False, k=key: self._set_engine(k, announce=True))
            eg.addAction(a)
            em.addAction(a)
            self.engine_actions[key] = a
        from .. import debug_mode as _DBG
        if not _DBG.on():   # engine chosen in debug mode only (otherwise HOMR/PS)
            for a_ in r.actions()[n_before_engine:]:
                a_.setVisible(False)
        self._apply_project_engine()
        r = mb.addMenu("A&pprentissage")
        self._act(r, "Profil de la partition (type, gravure, qualité)…", self.edit_profile)
        self.learn_corr_act = self._act(r, "Intégrer les corrections de cette partition", self.learn_corrections)
        self._act(r, "Apprendre d'une partition de référence (PDF + MusicXML)…", self.learn_reference)
        self._act(r, "Régler les seuils du profil (partitions de référence enregistrées)…", self.tune_profile)
        self._act(r, "Exporter pour l'entraînement…", self.export_training)
        self._act(r, "Gérer, exporter, importer l'apprentissage…", self.manage_learning)
        self._act(r, "Noms d'instruments appris (conducteurs)…", self.show_learned_labels)
        r.aboutToShow.connect(self._update_learning_menu)

        n = mb.addMenu("N&otes")
        M.fill_notes_menu(self, n)

        nt = mb.addMenu("Nota&tion")
        M.fill_notation_menu(self, nt)

        v = mb.addMenu("Affic&hage")
        # no menu entry (bars of the window): these shortcuts stay active
        self.prev_page_act = self._win_act("Page précédente", lambda: self.go_page(-1), "Ctrl+PgUp")
        self.next_page_act = self._win_act("Page suivante", lambda: self.go_page(1), "Ctrl+PgDown")
        self._shortcut_modes = []   # [(action, modes)]: active in these modes only
        for key, text, slot, modes in (
                ("jump_bar", "Barre de saut (commande, mesure, page, partie)…", self.show_jump_bar, None),
                ("play", "Lire / arrêter (depuis l'élément sélectionné)", self.toggle_play, "edition,export"),
                ("play_start", "Lire depuis le début", lambda: self.play(from_start=True), "edition,export"),
                ("mixer", "Mixer…", self.show_mixer, "edition,export")):
            a_ = self._kact(v, key, text, slot)
            v.removeAction(a_)
            self.addAction(a_)
            if modes:
                self._shortcut_modes.append((a_, modes))
            else:
                self.jump_bar_act = a_
        z = v.addMenu("Zoom")
        self.zoom_in_act = self._act(z, "Agrandir la partition", lambda: self.zoom_score(1.15), "Ctrl++")
        self.zoom_out_act = self._act(z, "Réduire la partition", lambda: self.zoom_score(1 / 1.15), "Ctrl+-")
        self.zoom_fit_act = self._act(z, "Afficher toute la page reconnue", self.zoom_fit)
        self._view_menu = z
        z.addSeparator()
        self._act(z, "Ajuster l'original à la largeur", self.page_view.fit_width)
        self.zoom_link_act = self._act(z, "Même zoom pour l'original et la partition reconnue", self.toggle_zoom_link,
                                       checkable=True)
        self.zoom_link = str(self.settings.value("zoom_link", "true")).lower() in ("true", "1")
        self.zoom_link_act.setChecked(self.zoom_link)
        self._zoom_timer = QTimer(self)
        self._zoom_timer.setSingleShot(True)
        self._zoom_timer.setInterval(250)
        self._zoom_timer.timeout.connect(self._sync_zoom)
        self.page_view.zoom_changed.connect(self._page_zoom_changed)
        self.page_view.horizontalScrollBar().valueChanged.connect(lambda _v: self._sync_score_scroll())
        self.page_view.verticalScrollBar().valueChanged.connect(lambda _v: self._sync_score_scroll())
        dm = v.addMenu("Disposition")
        self.layout_act = self._act(dm, "Conserver la mise en page d'origine", self.toggle_layout, checkable=True)
        self.layout_act.setChecked(True)
        self.one_line_act = self._act(dm, "Partition reconnue sur une seule ligne (défilement horizontal)",
                                      self.toggle_one_line, checkable=True)
        self.one_line_act.setChecked(str(self.settings.value("score_one_line", "true")).lower() == "true")
        self.score_view.one_line = self.one_line_act.isChecked()
        self.align_act = self._act(dm, "Mesures alignées sur l'original (même largeur)", self.toggle_align,
                                   checkable=True)
        self.align_act.setChecked(str(self.settings.value("align_measures", "true")).lower() == "true")
        self.score_view.align_measures = self.align_act.isChecked()
        self.concentration_act = self._act(dm, "Partition reconnue agrandie", lambda: self.toggle_concentration(),
                                           "Ctrl+F11", checkable=True)
        v.addSeparator()
        self._kact(v, "toggle_view", "Conducteur ou partie seule", self.toggle_view)
        self.restored_act = self._act(v, "Image restaurée", lambda *_: None, "Ctrl+Shift+R", checkable=True)
        self.restored_act.toggled.connect(self._toggle_restored)
        self.overlay_act = self._act(v, "Reconnaissance sur l'original", self.toggle_overlay, checkable=True)
        self.overlay_act.setChecked(True)
        v.addSeparator()
        pv_ = v.addMenu("Volet Partition")
        pv_.menuAction().setProperty("modes", "source,structure,edition,export")
        self.pages_act = self._act(pv_, "Afficher le volet Partition",
                                   lambda: self.show_score_panel(self._pages_hidden), checkable=True)
        self.pages_act.setChecked(not self._pages_hidden)
        self.pages_side_act = self._act(pv_, "Volet Partition à droite",
                                        lambda: self.dock_score_panel(not self._panel_on_right()), checkable=True)
        self._act(v, "Liste des erreurs", lambda: self.show_issues(), "Ctrl+Shift+E")
        v.addSeparator()
        fs = self._act(v, "Plein écran", self._toggle_fullscreen, "F11", checkable=True)
        fs.setProperty("modes", "*")
        self.fullscreen_act = fs

        h = mb.addMenu("&Aide")
        a_ = self._act(h, "Manuel d'utilisation", self.show_manual, "F1")
        a_.setProperty("modes", "*")
        a_ = self._act(h, "Visite guidée", lambda: self.tours.start_general())
        a_.setProperty("modes", "*")
        a_ = self._act(h, "Visite guidée de ce mode", lambda: self.tours.start_mode())
        a_.setProperty("modes", "*")
        self._act(h, "Raccourcis clavier", self.show_shortcuts, "Ctrl+F1")
        a_ = self._act(h, "Page du projet sur GitHub", self.open_project_page)
        a_.setProperty("modes", "*")
        self._act(h, "Journaux et rapports de plantage…", self.open_logs)
        self._act(h, "À propos de PartiScan", self.about)
        # global shortcuts handled by the window (F8)
        nx = QAction(self)
        nx.setShortcut(QKeySequence("F8"))
        nx.triggered.connect(lambda: self.check_step(1))
        self.addAction(nx)
        pv = QAction(self)
        pv.setShortcut(QKeySequence("Shift+F8"))
        pv.triggered.connect(lambda: self.check_step(-1))
        self.addAction(pv)
        # modes: Ctrl+Shift+1…4; next step: Ctrl+Enter
        for k_, m_ in enumerate(("source", "structure", "edition", "export"), start=1):
            a_ = QAction(self)
            a_.setShortcut(QKeySequence(f"Ctrl+Shift+{k_}"))
            a_.setShortcutContext(Qt.ApplicationShortcut)
            a_.triggered.connect(lambda _=False, m_=m_: self.set_mode(m_))
            self.addAction(a_)
        a_ = QAction(self)
        a_.setShortcuts([QKeySequence("Ctrl+Return"), QKeySequence("Ctrl+Enter")])
        a_.setShortcutContext(Qt.ApplicationShortcut)
        a_.triggered.connect(self.next_step)
        self.addAction(a_)
        self._update_recent()

    # ============================================================ settings
    def _engine_setting(self) -> str:
        """Note-reading engine offered: HOMR/PS (the other engines are chosen in debug mode only)."""
        from ..omr import homr_reader as _HR
        return "homr" if _HR.models_present() else "partiscan"

    def _apply_project_engine(self):
        """Engine of the open project (chosen at its creation in debug mode), otherwise HOMR/PS; outside
        debug mode, always HOMR/PS."""
        from .. import debug_mode
        pr = getattr(self, "project", None)
        key = str(getattr(pr.score, "engine", "") or "") if pr is not None else ""
        if key not in dict(ENGINE_CHOICES) or not debug_mode.on():
            key = self._engine_setting()
        self._set_engine(key, project=False)

    def _set_engine(self, key: str, announce: bool = False, project: bool = True):
        """"partiscan": PartiScan alone; "homr": HOMR re-reads all staves; "mixte": PartiScan, then
        HOMR re-reads the wrong measures. Chosen for the project (Recognition menu, Home); the
        default engine is set in the Preferences."""
        from ..omr import homr_reader as _HR
        if key != "partiscan" and not _HR.models_present():
            key = "partiscan"
        pr = getattr(self, "project", None)
        if project and pr is not None and getattr(pr.score, "engine", "") != key:
            pr.score.engine = key
            pr.modified = True
            if hasattr(self, "_update_title"):
                self._update_title()
        _HR.set_only(key in ("homr", "homr_pure"))
        _HR.set_pure(key == "homr_pure")
        _HR.set_enabled(key != "partiscan")
        for k, a in getattr(self, "engine_actions", {}).items():
            a.setChecked(k == key)
        if announce:
            self.statusBar().showMessage(f"Reconnaissance des notes : {dict(ENGINE_CHOICES)[key]} "
                                         "(prochaines lectures ; Reconnaissance → Relire… pour l'appliquer).", 6000)
            if key == "homr_pure" and pr is not None and str(getattr(pr.score, "kind", "") or "") not in ("", "part"):
                QMessageBox.information(
                    self, "HOMR seul",
                    "« HOMR seul » ne s'applique qu'aux parties séparées. Ce projet est un conducteur : "
                    "il sera lu en HOMR/PS.")

    def _set_restore_mode(self, key):
        from ..omr import restore as R
        R.set_mode(key)
        self.settings.setValue("restore_mode", R.mode())

    def _set_ocr(self, on):
        from ..omr import text as T
        T.OCR_ENABLED[0] = bool(on)
        self.settings.setValue("ocr_scans", bool(on))

    def _set_calibration(self, on):
        from .. import calibration as C
        C.ENABLED[0] = bool(on)
        self.settings.setValue("auto_calibration", bool(on))

    def _restore_settings(self):
        self._set_restore_mode(str(self.settings.value("restore_mode", "auto")))
        self._set_ocr(True)  # text of scans always read (instrument names, title)
        self._set_calibration(False)  # automatic calibration: removed (negligible gain)
        self._apply_fonts(str(self.settings.value("text_font", "Academico")),
                          str(self.settings.value("music_font", "Bravura")), rerender=False)
        self._apply_spacing(self.settings.value("system_spacing", sv.DEFAULT_SYSTEM_SPACING),
                            self.settings.value("staff_spacing", sv.DEFAULT_STAFF_SPACING), rerender=False)
        geo = self.settings.value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)
        st = self.settings.value("state")
        if st is not None:
            self.restoreState(st)
        # (layout of an older version: panel floating, at the top or at the bottom)
        if self.pages_dock.isFloating() or self.dockWidgetArea(self.pages_dock) not in (Qt.LeftDockWidgetArea,
                                                                                         Qt.RightDockWidgetArea):
            self.pages_dock.setFloating(False)
            self.addDockWidget(Qt.LeftDockWidgetArea, self.pages_dock)
        self._panel_moved()

    def _last_dir(self):
        return self.settings.value("last_dir", os.path.expanduser("~"))

    def _set_last_dir(self, path):
        self.settings.setValue("last_dir", os.path.dirname(path))

    def _update_recent(self):
        self.recent_menu.clear()
        recent = json.loads(self.settings.value("recent", "[]"))
        for path in recent:
            a = QAction(os.path.basename(path), self)
            a.triggered.connect(lambda _=False, p=path: self._open_project_path(p))
            self.recent_menu.addAction(a)
        self.recent_menu.setEnabled(bool(recent))

    def _add_recent(self, path):
        recent = json.loads(self.settings.value("recent", "[]"))
        recent = [path] + [p for p in recent if p != path]
        self.settings.setValue("recent", json.dumps(recent[:8]))
        self._update_recent()

    def _update_title(self):
        name = os.path.basename(self.project.path) if self.project.path else _tr("Sans titre")
        star = " •" if self.project.modified else ""
        from .. import debug_mode as _DBG
        app_ = "PartiScan — debug" if _DBG.on() else "PartiScan"
        self.setWindowTitle(f"{name}{star} — {app_}")
        if hasattr(self, "titlebar"):
            self.titlebar.set_title(f"{name}{star} — {app_}")
        if hasattr(self, "mode_bar"):
            self.update_modes()
        self.page_states_later()

    # ============================================================== modes
    # Source → Structure (full score) → Editing → Export, like Dorico's modes. Menus of each mode: File, Edit,
    # View and Help everywhere, plus those of the mode; in Edit and View, only the entries useful to the mode
    # ("modes" property of the entries; without it: Corrections mode)
    COMMON_MENUS = {"Fichier", "Édition", "Affichage", "Aide"}
    MODE_MENUS = {
        "home": COMMON_MENUS,
        "source": COMMON_MENUS | {"Source"},
        "structure": COMMON_MENUS | {"Reconnaissance", "Apprentissage"},
        "edition": COMMON_MENUS | {"Notes", "Notation"},
        "export": COMMON_MENUS | {"Export"},
    }
    FILTERED_MENUS = {"Édition", "Affichage"}

    def _build_modes(self):
        from PySide6.QtWidgets import QSizePolicy, QStackedWidget
        from .modes import EditionPane, ModeBar, SourcePane, StructurePane
        self.mode = ""
        edition = self.takeCentralWidget()      # current editing area (original + score)
        self.stack = _ModeStack()
        self.source_pane = SourcePane(self)
        self.structure_pane = StructurePane(self)
        self.pages_list.itemSelectionChanged.connect(self._pages_selection_changed)
        from .export_pane import ExportPane2
        self.export_pane = ExportPane2(self)
        self.edition_pane = EditionPane(self, edition)
        from .home import HomePane
        self.home_pane = HomePane(self)
        for w_ in (self.home_pane, self.source_pane, self.structure_pane, self.edition_pane, self.export_pane):
            self.stack.addWidget(w_)
        self.setCentralWidget(self.stack)
        self.mode_bar = ModeBar()
        self.mode_bar.mode_requested.connect(self.set_mode)
        tb = self.main_toolbar
        # mode choice on the left of the command bar
        first = tb.actions()[0] if tb.actions() else None
        tb.insertWidget(first, self.mode_bar)
        self.mode_bars = None
        # single row: the mode's toolbar to the right of the tabs (instead of a second row under them)
        self.mode_bars = QStackedWidget()
        self.mode_bars.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._mode_bar_of = {"home": QWidget()}
        self.mode_bars.addWidget(self._mode_bar_of["home"])
        for m_, pane in (("source", self.source_pane), ("structure", self.structure_pane),
                         ("edition", self.edition_pane), ("export", self.export_pane)):
            b_ = getattr(pane, "bar", None)
            if b_ is None:
                continue
            from ..theme import colors as _tc2
            c2_ = _tc2()
            b_.setStyleSheet("QScrollArea{background:transparent;border:0;}")
            b_.viewport().setAutoFillBackground(False)
            b_.viewport().setStyleSheet("background:transparent;")
            inner = getattr(b_, "bar", None)
            if inner is not None:
                nm_ = inner.objectName()
                inner.setStyleSheet(f"QFrame#{nm_}{{background:transparent;border:0;}}"
                                    f"QFrame#{nm_} QToolButton, QFrame#{nm_} QLabel{{color:{c2_['bar_fg']};}}")
            self.mode_bars.addWidget(b_)
            self._mode_bar_of[m_] = b_
        tb.insertWidget(first, self.mode_bars)
        from .blue_button import BlueButton
        self.blue = BlueButton(self)
        self.blue.act = tb.insertWidget(first, self.blue)   # same place in every mode
        self._tb_spacer_act.setVisible(False)
        # notification bell (bubble history): next to the preferences
        from ..i18n import tr as _tr_
        pref_ = next((a_ for a_ in tb.actions()
                      if a_.toolTip().startswith(("Préférences", _tr_("Préférences")))), None)
        if pref_ is not None:
            self.notif_button.setParent(None)
            self._notif_act = tb.insertWidget(pref_, self.notif_button)
            from .. import debug_mode as _DBG
            self._notif_act.setVisible(_DBG.on())
        self._hidden_menu_actions = set()

    def _mode_state(self) -> dict:
        """Accessibility of each mode: {mode: (accessible, visible, tooltip)}."""
        pr = self.project
        has_pages = bool(pr.pages)
        has_score = bool(pr.score.parts)
        reading = getattr(self, "bg", None) is not None
        st = {"home": (True, True, "Accueil : nouveau projet, projets récents"),
              "source": (True, True, "Pages du document : ouvrir, coller, pivoter, découper, contraste, restauration")}
        if not has_pages:
            st["structure"] = (False, True, "Ouvrez d'abord une partition (mode Source)")
        else:
            st["structure"] = (True, True, "Lancement de la lecture et avancement des pages ; conducteur : portées "
                                           "et instruments, page par page")
        st["edition"] = ((has_score or reading), True,
                         "Correction de la partition reconnue" if (has_score or reading)
                         else "Lancez d'abord la reconnaissance (mode Reconnaissance)")
        st["export"] = (has_score, True, "MusicXML, MIDI, envoi vers Dorico, MuseScore, Sibelius" if has_score
                        else "Rien à exporter : la partition n'est pas encore lue")
        return st

    def _pages_selection_changed(self):
        """Score panel selection: command labels ("Re-read the 3 pages"), "Applies to" chip of the
        mode bars."""
        if self.mode == "structure":
            self._update_launch()
        if hasattr(self, "edition_pane"):
            self.edition_pane.reset_b.setText("Réinitialiser")
            self.edition_pane.reset_b.setToolTip(self.reset_label() + " : abandonner les corrections, retour "
                                                 "à la lecture (annulable)")
        self._update_sel_chips()

    def _update_mode_bars(self):
        """"Next step" buttons of the mode bars."""
        st = self._mode_state()
        if hasattr(self, "structure_pane"):
            self.structure_pane.next_b.setEnabled(bool(st.get("edition", (False,))[0]))
        if hasattr(self, "source_pane") and self.mode == "source":
            self.source_pane._update_next()

    def next_step(self):
        """Ctrl+Enter: "next step" button of the displayed mode."""
        pane = {"source": self.source_pane, "structure": self.structure_pane,
                "edition": self.edition_pane}.get(self.mode)
        b = getattr(pane, "next_b", None)
        if b is not None and b.isEnabled():
            b.click()

    def update_modes(self):
        self._update_pending()
        self._update_mode_bars()
        QTimer.singleShot(0, self._refresh_checks)
        st = self._mode_state()
        for m, (ok, vis, tip) in st.items():
            self.mode_bar.set_state(m, ok, vis, tip)
        if self.mode and not st.get(self.mode, (True,))[0] and self.mode not in ("edition", "home"):
            self.set_mode("source")
        if self.mode and self.mode != "edition" and self.timing_dock.isVisible():
            self.timing_dock.hide()   # (the end of a reading showed it again)
        if self.mode == "source":
            self.source_pane._update_next()
        elif self.mode == "structure":
            self._update_launch()
        elif self.mode == "export":
            self.export_pane.refresh()
        self.edition_pane.next_b.setEnabled(bool(st.get("export", (False,))[0]))

    def advanced_mode(self) -> bool:
        try:
            return str(self.settings.value("advanced_mode", "false")).lower() in ("true", "1")
        except Exception:  # noqa: BLE001
            return False

    def _apply_mode_menus(self, mode: str):
        keep = self.MODE_MENUS.get(mode) or self.COMMON_MENUS
        for top in self.menuBar().actions():
            m = top.menu()
            if m is None:
                continue
            title = _atext(top).replace("&", "")   # French title, even when translated
            on = title in keep
            if title == "Apprentissage" and not self.advanced_mode():
                on = False   # advanced mode menu (Preferences ▸ General)
            top.setVisible(on)   # menus of the mode only
            filtered = title in self.FILTERED_MENUS
            # entries of a hidden menu (or irrelevant in this mode): shortcuts disabled
            stack_ = [(m, None)]
            while stack_:
                mm, inherited = stack_.pop()
                for a in mm.actions():
                    modes = a.property("modes") or inherited
                    if filtered and not modes and not a.isSeparator():
                        modes = "edition"
                    a_on = on and (not modes or modes == "*" or mode in str(modes).split(","))
                    if filtered and not a.isSeparator():
                        a.setVisible(a_on)
                    if a.menu() is not None:
                        stack_.append((a.menu(), modes if filtered else None))
                        continue
                    if a in (self.undo_act, self.redo_act, self.prev_page_act, self.next_page_act) or \
                            a in getattr(self, "_always_actions", ()):
                        continue   # bars of all modes: always active
                    if not a_on and a.isEnabled():
                        a.setEnabled(False)
                        self._hidden_menu_actions.add(a)
                    elif a_on and a in self._hidden_menu_actions:
                        a.setEnabled(True)
                        self._hidden_menu_actions.discard(a)
        for a, modes in self._shortcut_modes:
            a.setEnabled(mode in modes.split(","))

    def set_mode(self, mode: str, force: bool = False):
        if mode not in ("home", "source", "structure", "edition", "export"):
            return
        st = self._mode_state()
        if not force and not st[mode][0]:
            self.mode_bar.set_current(self.mode)
            if st[mode][2]:
                self.statusBar().showMessage(st[mode][2], 6000)
            return
        prev = self.mode
        if prev == mode and mode != "structure":
            self.mode_bar.set_current(mode)
            return
        if prev == "source" and not self.leave_settings():
            self.mode_bar.set_current(prev)
            return
        if prev == "structure" and mode != "structure":
            self._leave_structure()
        self._keep_panel_width()   # (before the new mode takes its room)
        self.mode = mode
        crashlog.breadcrumb("mode : " + mode)
        self.stack.setCurrentWidget({"home": self.home_pane, "source": self.source_pane,
                                     "structure": self.structure_pane, "edition": self.edition_pane,
                                     "export": self.export_pane}[mode])
        self.stack.updateGeometry()   # (its smallest width is that of the mode)
        self.mode_bar.set_current(mode)
        if getattr(self, "mode_bars", None) is not None:
            self.mode_bars.setCurrentWidget(self._mode_bar_of.get(mode, self._mode_bar_of["home"]))
        if mode != "edition" and getattr(self, "_concentration", None):
            self.toggle_concentration(False)
        # Score panel in all modes (page selection), except home
        self.pages_dock.setVisible(mode != "home" and not self._pages_hidden)
        self._apply_pages_view(mode)
        if getattr(self, "mode_bars", None) is not None:
            QTimer.singleShot(0, lambda m=mode: self._pages_strip(m))
        if mode == "home":
            self.home_pane.refresh()
        self.read_button.setVisible(False)  # reading: Recognition mode toolbar
        from .. import debug_mode as _DBG
        if getattr(self, "_notif_act", None) is not None:
            self._notif_act.setVisible(_DBG.on())   # (top row: message history, all modes; debug mode)
        else:
            self.notif_button.setVisible(_DBG.on() and mode in ("source", "structure", "edition"))
        if self.page_delegate.show_prep != (mode == "source"):
            self.page_delegate.show_prep = mode == "source"   # Source: mark of the prepared images
            self.pages_list.viewport().update()
        self.timing_dock.setVisible(mode == "edition" and self._issues_detached)
        self._apply_panel_tab()
        self._apply_page_visibility()
        QTimer.singleShot(0, self._update_page_nav)
        if mode in ("edition", "export") and self.current_page is not None and \
                self.project.is_part_page(self.current_page):
            first = next((p for p in self.project.pages if not self.project.is_part_page(p)), None)
            if first is not None:
                self.current_page = first
        self._apply_mode_menus(mode)
        if mode == "edition":
            QTimer.singleShot(0, self._restore_split)
            QTimer.singleShot(300, self._restore_split)   # after setting up the editing area
        if mode == "source":
            self.source_pane.refresh()
        elif mode == "structure":
            self._enter_structure()
        elif mode == "export":
            self.export_pane.refresh()
        elif mode == "edition" and prev in ("source", "structure"):
            self.show_page(self.current_page) if self.current_page is not None else None
        if mode in ("edition", "export") and self.__dict__.get("_score_late"):
            self._render_score()   # (page changed while the recognised score was hidden)
        self.update_modes()
        self.page_states_later()   # (blue button: its action depends on the mode)
        if getattr(self, "tours", None) is not None:
            self.tours.offer_mode(mode)   # first opening of the mode: short tour of its commands

    # ------------------------------------------------ "To check" lists of the modes
    def _checks_source(self):
        """Points to check in Source mode that the Score panel does not count."""
        out = []
        for p in self.project.pages:
            n = p.index + 1
            if p.read and not p.staves:
                out.append((f"Page {n} : aucune portée trouvée — pivoter, rogner ou retoucher ?",
                            lambda p=p: self.show_page(p)))
        return out

    def _checks_structure(self):
        """Points to check in Recognition mode that the Score panel does not count."""
        out = []
        for p in self.project.pages:
            n = p.index + 1
            if p.read and not p.staves:
                out.append((f"Page {n} : aucune portée lue", lambda p=p: self.show_page(p)))
            dd_ = (self.__dict__.get("_detect_diffs") or {}).get(p.index)
            if dd_ is not None and p.read:
                # "Detect the staves": staves found other than at the reading (kept until a re-read)
                out.append((f"Page {n} : {dd_[0]} portée(s) détectée(s), {dd_[1]} lue(s) — à relire",
                            lambda p=p: self.show_page(p)))
        return out


    def _checks_export(self):
        sc = self.project.score
        out = []
        from ..page_state import todo_counts
        if sc.parts:
            out += [(txt, lambda k=k: self.show_state(k)) for k, txt in todo_counts(self.page_states())]
        excl = getattr(getattr(self, "export_pane", None), "excluded", set()) or set()
        if excl:
            out.append((f"{len(excl)} partie(s) décochée(s) : non exportée(s)", lambda: None))
        return out

    def detect_staves(self, pages=None):
        """Detect the staves of the pages (without reading the notes): detection is redone on the
        current image (in the background) and compared with the read staves; on an unread page,
        the detected staves are displayed."""
        from .modes import _detect_boxes
        pages = self._target_pages() if pages is None else list(pages)
        if not pages:
            return
        ex = self.__dict__.get("_bg_pool")
        if ex is None:
            from concurrent.futures import ThreadPoolExecutor
            ex = self._bg_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="detect")
        cache = self.__dict__.setdefault("_staff_boxes", {})
        futs = {p.index: ex.submit(_detect_boxes, self, p) for p in pages}
        try:
            self.busy().start("detect", f"Détection des portées ({len(pages)} page(s))")
        except Exception:  # noqa: BLE001
            pass

        def poll():
            if not all(f.done() for f in futs.values()):
                QTimer.singleShot(200, poll)
                return
            try:
                self.busy().stop("detect")
            except Exception:  # noqa: BLE001
                pass
            res, diff, diff_pages = {}, [], []
            dd_ = self.__dict__.setdefault("_detect_diffs", {})
            for p in pages:
                try:
                    boxes = futs[p.index].result()
                except Exception:  # noqa: BLE001
                    boxes = []
                res[p.index] = len(boxes)
                if not p.read:
                    for k_ in [k_ for k_ in cache if k_[0] == p.index]:
                        cache.pop(k_, None)
                    from .pre_assign import _staff_key
                    cache[_staff_key(p)] = boxes
                elif len(p.staves) != len(boxes):
                    diff.append(f"Page {p.index + 1} : {len(boxes)} portée(s) détectée(s), {len(p.staves)} lue(s)")
                    diff_pages.append(p)
                    dd_[p.index] = (len(boxes), len(p.staves))
                else:
                    dd_.pop(p.index, None)
            # durable messages: in the notice of Recognition mode (and the "To check" list), not only 5 to 12 s
            # in the status bar
            if diff:
                txt_ = ("Détection des portées — différences avec la lecture :\n" + "\n".join(diff[:8])
                        + ("\n…" if len(diff) > 8 else "")
                        + "\nRelire ces pages pour en tenir compte (ou ajouter / supprimer une portée à la main).")
                btns_ = [("Relire ces pages", lambda ps=list(diff_pages): self.read_command(ps))]
            else:
                txt_ = (f"Détection des portées : {sum(res.values())} portée(s) sur {len(pages)} page(s)"
                        + (", comme à la lecture." if all(p.read for p in pages) else "."))
                btns_ = []
            self.statusBar().showMessage(txt_.replace("\n", " "), 8000)
            try:
                self.structure_pane.notice.show_notice(txt_, btns_)
            except (AttributeError, RuntimeError):
                pass
            QTimer.singleShot(0, self._refresh_checks)
            if self.mode == "structure" and any(not p.read for p in pages):
                try:
                    self._enter_structure()
                except Exception:  # noqa: BLE001
                    pass
        QTimer.singleShot(200, poll)

    def page_verified(self, all_pages: bool = False, pages=None):
        """Recognition mode: staff assignment of the page (or of all, or of the given pages) checked — the
        purple "?" disappears. A re-read of the page redoes the estimate."""
        if pages is None:
            pages = list(self.project.pages) if all_pages else ([self.current_page] if self.current_page else [])
        from . import reading_guard as guard
        locked = self._bg_locked()   # (pages being read again: their estimate is redone)
        pages = [p for p in pages if p.index not in locked
                 and (getattr(p, "uncertain_systems", None) or getattr(p, "confirm", None))]
        if not pages:
            return
        guard.mark_undo(self, "Page vérifiée" if len(pages) == 1 else "Pages vérifiées")
        for p in pages:
            p.uncertain_systems = []
            p.confirm = []
            if [-1, "*"] not in (getattr(p, "checked_cells", None) or []):
                p.checked_cells = list(getattr(p, "checked_cells", None) or []) + [[-1, "*"]]   # overview too
        self.project.modified = True
        self._update_title()
        self.refresh_pages()
        QTimer.singleShot(0, self._refresh_checks)
        rest = sum(1 for p in self.project.pages if getattr(p, "uncertain_systems", None) or getattr(p, "confirm", None))
        self.statusBar().showMessage(("Toutes les pages sont vérifiées." if all_pages else
                                      f"Page {pages[0].index + 1} vérifiée." if len(pages) == 1 else
                                      f"{len(pages)} pages vérifiées.")
                                     + (f" Encore {rest} page(s) à vérifier." if rest else ""), 5000)

        def ov_refresh():
            sp_ = getattr(self, "structure_pane", None)
            ov = getattr(sp_, "overview", None)
            try:
                if ov is not None and not ov.isHidden() and type(ov).__name__ == "OverviewPanel":
                    ov.refresh()
                    sp_._mark_column()
            except RuntimeError:
                pass
        QTimer.singleShot(0, ov_refresh)

    # ------------------------------------------------ actions of the blue button
    def _next_in(self, key: str):
        """Next page in this state, if there is one (staves to check: on its first system to check)."""
        from ..page_state import next_page
        cur = self.current_page.index if self.current_page is not None else -1
        i = next_page(self.page_states(), cur, (key,))
        if i is not None and i != cur:
            page = self.project.pages[i]
            unsure = [int(s) for s in getattr(page, "uncertain_systems", None) or []]
            if key == "confirm" and unsure and min(unsure) > 0 and self._sys_dialog() is not None:
                self._goto_system(page, min(unsure))
            else:
                self.show_page(page)

    def _show_kept(self, key):
        """System left with a number of staves that does not match: shown again with its ticks."""
        d_ = self.structure_pane.dialog
        pre = self._pre_read_dialog()
        if pre is not None and key[0] == "pre":
            pre._pv_page = None
            pre._psys_next = key[2]
            self.structure_pane.show_view("page")
            pre.preview_page(self, key[1])
        elif d_ is not None and hasattr(d_, "kept_key"):
            k = next((k for k in range(len(d_.systems)) if d_.kept_key(k) == key), None)
            if k is not None:
                d_.k = k
                d_._load()

    def confirm_page(self):
        """"Confirm and next" (blue button): the staves and the instruments of the
        displayed system are right (its changes applied first), then the next system to confirm: on the page, then
        on the next page with some. Nothing to confirm on the page: simply the next system."""
        d_ = self._sys_dialog() if self._pre_read_dialog() is None else None
        at = d_.k if d_ is not None else -1
        if self.current_page is None:
            return
        if self.current_page.index in self._bg_locked():
            return
        i = self.current_page.index
        self._leave_panel()
        bad = next((k for k, e in self.__dict__.get("_kept_counts", {}).items()
                    if e["project"] is self.project and e["page"] == i), None)
        if bad is not None:
            self._show_kept(bad)
            self.statusBar().showMessage("Le nombre de portées attribuées doit d'abord tomber juste.", 8000)
            return
        pages = self.project.pages
        if i >= len(pages):
            return
        page = pages[i]
        unsure = sorted(int(s) for s in getattr(page, "uncertain_systems", None) or [])
        if d_ is not None and 0 <= at < len(d_.systems) and not unsure and not page.confirm \
                and at + 1 < len(d_.systems):
            d_._go(at + 1)
            return
        if d_ is not None and 0 <= at < len(d_.systems) and self._system_page(d_.systems[at]) == i:
            on_page = [k for k, r in enumerate(d_.systems) if self._system_page(r) == i]
            si = on_page.index(at)
            rest = [s for s in unsure if s != si and s < len(on_page)]
            if rest:
                # (the other systems have not been looked at: the page is not confirmed yet)
                if si in unsure:
                    from . import reading_guard as guard
                    guard.mark_undo(self, "Système vérifié")
                    page.uncertain_systems = [s for s in page.uncertain_systems if int(s) != si]
                    self.project.modified = True
                    self._update_title()
                    self.refresh_pages()
                    QTimer.singleShot(0, self._refresh_checks)
                d_._go(on_page[next((s for s in rest if s > si), rest[0])])
                return
        self.page_verified(pages=[page])
        self._next_in("confirm")
        if self.current_page is page and d_ is not None:
            d_._load()      # (last one: its state and its button)

    def accept_image(self):
        """"Image correct": poor scan of the displayed page (or of the selected pages) accepted as it is."""
        if self._page_locked_msg():
            return
        st = self.page_states()
        pages = [p for p in self._target_pages() if p.index in st and st[p.index].key == "image"]
        if not pages and self.current_page is not None:
            pages = [self.current_page]
        if not pages:
            return
        self._page_undo("Image acceptée", [])
        for p in pages:
            p.image_ok = True
        self.project.modified = True
        self._update_title()
        self._next_in("image")

    def reread_changed_page(self):
        """"Re-read the page": image changed: the whole page (corrections lost announced); staves or systems
        changed: the unchanged systems keep their corrections."""
        page = self.current_page
        if page is None or self.bg is not None:
            return
        if getattr(page, "source_dirty", False) or (page.reread or {}).get("unchecked"):
            self.read_command([page])
            return
        layer = getattr(getattr(self.structure_pane, "dialog", None), "systems_layer", None)
        if layer is not None and layer.page() is page and getattr(layer, "m", None) is not None:
            # (systems whose staves were assigned again in the panel: read again even if they look unchanged)
            layer.reread([layer._band_at(y) for y in (page.reread or {}).get("ys", [])])
        else:
            self._page_undo(f"Systèmes de la page {page.index + 1} relus", [])
            self._reread_keeping_systems(page, [])

    def _goto_system(self, page, si: int):
        """Recognition mode: system si (rank on the page) of the page, in the systems window."""
        self.show_page(page)

        def go():
            d_ = self.structure_pane.dialog
            systems = getattr(d_, "systems", None)
            if not systems:
                return
            on_page = [k for k, r in enumerate(systems) if self._system_page(r) == page.index]
            if on_page:
                d_._go(on_page[min(si, len(on_page) - 1)])
        QTimer.singleShot(120, go)

    def _refresh_checks(self):
        pane = {"source": getattr(self, "source_pane", None), "structure": getattr(self, "structure_pane", None),
                "edition": getattr(self, "edition_pane", None), "export": getattr(self, "export_pane", None)
                }.get(getattr(self, "mode", ""))
        ch = getattr(pane, "checks", None)
        if ch is not None:
            ch.refresh()
        self._refresh_card()
        if getattr(self, "blue", None) is not None:
            self.blue.refresh()   # (state of the page beside it, when the panel is hidden)

    def check_step(self, d: int):
        """F8 / Shift+F8: next / previous thing to deal with in the mode, as the arrows of the Score panel."""
        if self.mode == "export":
            return      # (nothing is corrected there: the links of the summary open the right mode)
        card = self.pages_summary.card_data
        if self.mode == "edition" or card is not None and card.keys:
            self.panel_step(d)
            return
        pane = {"source": self.source_pane, "structure": self.structure_pane, "export": self.export_pane}.get(self.mode)
        ch = getattr(pane, "checks", None)
        if ch is not None:
            ch.step(d)

    # ------------------------------------------------ pending changes of a mode
    def _dirty_pages(self):
        return [p for p in self.project.pages if getattr(p, "source_dirty", False)]

    def _pending(self, mode: str) -> bool:
        """Changes of a mode waiting for a reading: pages retouched after theirs (Source)."""
        return mode == "source" and bool(self._dirty_pages())

    def _update_pending(self):
        if hasattr(self, "mode_bar"):
            for m in ("source", "structure"):
                self.mode_bar.set_pending(m, self._pending(m))

    def source_next(self):
        """Source mode ▸ Next: Recognition mode (staves and instruments to check)."""
        if not self.project.pages:
            return
        if not self.project.score.parts and self.bg is None:
            self._ensure_kind()
            self.update_modes()
        self.set_mode("structure", force=True)

    def _ensure_kind(self) -> str:
        """Score type: choice of Source mode, otherwise detection (kept)."""
        pr = self.project
        if pr.score.parts:
            return pr.score.kind or ("score" if len(pr.score.parts) > 1 else "part")
        kind = self.source_pane.chosen_kind()
        lay = getattr(self, "_detected_layout", None)
        if not kind or lay is None:
            fut = getattr(self, "_detect_future", None)
            if fut is not None:
                # detection already started in the background: waiting for it (animated interface)
                from .busy import wait_for
                wait_for(self, fut.done, "Détection du type de partition et des portées…")
                lay, prof = fut.result()
                self._detect_future = None
            if fut is None or getattr(self, "_detect_sig", None) not in (None, self._pages_sig()):
                # (images prepared during the detection: staves located on the former image, detected again)
                self._detect_sig = self._pages_sig()
                lay, prof = self.run_waiting(lambda: self._detect_job(pr),
                                             "Détection du type de partition et des portées…")
            if prof is not None and not pr.score.quality:
                pr.set_profile(*prof)
            self._detected_layout = lay
            kind = kind or lay.kind
        return kind

    @staticmethod
    def _detect_job(pr):
        """Detection of the score type and profile (possibly outside the interface)."""
        lay = pr.detect_layout()
        prof = pr.detect_profile() if not pr.score.quality else None
        return lay, prof

    def _pages_sig(self):
        """Signature of the page images (preparation included): detection outdated if it changes."""
        pr = self.project
        return tuple((p.index, p.image_file, repr(getattr(p, "prep", None) or {})) for p in list(pr.pages)[:6]) \
            if pr is not None else ()

    def start_kind_detection(self, done=None) -> bool:
        """Detection of the score type in the background (the interface stays usable); done() called
        at the end. False if nothing to do."""
        pr = self.project
        if pr.score.parts or not pr.pages or getattr(self, "_detected_layout", None) is not None:
            return False
        if getattr(self, "_detect_future", None) is None:
            from concurrent.futures import ThreadPoolExecutor
            ex = self.__dict__.get("_bg_pool")
            if ex is None:
                ex = self._bg_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="detect")
            self._detect_future = ex.submit(self._detect_job, pr)
            self._detect_project = pr
            self._detect_sig = self._pages_sig()
            self.busy().start("kind", "Détection du type de partition")

        # (several requests during the same detection: each is notified at the end; before, only the first was
        # and "Detecting score type…" stayed displayed)
        waiters = self.__dict__.setdefault("_detect_waiters", [])
        if done is not None:
            waiters.append(done)
        fut0 = self._detect_future
        if getattr(self, "_detect_polling", None) is fut0:
            return True   # a wait is already running on this detection: it will call done()
        self._detect_polling = fut0

        def poll():
            fut = fut0
            if not fut.done():
                QTimer.singleShot(150, poll)
                return
            if getattr(self, "_detect_polling", None) is fut:
                self._detect_polling = None
            if getattr(self, "_detect_future", None) is fut:
                self._detect_future = None
            self.busy().stop("kind")
            if getattr(self, "_detect_project", None) is self.project and \
                    getattr(self, "_detect_sig", None) != self._pages_sig():
                # images changed during detection (automatic preparation: enlargement, cropping…): staves
                # located on the old image, detection redone
                self.busy().stop("kind")
                self._detected_layout = None
                if self.start_kind_detection():
                    return
            try:
                lay, prof = fut.result()
                if getattr(self, "_detect_project", None) is self.project and not self.project.score.parts:
                    self._detected_layout = lay
                    if prof is not None and not self.project.score.quality:
                        self.project.set_profile(*prof)
            except Exception:  # noqa: BLE001 — detection will be redone at reading
                pass
            ws = list(self._detect_waiters)
            self._detect_waiters.clear()
            for w in ws:
                try:
                    w()
                except Exception:  # noqa: BLE001
                    import traceback
                    traceback.print_exc()
        QTimer.singleShot(150, poll)
        return True

    def _pages_to_read(self):
        """Pages to read: panel selection (unread), otherwise all unread pages."""
        only = self.__dict__.get("_read_only")
        if only is not None:   # choice made just before the reading (forgotten once it starts)
            return [p for p in self.project.pages if not p.read and p.index in only]
        sel = [p for p in self._selected_pages() if not p.read]
        from ..page_state import no_music
        return sel if len(sel) > 1 else [p for p in self.project.pages if not p.read and not no_music(p)]

    @staticmethod
    def read_n_label(n: int) -> str:
        """"Read 5 pages" (primary button of Recognition mode: the unread pages)."""
        return f"Lire {n} page{'s' if n > 1 else ''}" if n else "Lire"

    def structure_launch(self, only=None):
        """Recognition mode ▸ "Read N pages": first reading or unread pages. only: pages chosen (selection),
        otherwise those of _pages_to_read."""
        pr = self.project
        if self.bg is not None or not pr.pages:
            return
        self._read_only = None
        self._leave_panel()
        n_pages = len(pr.pages)
        self.wait_preps()   # (can take pages without music out: the pages are renumbered)
        if len(pr.pages) != n_pages:
            self._enter_structure()
        if only is not None:
            only = [p for p in only if any(p is q for q in pr.pages)]   # (pages by themselves, not by number)
            self._read_only = {p.index for p in only}
        todo = self._pages_to_read()
        if only and not todo:
            self._read_only = None
            return
        keep = self._ask_not_ready(todo)
        if todo and not keep:
            return
        dlg = self.structure_pane.dialog
        if len(keep) < len(todo):
            self._read_only = {p.index for p in keep}   # "Read only the pages that are ready"
        if not pr.score.parts and dlg is not None and hasattr(dlg, "result_layout"):
            from . import arrivals
            from ..i18n import tr as _tr
            self.__dict__["_auto_read"] = None   # (the reading is starting: not a second time)
            try:
                late = arrivals.settle(self)   # instruments of the following pages, still without an answer
            except Exception:  # noqa: BLE001 — never prevents the reading
                traceback.print_exc()
                late = []
            if self.project is not pr or self.structure_pane.dialog is not dlg:
                return
            if late:
                self.structure_pane.notice.show_notice(
                    _tr("Ajoutés à la liste des instruments :") + " " + arrivals.listing(late) + ".")
            dlg._apply()   # full score: validated instruments, reading (_structure_before)
            return
        if not pr.score.parts and pr.is_score_parts():
            # full score + parts: the full-score instruments first (its first page)
            first = next((p for p in pr.pages if not pr.is_part_page(p)), None)
            if first is not None:
                self.show_page(first)
                QTimer.singleShot(0, self._enter_structure)
                self.statusBar().showMessage("Vérifiez les instruments du conducteur, puis « Lire » : les "
                                             "parties sont lues avec lui.", 8000)
            return
        if not pr.score.parts:
            from .modes import PartPanel
            lay = getattr(self, "_detected_layout", None)
            n_st = lay.staves if lay is not None and lay.kind == "part" else 1
            if isinstance(dlg, PartPanel):
                n_st = dlg.staves.value()            # staves per system and chosen instrument
                self._part_choice = dlg.choice()
                # objects to recognise: chosen in the panel (it is removed before reading; without this, the
                # same question was asked again in a window)
                self._part_objects = dlg.objects_result()
            pr.set_layout("part", None, n_st)
            pages = self._pages_to_read()
        else:
            pages = self._pages_to_read()
            if not pages:
                self._update_launch()   # nothing to read (re-read: "Read ▾" button of the bar)
                return
        if pages:
            self.structure_pane.set_message("Lecture en cours…")
            self.read_pages(pages)
            if self.bg is not None and self.mode == "structure":
                self._enter_structure()   # page being read, with its staves
            self._update_launch()

    def _update_launch(self):
        """Button and state of Recognition mode."""
        self._update_pending()
        pane = self.structure_pane
        if getattr(self, "blue", None) is not None:
            self.blue.refresh()
        self.reading.sync_bar(pane.read_b)

    # ---------------------------------------- instruments of a system, applied without a button
    def _leave_panel(self):
        """The displayed system is about to be left (other page or mode, reading, project closed): its changes are
        applied, or its ticks kept if the number of staves does not match."""
        d_ = self.structure_pane.dialog
        if d_ is None or getattr(d_, "project_ref", self.project) is not self.project:
            return
        if self.bg is not None:
            from . import reading_guard as guard
            d_ = self._read_dialog()
            if d_ is None:
                return   # (panel of before the reading, or progress)
            if not guard.free(self, d_.cur_range(d_.k)):
                d_.discard()
                return
        if hasattr(d_, "leave"):
            d_.leave()

    def _read_dialog(self):
        """Instruments panel of the systems already read, in Recognition mode (otherwise None)."""
        d_ = self.structure_pane.dialog if hasattr(self, "structure_pane") else None
        return d_ if d_ is not None and hasattr(d_, "system_keys") else None

    def _panel_in_use(self) -> bool:
        """A window, a menu or a drop-down list opened from the panel of Recognition mode is still displayed: built
        again now, the panel would delete it, or what it is about to change."""
        if getattr(self.structure_pane.dialog, "asking", 0):
            return True   # (window of an instrument: a child of the main window)
        for w in (QApplication.activeModalWidget(), QApplication.activePopupWidget()):
            while w is not None:
                if w is self.structure_pane:
                    return True
                w = w.parentWidget()   # (through the windows, unlike isAncestorOf)
        return False

    def _panel_waits(self, fn) -> bool:
        """Panel in use (_panel_in_use): fn is called once what is displayed over it is closed. False: it is not."""
        if not self._panel_in_use():
            return False
        waiting = self.__dict__.setdefault("_panel_later", [])
        waiting.append(fn)
        if len(waiting) == 1:
            pr = self.project

            def go():
                if self._panel_in_use():
                    QTimer.singleShot(100, go)
                    return
                fns, self._panel_later = self.__dict__.get("_panel_later") or [], []
                for f in fns if self.project is pr else ():
                    f()
            QTimer.singleShot(100, go)
        return True

    def _structure_follow(self, idx=(), leave: bool = False):
        """Recognition mode, while pages are being read (and at the end): the panel follows. A page that can now be
        changed, or that no longer can, gets its panel; the instruments panel that stays keeps its system, its tab and
        its ticks. idx: pages just inserted or checked. leave: the changes waiting are applied first."""
        if getattr(self, "mode", "") != "structure" or not hasattr(self, "structure_pane"):
            return
        if self._panel_waits(lambda: self._structure_follow(idx, leave)):
            return
        from . import reading_guard as guard
        from .modes import ReadingPanel
        d_ = self._read_dialog()
        if self.bg is not None:
            view = guard.view_of(self, self.current_page)
            if (view == "systems") != (d_ is not None):
                self._enter_structure()
                return
            if isinstance(self.structure_pane.dialog, ReadingPanel):
                self.structure_pane.dialog.show_current()
                return
        if d_ is None:
            if self.bg is None:
                self._enter_structure()
            return
        if leave:
            d_.leave()
        self._sys_keys_memo = None
        systems = guard.free_systems(self)
        keys = [self._system_key(r) for r in systems]
        was = d_.system_keys[d_.k] if 0 <= d_.k < len(d_.system_keys) else None
        near = [(abs(k2[1] - was[1]), k) for k, k2 in enumerate(keys) if was and k2 and k2[0] == was[0]]
        if not near:
            self._enter_structure()
            return
        k = min(near)[1]
        known = {getattr(o, "id", None) for o, _c in d_.rows}
        parts = {q.id for q in self._panel_parts()}
        same = keys == d_.system_keys
        d_.systems[:], d_.system_keys[:] = systems, keys
        d_.k = k
        if leave or (known - {None} != parts and not d_.dirty):
            d_._load()
        elif not same:
            d_.show_position()
            if d_.on_applied is not None:
                d_.on_applied()   # (columns of the overview)

    def _panel_apply(self, dlg, r, key, rows, staves=None, groups=None) -> str:
        """Instruments panel → score, for system r. The changes made on a system until it is left are one undo
        step: the state before the first one is given back, then the whole is applied again."""
        ed = self.editor
        g = self.__dict__.get("_sys_group")
        self._sys_group = None
        if g is not None and g["key"] == key and ed.undo_stack and ed.undo_stack[-1] is g["entry"]:
            ed.take_back()
            self._sys_keys_memo = None
            r = self._find_system(key, r)
        self._followed_n = 0
        dlg.only_groups = groups is not None and not staves and self._same_as_score(r, rows)
        if not staves and self._same_as_score(r, rows, groups):
            ed._same_state = None
            self._panel_done()   # back to the start: nothing to undo
        else:
            learned = []
            try:
                err = self._apply_and_verify(r, rows, False, staves=staves, learned=learned, groups=groups)
            finally:
                ed._same_state = None
            if err:
                return err
            self._sys_group = {"key": key, "entry": ed.undo_stack[-1], "learned": learned}
        dlg.followed = self._followed_n
        self._drop_kept(key, self._system_page(r), self._system_rank(r))
        self.page_states_later()
        return ""

    def _panel_done(self):
        self.project.modified = True
        self._sys_dialog_dirty = True
        self._update_title()
        self._update_undo_state()
        self.refresh_pages()

    def _panel_left(self):
        """System left: its undo step is closed; the names read in front of its staves are learned now, from
        the final choice."""
        g = self.__dict__.pop("_sys_group", None)
        if g and any(e is g["entry"] for e in self.editor.undo_stack):
            from .. import dictionaries as dic
            for lb, name in dict.fromkeys(g["learned"]):
                dic.learn_label(lb, name)

    def _system_counts(self, r) -> tuple:
        """(staves of each instrument on system r {rank of the part: number}, names read in front of them)."""
        sc = self.project.score
        ed = self.editor

        def base_of(pi):
            root, n = ed.divisi_root(sc.parts[pi].name)
            if n == 1:
                return pi
            return next((j for j, q in enumerate(sc.parts) if q.full_name() == root and
                         ed.divisi_root(q.name)[1] == 1), pi)
        counts, lus = {}, {}
        for pi in ed.system_staves(*r):
            b = base_of(pi)
            counts[b] = counts.get(b, 0) + 1
            lb = ed.staff_label(pi, *r)
            lus.setdefault(b, []).append(f"« {lb} »" if lb else "")
        return counts, lus

    def _panel_parts(self) -> list:
        """Instruments of the score as the panel lists them (without the extra staves of a section)."""
        return [q for q in self.project.score.parts if self.editor.divisi_root(q.name)[1] == 1]

    def _system_groups(self, r) -> list:
        """Instruments grouped on one staff on system r: [(host, [guests], upper / lower voices)]."""
        from ..shared_staves import spans_on
        sc = self.project.score
        return [(sc.parts[s.host], [sc.parts[g] for g in s.guests], s.share.split) for s in spans_on(sc, *r)]

    def _set_system_groups(self, r, groups):
        """Groups of system r: [(host, [guests], upper / lower voices)]. Those that the staves of the system do
        not allow are left out."""
        from .. import shared_staves as SS
        sc = self.project.score
        SS.drop(sc, [q.id for q in sc.parts], *r)
        rank = {q.id: k for k, q in enumerate(sc.parts)}
        for host, guests, split in groups:
            try:
                SS.group(sc, rank[host.id], [rank[g.id] for g in guests if g.id in rank], *r, split=split)
            except (KeyError, ValueError):
                continue

    def _staff_name(self, r, part) -> str:
        """Name read in front of the staff of the part on system r."""
        sc = self.project.score
        return self.editor.staff_label(sc.parts.index(part), *r).strip()

    def _alike_systems(self, r, host, guests, grouped: bool = False) -> list:
        """Other systems where the staff of host has the same printed name as on r and where the guests have no
        staff: they can be grouped the same way. grouped: the systems where they are grouped."""
        from ..shared_staves import same_name
        ed, ids = self.editor, {g.id for g in guests}

        def same(rr):
            return any(h is host and ids <= {g.id for g in gs} for h, gs, _sp in self._system_groups(rr))
        from .reading_guard import free
        if grouped:
            return [rr for rr in ed.system_ranges() if rr != r and same(rr) and free(self, rr)]
        name = self._staff_name(r, host)
        if not name:
            return []
        parts = self.project.score.parts
        hi, gi = parts.index(host), [parts.index(g) for g in guests]
        out = []
        for rr in ed.system_ranges():
            if rr == r or not ed.staff_visible(hi, *rr) or any(ed.staff_visible(g, *rr) for g in gi) or same(rr):
                continue
            if same_name(self._staff_name(rr, host), name) and free(self, rr):
                out.append(rr)
        return out

    def group_systems(self, ranges, host, guests, split: bool = False, on: bool = True) -> int:
        """The guests share the staff of host on these systems (on=False: no longer). One undo step. Returns the
        number of systems changed."""
        from .. import shared_staves as SS
        from .reading_guard import free
        ranges = [r for r in ranges if free(self, r)]   # (pages being read: locked)
        if not ranges:
            return 0
        sc, ed = self.project.score, self.editor
        self._panel_left()   # the undo step of the instruments panel, if any, is closed
        ed._snapshot("Instruments groupés" if on else "Instruments dégroupés", marks=True)
        n = 0
        for r in ranges:
            if on:
                try:
                    SS.group(sc, sc.parts.index(host), [sc.parts.index(g) for g in guests], *r,
                             split=split).split = bool(split)
                except ValueError:
                    continue
                n += 1
            else:
                n += bool(SS.drop(sc, [g.id for g in guests], *r))
            self._remember_forced(r)
        self.project.modified = True
        if getattr(self, "_sys_dialog_open", False):
            self._sys_dialog_dirty = True   # (score redrawn when the instruments panel closes)
        else:
            self.refresh()
        self._update_title()
        self._update_undo_state()
        self.page_states_later()
        self.statusBar().showMessage(f"{n} système(s) " + ("groupé(s)." if on else "dégroupé(s)."), 6000)
        return n

    def _same_as_score(self, r, rows, groups=None) -> bool:
        if groups is not None:
            ids = [getattr(o, "id", None) for o, *_ in rows]
            if sorted((h.id, sorted(g.id for g in gs), sp) for h, gs, sp in self._system_groups(r)) != \
                    sorted((ids[h] or "", sorted(ids[g] or "" for g in gs), sp) for h, gs, sp in groups):
                return False
        parts = self.project.score.parts
        counts = self._system_counts(r)[0]
        now = [(q.id, counts.get(pi, 0)) for pi, q in enumerate(parts) if self.editor.divisi_root(q.name)[1] == 1]
        return now == [(getattr(o, "id", None), n) for o, _nm, n, *_ in rows]

    # ticks of a system left with a number of staves that does not match (the page is "to confirm")
    def kept_counts(self, key):
        e = self.__dict__.setdefault("_kept_counts", {}).get(key)
        return (e["rows"], e["n"]) if e is not None and e["project"] is self.project else None

    def keep_counts(self, key, rows, n: int, page: int, system: int):
        why = f"Portées mal attribuées (système {system + 1})"
        self.__dict__.setdefault("_kept_counts", {})[key] = {"rows": rows, "n": n, "page": page, "why": why,
                                                            "project": self.project}
        pages = self.project.pages
        if 0 <= page < len(pages) and why not in pages[page].confirm:
            pages[page].confirm = list(pages[page].confirm) + [why]
            self.project.modified = True
        self.page_states_later()

    def _drop_kept(self, key, page=None, system: int = 0):
        """Ticks of a system no longer needed; page, system: its reason is removed too, even kept from an earlier
        session."""
        e = self.__dict__.setdefault("_kept_counts", {}).pop(key, None)
        why = f"Portées mal attribuées (système {system + 1})"
        if e is not None and e["project"] is self.project:
            page, why = e["page"], e["why"]
        if page is not None and page < len(self.project.pages) and why in self.project.pages[page].confirm:
            p = self.project.pages[page]
            p.confirm = [w for w in p.confirm if w != why]
            self.page_states_later()

    # before the first reading of a full score
    def _pre_step(self, label: str, key):
        """Undo step of a setting made before the reading; the next ones of the same system join it."""
        ed = self.editor
        g = self.__dict__.get("_pre_group")
        if g is not None and g[0] == key and ed.undo_stack and ed.undo_stack[-1] is g[1]:
            return
        self.project.score.__dict__.setdefault("_first_instruments", None)   # (so that an undo gives it back)
        ed._snapshot(label, marks=True)
        self._pre_group = (key, ed.undo_stack[-1]) if ed.undo_stack else None
        self._update_undo_state()

    def store_forced(self, page: int, systems: dict, groups: dict | None = None):
        """Before the reading: {system: names of its staves} of the page, taken as they are by the reading; groups:
        {system: instruments grouped on one staff} (shared_staves.page_groups)."""
        from ..shared_staves import set_page_groups
        self._pre_step("Instruments du système", (page, tuple(sorted(systems))))
        p = self.project.pages[page]
        p.forced_systems = [e for e in (p.forced_systems or []) if e and e[0] not in systems] + \
            [[s, list(v)] for s, v in sorted(systems.items())]
        for s, g in (groups or {}).items():
            set_page_groups(p, s, g)
        for s in systems:
            self._drop_kept(("pre", page, s), page, s)
        self.project.modified = True
        self._update_title()
        self.page_states_later()

    def store_first_instruments(self, page: int, n: int, specs: list, absent: list, forced: dict | None = None,
                                renamed: dict | None = None, groups: dict | None = None):
        """Before the reading: instruments of the score (their ticks are those of the first page of music),
        found again if the panel is opened again. forced: {system: names of its staves} of that page, for the
        reading. renamed: {former name: new name}, followed on the systems already set by hand."""
        import pickle
        from ..shared_staves import rename_on_pages, set_page_groups
        new = {"page": page, "n": n, "specs": specs, "absent": absent, "groups": groups or {}}
        if pickle.dumps(self.project.score.__dict__.get("_first_instruments")) == pickle.dumps(new):
            return
        self._pre_step("Instruments du conducteur", "model")
        self.project.score.__dict__["_first_instruments"] = new
        renamed = {a: b for a, b in (renamed or {}).items() if a != b}
        rename_on_pages(self.project.pages if renamed else (), renamed)
        for s, g in (groups or {}).items() if 0 <= page < len(self.project.pages) else ():
            set_page_groups(self.project.pages[page], s, g)
        for p in self.project.pages if renamed else ():
            if p.forced_systems:
                p.forced_systems = [[e[0], [("+" + renamed.get(x[1:], x[1:])) if x.startswith("+") else renamed.get(x, x)
                                            for x in e[1]]] for e in p.forced_systems if e]
        if forced and 0 <= page < len(self.project.pages):
            p = self.project.pages[page]
            p.forced_systems = [e for e in (p.forced_systems or []) if e and e[0] not in forced] + \
                [[s, list(v)] for s, v in sorted(forced.items())]
        self.project.modified = True
        self._update_title()

    def _panel_after_undo(self, was: tuple):
        """Undo / redo in Recognition mode: the instruments panel shows the state given back. was: (layout,
        instruments set before the reading) before the undo."""
        self._sys_group = self._pre_group = None
        d_ = self.structure_pane.dialog
        pre = self._pre_read_dialog()
        if pre is not None:
            self._detected_layout = was[0]
            view = self.structure_pane.shown_view()
            if was[1] is not self.project.score.__dict__.get("_first_instruments"):
                self._enter_structure()
                pre = self._pre_read_dialog()
            else:
                pre._pv_page = None
                ov = self.structure_pane.overview
                if ov is not None:
                    ov.edits = {}
                    ov._later()
            if pre is not None and self.current_page in self.project.pages:
                pre._psys_next = getattr(pre, "_cur_sys", None)
                if view != "page":
                    self.structure_pane.show_view(view)
                else:
                    pre.preview_page(self, list(self.project.pages).index(self.current_page))
        elif d_ is not None and hasattr(d_, "parts_fn"):
            d_._load()
            if d_.on_applied is not None:
                d_.on_applied()
        elif d_ is not None and hasattr(d_, "_init_values") and self.project.score.parts:
            d_.reload()

    # ---------------------------------------------------------- Structure
    def _enter_structure(self, keep: bool = True):
        """Panel of Recognition mode built again. keep: the tab of the names stays displayed, at the same place (only a
        page chosen by the user leaves it)."""
        if self._panel_waits(lambda: self._enter_structure(keep)):
            return
        pane = self.structure_pane
        at = pane.names.area.verticalScrollBar().value() if keep and pane.shown_view() == "names" else None
        self._build_structure()
        if at is not None and pane.names is not None:
            pane.show_view("names")
            QTimer.singleShot(0, lambda: pane.names is not None and pane.names.area.verticalScrollBar().setValue(at))

    def _build_structure(self):
        pane = self.structure_pane
        pr = self.project
        self._leave_panel()
        self._update_launch()
        if not pr.pages:
            pane.set_message("Ouvrez d'abord une partition (mode Source).")
            return
        if self.bg is not None:
            from .reading_guard import view_of
            if view_of(self, self.current_page) != "systems":
                # reading in progress: the displayed page, its staves (to be corrected if it waits) and its progress
                from .modes import ReadingPanel
                pane.set_dialog(ReadingPanel(self))
                return
        if pr.is_score_parts() and self.current_page is not None and pr.is_part_page(self.current_page):
            # full score + parts: page of a separate part → the list of parts
            from .modes import PartsPanel
            pane.set_dialog(PartsPanel(self), "")
            return
        kind = self._ensure_kind()
        self._update_launch()
        if kind != "score":
            # separate part: the page with its staves and the instrument (editable); parts in sequence: the
            # list of parts
            from .modes import PartPanel, PartsPanel
            pane.set_dialog(PartsPanel(self) if pr.is_parts() else PartPanel(self), "")
            return
        if pr.score.parts:
            sc = pr.score
            mi = 0
            cur = self.current_page
            if cur is not None:
                n = max(len(q.measures) for q in sc.parts)
                mi = next((k for k in range(n) for q in sc.parts if k < len(q.measures)
                           and q.measures[k].bbox is not None and q.measures[k].bbox.page == cur.index), None)
                if mi is None:
                    # page without any measure (not read, or its reading lost): stay on it (the systems window
                    # would open on the first page) and offer to read it
                    pane.set_message(f"La page {cur.index + 1} n'a aucune mesure reconnue. Sélectionnez-la dans le "
                                     "volet Partition et cliquez sur « Lire » pour la lire.")
                    return
                mi = mi or 0
            dlg = self._make_system_dialog(mi)
            if dlg is None:
                pane.set_message("Aucune portée lue : relisez les pages (mode Source).")
                return
            self._sys_dialog_open, self._sys_dialog_dirty = True, False
            dlg.finished.connect(lambda r, d=dlg: QTimer.singleShot(0, lambda: self._structure_after(d, r)))
            self._embed_tidy(dlg, ("Fermer",))
            pane.set_dialog(dlg)
            return
        lay = getattr(self, "_detected_layout", None)
        if lay is not None and getattr(self, "_detect_sig", None) not in (None, self._pages_sig()):
            lay = None   # staves located on the image before its preparation (automatic cropping…): again
        if lay is None or lay.kind != "score":
            self._detect_sig = self._pages_sig()

            def job():
                lay_ = pr.detect_layout()
                return lay_, (pr.detect_profile() if not pr.score.quality else None)
            lay, prof = self.run_waiting(job, "Détection des portées et des instruments…")
            if prof is not None and not pr.score.quality:
                pr.set_profile(*prof)
        self._detected_layout = lay
        own = pr.score.__dict__.get("_first_instruments")
        if own and (own["page"], own["n"]) == (getattr(lay, "page", -1), len(getattr(lay, "boxes", None) or [])):
            lay = copy.copy(lay)   # (what was detected stays as it is, for Ctrl+Z)
            lay.specs, lay.absent = list(own["specs"]), list(own["absent"])   # set by hand before
        dlg = self._score_layout_dialog(lay)
        if dlg is None:
            dlg = InstrumentsDialog(self, "score", lay.specs, lay.reason, lay.staves, **self._page_preview_args())
        dlg.finished.connect(lambda r, d=dlg: QTimer.singleShot(0, lambda: self._structure_before(d, r)))
        self._embed_tidy(dlg, ("Annuler", "Valider et lire", "OK", "Cancel"))
        pane.set_dialog(dlg, "")
        QTimer.singleShot(0, self._update_page_nav)   # "Page 3/18 · syst. 1/2"
        from . import arrivals
        QTimer.singleShot(400, lambda: arrivals.watch(self))   # names of the other pages, in the background

    def _embed_tidy(self, dlg, texts):
        """Window embedded in Recognition mode: buttons and navigation already in the mode bar (tabs,
        "Read" / "Corrections ▸", pages) hidden."""
        from PySide6.QtWidgets import QPushButton as _QPB
        for b in dlg.findChildren(_QPB):
            if b.text() in texts or i18n_is_text(b.text(), *texts):
                b.hide()
        v = getattr(dlg, "viewer", None)
        for w_ in (getattr(v, "prev_b", None), getattr(v, "label", None), getattr(v, "next_b", None)):
            if w_ is not None:
                w_.hide()

    def _structure_before(self, dlg, result):
        """Full-score window before reading validated: instruments fixed, reading."""
        if self.mode != "structure":
            return
        if result != QDialog.Accepted:
            self.set_mode("source")
            return
        pr = self.project
        self._store_staff_edits(dlg)
        kind, specs = dlg.result_layout()
        pr.set_layout(kind, specs if kind == "score" else None, dlg.staves())
        if kind == "score" and hasattr(dlg, "staff_edits") and specs:
            pr.remember_layout(dlg.staff_edits()[0], dlg.n_staves, specs)
        pages = self._pages_to_read()
        if pages:
            self.structure_pane.set_message("Lecture en cours…")
            self.read_pages(pages)
            if self.bg is not None and self.mode == "structure":
                self._enter_structure()   # page being read, with its staves
        self._update_launch()

    def _structure_after(self, dlg, result):
        """Systems window (read pages) closed or applied with a re-read."""
        if self.structure_pane.dialog is not dlg:
            return
        self._sys_dialog_open = False
        if self._sys_dialog_dirty:
            self.refresh()
        self.set_mode("edition", force=True)   # "Close"

    def _leave_structure(self):
        self._leave_panel()
        self.structure_pane.clear()
        if getattr(self, "_sys_dialog_open", False):
            self._sys_dialog_open = False
            if self._sys_dialog_dirty:
                self.refresh()

    # ------------------------------------------------ Source mode: image preparation
    def _prep_procs(self, n_pages: int):
        """Processes of the automatic preparation (kept until the end of the preparations), or None
        (a single page, or parallel reading impossible)."""
        if n_pages < 2:
            return None
        ex = self.__dict__.get("_prep_proc_pool")
        if ex is not None:
            return ex
        try:
            import multiprocessing as mp
            from concurrent.futures import ProcessPoolExecutor
            from .. import parallel_read as PR
            from ..learning import active_profile
            n = PR.n_workers(n_pages)
            if n < 2:
                return None
            cfg = PR.settings_snapshot(active_profile(), getattr(self.project, "single_line", False))
            cfg["threads"] = max(1, round(max(1, (os.cpu_count() or 2) // 2) / n))
            ex = ProcessPoolExecutor(max_workers=n, mp_context=mp.get_context("spawn"),
                                     initializer=PR._init, initargs=(cfg, None))
        except Exception:  # noqa: BLE001
            return None
        self._prep_proc_pool = ex
        return ex

    def analysis_procs(self):
        """Processes of the page analysis before reading (staves, names, clefs; overview), kept until
        the end of the analysis; None: threads."""
        ex = self.__dict__.get("_analysis_pool")
        if ex is not None:
            return ex
        try:
            import multiprocessing as mp
            from concurrent.futures import ProcessPoolExecutor
            from .. import parallel_read as PR
            from ..learning import active_profile
            n = max(2, min(6, (os.cpu_count() or 2) // 2))
            cfg = PR.settings_snapshot(active_profile(), getattr(self.project, "single_line", False))
            cfg["threads"] = max(1, round(max(1, (os.cpu_count() or 2) // 2) / n))
            ex = ProcessPoolExecutor(max_workers=n, mp_context=mp.get_context("spawn"),
                                     initializer=PR._init, initargs=(cfg, None))
            ex._ps_n = n
        except Exception:  # noqa: BLE001
            return None
        self._analysis_pool = ex
        return ex

    def analysis_procs_stop(self):
        ex = self.__dict__.get("_analysis_pool")
        self._analysis_pool = None
        if ex is not None:
            try:
                ex.shutdown(wait=False, cancel_futures=True)
            except Exception:  # noqa: BLE001
                pass

    def _prep_procs_stop(self):
        ex = self.__dict__.get("_prep_proc_pool")
        self._prep_proc_pool = None
        if ex is not None:
            try:
                ex.shutdown(wait=False, cancel_futures=True)
            except Exception:  # noqa: BLE001
                pass

    @staticmethod
    def _prep_job(pr, page):
        """Automatic settings of a page and processed image (outside the interface)."""
        from .. import source_prep as SP
        return SP.prepare_page(pr.base_gray(page), pr.page_digital(page), page.keep, not page.side_ok)

    def start_auto_prep(self, pages=None):
        """On opening: automatic settings of each page, in the background (progress on the pages, see
        prep_progress, then ✦; list in the notifications)."""
        pr = self.project
        pages = [p for p in (pages if pages is not None else pr.pages)
                 if not getattr(p, "prep", None) and not p.read]
        if not pages:
            return
        jobs = self.__dict__.setdefault("_prep_jobs", [])
        busy = self.__dict__.setdefault("_prep_busy", set())
        todo = [p for p in pages if not any(j[1] is p for j in jobs)]
        pex = self._prep_procs(len(todo) + len(jobs)) if todo else None
        for p in todo:
            fut = None
            if pex is not None:
                # preparation in separate processes: several pages at the same time (in the interface, two
                # threads shared a single core: 10 to 20 s per scanned full-score page, one after the other)
                try:
                    import copy as _copy
                    fut = pex.submit(SP_auto_page_job(), _copy.deepcopy(p), pr.page_image_path(p, render=False),
                                     pr.orig_path(p), pr.page_digital(p), not p.side_ok)
                    fut._ps_proc = True
                except Exception:  # noqa: BLE001 — processes refused: preparation in the interface
                    self._prep_proc_pool = None
                    pex = None
                    fut = None
            if fut is None:
                from concurrent.futures import ThreadPoolExecutor
                ex = self.__dict__.get("_prep_pool")
                if ex is None:
                    ex = self._prep_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="prep")
                fut = ex.submit(self._prep_job, pr, p)
            fut._ps_turns = p.turns
            jobs.append((pr, p, fut))
            busy.add(p.index)
        self._prep_msgs = getattr(self, "_prep_msgs", [])
        if self.__dict__.get("_prep_progress") is None:
            from .prep_progress import PrepProgress
            self._prep_progress = PrepProgress(self)
        self._prep_progress.start()
        self._mark_pages()
        self._prep_done_n = getattr(self, "_prep_done_n", 0)
        self._prep_total = len(jobs) + self._prep_done_n
        self.busy().start("prep", "Préparation automatique des images", self._prep_total)
        self.statusBar().showMessage(f"Préparation automatique des images : {len(jobs)} page(s)…")
        QTimer.singleShot(300, self._prep_poll)

    def _prep_poll(self, wait: bool = False):
        jobs = self.__dict__.get("_prep_jobs") or []
        if not jobs:
            return
        done = [j for j in jobs if wait or j[2].done()]
        changed = False
        changed_pages = []
        again = []
        for j in done:
            jobs.remove(j)
            pr, page, fut = j
            self._prep_busy.discard(page.index)
            if page.turns != fut._ps_turns and pr is self.project and page in pr.pages:
                again.append(page)   # turned by hand meanwhile: its settings are those of the former image
                continue
            self._prep_done_n = getattr(self, "_prep_done_n", 0) + 1
            try:
                res = fut.result()
                if getattr(fut, "_ps_proc", False):
                    prep, img, rendered, quality, music, side = res
                    if rendered and pr is self.project and page in pr.pages:
                        # PDF page rendered by the process: resolution and dimensions
                        page.dpi, page.width, page.height = rendered
                else:
                    prep, img, quality, music, side = res
            except Exception as ex_:  # noqa: BLE001 — the page stays as it is
                if pr is self.project:   # (project closed in the meantime: irrelevant)
                    crashlog.breadcrumb(f"préparation automatique impossible : {ex_}")
                continue
            if pr is not self.project or page not in pr.pages or page.read or getattr(page, "prep", None):
                continue
            from .. import source_prep as SP
            page.prep_quality = quality
            page.music = music
            self.__dict__.setdefault("_sides", []).append((page, side))
            if side == "down":   # (before the settings, computed on the page the right way up)
                pr.rotate_page(page, 2)
                self.__dict__.setdefault("_turned", []).append(page)
                changed = True
            page.side_ok = True
            if music == "none":
                self.__dict__.setdefault("_no_music", []).append(page)
            if not SP.is_empty(prep):
                pr.set_prep(page, prep, image=img)
                self._prep_msgs.append(f"Page {page.index + 1} : " + ", ".join(SP.describe(prep)))
                changed = True
                changed_pages.append(page)
        if again:
            self.start_auto_prep(again)
        if changed:
            self.refresh_pages()
            if self.mode == "source":
                self.source_pane.refresh()
            d_ = self._pre_read_dialog()
            pages_ = list(self.project.pages)
            model_ = pages_[d_._page] if d_ is not None and 0 <= getattr(d_, "_page", -1) < len(pages_) else None
            if d_ is not None and not getattr(d_, "dirty", False) and self.bg is None and \
                    any(p_ is model_ for p_ in changed_pages):
                # (only if the model page changed: otherwise, with many pages, the window was redone at each
                # prepared page and the screen jumped); instruments window opened on the image before
                # preparation: shifted markers (enlarged, cropped image); redone on the prepared image
                QTimer.singleShot(0, self._enter_structure)
        else:
            self._mark_pages()
        if jobs:
            QTimer.singleShot(300, self._prep_poll)
            d_ = getattr(self, "_prep_done_n", 0)
            self.busy().update_job("prep", d_, max(getattr(self, "_prep_total", 0), d_ + len(jobs)))
            self.statusBar().showMessage(f"Préparation automatique des images : {len(jobs)} page(s) restante(s)…")
            return
        late = self._turn_doubtful()
        if late:
            self.start_auto_prep(late)
            return
        self._prep_done_n = 0
        self._prep_procs_stop()
        self.busy().stop("prep")
        msgs, self._prep_msgs = self._prep_msgs, []
        if msgs:
            self.notif_button.add("Préparation automatique des images", "\n".join(msgs))
            self.statusBar().showMessage(f"{len(msgs)} page(s) préparée(s) automatiquement (détail : notifications ; "
                                         "mode Source pour modifier).", 8000)
        else:
            self.statusBar().showMessage("Images vérifiées : aucune préparation nécessaire.", 5000)
        turned = self._say_turned()
        self._drop_no_music(delay=14000 if turned else 1500)   # (one bubble at a time)

    def _turn_doubtful(self) -> list:
        """Pages just prepared whose side is in doubt (a single staff…), when the others were all upside down: turned
        like them. Returns them, to prepare again."""
        pr = self.project
        sides = [(p, s) for p, s in self.__dict__.pop("_sides", []) if any(p is q for q in pr.pages) and not p.read]
        if sum(s == "down" for _p, s in sides) < 3 or any(s == "up" for _p, s in sides):
            return []
        late = [p for p, s in sides if s == "?" and not p.turns]
        for p in late:
            pr.set_prep(p, {})
            pr.rotate_page(p, 2)
            self.__dict__.setdefault("_turned", []).append(p)
        return late

    def _say_turned(self) -> list:
        """End of the automatic preparation: the pages turned the right way up are told, with a button to put them
        back as they were."""
        pr = self.project
        pages = [p for p in self.__dict__.pop("_turned", []) if any(p is q for q in pr.pages)]
        if not pages:
            return []
        if any(p is self.current_page for p in pages):
            self.show_page(self.current_page)
        if pr.score.ui_state.get("parts_detected"):
            self._parts_after_rotation()
        txt = (_tr(f"{len(pages)} page(s) à l'envers remise(s) à l'endroit")
               + f" ({self._num_list(sorted(p.index + 1 for p in pages))}).")
        self.notif_button.add("Pages à l'envers", txt)
        QTimer.singleShot(1500, lambda: self.project is pr and self.toast.show_message(
            txt, 15000, action=(_tr("Annuler"), lambda: self._turn_back(pages))))
        return pages

    def _turn_back(self, pages):
        """Pages turned by the automatic preparation: as they were scanned, and prepared again that way."""
        pr = self.project
        files = {p.image_file for p in pages}
        pages = [p for p in pr.pages if p.image_file in files]   # (an undo replaces the objects)
        if not pages or not self.leave_settings() or self._page_locked_msg():
            return
        self._page_undo("Rotation de page(s)", pages)
        for p in pages:
            if p.read:
                p.source_dirty = True
            pr.set_prep(p, {})
            pr.rotate_page(p, 2)
        self.refresh_pages()
        self.show_page(pages[0])
        self._update_title()
        self._parts_after_rotation()
        self.start_auto_prep(pages)

    # ------------------------------------------------------------ pages without music
    def _drop_no_music(self, delay: int = 1500):
        """End of the automatic preparation: the pages of the opened document without any staff (cover,
        preface…) are taken out, once; a message offers to put them back."""
        pr = self.project
        if self.bg is not None:
            return   # pages added during a reading: dealt with at its end
        found = [p for p in self.__dict__.pop("_no_music", []) if any(p is q for q in pr.pages) and not p.read]
        if not found:
            return
        gone = pr.pages_without_music(found)
        if not gone:
            for p in found:
                p.music = ""   # (no staff anywhere: the search is in doubt, the pages can be read)
            self._mark_pages()
            self.statusBar().showMessage("Aucune portée trouvée sur ces pages : aucune n'a été retirée.", 10000)
            return
        if str(self.settings.value("drop_no_music", "true")).lower() not in ("true", "1"):
            self._mark_pages()
            return
        self._leave_panel()
        nums = [p.index + 1 for p in gone]
        self._page_undo("Pages sans musique retirées", [])
        pr.set_aside(gone)
        self._pages_moved(gone)
        n = len(nums)
        txt = (_tr(f"{n} page(s) sans musique retirée(s)") + f" ({self._num_list(nums)}). "
               + _tr("Elles restent dans le projet."))
        self.notif_button.add("Pages sans musique", txt)
        # (after the messages of the instruments panel, shown again with the new page numbers)
        QTimer.singleShot(delay, lambda: self.project is pr and pr.score.set_aside and self.toast.show_message(
            txt, 15000, action=("Rétablir les pages", lambda: self.put_back_pages(gone))))

    @staticmethod
    def _num_list(nums) -> str:
        """[1, 2, 3, 36] → "1–3, 36"."""
        runs = []
        for k in nums:
            if runs and k == runs[-1][1] + 1:
                runs[-1][1] = k
            else:
                runs.append([k, k])
        return ", ".join(str(a) if a == b else f"{a}–{b}" if b > a + 1 else f"{a}, {b}" for a, b in runs)

    def put_back_pages(self, pages=None):
        """Pages without music put back among the pages (None: all)."""
        pr = self.project
        files = {p.image_file for p in (pages if pages is not None else pr.score.set_aside)}
        back = [p for p in pr.score.set_aside if p.image_file in files]   # (an undo replaces the objects)
        if not back or self._page_locked_msg():
            return
        self._leave_panel()
        self._page_undo("Pages rétablies", [])
        pr.put_back(back)
        self._pages_moved([])
        self.show_page(back[0])
        self.statusBar().showMessage(f"{len(back)} page(s) rétablie(s) à leur place.", 5000)

    def _pages_moved(self, gone):
        """Pages renumbered (some taken out or put back): list, displayed page and instruments panel."""
        pr = self.project
        if self.current_page is None or any(self.current_page is p for p in gone):
            self.current_page = pr.pages[0] if pr.pages else None
        self._sys_group = self._pre_group = None
        self.__dict__.pop("_staff_boxes", None)
        self.refresh_pages()
        self.refresh()
        if self.current_page is not None:
            self.show_page(self.current_page)
        self._update_title()
        if self.mode == "structure":
            QTimer.singleShot(0, self._enter_structure)

    def _show_aside(self):
        """Score panel, "3 ignored pages · Show": their section, at the end of the list."""
        L = self.pages_list
        for k in range(L.count()):
            if L.row_data(L.item(k)).get("kind") == "ignored":
                L.scrollToItem(L.item(k), QAbstractItemView.PositionAtTop)
                return

    def _restore_aside(self, file: str):
        """Ignored pages: "Put back" one of them, or all ("")."""
        self.put_back_pages([p for p in self.project.score.set_aside if p.image_file == file] if file else None)

    # ------------------------------------------------------------------ attentes
    def busy(self):
        """Background work indicator (spinner and gauge in the status bar)."""
        b = self.__dict__.get("_busy_ind")
        if b is None:
            from .busy import BusyIndicator
            b = self._busy_ind = BusyIndicator(self)
            self.statusBar().addPermanentWidget(b)
        return b

    def run_waiting(self, fn, text: str, progress=None):
        """fn() executed outside the interface; the interface stays animated, with a veil (spinner,
        text, gauge) if the wait goes on. Returns the result (or raises its error)."""
        from concurrent.futures import ThreadPoolExecutor
        from .busy import wait_for
        ex = self.__dict__.get("_wait_pool")
        if ex is None:
            ex = self._wait_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="wait")
        fut = ex.submit(fn)
        wait_for(self, fut.done, text, progress)
        return fut.result()

    def wait_preps(self):
        """Before a reading: automatic preparations in progress finished (veil with the gauge of the
        remaining pages, the interface stays animated)."""
        jobs = self.__dict__.get("_prep_jobs") or []
        if not jobs:
            return
        # (copy: _prep_poll removes the finished pages from the list, the gauge stayed at 0 / N)
        mine = list(jobs)
        total = len(mine)
        from .busy import wait_for
        wait_for(self, lambda: all(j[2].done() for j in mine), "Préparation automatique des images…",
                 lambda: (sum(1 for j in mine if j[2].done()), total), delay_ms=150)
        self._prep_poll(wait=True)
        self.wait_preps()   # (pages turned meanwhile: prepared again)

    def prep_pages(self, pages, update, label: str, images=None) -> bool:
        """Source mode processing on pages: update(page, prep) → new prep. Undoable; page already
        read: to re-read."""
        pages = [p for p in pages if p is not None]
        if not pages or self._page_locked_msg():
            return False
        self.wait_preps()
        self._page_undo(label, pages)
        dlg = self._wait_dialog(label, label + "…") if len(pages) > 2 else None
        QApplication.setOverrideCursor(Qt.WaitCursor)
        n = 0
        try:
            for k, p in enumerate(pages):
                self._gauge(dlg, 100 * k / len(pages), f"{label} : page {p.index + 1}")
                old = dict(getattr(p, "prep", None) or {})
                new = update(p, dict(old))
                if new is None or new == old:
                    continue
                if p.read:
                    p.source_dirty = True   # to re-read (state of the page)
                self.project.set_prep(p, new, (images or {}).get(p.index))
                n += 1
        finally:
            QApplication.restoreOverrideCursor()
            if dlg is not None:
                dlg.close()
        self.refresh_pages()
        if self.mode == "source":
            self.source_pane.refresh()
        self._update_title()
        self._update_pending()
        return n > 0

    def auto_prep_now(self, pages):
        """Optimise automatically (bar, menu, right-click): settings recomputed."""
        if not self.leave_settings():
            return
        pr = self.project
        pages = [p for p in pages if p is not None]
        done, images = self._auto_prep_parallel(pages)

        def upd(p, _prep):
            if p.index in done:
                return done[p.index]
            from .. import source_prep as SP
            base = pr.base_gray(p)
            digital = pr.page_digital(p)
            prep = SP.auto(base, digital, "" if digital else SP.page_quality(base))
            SP.final_quality(prep, "")
            return prep
        if self.prep_pages(pages, upd, "Optimisation automatique", images):
            from .. import source_prep as SP
            self.notif_button.add("Optimisation automatique",
                                  "\n".join(f"Page {p.index + 1} : " + (", ".join(SP.describe(p.prep)) or "rien à faire")
                                            for p in pages))

    def _auto_prep_parallel(self, pages):
        """Settings and images of several pages computed in separate processes, several pages at the same time
        (as at opening; one after the other in the interface it was much slower). Returns ({page: prep},
        {page: image}); empty if not possible (each page is then computed in the interface)."""
        if len(pages) < 2 or self.bg is not None:
            return {}, {}
        pr = self.project
        self.wait_preps()
        pex = self._prep_procs(len(pages))
        if pex is None:
            return {}, {}
        import copy as _copy
        futs = []
        try:
            for p in pages:
                futs.append((p, pex.submit(SP_auto_page_job(), _copy.deepcopy(p), pr.page_image_path(p, render=False),
                                           pr.orig_path(p), pr.page_digital(p))))
        except Exception:  # noqa: BLE001
            return {}, {}

        def job():
            out = {}
            for p_, f_ in futs:
                try:
                    out[p_.index] = f_.result()
                except Exception:  # noqa: BLE001
                    pass
            return out
        try:
            res = self.run_waiting(job, f"Optimisation automatique de {len(pages)} pages…") or {}
        except Exception:  # noqa: BLE001
            return {}, {}
        finally:
            self._prep_procs_stop()
        preps = {i: r[0] for i, r in res.items()}
        imgs = {i: r[1] for i, r in res.items() if r[1] is not None}
        return preps, imgs

    def reset_prep(self, pages):
        if not self.leave_settings():
            return
        self.prep_pages([p for p in pages if getattr(p, "prep", None)], lambda p, _x: {}, "Image d'origine")

    def adjust_pages(self, pages, contrast, brightness):
        """Source mode: contrast and brightness of the pages (from their original)."""
        if not pages or self._page_locked_msg():
            return
        self._page_undo("Contraste et luminosité", pages)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for p in pages:
                if p.read:
                    p.source_dirty = True   # to re-read (state of the page)
                self.project.adjust_page(p, contrast, brightness)
        finally:
            QApplication.restoreOverrideCursor()
        self.refresh_pages()
        self.show_page(self.current_page or pages[0])
        self._update_title()

    # ============================================================ fichiers
    def _confirm_discard(self) -> bool:
        if not self.leave_settings():
            return False
        if getattr(self, "bg", None) is not None:
            QMessageBox.information(self, "Reconnaissance en cours",
                                    "Une reconnaissance est en cours : arrêtez-la d'abord.")
            return False
        if not self.project.modified:
            return True
        r = QMessageBox.question(self, "PartiScan", "Le projet a été modifié. L'enregistrer ?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.save_project()
        return r == QMessageBox.Discard

    def _ask_replace(self) -> bool:
        """New PDF / image while a score is open: replace it or add the pages to it. Returns False if
        the user cancels."""
        self._import_as_parts = False
        if not self.project.pages:
            return True
        box = QMessageBox(self)
        box.setWindowTitle("Ouvrir")
        box.setIcon(QMessageBox.Question)
        box.setText("Une partition est déjà ouverte.")
        box.setInformativeText("Remplacer la partition actuelle par ce document, ou ajouter ses pages à la "
                               "partition actuelle ?")
        rb = box.addButton("Remplacer", QMessageBox.AcceptRole)
        ab = box.addButton("Ajouter les pages", QMessageBox.ActionRole)
        pt = (getattr(self.project.score, "project_type", "") or "")
        pb = None
        if pt in ("", "score", "score_parts"):
            pb = box.addButton("Ajouter comme parties séparées", QMessageBox.ActionRole)
            pb.setToolTip("Parties séparées du conducteur (IMSLP…) : lues pour corriger le conducteur, "
                          "elles ne sont pas montrées en mode Corrections (projet « Conducteur amélioré avec des parties »)")
            box.setInformativeText(box.informativeText() + "\n\nParties séparées du même morceau (conducteur amélioré "
                                   "avec des parties) : elles servent à corriger la lecture du conducteur.")
        box.addButton("Annuler", QMessageBox.RejectRole)
        box.setDefaultButton(rb)
        box.exec()
        self._import_as_parts = pb is not None and box.clickedButton() is pb
        if self._import_as_parts:
            return True
        if box.clickedButton() is rb:
            if not self._confirm_discard():
                return False
            self._set_project(Project())
            return True
        return box.clickedButton() is ab

    def _set_project(self, project: Project, gauge=None):
        self.player.stop()
        if getattr(self, "_mixer", None) is not None:
            self._mixer.hide()
        old = self.project
        if hasattr(self, "source_pane"):
            self.source_pane.panel.forget()
        self.project = project
        self.editor = Editor(project.score)
        before = self.overview()
        self._view_ids = None   # full score displayed
        self._overview_changed(before)
        if hasattr(self, "engine_actions"):
            self._apply_project_engine()
        self.current_page = project.pages[0] if project.pages else None
        self._detected_layout = None
        self._part_choice = ""
        if getattr(self, "timing_filter", None) is not None:
            self.timing_filter.setCurrentIndex(0)   # new score: all errors (the filter hid some)
        if hasattr(self, "source_pane"):
            self.source_pane.reset_kind()
        if hasattr(self, "export_pane"):
            self.export_pane.excluded = set()
        if old is not project:
            old.close()
        self._gauge(gauge, 55, "Affichage des pages…")
        n_ = max(1, len(project.pages))
        self.refresh_pages(lambda i: self._gauge(gauge, 55 + 15 * (i + 1) / n_,
                                                 f"Affichage des pages : vignette {i + 1}/{n_}"))
        self._gauge(gauge, 70, "Vérification des mesures…")
        self._refresh_gauge = gauge
        try:
            self.refresh()
        finally:
            self._refresh_gauge = None
        self._update_title()
        if hasattr(self, "mode_bar"):
            self.set_mode("edition" if project.score.parts else "source", force=True)

    def new_project(self):
        """File ▸ New project: home screen (one card per project type)."""
        self.set_mode("home", force=True)

    def open_recent_project(self, path):
        if self._confirm_discard():
            self._open_project_path(path)

    def new_project_flow(self, ptype: str):
        """Home ▸ new project of the chosen type. "capture": screenshot pasted, then everything is done
        automatically (type, staves, instruments, reading) up to Corrections mode. "part", "score",
        "parts", "score_parts": files chosen, Source mode with the project type already set (no
        information window: title and composer are read on the first page). "score_parts": the full
        score, then its separate parts."""
        capture = ptype == "capture"
        paths, part_paths = [], []
        if not capture:
            heads = {"part": "Nouveau projet : la partie à importer",
                     "score": "Nouveau projet : le conducteur à importer",
                     "parts": "Nouveau projet : les parties à importer",
                     "score_parts": "Nouveau projet : le conducteur à importer"}
            paths, _ = QFileDialog.getOpenFileNames(
                self, heads.get(ptype, "Nouveau projet : partitions à importer"), self._last_dir(),
                "Partitions (*.pdf *.png *.jpg *.jpeg *.tif *.tiff *.bmp);;Tous les fichiers (*)")
            if not paths:
                return
            self._set_last_dir(paths[0])
            if ptype == "score_parts":
                # the separate parts of the same piece (can also be added later: Open ▸ "Add as separate parts")
                part_paths, _ = QFileDialog.getOpenFileNames(
                    self, "Nouveau projet : les parties séparées du conducteur", self._last_dir(),
                    "Partitions (*.pdf *.png *.jpg *.jpeg *.tif *.tiff *.bmp);;Tous les fichiers (*)")
        elif QApplication.clipboard().image().isNull() and not (QApplication.clipboard().mimeData() and
                                                                 QApplication.clipboard().mimeData().hasUrls()):
            QMessageBox.information(self, "Coller une capture",
                                    for_os("Le presse-papiers ne contient pas d'image.\n\nFaites une capture avec "
                                           "Win+Maj+S (outil Capture d'écran de Windows), sélectionnez la partition, "
                                           "puis revenez ici."))
            return
        if not self._confirm_discard():
            return
        self._set_project(Project())
        eng = (self.home_pane.engine_choice() if hasattr(self, "home_pane") else "") or self._engine_setting()
        if eng:
            self._set_engine(eng, project=True)
            self.project.modified = False
        if capture:
            self.paste_capture(replace=False, auto=False)
        else:
            # long PDF: pages to import asked (number of pages: Preferences)
            self.import_paths(paths, read=False, confirm_pages=True)
            if part_paths and self.project.pages:
                self._import_as_parts = True
                self.import_paths(part_paths, read=False)
        if not self.project.pages:
            self.set_mode("home", force=True)
            return
        if capture:
            QTimer.singleShot(0, lambda: project_start.begin(self, capture=True))
        else:
            QTimer.singleShot(0, lambda: self._full_start(ptype))

    def _full_start(self, ptype: str = "part"):
        """Project of a type chosen on the home screen: Source mode, title and composer read on the
        first page, type set (no window); a detection that contradicts the type is reported."""
        self.set_mode("source", force=True)
        sc = self.project.score
        self._apply_project_type(ptype)
        try:
            meta = self.run_waiting(self.project.read_metadata, "Lecture du titre et du compositeur…")
            self._ensure_kind()
        except Exception:  # noqa: BLE001
            meta = ("", "", "", "")
        for k_, v_ in zip(("title", "subtitle", "composer"), meta[:3]):
            if v_ and not getattr(sc, k_):
                setattr(sc, k_, v_)
        self._update_title()
        detected = getattr(getattr(self, "_detected_layout", None), "kind", "")
        if ptype == "score" and detected == "part":
            from . import dialogs as _dl
            self.statusBar().showMessage(
                f"Cette partition ressemble plutôt à « {_dl.project_type_label(detected)} ». Pour changer de type : "
                "Fichier ▸ Informations sur la partition… (Ctrl+I).", 15000)
        if ptype == "part" or project_start.automatic(self):
            project_start.begin(self)

    def _apply_project_type(self, ptype: str):
        """Project type of a score not read yet (home screen, Information window)."""
        sc = self.project.score
        if sc.parts or not ptype:
            return
        changed = ptype != getattr(sc, "project_type", "")
        sc.project_type = ptype
        self.source_pane._override = "score" if ptype in ("score", "score_parts") else "part"
        self.project.modified = True
        self.refresh_pages()   # page groups (parts in sequence) displayed or removed
        self._update_title()
        self.update_modes()
        if changed and ptype in ("parts", "score_parts"):
            QTimer.singleShot(0, self.detect_parts)

    def open_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Ouvrir des partitions", self._last_dir(),
            "Partitions (*.pdf *.png *.jpg *.jpeg *.tif *.tiff *.bmp);;Projets PartiScan (*.psproj);;"
            "Tous les fichiers (*)")
        if not paths:
            return
        self._set_last_dir(paths[0])
        if len(paths) == 1 and paths[0].lower().endswith(PROJECT_EXT):
            self._open_project_path(paths[0])
            return
        if not self._ask_replace():
            return
        self.import_paths(paths)

    def paste_capture(self, replace=None, auto=True):
        """Reads the clipboard image (Windows Snipping Tool: Win+Shift+S) or the copied files: added
        to or replacing the score (replace None: asked if a score is open), then read (project_start)."""
        cb = QApplication.clipboard()
        md = cb.mimeData()
        if md is not None and md.hasUrls():
            paths = [u.toLocalFile() for u in md.urls() if u.isLocalFile()]
            paths = [p for p in paths if os.path.splitext(p)[1].lower() in (".pdf",) + IMAGE_EXTS]
            if paths:
                if self._replace_or_add(replace):
                    self.import_paths(paths, read=auto)
                return
        img = cb.image()
        if img.isNull():
            QMessageBox.information(self, "Coller une capture",
                                    for_os("Le presse-papiers ne contient pas d'image.\n\nFaites une capture avec "
                                           "Win+Maj+S (outil Capture d'écran de Windows), sélectionnez l'extrait de "
                                           "partition, puis revenez ici et faites Ctrl+Maj+V."))
            return
        if not self._replace_or_add(replace):
            return
        self._take_capture(qimage_to_gray(img), auto)

    def _take_capture(self, gray, auto: bool = True):
        """Screenshot added to the project, prepared and read."""
        page = self.project.import_capture(gray)
        if getattr(self, "_import_as_parts", False):
            self._import_as_parts = False
            page.role = "part"
            page.part_start = True
            self.project.score.project_type = "score_parts"
        self.current_page = page
        self.refresh_pages()
        self.show_page(page)
        self._update_title()
        self.set_mode("source")
        self.start_auto_prep([page])
        if self.project.score.parts:
            self.read_pages([page])   # score already read: the screenshot completes it
            if self.bg is not None and not self.project.is_part_page(page):
                self.set_mode("edition", force=True)
        elif auto and project_start.automatic(self):
            project_start.begin(self, capture=True)

    def _replace_or_add(self, replace) -> bool:
        """replace True: new score; False: addition; None: asked."""
        if replace is None:
            return self._ask_replace()
        if replace and self.project.pages:
            if not self._confirm_discard():
                return False
            self._set_project(Project())
        return True

    def dragEnterEvent(self, ev):
        md = ev.mimeData()
        if md.hasImage() or (md.hasUrls() and any(
                os.path.splitext(u.toLocalFile())[1].lower() in (".pdf", PROJECT_EXT) + IMAGE_EXTS
                for u in md.urls())):
            ev.acceptProposedAction()

    def dropEvent(self, ev):
        md = ev.mimeData()
        paths = [u.toLocalFile() for u in md.urls() if u.isLocalFile()] if md.hasUrls() else []
        if len(paths) == 1 and paths[0].lower().endswith(PROJECT_EXT):
            if self._confirm_discard():
                self._open_project_path(paths[0])
            return
        paths = [p for p in paths if os.path.splitext(p)[1].lower() in (".pdf",) + IMAGE_EXTS]
        if paths:
            if self._ask_replace():
                self.import_paths(paths)
        elif md.hasImage():
            img = md.imageData()
            if img is not None and not img.isNull():
                self._take_capture(qimage_to_gray(img))
        ev.acceptProposedAction()

    def import_paths(self, paths, read=True, confirm_pages=False):
        crashlog.breadcrumb(f"import : {[os.path.basename(p) for p in paths]}")
        # long PDF: complete document or selection of pages. The number of pages is set in the Preferences for a
        # new project; elsewhere (Open, drag and drop…) only large collections are concerned
        from .preferences import ask_pages_from
        ask_from = ask_pages_from(self.settings)
        if not confirm_pages:
            ask_from = max(ask_from, 41)
        ranges = {}
        for path in paths:
            if path.lower().endswith(".pdf"):
                try:
                    import pymupdf
                    with pymupdf.open(path) as doc_:
                        n_pdf = len(doc_)
                except Exception:  # noqa: BLE001
                    n_pdf = 0
                if n_pdf >= ask_from:
                    r_ = dialogs.ask_page_range(self, n_pdf, f"« {os.path.basename(path)} » compte {n_pdf} pages. "
                                                "Ouvrir le document complet ou seulement une sélection de pages ?",
                                                heading="Pages à ouvrir")
                    if r_ is None:
                        return
                    if tuple(r_) != (1, n_pdf):
                        ranges[path] = tuple(r_)
        dlg = self._wait_dialog("Import", "Import des pages…")
        added = []
        try:
            for path in paths:
                def prog(i, n, path=path):
                    self._gauge(dlg, 5 + 75 * i / max(1, n), f"Import de {os.path.basename(path)} : page {i + 1}/{n}")
                got = self.project.import_file(
                    path, prog, split=str(self.settings.value("split_pages", "true")).lower() in ("true", "1"),
                    page_range=ranges.get(path))
                if getattr(self, "_import_as_parts", False) and got:
                    # full score + parts: separate part pages; a file starts a part
                    for p_ in got:
                        p_.role = "part"
                    got[0].part_start = True
                    got[0].part_name = self._part_name_from_file(path)
                added += got
                n_split = sum(1 for p in added if p.crop)
                if n_split:
                    self.statusBar().showMessage(
                        f"Feuilles à plusieurs pages découpées : {n_split} pages (Préférences ▸ Général "
                        "pour désactiver ; clic droit sur une page ▸ Découper pour le faire à la main).", 12000)
        except Exception as ex:  # noqa: BLE001
            QMessageBox.critical(self, "Import", f"Impossible d'importer le fichier :\n{ex}")
        self._gauge(dlg, 80, "Préparation de l'affichage…")
        try:
            if self.current_page is None and self.project.pages:
                self.current_page = self.project.pages[0]
            n_ = max(1, len(self.project.pages))
            self.refresh_pages(lambda i: self._gauge(dlg, 80 + 18 * (i + 1) / n_,
                                                     f"Préparation de l'affichage : vignette {i + 1}/{n_}"))
            self.show_page(self.current_page)
            self._update_title()
        finally:
            dlg.close()
        as_parts = getattr(self, "_import_as_parts", False)
        self._import_as_parts = False
        if not added:
            return
        if as_parts:
            pr = self.project
            pr.score.project_type = "score_parts"
            pr.modified = True
            self.refresh_pages()
            self.notify("Conducteur amélioré avec des parties", f"{len(added)} page(s) de parties séparées ajoutée(s) : elles seront "
                        "lues avec le conducteur et serviront à corriger sa lecture (elles ne sont pas montrées en "
                        "mode Corrections).")
            QTimer.singleShot(0, lambda: self.detect_parts(force=False, only_starts=True))
        self.set_mode("source")
        self.start_auto_prep(added)
        if as_parts and self.project.score.parts:
            self.statusBar().showMessage("Parties ajoutées : mode 2. Reconnaissance ▸ Lire, pour les lire et "
                                         "corriger le conducteur.", 10000)
            return
        if not read:
            return
        if str(self.settings.value("auto_recognize", "true")).lower() not in ("true", "1") or \
                self.project.score.parts:
            self.statusBar().showMessage(f"{len(added)} page(s) importée(s) : réglez la source (pivoter, découper, "
                                         "contraste…) puis « Suivant ▸ ».", 10000)
            return
        project_start.begin(self)

    @staticmethod
    def _part_name_from_file(path: str) -> str:
        """Name of a part from its file: "…Title_-_Violin_I.pdf" → "Violin I"."""
        import re as _re
        b = os.path.splitext(os.path.basename(path))[0]
        for sep in ("_-_", " - ", " – "):
            if sep in b:
                b = b.split(sep)[-1]
        b = _re.sub(r"^(IMSLP\d+-)?(PMLP\d+-)?", "", b)
        b = _re.sub(r"[_]+", " ", b).strip(" -.")
        return b

    def open_project(self):
        if not self._confirm_discard():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Ouvrir un projet", self._last_dir(),
                                              f"Projets PartiScan (*{PROJECT_EXT})")
        if path:
            self._open_project_path(path)

    def _wait_dialog(self, title, text):
        """Waiting gauge (opening, import): visible right away, graduated from 0 to 100 in steps (an
        "indeterminate" gauge stays frozen, full, while the interface is busy)."""
        dlg = QProgressDialog(_tr(text), None, 0, 100, self)
        dlg.setWindowTitle(title)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.setMinimumWidth(420)
        dlg.setAutoClose(False)
        dlg.setAutoReset(False)
        dlg.setValue(2)
        dlg.show()
        QApplication.processEvents()
        return dlg

    @staticmethod
    def _gauge(dlg, value, text=None):
        if dlg is None:
            return
        dlg.setValue(int(max(dlg.value(), min(100, value))))
        if text:
            dlg.setLabelText(text)
        QApplication.processEvents()

    def _finish_gauge(self, dlg):
        """The gauge closes when the recognised score is displayed (or at the latest after a few
        seconds)."""
        self._gauge(dlg, 90, "Affichage de la partition…")
        self._pending_gauge = dlg
        # engraving is done in the web view: the gauge advances slowly while waiting
        tick = QTimer(self)
        tick.setInterval(250)

        def step(d=dlg):
            try:
                if d.value() < 99:
                    d.setValue(d.value() + 1)
            except RuntimeError:
                tick.stop()
        tick.timeout.connect(step)
        tick.start()

        def close(d=dlg):
            tick.stop()
            if getattr(self, "_pending_gauge", None) is d:
                self._pending_gauge = None
            try:
                d.setValue(100)
                d.close()
            except RuntimeError:
                pass
        self._close_gauge = close
        QTimer.singleShot(15000, close)

    def _open_project_path(self, path):
        dlg = self._wait_dialog("Ouverture", f"Ouverture de {os.path.basename(path)}…")

        def prog(i, n):
            self._gauge(dlg, 5 + 45 * i / max(1, n), f"Ouverture de {os.path.basename(path)} : page {i + 1}/{n}")
        try:
            pr = Project.open(path, prog)
        except Exception as ex:  # noqa: BLE001
            dlg.close()
            QMessageBox.critical(self, "Ouvrir", f"Impossible d'ouvrir le projet :\n{ex}")
            return
        self._gauge(dlg, 50, "Mise en page de la partition…")
        fixed_ts = []
        try:
            fixed_ts = pr.fix_time_changes()
        except Exception:  # noqa: BLE001
            fixed_ts = []
        realigned = []
        try:
            # clef missed when reading (pitches computed with the clef seen by the reader): the notes come back
            # to their written place under the clef of the score
            realigned = pr.align_pitches_to_written()
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        tone_keys, lost_keys = [], []
        try:
            # changes of key of the instrument (horn in E → in G): written key signature in line with the
            # concert key signature (projects saved before the rule)
            from .. import tones as _T
            # key signature lost by the reading in the middle of the piece, still printed on the pages
            from ..layout import restore_printed_keys
            lost_keys = sorted({mi for _pi, mi in restore_printed_keys(pr.score)})
            tone_keys = _T.fix_tone_keys(pr.score) + _T.clear_percussion_keys(pr.score)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        try:
            # instrument always on 5 lines read on a one-line staff (viola, cello): 5 lines
            from ..layout import fix_staff_lines
            if fix_staff_lines(pr.score):
                pr.modified = True
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        try:
            # dynamics left at the start of the measure by the reading (notes replaced by HOMR): on their note
            from ..conductor_rules import reattach_dynamics
            if reattach_dynamics(pr.score):
                pr.modified = True
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        if pr.is_parts() and getattr(pr.score, "rebuild_conductor", False):
            # rebuilt full score: parts realigned on their common markers
            try:
                pr.arrange_parts()
            except Exception:  # noqa: BLE001
                traceback.print_exc()
        self._set_last_dir(path)
        self._add_recent(path)
        try:
            self._set_project(pr, dlg)
        finally:
            self._finish_gauge(dlg)
        collection.new_score()
        QTimer.singleShot(0, self._restore_ui_state)
        if tone_keys or lost_keys:
            self.project.modified = True
            self._update_title()
        if lost_keys:
            nums = [next((p.measures[k].number for p in pr.score.parts if k < len(p.measures)), "") for k in lost_keys]
            self.statusBar().showMessage("Armure perdue à la lecture, remise comme sur la page : mesure(s) "
                                         + ", ".join(str(n) for n in nums) + ".", 15000)
        if realigned:
            self.project.modified = True
            self._update_title()
            self.statusBar().showMessage(
                "Clé non lue : notes remises à leur place écrite sur la portée, mesure(s) "
                + ", ".join(realigned[:12]) + ("…" if len(realigned) > 12 else "")
                + ". Posez la clé manquante pour retrouver leur hauteur.", 15000)
        if fixed_ts:
            self._update_title()
            self.statusBar().showMessage(
                "Chiffrage lu par erreur retiré (la musique ne le suit pas) : mesure(s) "
                + ", ".join(str(n) for n in fixed_ts) + ". Ctrl+Z n'annule pas : ne pas enregistrer pour garder "
                "l'original.", 15000)

    def open_musicxml(self):
        if not self._confirm_discard():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Ouvrir un fichier MusicXML", self._last_dir(),
                                              "MusicXML (*.musicxml *.xml *.mxl)")
        if not path:
            return
        dlg = self._wait_dialog("Ouverture", f"Lecture de {os.path.basename(path)}…")
        try:
            sc = load_musicxml(path)
        except Exception as ex:  # noqa: BLE001
            dlg.close()
            QMessageBox.critical(self, "MusicXML", f"Lecture impossible :\n{ex}")
            return
        self._gauge(dlg, 40, "Mise en page de la partition…")
        pr = Project()
        pr.score = sc
        renumber(sc)
        try:
            self._set_project(pr, dlg)
        finally:
            self._finish_gauge(dlg)

    def save_project(self) -> bool:
        if not self.leave_settings():
            return False
        if not self.project.path:
            return self.save_project_as()
        from PySide6.QtWidgets import QProgressDialog
        dlg = QProgressDialog(_tr("Enregistrement du projet…"), None, 0, 100, self)
        dlg.setWindowTitle("Enregistrer")
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(250)
        dlg.setAutoClose(True)

        def prog(i, n):
            dlg.setMaximum(max(1, n))
            dlg.setValue(i)
            dlg.setLabelText(f"Enregistrement du projet… (page {i} / {n - 1})" if i else
                             "Enregistrement du projet…")
            QApplication.processEvents()
        self._store_ui_state()
        try:
            self.project.save(self.project.path, prog)
        except Exception as ex:  # noqa: BLE001
            dlg.close()
            QMessageBox.critical(self, "Enregistrer", f"Échec de l'enregistrement :\n{ex}")
            return False
        dlg.setValue(dlg.maximum())
        dlg.close()
        self._add_recent(self.project.path)
        self._update_title()
        self.statusBar().showMessage("Projet enregistré", 3000)
        return True

    def _store_ui_state(self):
        """Mode, displayed page and parts unticked for export: kept in the project."""
        st = {k: v for k, v in (self.project.score.ui_state or {}).items() if k in ("parts_detected", "parts_found", "arrivals_asked", "names")}
        st.update({"mode": self.mode or "", "page": self.current_page.index if self.current_page is not None else 0})
        ep = getattr(self, "export_pane", None)
        if ep is not None and ep.excluded:
            st["export_excluded"] = sorted(ep.excluded)
        self.project.score.ui_state = st

    def _restore_ui_state(self):
        """On opening a project: resume where it was left."""
        st = dict(getattr(self.project.score, "ui_state", {}) or {})
        if not st:
            return
        pages = list(self.project.pages)
        k = int(st.get("page", 0) or 0)
        if pages and 0 <= k < len(pages):
            self.show_page(pages[k])
        ex = st.get("export_excluded")
        if ex and hasattr(self, "export_pane"):
            self.export_pane.excluded = set(ex) & {q.id for q in self.project.score.parts}
        m = st.get("mode")
        if m in ("source", "structure", "edition", "export") and m != self.mode \
                and self._mode_state().get(m, (False,))[0]:
            self.set_mode(m)

    def save_project_as(self) -> bool:
        if not self.leave_settings():
            return False
        base = self.project.score.title or "partition"
        path, _ = QFileDialog.getSaveFileName(self, "Enregistrer le projet",
                                              os.path.join(self._last_dir(), base + PROJECT_EXT),
                                              f"Projets PartiScan (*{PROJECT_EXT})")
        if not path:
            return False
        if not path.lower().endswith(PROJECT_EXT):
            path += PROJECT_EXT
        self.project.path = path
        self._set_last_dir(path)
        return self.save_project()

    def _export_score(self):
        """Score to export: the project's, or a copy whose multi-instrument staves ("Cor 1.2") are
        split (Export mode option, full score only). The project's score is not modified."""
        import re as _re
        from ..shared_staves import expanded
        sc = expanded(self.project.score)   # before the unticked parts go: a guest keeps the notes of its host
        kind = sc.kind or ("score" if len(sc.parts) > 1 else "part")
        # parts unticked in Export mode: removed from a copy
        excl = set(getattr(getattr(self, "export_pane", None), "excluded", set()) or set())
        excl &= {q.id for q in sc.parts}
        if excl and len(excl) < len(sc.parts):
            import pickle
            sc = pickle.loads(pickle.dumps(sc))
            sc.freeze_free()
            sc.parts = [q for q in sc.parts if q.id not in excl]
            self.statusBar().showMessage(f"Export : {len(sc.parts)} partie(s) sur {len(sc.parts) + len(excl)}.", 6000)
        if kind != "score" or str(self.settings.value("export_split_multi", "false")).lower() not in ("true", "1"):
            return sc
        multi = [pi for pi, q in enumerate(sc.parts)
                 if len([x for x in _re.split(r"[.,+/&\s]+", q.number or "") if x]) >= 2]
        if not multi:
            return sc
        import pickle
        from ..editing import Editor as _Ed
        cp = pickle.loads(pickle.dumps(sc))
        ed = _Ed(cp)
        for pi in sorted(multi, reverse=True):   # from bottom to top: the ranks stay correct
            try:
                ed.split_part(pi)
            except Exception:  # noqa: BLE001 — a staff that cannot be split stays as it is
                crashlog.breadcrumb(f"export : séparation impossible de la partie {pi}")
        self.statusBar().showMessage(f"Export : {len(multi)} portée(s) à plusieurs instruments séparée(s).", 6000)
        return cp

    def _export_anyway(self, title: str) -> bool:
        """Pages left to deal with (same count as in the Score panel): the export is confirmed."""
        from ..i18n import tr as _tr
        from ..page_state import todo_counts
        todo = todo_counts(self.page_states())
        return not todo or ask(
            self, title, " · ".join(_tr(t) for _k, t in todo) + "\n\n"
            + _tr("Exporter quand même ?"), yes="Exporter quand même", no="Annuler") == QMessageBox.Yes

    def export_musicxml(self):
        if not self.project.score.parts:
            QMessageBox.information(self, "Export", "Aucune partition à exporter.")
            return
        if not self._export_anyway("Export MusicXML"):
            return
        base = self.project.score.title or "partition"
        path, filt = QFileDialog.getSaveFileName(
            self, "Exporter en MusicXML", os.path.join(self._last_dir(), base + ".musicxml"),
            "MusicXML non compressé (*.musicxml);;MusicXML compressé (*.mxl)")
        if not path:
            return
        if not path.lower().endswith((".musicxml", ".xml", ".mxl")):
            path += ".mxl" if "mxl" in filt else ".musicxml"
        try:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                written, problems, method = self._write_exports(path)
            finally:
                QApplication.restoreOverrideCursor()
        except Exception as ex:  # noqa: BLE001
            QMessageBox.critical(self, "Export", f"Échec de l'export :\n{ex}")
            return
        self._set_last_dir(path)
        folder = os.path.dirname(path)
        head = (f"Exporté : {os.path.basename(written[0])}" if len(written) == 1
                else f"{len(written)} fichiers exportés dans {folder} :\n"
                + "\n".join("• " + os.path.basename(w) for w in written[:30])
                + ("\n…" if len(written) > 30 else ""))
        if method is None:
            self.statusBar().showMessage(head.split("\n")[0], 6000)
            if len(written) > 1:
                QMessageBox.information(self, "Export MusicXML", head)
        elif not problems:
            self.statusBar().showMessage(head.split("\n")[0] + " — conforme", 6000)
            QMessageBox.information(self, "Export MusicXML", head + f"\n\nConformité : aucun défaut ({method}).")
        else:
            det = "\n".join(f"{os.path.basename(f)} : {m}" for f, ms in problems for m in ms[:6])
            QMessageBox.warning(self, "Export MusicXML", head + f"\n\nConformité ({method}) : "
                                f"{len(problems)} fichier(s) avec des défauts.\n\n{det[:3000]}")

    def _write_exports(self, path):
        """Files of the MusicXML export: a single one, or one per instrument and / or per section
        (Export mode options). Returns (files written, compliance defects, method)."""
        import copy as _copy
        import re as _re
        from ..musicxml_export import (EXPORT_OPTIONS, add_section_marks, export_xml, multi_staff_spans,
                                       prepare_export, write_musicxml_text)
        ep = getattr(self, "export_pane", None)
        per_part = bool(ep is not None and ep.per_part.isChecked())
        from .. import movements
        movements.sync(self.project.score)   # changes of movement of the score: movements up to date
        sections = [dict(x) for x in (self.project.score.sections or [])]
        sec_files = bool(sections) and (ep is None or ep.sec_files.isChecked())
        check = True   # MusicXML compliance: checked at each export
        prepared = prepare_export(self._export_score())
        if sections and not sec_files:
            add_section_marks(prepared, sections)
        # groups of parts: all, or one per instrument (piano staves together)
        n = len(prepared.parts)
        if per_part:
            spans = dict(multi_staff_spans(prepared)) if EXPORT_OPTIONS["staves"] else {}
            groups, k = [], 0
            while k < n:
                b = spans.get(k, k)
                groups.append(list(range(k, b + 1)))
                k = b + 1
        else:
            groups = [list(range(n))]
        nm = len(prepared.parts[0].measures) if prepared.parts else 0
        if sec_files:
            secs = [(k + 1, x.get("title", ""), range(max(0, int(x["start"])), min(nm, int(x["end"]) + 1)))
                    for k, x in enumerate(sorted(sections, key=lambda x: int(x["start"])))]
        else:
            secs = [(None, "", None)]
        root, ext = os.path.splitext(path)

        def clean(t):
            return _re.sub(r'[\\/:*?"<>|]+', "-", str(t)).strip() or "partie"
        written, problems, method = [], [], None
        trim = per_part and self.project.is_parts() and not self.rebuilt_conductor()
        from ..project import Project as _P
        for g in groups:
            g_secs = secs
            if trim and not sec_files:
                # parts in sequence: without the rests added to equalise the parts
                last = max((max((k for k, m in enumerate(prepared.parts[i].measures) if not _P._is_pad(m)),
                                default=-1) for i in g), default=-1)
                if 0 <= last < nm - 1:
                    g_secs = [(None, "", range(0, last + 1))]
            if per_part:
                sub = _copy.copy(prepared)
                sub.parts = [prepared.parts[i] for i in g]
                ids = {q.id for q in sub.parts}
                sub.staff_groups = [x for x in prepared.staff_groups if x.first in ids and x.last in ids]
                pname = prepared.parts[g[0]].shown_name() if len(g) == 1 else \
                    _re.sub(r"\s+portée\s+\d+$", "", prepared.parts[g[0]].full_name())
            else:
                sub, pname = prepared, ""
            for num, title, rng in g_secs:
                bits = [root]
                if pname:
                    from ..musicxml_export import _export_name
                    bits.append(clean(_export_name(pname)))   # language chosen for the names
                if num is not None:
                    bits.append(clean(f"{num} {title}".strip()))
                fpath = " - ".join(bits) + ext
                xml = export_xml(sub, measures=rng, movement=(num, title) if num is not None else None,
                                 prepared=sub)
                write_musicxml_text(xml, fpath)
                written.append(fpath)
                if check:
                    from ..xml_check import check_musicxml
                    ok, msgs, method = check_musicxml(xml)
                    if not ok:
                        problems.append((fpath, msgs))
        return written, problems, method

    def export_midi(self):
        if not self.project.score.parts:
            return
        base = self.project.score.title or "partition"
        path, _ = QFileDialog.getSaveFileName(self, "Exporter en MIDI", os.path.join(self._last_dir(), base + ".mid"),
                                              "Fichiers MIDI (*.mid)")
        if not path:
            return
        if not path.lower().endswith((".mid", ".midi")):
            path += ".mid"
        export_midi(self._export_score(), path, self.tempo)
        self.statusBar().showMessage(f"Exporté : {path}", 5000)

    def _running_thread(self):
        task = getattr(self, "_task", None)
        if task is not None and task[0].isRunning():
            return task[0]
        if self.bg is not None and self.bg.isRunning():
            return self.bg
        return None

    def closeEvent(self, ev):  # noqa: N802
        th = self._running_thread()
        if th is not None:
            # closing during a reading or a training destroyed the running worker thread ("QThread: Destroyed
            # while thread is still running"): a stop is requested and the window closes once the task has
            # stopped
            if ask(self, "Tâche en cours",
                                    "Une lecture ou un apprentissage est en cours.\nL'arrêter et quitter ?", yes="Arrêter et quitter", no="Annuler") \
                    != QMessageBox.Yes:
                ev.ignore()
                return
            th.cancel = True
            self._open_names_gate()
            self._close_after_task = True
            th.finished.connect(self.close)
            self.statusBar().showMessage("Arrêt de la tâche en cours… PartiScan se fermera ensuite.")
            ev.ignore()
            return
        if not self._confirm_discard():
            ev.ignore()
            return
        self.restart_path = self.project.path if getattr(self, "restart_wanted", False) else None
        self.player.close()
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("state", self.saveState())
        self._keep_panel_width()
        self.project.close()
        ev.accept()

    # ============================================================ reading (OMR)
    def read_unread(self):
        """Read the unread pages (selection of the Score panel if it contains several). First
        reading: through Recognition mode (score type, staves and instruments)."""
        if not self.leave_settings():
            return
        pages = self._pages_to_read()
        if not pages:
            QMessageBox.information(self, "Reconnaissance", "Toutes les pages ont déjà été lues.")
            return
        if not self.project.score.parts:
            self._route_first_read()
            return
        self.read_command(pages)

    def _route_first_read(self):
        """First reading requested outside Recognition mode (menu, shortcut, right-click): as after the
        opening of the pages (project_start)."""
        if getattr(self, "_routing_read", False):
            return
        self._routing_read = True
        try:
            project_start.begin(self)
            if self.mode == "structure" and self.bg is None and self._pre_read_dialog() is not None \
                    and not self.__dict__.get("_auto_read"):
                self.statusBar().showMessage("Conducteur : vérifiez les portées et les instruments, puis « Lire ».",
                                             10000)
        finally:
            self._routing_read = False

    def read_from_selected(self):
        sel = self._target_pages()
        if sel:
            first = min(p.index for p in sel)
            self.read_command([p for p in self.project.pages if p.index >= first])

    def read_selected(self):
        self.read_command()

    def notify(self, title: str, text: str):
        """Notification (bell of the Score panel, debug mode) instead of a window."""
        if hasattr(self, "notif_button"):
            self.notif_button.add(title, text)

    def notify_details(self, title: str, text: str, message: str, timeout: int = 10000):
        """Message (bubble) with its detailed report behind the "Details" button (also in the bell)."""
        self.notify(title, text)
        self._toast_details = (title, text)
        self.statusBar().showMessage(message, timeout)
        self.__dict__.pop("_toast_details", None)


    def restart_recognition(self, confirmed: bool = False):
        """Starts from scratch: instruments detected again (instruments window), then reading of all
        pages; the corrections made are lost (undoable). confirmed: already accepted."""
        pr = self.project
        if not pr.pages:
            return
        if self.bg is not None:
            self.statusBar().showMessage("Une reconnaissance est en cours : attendez qu'elle se termine.", 5000)
            return
        if pr.score.parts and not confirmed and ask(
                self, "Tout relire depuis le début",
                "Tout relire depuis le début ?\n\nLes portées et les instruments sont détectés de nouveau et "
                "toutes les pages relues : les corrections faites dans la partition sont perdues "
                "(Édition ▸ Annuler pour revenir en arrière).", yes="Tout relire", no="Annuler", danger=True) != QMessageBox.Yes:
            return
        self.player.stop()
        if pr.score.parts:
            self.editor._snapshot("Tout relire depuis le début")
        pr.score.parts = []
        pr.score.kind = ""
        pr.specs = None
        if pr.is_score_parts():
            pr.score.aux_parts = []
            pr.score.parts_checked = []
        for p in pr.pages:
            # all pages are to be re-read: otherwise "Read N pages" found no unread page and nothing started
            # (the emptied score had disappeared)
            p.read = False
            # assignment chosen by hand for the former instruments: their names no longer exist (the
            # reading then dropped it and redid its own); chosen again in the instruments panel
            p.forced_systems = []
            p.grouped_systems = []
        self._detected_layout = None
        pr.modified = True
        self.refresh()
        self.read_pages(list(pr.pages))

    def reread_all(self):
        if self.project.pages:
            self.read_command(list(self.project.pages))

    def read_pages(self, pages):
        if not self.leave_settings():
            return
        if self.bg is not None and self.bg.cancel:
            # (reading being stopped: these pages would join a queue that is about to be emptied)
            self.statusBar().showMessage("Arrêt de la lecture…", 4000)
            return
        self._read_only = None
        self._leave_panel()
        dd_ = self.__dict__.get("_detect_diffs")
        if dd_:
            for p_ in pages:   # (differences of "Detect the staves" settled by the re-read)
                dd_.pop(p_.index, None)
        self.wait_preps()
        # (the end of the preparation can take pages without music out)
        pages = [p for p in pages if any(p is q for q in self.project.pages)]
        if not pages:
            return
        if not self.project.score.parts and not self.project.score.kind and self.bg is None \
                and getattr(self, "mode", "") and not getattr(self, "_routing_read", False):
            # first reading: through Recognition mode (type, staves and instruments checked), no longer
            # through the old windows
            self._route_first_read()
            return
        if self.bg is None and not self.__dict__.pop("_skip_read_undo", False):
            self._page_undo("Lecture de page(s)", [])   # Ctrl+Z: state before the reading
        eng_ = str(getattr(self.project.score, "engine", "") or self._engine_setting())
        if self.bg is None:
            self._read_pages_idx = set()
        self._read_pages_idx = set(getattr(self, "_read_pages_idx", set())) | {p.index for p in pages}
        self._keep_read_state(pages)
        from ..page_state import structure as _structure
        for p in pages:
            p.reread = {}
            p.read_struct = _structure(p)   # staves and systems set by hand that this reading uses
            p.read_engine = eng_
            p.source_dirty = p.regrouped = False   # re-read: "modified" marker removed
            p.read_sig = {}          # fingerprint taken at the end of the reading
            p.read_copy = ""         # copy of the reading (reset of the corrections)
        if self.bg is not None:
            # recognition already in progress: the pages join the queue
            self.bg.add(pages)
            self._update_overlay()
            self._bg_status()
            QTimer.singleShot(0, self._structure_follow)
            return
        if not self._ask_layout_before_reading():
            self._give_back_read_state()
            return
        self.player.stop()
        if self.project.score.parts:  # re-read: undoable
            self.editor._snapshot("Lecture des pages")
            if self.project.prepare_full_reread(pages):
                # re-read of the whole full score: instruments validated at the start (the parts created by
                # the previous reading are recreated if needed)
                self.statusBar().showMessage(
                    "Relecture complète du conducteur : liste des instruments rétablie telle qu'elle "
                    "avait été validée avant la première lecture.", 10000)
        self.project.instrument_rules = self.instrument_rules
        self.project.objects_override = None
        self.project.single_line = False
        r = None
        from .modes import PartPanel
        panel = getattr(getattr(self, "structure_pane", None), "dialog", None)
        pre = self.__dict__.pop("_part_objects", None)
        if (self.project.score.kind or "part") == "part" and pre is not None:
            r = pre   # chosen in the separate part panel (Recognition mode)
        elif (self.project.score.kind or "part") == "part" and isinstance(panel, PartPanel):
            # separate part: instrument, objects and staves chosen in Recognition mode
            r = panel.objects_result()
        if r is not None and (self.project.score.kind or "part") == "part":
            allowed, entry, remember, _noask, one_line, staves = r
            if staves is not None:
                self.project.score.staves_per_system = int(staves)
            self.project.objects_override = allowed
            self.project.single_line = one_line
            if remember:
                from ..instrument_rules import UNKNOWN, default_allowed
                self.instrument_rules.set_allowed(entry["name"] if entry else UNKNOWN,
                                                  allowed | ({"one_line"} if one_line else set()),
                                                  default_allowed(entry))
                self.settings.setValue("instrument_rules", self.instrument_rules.to_json())
        self._start_background_read(pages)

    def _keep_read_state(self, pages):
        """Pages about to be read: what they are is set aside, for a reading stopped (or failed) before
        they are inserted."""
        import copy as _copy
        if self.bg is None:
            self._read_state = {}
        kept = self.__dict__.setdefault("_read_state", {})
        for p in pages:
            if p.index not in kept:
                kept[p.index] = _copy.deepcopy(p.__dict__)

    def _give_back_read_state(self, merged=()):
        """Pages whose reading was not inserted: as they were before it (a page already read keeps its
        previous reading, its corrections and its reasons to be read again)."""
        kept, self._read_state = self.__dict__.get("_read_state") or {}, {}
        pages = list(self.project.pages)
        for i, old in kept.items():
            if i in merged or not 0 <= i < len(pages):
                continue
            size = {k: getattr(pages[i], k) for k in ("dpi", "width", "height")}   # (image on the disk)
            pages[i].__dict__.update(old)
            if not old.get("read"):
                pages[i].__dict__.update(size)
            if old.get("skip_systems"):
                pages[i].skip_systems = []

    # ------------------------------------------------ background recognition
    def _start_background_read(self, pages):
        from .background_read import BackgroundReader
        crashlog.breadcrumb(f"reconnaissance en arrière-plan de {len(pages)} page(s)")
        self.project.exclude = self._exclusions()
        self._bg_warnings = []
        self._bg_start_asked = False
        self._bg_merged = set()
        self._bg_checked = set()
        self._bg_progress_of = {}
        self._read_t0 = time.time()
        self._bg_steps = []        # undo steps of the reading itself (reading_guard.undo_refused)
        self._after_reading = []   # operations noted for the end (reading_guard.defer)
        self.project._by_hand = set()
        self.project.score.ui_state.pop("follow_later", None)
        self.editor.busy_pages = lambda: self.bg.busy() if self.bg is not None else set()
        self.bg = BackgroundReader(self.project, pages)
        self.bg.batch_started.connect(self._bg_batch_started)
        self.bg.page_progress.connect(self._bg_page_progress)
        self.bg.batch_ready.connect(self._bg_batch_ready)
        self.bg.homr_ready.connect(self._bg_homr_ready)
        self.bg.all_done.connect(self._bg_done)
        self.bg.start()
        try:
            self.busy().start("bgread", "Lecture en cours", 100)
        except Exception:  # noqa: BLE001
            pass
        self._update_overlay()
        self._bg_status()
        self._mark_pages()

    def stop_background_read(self):
        if self.bg is not None:
            self.bg.cancel = True
            self._open_names_gate()
            self._refresh_page_states()
            self._update_overlay()
            self.statusBar().showMessage("Arrêt de la lecture…")

    def _open_names_gate(self):
        """Reading stopped: it no longer waits for the names of the other pages."""
        gate = self.project.__dict__.pop("_names_gate", None)
        if gate is not None:
            gate.open()

    def _bg_locked(self) -> set:
        return self.bg.pending() if self.bg is not None else set()

    def _bg_status(self):
        if self.bg is None:
            self.statusBar().clearMessage()
            return
        if self.bg.cancel:
            return   # ("Arrêt de la lecture…" stays until the end)
        pend = sorted(self._bg_locked())
        cur = ", ".join(str(i + 1) for i in (self.bg.current or [])) or "…"
        self.statusBar().showMessage(f"Reconnaissance en arrière-plan : page(s) {cur} en cours, "
                                     f"{max(0, len(pend) - len(self.bg.current or []))} en attente. "
                                     "Vous pouvez corriger les pages déjà reconnues.")

    def _mark_pages(self):
        """Thumbnail labels: read / in progress (progress) / waiting / unread."""
        locked = self._bg_locked()
        cur = set(self.bg.current) if self.bg is not None else set()
        if hasattr(self, "page_delegate"):
            prog = getattr(self, "_bg_progress_of", {})
            self.page_delegate.set_state({i: prog.get(i, 0.0) for i in cur}, locked - cur)
        if self._rows_now() != self.__dict__.get("_rows_sig"):
            self.refresh_pages()     # (part renamed, started or joined: other rows)
            return
        for i in range(self.pages_list.count()):
            it = self.pages_list.item(i)
            idx = it.data(Qt.UserRole)
            if not (0 <= idx < len(self.project.pages)):
                continue
            p = self.project.pages[idx]
            if idx in cur:
                from .background_read import READ_SHARE
                f = self._bg_progress_of.get(idx, 0.0) if hasattr(self, "_bg_progress_of") else 0.0
                from .background_read import homr_stage
                state = f"⟳ {homr_stage() if f >= READ_SHARE else 'lecture'} {int(f * 100)} %"
            elif idx in locked:
                state = "… en attente"
            else:
                state = f"lue — {len(p.staves)} portée(s)" if p.read else "non lue"
            txt_ = f"Page {p.index + 1}\n{state}"
            if it.text() != txt_:
                it.setText(txt_)
            inf_ = {"read": bool(p.read), "staves": len(p.staves), "dirty": bool(getattr(p, "source_dirty", False)),
                    "prep": bool(getattr(p, "prep", None))}
            if it.data(Qt.UserRole + 2) != inf_:
                it.setData(Qt.UserRole + 2, inf_)
        self._update_page_stats()

    def _bg_batch_started(self, idx):
        self._update_overlay()
        self._bg_status()
        self._mark_pages()
        if self.current_page is not None and self.current_page.index in idx:
            self._structure_follow(idx)   # (its staves can no longer be corrected)

    def _bg_page_progress(self, i, f, stage):
        self._bg_progress_of[i] = f
        if self.current_page is not None and self.current_page.index == i:
            try:
                self._reading_badge()
            except Exception:  # noqa: BLE001
                pass
        try:
            self.busy().update_job("bgread", int(f * 100), 100, f"Lecture de la page {i + 1}")
        except Exception:  # noqa: BLE001
            pass
        if self.current_page is not None and self.current_page.index == i and self.page_overlay.mode == "reading":
            self.page_overlay.detail.setText(f"{int(f * 100)} %" + (f" — {_tr(stage)}" if stage and stage not in
                                                                         ("start", "end") else ""))
            self.page_overlay.detail.show()
        # thumbnail label: not modified at each step (the card draws the progress)
        if hasattr(self, "page_delegate") and i in self.page_delegate.progress:
            self.page_delegate.progress[i] = f
            self.page_delegate.stage[i] = stage
            self.page_delegate._update()

    def _bg_batch_ready(self, new_score, idx, warnings):
        try:
            self.editor._snapshot("Lecture de la page " + ", ".join(str(i + 1) for i in idx))
            self._bg_steps.append(self.editor.undo_stack[-1])
            self.project.merge_batch(new_score, idx)
            self._bg_merged |= set(idx)
            self._bg_warnings += list(warnings or [])
        except Exception:  # noqa: BLE001
            self._bg_warnings.append("Insertion impossible : " + traceback.format_exc()[-300:])
        finally:
            if self.bg is not None:
                self.bg.merged()
        # thumbnails (straightened pages) and score
        sel = [p.index for p in self._selected_pages()] if hasattr(self, "pages_list") else []
        self.refresh_pages()
        self._mark_pages()
        for k in range(self.pages_list.count()):
            if self.pages_list.item(k).data(Qt.UserRole) in sel:
                self.pages_list.item(k).setSelected(True)
        self.refresh()
        if self.current_page is not None and self.current_page.index in idx:
            self.show_page(self.current_page, keep_view=True)
        self._update_overlay()
        if self.current_page is not None and self.current_page.index in idx and self.page_overlay.mode:
            self.page_overlay.detail.setText("Vérification des mesures fausses…")
            self.page_overlay.detail.show()
        from .background_read import READ_SHARE
        for i in idx:
            self._bg_progress_of[i] = max(self._bg_progress_of.get(i, 0.0), READ_SHARE)
        if self._read_dialog() is not None:
            self._structure_follow(idx)   # (measures shifted, instruments added)
        self._update_title()
        self._bg_status()

    def _bg_homr_ready(self, checked, idx, warnings):
        try:
            # comparison with the parts: once, at the end of the recognition (at each batch, it occupied the
            # interface and slowed down the reading of the following batches)
            later = self.bg is not None and bool(set(self.bg.pending()) - set(idx))
            ed = self.editor
            if ed.undo_stack and not any(e is ed.undo_stack[-1] for e in self._bg_steps):
                # changes made since the pages were inserted: undoing them must not undo this check
                ed._snapshot("Vérification de la page " + ", ".join(str(i + 1) for i in idx))
                self._bg_steps.append(ed.undo_stack[-1])
            ed.redo_stack.clear()
            self.project.apply_homr(checked, idx, merge_parts=not later)
            self._bg_checked |= set(idx)
            self._parts_merge_pending = self.__dict__.get("_parts_merge_pending", False) or later
        except Exception:  # noqa: BLE001
            self._bg_warnings.append("Vérification non reprise : " + traceback.format_exc()[-300:])
        finally:
            if self.bg is not None:
                self.bg.release(idx)   # (these pages can be changed)
                self.bg.merged()
        self._take_read_copy([self.project.pages[i] for i in idx if 0 <= i < len(self.project.pages)])
        self._restore_kept_systems(idx)   # systems corrected by hand: the unchanged ones keep their corrections
        try:
            from .reading_guard import apply_follow
            apply_follow(self, set(idx))   # changes of instruments made meanwhile on the previous pages
        except Exception:  # noqa: BLE001 — the pages stay as they were read
            traceback.print_exc()
        self._post_parts_report()
        self.refresh()
        self._structure_follow(idx)
        self._update_overlay()
        self._mark_pages()
        self._bg_status()
        # initial time signature and pickup: asked as soon as the 1st page is read and checked (not at the
        # end)
        sc = self.project.score
        if not self._bg_start_asked and sc.parts and sc.parts[0].measures:
            m0 = sc.parts[0].measures[0]
            if m0.bbox is None or m0.bbox.page in idx:
                self._bg_start_asked = True
                QTimer.singleShot(700, self._confirm_start)

    def _bg_done(self, warnings, error):
        bg = self.bg
        if bg is not None:
            bg.wait()
        cancelled = bool(getattr(bg, "cancel", False))
        self.bg = None
        self.project.score.ui_state.pop("follow_later", None)
        if self._read_dialog() is not None and getattr(self, "mode", "") == "structure":
            self._leave_panel()   # changes waiting in the instruments panel: applied before what follows
        try:
            self.busy().stop("bgread")
        except Exception:  # noqa: BLE001
            pass
        if getattr(self, "_keep_systems", None):
            # (check of the measures not done) systems corrected by hand: restored now
            self._restore_kept_systems([i for i in list(self._keep_systems) if 0 <= i < len(self.project.pages)]
                                       if not cancelled else [])
            self._keep_systems = {}
        from . import names
        try:
            names.after_reading(self)   # names answered during the reading
        except Exception:  # noqa: BLE001 — the pages stay as they were read
            traceback.print_exc()
        from . import reading_guard, time_recheck
        time_recheck.after_reading(self)   # time signature changed during the reading
        reading_guard.run_deferred(self)   # instruments renamed, merged, moved or deleted during the reading
        if hasattr(self, "mode_bar"):
            QTimer.singleShot(0, self.update_modes)
            if self.mode == "structure":
                QTimer.singleShot(0, lambda: self._structure_follow(leave=True))
        QTimer.singleShot(0, self._drop_no_music)   # pages added during the reading
        unchecked = sorted(set(getattr(self, "_bg_merged", ())) - set(getattr(self, "_bg_checked", ()))) \
            if cancelled else []
        for i in unchecked:   # inserted, but their measures were not checked: to be read again
            if 0 <= i < len(self.project.pages):
                self.project.pages[i].reread = {"unchecked": True}
        # pages not inserted (stop, failure): as they were before the reading
        self._give_back_read_state(getattr(self, "_bg_merged", set()))
        if hasattr(self, "page_delegate"):
            self.page_delegate.set_state({}, set())
        if getattr(self, "_close_after_task", False):
            return
        if error:
            QMessageBox.critical(self, "Reconnaissance", "La reconnaissance a échoué :\n\n" + error[-1500:])
        if self.__dict__.get("_parts_merge_pending"):
            # full score + parts: comparison done once, all pages read
            self._parts_merge_pending = False
            try:
                self.run_waiting(self.project.correct_with_parts, "Comparaison du conducteur avec les parties…")
                self._post_parts_report()
                self.refresh()
            except Exception:  # noqa: BLE001
                crashlog.breadcrumb("comparaison avec les parties impossible : " + traceback.format_exc()[-300:])
        self.refresh_pages()
        self._update_overlay()
        self._update_title()
        if not error and not cancelled:
            try:
                from .. import stats
                from ..omr import restore as R
                stats.record(self.project.score, self.issues, time.time() - getattr(self, "_read_t0", time.time()),
                             R.mode())
                self._log_read_run()
            except Exception:  # noqa: BLE001
                pass
        smsg = self.__dict__.pop("_systems_msg", None)
        if cancelled or error:
            msg = "Lecture arrêtée." if cancelled else "La reconnaissance a échoué."
            if unchecked:
                msg = f"Lecture arrêtée. {len(unchecked)} page(s) lue(s) sans la vérification des mesures : à relire."
            self.statusBar().showMessage(msg, 8000)
            self.notify("Reconnaissance", msg)
        else:
            if hasattr(self, "structure_pane"):
                self.structure_pane.notice.hide()   # (instruments added, staves detected: settled by the reading)
            pr_ = self.project
            QTimer.singleShot(0, lambda: self.project is pr_ and self._read_summary(smsg))
        if self.issues and self._issues_detached and getattr(self, "mode", "edition") == "edition":
            self.timing_dock.show()
        if not cancelled:
            ws = list(dict.fromkeys(list(getattr(self, "_bg_warnings", [])) + list(warnings or [])))
            QTimer.singleShot(600, lambda: self._after_read(ws, bool(error)))

    def _reading_badge(self):
        """Page being read shown on the original image (Recognition mode, systems): spinner and progress at
        the top of the image (the score overlay does not cover that view)."""
        vp = None
        try:
            L = getattr(getattr(getattr(self, "structure_pane", None), "dialog", None), "systems_layer", None)
            vw = getattr(L, "viewer", None) if L is not None else None
            vp = vw.view.viewport() if vw is not None and vw.view.isVisible() else None
        except (RuntimeError, AttributeError):
            vp = None
        old = getattr(self, "_read_badge", None)
        try:
            if old is not None and (vp is None or old.parentWidget() is not vp):
                old.done()
                if vp is not None:
                    old.deleteLater()
                    self._read_badge = old = None
        except RuntimeError:
            self._read_badge = old = None
        page = self.current_page
        reading = self.bg is not None and page is not None and page.index in (self.bg.current or [])
        queued = self.bg is not None and page is not None and not reading and page.index in self._bg_locked()
        if vp is None or not (reading or queued):
            if old is not None:
                try:
                    old.done()
                except RuntimeError:
                    self._read_badge = None
            return
        if old is None:
            from .busy import ReadingBadge
            old = self._read_badge = ReadingBadge(vp)
        if reading:
            f = getattr(self, "_bg_progress_of", {}).get(page.index, 0.0)
            old.set_state(f"Lecture de la page {page.index + 1}…  {int(f * 100)} %", f)
        else:
            old.set_state(f"Page {page.index + 1} en attente de lecture…", None)

    def _update_overlay(self):
        try:
            self._reading_badge()
        except Exception:  # noqa: BLE001 — an indicator never blocks
            traceback.print_exc()
        ov = getattr(self, "page_overlay", None)
        if ov is None:
            return
        page = self.current_page
        if page is None or not self.project.pages:
            ov.set_mode("")
            return
        locked = self._bg_locked()
        if page.index in locked:
            mode = "reading" if self.bg is not None and page.index in (self.bg.current or []) else "queued"
            ov.set_mode(mode, page.index + 1)
            if self.bg is not None and self.bg.cancel:
                ov.set_stopping()
        elif not page.read:
            ov.set_mode("unread", page.index + 1)
        else:
            ov.set_mode("")

    def eventFilter(self, obj, ev):  # noqa: N802
        from PySide6.QtCore import QEvent
        if obj is self.__dict__.get("timing_dock") and ev.type() == QEvent.Close and self._issues_detached:
            QTimer.singleShot(0, self.attach_issues)
            return False
        if obj is getattr(self, "pages_list", None) and ev.type() == QEvent.ShortcutOverride \
                and ev.key() in (Qt.Key_Delete, Qt.Key_Backspace) and not ev.modifiers():
            ev.accept()   # (Delete for the Score panel, not for a window shortcut)
            return True
        if obj is getattr(self, "pages_list", None) and ev.type() == QEvent.KeyPress \
                and ev.key() in (Qt.Key_Delete, Qt.Key_Backspace) and not ev.modifiers():
            # Score panel: Delete deletes the selected pages (with confirmation)
            sel = self._selected_pages()
            if sel:
                self._delete_pages(sel)
            return True
        if obj is getattr(self, "score_view", None) and ev.type() in (QEvent.Resize, QEvent.Move, QEvent.Show):
            ov = getattr(self, "page_overlay", None)
            if ov is not None and ov.isVisible():
                ov.follow()
        return super().eventFilter(obj, ev)


    def _page_locked_msg(self) -> bool:
        """Page operation impossible during recognition."""
        if self.bg is not None:
            self.statusBar().showMessage("Reconnaissance en cours : arrêtez-la d'abord (ou attendez la fin).", 5000)
            return True
        return False

    def export_training(self):
        """Sets aside the corrected score (images + correction) to train the network."""
        from .. import training_export as TE
        sc = self.project.score
        if not sc.parts or not any(p.measures for p in sc.parts):
            QMessageBox.information(self, "Exporter pour l'entraînement", "Aucune page lue.")
            return
        bad = len(self.issues or [])
        txt = ("La partition corrigée et les images de ses pages vont être mises de côté pour entraîner le "
               "réseau de reconnaissance. Plus vos corrections sont complètes, plus l'entraînement est utile.")
        if bad:
            txt += f"\n\n{bad} mesure(s) au rythme encore incorrect : elles seront ignorées."
        txt += f"\n\nDossier : {TE.training_dir()}"
        if ask(self, "Exporter pour l'entraînement", txt + "\n\nContinuer ?", yes="Exporter", no="Annuler") != QMessageBox.Yes:
            return
        try:
            path = TE.export(self.project)
        except OSError as ex:
            QMessageBox.warning(self, "Exporter pour l'entraînement", f"Enregistrement impossible : {ex}")
            return
        n, pages = TE.exported_count()
        QMessageBox.information(self, "Exporter pour l'entraînement",
                                f"Enregistré : {os.path.basename(path)}\n\nDossier d'entraînement : {n} "
                                f"partition(s), {pages} page(s). Quelques dizaines de pages corrigées suffisent "
                                "pour un premier entraînement.")

    def _log_read_run(self):
        """Reading finished: duration, pages and engine kept with the score (statistics)."""
        import datetime as _dt
        sc = self.project.score
        pages = sorted(getattr(self, "_read_pages_idx", None) or [])
        sc.read_log = list(getattr(sc, "read_log", []) or [])[-49:] + [{
            "date": _dt.datetime.now().isoformat(timespec="seconds"),
            "pages": len(pages), "page_list": pages[:400],
            "seconds": round(time.time() - getattr(self, "_read_t0", time.time()), 1),
            "engine": str(getattr(sc, "engine", "") or self._engine_setting())}]
        self.project.modified = True

    def show_stats(self):
        from .stats_dialog import StatsDialog
        dlg = StatsDialog(self, self.project.score, self.issues)
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        dlg.show()

    def _after_read(self, warnings, error):
        if warnings:
            # remarks: "Details" button of the end-of-reading bubble (and bell, debug mode)
            title_, text_ = "Remarques de la reconnaissance", "\n".join(warnings[:40])
            toast_ = getattr(self, "toast", None)
            if toast_ is not None and toast_.attach_details(title_, text_):
                self.notify(title_, text_)
            else:
                self.notify_details(title_, text_, f"La reconnaissance a fait {len(warnings)} remarque(s).")
        if not error and not getattr(self, "_bg_start_asked", False):
            self._confirm_start()
        self._bg_start_asked = False

    def _set_pickup(self, on: bool):
        sc = self.project.score
        _, _, t = sc.attributes_at(sc.parts[0], 0)
        if self.editor.set_start(t[0], t[1], on):
            self.project.modified = True
            from . import time_recheck
            time_recheck.check_edit(self)
            self.refresh()
            self._update_title()

    def _read_summary(self, kept=None):
        """End of reading: one bubble that fades away (no banner, the Score panel keeps the numbers and leads to
        what is left). kept: systems corrected by hand, what was kept of the page."""
        from ..i18n import tr as _tr
        pr = self.project
        n_read = sum(1 for p in pr.pages if p.read)
        n_err = len({(i.part_index, i.measure_index) for i in self._counted_issues()})
        n_d = sum(len(getattr(p, "uncertain_systems", None) or []) for p in pr.pages)
        txt = kept or (_tr(f"Lecture terminée : {n_read} page(s) lue(s)") + ", "
                       + (_tr(f"{n_err} erreur(s)") if n_err else _tr("aucune erreur"))
                       + (_tr(f", {n_d} système(s) aux instruments à vérifier") if n_d else "") + ".")
        self.statusBar().showMessage(txt, 12000)
        self.notify("Reconnaissance", txt)

    def _confirm_start(self, force=False):
        """After recognition: initial time signature to confirm if it was not read, and pickup to
        confirm if the 1st measure is incomplete. Unless explicitly requested (force), a banner
        of Corrections mode offers it instead of a window."""
        from ..timing import fmt_q, measure_quarters
        sc = self.project.score
        if not sc.parts or not sc.parts[0].measures:
            return
        p0 = sc.parts[0]
        m0 = p0.measures[0]
        missing = bool(getattr(sc, "time_missing", False))
        q = measure_quarters(m0) if m0.events and not any(e.measure_rest for e in m0.events) else None
        exp = sc.expected_quarters(p0, 0)
        short = q is not None and 0 < q < exp
        if not force and not missing and not (short and sc.pickup is None):
            return
        _, _, t = sc.attributes_at(p0, 0)
        if not force and hasattr(self, "edition_pane"):
            bits = []
            if missing:
                bits.append(f"le chiffrage de la mesure 1 n'a pas été lu ({t[0]}/{t[1]} supposé)")
            if short and sc.pickup is None:
                bits.append(f"la mesure 1 est incomplète ({fmt_q(q)} noire(s) sur {fmt_q(exp)}) : anacrouse ?")
            btns = [("Régler…", lambda: self._confirm_start(force=True))]
            if short and sc.pickup is None:
                btns = [("C'est une anacrouse", lambda: self._set_pickup(True)),
                        ("Pas d'anacrouse", lambda: self._set_pickup(False))] + btns
            self.edition_pane.notice.show_notice("Début de la partition : " + " ; ".join(bits) + ".", btns)
            return
        r = dialogs.ask_start(self, t, (sc.pickup if sc.pickup is not None else short), missing,
                              fmt_q(q) + " noire(s)" if q is not None else "", fmt_q(exp) + " noire(s)")
        if r is None:
            sc.time_missing = False
            return
        if self.editor.set_start(*r):
            self.project.modified = True
            from . import time_recheck
            time_recheck.check_edit(self)
            self.refresh()
            self._update_title()

    # ============================================================ pages
    def _thumb_icon(self, path):
        pm = QPixmap(path)
        return QIcon(pm.scaled(150, 200, Qt.KeepAspectRatio, Qt.SmoothTransformation)) if not pm.isNull() \
            else QIcon()

    def _fill_thumbnails(self):
        """Thumbnails not yet made: one at a time, when the interface is free (opening does not wait
        for the decoding of all pages)."""
        q = getattr(self, "_thumb_queue", None)
        if not q:
            return
        idx = q.pop(0)
        if 0 <= idx < len(self.project.pages):
            path = self.project.thumbnail_path(self.project.pages[idx])
            for i in range(self.pages_list.count()):
                it = self.pages_list.item(i)
                if it.data(Qt.UserRole) == idx:
                    it.setIcon(self._thumb_icon(path))
                    break
        if q:
            QTimer.singleShot(0, self._fill_thumbnails)

    def refresh_pages(self, progress=None):
        if self.bg is None:
            self._ensure_sigs()
        if hasattr(self, "mode_bar"):
            QTimer.singleShot(0, self._update_mode_bars)
            QTimer.singleShot(0, self._update_pending)
            QTimer.singleShot(0, self._refresh_checks)
        if not self.project.score.parts:
            self._detected_layout = None   # pages changed: type and staves to detect again
        # panel selection kept (a thumbnail prepared in the background redoes the list: the selection of
        # several pages disappeared before acting on it)
        sel_idx, cur_idx, scroll = set(), None, 0
        sel_idx = {it.data(Qt.UserRole) for it in self.pages_list.selectedItems()}
        ci = self.pages_list.currentItem()
        cur_idx = ci.data(Qt.UserRole) if ci is not None else None
        scroll = self.pages_list.verticalScrollBar().value()
        self.pages_list.blockSignals(bool(sel_idx))
        self.pages_list.clear()
        queue = []
        sig_ = self._rows_now()
        new_rows, self._rows_sig = sig_ != self.__dict__.get("_rows_sig"), sig_
        from .page_list import panel_rows
        k = -1
        for what, p in panel_rows(self.project):
            if what == "row":
                it = QListWidgetItem()
                it.setFlags(Qt.ItemIsEnabled)      # (neither selected nor dragged)
                it.setData(Qt.UserRole, -1)
                it.setData(self.page_delegate.KIND, p)
                it.setText(_tr(p.get("name", "")))
                if p["kind"] == "ignored_page":
                    pg_ = next(q for q in self.project.score.set_aside if q.image_file == p["file"])
                    it.setIcon(self._thumb_icon(self.project.thumbnail_path(pg_)))
                    it.setText(_tr(f"Page {p['number']} du fichier d'origine"))
                it.setToolTip(it.text())
                self.pages_list.addItem(it)
                continue
            k += 1
            if progress is not None:
                progress(k)
            cached = self.project.cached_thumbnail(p)
            if cached is None:
                icon = QIcon()
                queue.append(p.index)
            else:
                icon = self._thumb_icon(cached or self.project.thumbnail_path(p))
            state = f"lue — {len(p.staves)} portée(s)" if p.read else "non lue"
            it = QListWidgetItem(icon, f"Page {p.index + 1}\n{state}")
            it.setData(Qt.UserRole, p.index)
            it.setData(Qt.UserRole + 2, {"read": bool(p.read), "staves": len(p.staves),
                                         "dirty": bool(getattr(p, "source_dirty", False)),
                                         "prep": bool(getattr(p, "prep", None))})
            self.pages_list.addItem(it)
        if (sel_idx or cur_idx is not None):
            sm = self.pages_list.selectionModel()
            for k in range(self.pages_list.count()):
                it = self.pages_list.item(k)
                i = it.data(Qt.UserRole)
                if i == cur_idx:
                    sm.setCurrentIndex(self.pages_list.indexFromItem(it), QItemSelectionModel.SelectionFlag.NoUpdate)
                if i in sel_idx:
                    it.setSelected(True)
            self.pages_list.verticalScrollBar().setValue(scroll)
        if self.pages_list.signalsBlocked():
            self.pages_list.blockSignals(False)
            QTimer.singleShot(0, self._pages_selection_changed)
        self._thumb_queue = queue
        self._apply_page_visibility()
        if new_rows:
            self._revealed = None
            self._reveal_page(self.current_page if self.current_page in self.project.pages else None)
        if queue:
            QTimer.singleShot(50, self._fill_thumbnails)
        if getattr(self, "bg", None) is not None:
            self._mark_pages()
        else:
            self._update_page_stats()
        if getattr(self, "mode", "") == "source":
            self.source_pane.refresh()

    def _counted_issues(self) -> list:
        """Errors counted in the state of the pages: the types chosen in the Preferences. The temporary
        filter of the list of errors changes nothing here."""
        al = getattr(self, "all_issues", None) or []
        try:
            off = self._kinds_off()
            return [i for i in al if self._issue_kind(i) not in off]
        except Exception:  # noqa: BLE001
            return list(al)

    def page_states(self) -> dict:
        """State of each page of the project (page_state)."""
        from ..page_state import project_states
        stats = self.__dict__.get("_page_stats") or {}
        cur = set(self.bg.current) if self.bg is not None else set()
        return project_states(self.project, {i: b for i, (_m, b) in stats.items()}, reading=cur,
                              queued=self._bg_locked() - cur, analysis=self.__dict__.get("_prep_busy") or ())

    def page_states_later(self):
        """Something changed on a page: its state is shown again once the current operation is over (one
        refresh for several calls)."""
        if self.__dict__.get("_states_timer") is None:
            self._states_timer = QTimer(self)
            self._states_timer.setSingleShot(True)
            self._states_timer.timeout.connect(self._refresh_page_states)
        self._states_timer.start(0)

    def show_state(self, key: str):
        """Export mode, "See": first page in this state, in the mode where it is dealt with."""
        from ..page_state import WHERE, next_page
        i = next_page(self.page_states(), -1, (key,))
        if i is not None:
            self.set_mode(WHERE[key][0], force=True)
            self.show_page(self.project.pages[i])

    def open_state(self, key: str, i: int):
        """Click on a badge: page i, in the mode where this state is dealt with."""
        from ..page_state import WHERE
        if not 0 <= i < len(self.project.pages):
            return
        page, mode = self.project.pages[i], WHERE[key][0]
        if self.mode != mode:
            self.set_mode(mode)
            if self.mode != mode:
                return   # (the user stayed in the mode: a change waiting there)
        self.show_page(page)

    def _badge_tip(self, i: int, key: str) -> str:
        """Tooltip of a badge: what it says, where a click leads, why."""
        from ..page_state import LABELS, WHERE
        do = {"source": f"ouvrir la page {i + 1} en mode Source",
              "structure": f"ouvrir la page {i + 1} en mode Reconnaissance",
              "edition": f"ouvrir la page {i + 1} en mode Corrections"}[WHERE[key][0]]
        st = self.page_delegate.states.get(i)
        why = [] if st is None else st.reasons if st.key == key else \
            next((w for k, _n, w in st.more if k == key), ())
        return "\n".join([f"{_tr(LABELS[key])} : {_tr(do)}"] + ["• " + _tr(r) for r in why])

    def _update_page_stats(self):
        """Score panel: measures and reported measures per page, state of each page."""
        if not hasattr(self, "page_delegate"):
            return
        sc = getattr(self.project, "score", None)
        stats: dict = {}
        if sc is not None and sc.parts and self.project.is_parts():
            # parts in sequence: each part has its own pages
            for q in sc.parts:
                for m in q.measures:
                    if m.bbox is not None:
                        m_, b_ = stats.get(m.bbox.page, (0, 0))
                        stats[m.bbox.page] = (m_ + 1, b_)
            for pi, mi in {(i.part_index, i.measure_index) for i in self._counted_issues()}:
                if 0 <= pi < len(sc.parts) and 0 <= mi < len(sc.parts[pi].measures):
                    bb = sc.parts[pi].measures[mi].bbox
                    if bb is not None:
                        m_, b_ = stats.get(bb.page, (0, 0))
                        stats[bb.page] = (m_, b_ + 1)
        elif sc is not None and sc.parts:
            n = max(len(q.measures) for q in sc.parts)
            page_of = []
            for mi in range(n):
                pg = next((q.measures[mi].bbox.page for q in sc.parts
                           if mi < len(q.measures) and q.measures[mi].bbox is not None), None)
                page_of.append(pg)
                if pg is not None:
                    m_, b_ = stats.get(pg, (0, 0))
                    stats[pg] = (m_ + 1, b_)
            bad = {(i.part_index, i.measure_index) for i in self._counted_issues()}
            for _, mi in bad:
                pg = page_of[mi] if 0 <= mi < len(page_of) else None
                if pg is not None:
                    m_, b_ = stats.get(pg, (0, 0))
                    stats[pg] = (m_, b_ + 1)
        self._page_stats = stats
        self._refresh_page_states()

    def _refresh_page_states(self):
        """Score panel: state of each page (badges, summary, tooltips), from the last count of the errors."""
        stats = self.__dict__.get("_page_stats") or {}
        states = self.page_states()
        self.page_delegate.set_states(states)
        parts = {p.index for p in self.project.part_pages()}
        self.pages_summary.set_states(states, parts)
        self.pages_summary.set_aside(len(self.project.score.set_aside) if self.mode == "source" else 0)
        if self.mode == "export":
            self.export_pane.refresh_todo()
        cur_ = len(self.bg.current or []) if self.bg is not None else None
        self.pages_summary.set_reading(cur_, max(0, len(self._bg_locked()) - (cur_ or 0)),
                                       bool(self.bg is not None and self.bg.cancel))
        self._refresh_card(states)
        if getattr(self, "blue", None) is not None:
            self.blue.refresh(states)
        card = getattr(self.structure_pane.dialog, "state_card", None) if self.mode == "structure" else None
        if card is not None:
            card.set_state(self.page_delegate, states.get(self.current_page.index) if self.current_page is not None
                           else None)
        # summary of each page in the tooltip
        pages = list(self.project.pages)
        for k in range(self.pages_list.count()):
            it = self.pages_list.item(k)
            i = it.data(Qt.UserRole)
            if isinstance(i, int) and 0 <= i < len(pages):
                tip = self._page_tip(pages[i], stats.get(i), states.get(i))
                if it.toolTip() != tip:
                    it.setToolTip(tip)

    def legend_kinds(self) -> set:
        """Badges and signs seen on the pages listed in the displayed mode."""
        L, pages, d = self.pages_list, self.project.pages, self.page_delegate
        out = set()
        for k in range(L.count()):
            i = L.item(k).data(Qt.UserRole)
            if L.isRowHidden(k) or not isinstance(i, int) or not 0 <= i < len(pages):
                continue
            key, st = d.state_of(i)
            out |= {k_ for k_, _n in d._badge_items(key, st)}
            if st is not None and st.weak and key != "image":
                out.add("weak")
            if d.show_prep and (L.item(k).data(Qt.UserRole + 2) or {}).get("prep"):
                out.add("prep")
        return out

    def _show_legend(self):
        """Graphical legend of the pages (drawn badges), under its button: those of the list of this mode only."""
        from .pages_panel import LEGEND_ITEMS, show_legend
        shown = self.legend_kinds()
        try:
            self._legend_popup = show_legend(self.pages_list.itemDelegate(), self.legend_button, shown)
        except Exception:  # noqa: BLE001 — fallback: the legend as text
            from PySide6.QtWidgets import QToolTip
            QToolTip.showText(self.legend_button.mapToGlobal(self.legend_button.rect().bottomLeft()),
                              "\n".join(_tr(t) for k, t in LEGEND_ITEMS if k in shown), self.legend_button)

    def _page_todo(self, state) -> list:
        """[(state, count, sentence)] of what is left to do on a page, the most urgent first; a page with
        nothing left: its state alone."""
        from ..page_state import FIX, LABELS
        if state is None:
            return []
        out = []
        for key, n, why in [(state.key, state.count, state.reasons), *state.more]:
            txt = _tr(f"{n} erreur(s)") if key == FIX else _tr(LABELS[key])
            out.append((key, n, txt + (" : " + ", ".join(_tr(r) for r in why) if why else "")))
        return out

    def _page_tip(self, p, st=None, state=None) -> str:
        """Summary of a page (thumbnail tooltip): what is left to do and why, then what was read."""
        from .. import i18n
        from ..plurals import plurals
        lines = [_tr(f"Page {p.index + 1}")] + ["• " + t for _k, _n, t in self._page_todo(state)]
        # (tooltip of a list item: not a hooked text)
        return plurals("\n".join(lines + self._page_facts(p, st, state)), i18n.LANG[0])

    def _page_preview(self, i: int):
        """What the large preview of page i shows (page_list.PagePreview.fill), or None."""
        if not 0 <= i < len(self.project.pages):
            return None
        from .. import i18n
        from ..plurals import plurals
        p = self.project.pages[i]
        state = self.page_delegate.states.get(i)
        stats = (self.__dict__.get("_page_stats") or {}).get(i)
        lang = i18n.LANG[0]
        return (self._preview_pixmap(p), _tr(f"Page {p.index + 1}"),
                [(k, n, plurals(t, lang)) for k, n, t in self._page_todo(state)],
                plurals("\n".join(self._page_facts(p, stats, state)), lang))

    def _preview_pixmap(self, page) -> QPixmap:
        """Image of the page for the preview: a quarter of its size, enough to recognise it (kept for a few
        pages); its thumbnail if the page is not drawn yet."""
        path = self.project.page_image_path(page, render=False)
        try:
            key = (path, os.path.getmtime(path))
        except OSError:
            key = None
        cache = self.__dict__.setdefault("_previews", {})
        if key is not None and key not in cache:
            try:
                import cv2
                from ..omr.image import read_bytes
                g = cv2.imdecode(read_bytes(path), cv2.IMREAD_REDUCED_GRAYSCALE_4)
                h, w = g.shape[:2]
                if h >= 400:
                    from PySide6.QtGui import QImage
                    while len(cache) >= 12:
                        cache.pop(next(iter(cache)))
                    cache[key] = QPixmap.fromImage(QImage(g.tobytes(), w, h, w, QImage.Format_Grayscale8))
            except Exception:  # noqa: BLE001 — the thumbnail is shown
                pass
        pm = cache.get(key)
        return pm if pm is not None else QPixmap(self.project.thumbnail_path(page))

    def _page_facts(self, p, st=None, state=None) -> list:
        """What is known of a page, apart from what is left to do."""
        lines = []
        if (p.source or "").lower().endswith(".pdf") and p.source_page != p.index:
            lines.append(_tr(f"Page {p.source_page + 1} du fichier d'origine"))
        if p.read:
            txt = f"{len(p.staves)} portée(s) lue(s)"
            lines.append(_tr(txt))
        if st:
            m_, b_ = st    # (the measures to correct are in what is left to do)
            lines.append(_tr(f"{m_} mesure(s)" if b_ else f"{m_} mesure(s), aucune erreur signalée"))
        if state is not None and state.weak and state.key != "image":
            lines.append(_tr("Scan de faible qualité"))
        prep = getattr(p, "prep", None) or {}
        if prep:
            from ..source_prep import describe
            auto_ = set(prep.get("auto", []))
            lines.append(_tr("Image préparée") + (" " + _tr("(automatiquement)") if auto_ else "") + " : "
                         + ", ".join(describe(prep)))
        elif getattr(p, "restore_mode", ""):
            lines.append(_tr("Restauration : " + {"always": "toujours", "never": "jamais"}.get(p.restore_mode,
                                                                                              p.restore_mode)))
        if p.message:
            lines.append(_tr(p.message))
        return lines

    def _page_clicked(self, item):
        idx = item.data(Qt.UserRole)
        if idx < 0:
            return
        mods = QApplication.keyboardModifiers()
        if mods & (Qt.ControlModifier | Qt.ShiftModifier):
            # selection of several pages: the clicked page is displayed without touching the selection
            if not item.isSelected() or (self.mode == "source" and self.source_pane.panel.has_held()):
                return   # (settings being prepared: the pages they will be applied to are being chosen)
        if 0 <= idx < len(self.project.pages):
            self.show_page(self.project.pages[idx])

    def _selected_pages(self):
        n_ = len(self.project.pages)
        return [self.project.pages[it.data(Qt.UserRole)] for it in self.pages_list.selectedItems()
                if isinstance(it.data(Qt.UserRole), int) and 0 <= it.data(Qt.UserRole) < n_]

    def _pages_menu(self, pos):
        """Right-click on a page: the page operations of the displayed mode's bar."""
        row = self.pages_list.row_data(self.pages_list.itemAt(pos))
        if row.get("kind") in ("ignored", "ignored_page"):
            menu = QMenu(self)
            if row["kind"] == "ignored_page":
                menu.addAction("Rétablir cette page", lambda: self._restore_aside(row["file"]))
            menu.addAction("Tout rétablir", lambda: self._restore_aside(""))
            menu.exec(self.pages_list.mapToGlobal(pos))
            return
        pages = self._selected_pages()
        if not pages:
            return
        menu = QMenu(self)
        n_ = len(pages)
        one = n_ == 1
        sel = f" les {n_} pages" if n_ > 1 else " la page"
        mode = getattr(self, "mode", "")
        if mode == "source":
            rot = menu.addMenu("Pivoter" + sel)
            rot.addAction("90° à gauche", lambda: self._rotate_pages(pages, 1))
            rot.addAction("90° à droite", lambda: self._rotate_pages(pages, -1))
            rot.addAction("Retourner (180°)", lambda: self._rotate_pages(pages, 2))
            sub = menu.addMenu("Découper" + sel + " (feuille à plusieurs pages)")
            from .source_tools import fill_split_menu
            fill_split_menu(sub, lambda how: self._split_pages(pages, how),
                            QApplication.palette().windowText().color().name())
            menu.addSeparator()
            menu.addAction("Optimiser automatiquement" + sel, lambda: self.auto_prep_now(pages))
            a_ = menu.addAction("Rétablir l'image d'origine" + (" des pages" if n_ > 1 else ""),
                                lambda: self.reset_prep(pages))
            a_.setEnabled(any(getattr(p, "prep", None) for p in pages))
            menu.addSeparator()
            mv = menu.addMenu("Déplacer" + sel)
            mv.addAction("Au début", lambda: self._move_pages(pages, 0))
            mv.addAction("Vers le haut", lambda: self._move_pages(pages, "up"))
            mv.addAction("Vers le bas", lambda: self._move_pages(pages, "down"))
            mv.addAction("À la fin", lambda: self._move_pages(pages, len(self.project.pages)))
            mv.addAction("Avant la page n°…", lambda: self._move_pages(pages, "ask"))
            menu.addSeparator()
            menu.addAction("Supprimer" + sel, lambda: self._delete_pages(pages))
        elif mode == "structure":
            self.reading.fill(menu)
            if self.project.score.parts and (self.project.score.kind or "") == "score":
                menu.addSeparator()
                a_ = menu.addAction("Portées et instruments de cette page",
                                    lambda p_=pages[0]: self.show_page(p_))
                a_.setEnabled(one and pages[0].read and pages[0].index not in self._bg_locked())
        elif mode == "edition":
            a_ = menu.addAction(self.read_label(pages), lambda: self.read_command(pages, stay=True))
            a_.setEnabled(self.bg is None)
            a_ = menu.addAction(self.reset_label(pages) + "…", lambda: self.reset_corrections(pages))
            a_.setEnabled(self.bg is None and any(p.read for p in pages))
        else:
            return
        if mode in ("source", "structure") and (self.project.is_parts() or self.project.is_score_parts()):
            self._parts_menu(menu, pages)
        if not menu.actions():
            return
        menu.exec(self.pages_list.mapToGlobal(pos))

    # ------------------------------------------------ several parts in sequence
    def _parts_menu(self, menu, pages):
        """Right-click on the thumbnails: page groups (one part per group)."""
        menu.addSeparator()
        sub = menu.addMenu("Parties à la suite")
        page = pages[0]
        first = min(self.project.pages, key=lambda q: q.index)
        busy = self.bg is not None
        a_ = sub.addAction("Nouvelle partie à partir de cette page…", lambda: self.start_part_at(page))
        a_.setEnabled(len(pages) == 1 and page is not first and not getattr(page, "part_start", False) and not busy)
        a_ = sub.addAction("Rattacher à la partie précédente", lambda: self.join_previous_part(page))
        a_.setEnabled(len(pages) == 1 and page is not first and getattr(page, "part_start", False) and not busy)
        sub.addAction("Renommer la partie…", lambda: self.rename_part_group(page)).setEnabled(len(pages) == 1)
        sub.addSeparator()
        a_ = sub.addAction("Détecter les parties automatiquement", lambda: self.detect_parts(force=True))
        a_.setEnabled(not busy)
        if self.project.is_score_parts():
            sub.addSeparator()
            is_part = all(getattr(p, "role", "") == "part" for p in pages)
            a_ = sub.addAction("Pages du conducteur" if is_part else "Pages de parties séparées",
                               lambda: self.set_pages_role(pages, "" if is_part else "part"))
            a_.setEnabled(not busy)

    def set_pages_role(self, pages, role: str):
        """Full score + parts: pages marked as separate part pages (read to correct the full score)
        or as full-score pages."""
        self._page_undo("Pages de parties" if role else "Pages du conducteur", [])
        for p in pages:
            if getattr(p, "role", "") != role:
                p.role = role
                if p.read:
                    p.source_dirty = p.regrouped = True
            if role and p is min(pages, key=lambda q: q.index) and not any(
                    getattr(q, "role", "") == "part" and q.index < p.index for q in self.project.pages):
                p.part_start = True
        self.project.modified = True
        self.project.arrange_parts()
        self.refresh_pages()
        self.refresh()
        self._update_title()
        self.statusBar().showMessage(f"{len(pages)} page(s) : " + ("parties séparées (relire pour en tenir compte)."
                                                                   if role else "conducteur (relire)."), 8000)

    def _group_start(self, page):
        for gid, name, pgs in self.project.page_groups():
            if any(q is page for q in pgs):
                return pgs[0], name, pgs
        return page, "", [page]

    def _regrouped(self, pages, what):
        """Groups changed: already read pages whose part changes → to re-read."""
        n = 0
        for p in pages:
            if p.read:
                p.source_dirty = p.regrouped = True
                n += 1
        self.project.modified = True
        self.project.check_groups()
        self.project.arrange_parts()
        self.refresh_pages()
        self.refresh()
        self._update_title()
        msg = what + (f" — {n} page(s) déjà lue(s) à relire (bouton bleu)."
                      if n else ".")
        self.statusBar().showMessage(msg, 8000)
        self._parts_panel_refresh()

    def _parts_panel_refresh(self):
        """Page groups changed: list of parts of Recognition mode redone."""
        d = getattr(getattr(self, "structure_pane", None), "dialog", None)
        if d is not None and hasattr(d, "fill_rows"):
            try:
                d.fill_rows()
            except RuntimeError:
                pass

    def edit_part_groups(self, op: str, k: int, n: int = 0):
        """Recognition mode, list of parts: number of pages of a part (op "size"), part added
        ("insert", between k and k + 1) or deleted ("remove"); "conductor": number of pages of
        the full score (full score + parts). Undoable; already read pages that change part are
        to be re-read."""
        pr = self.project
        if self.bg is not None:
            self.statusBar().showMessage("Reconnaissance en cours : attendez la fin pour modifier les parties.",
                                         6000)
            return
        self._page_undo({"size": "Pages de la partie", "insert": "Nouvelle partie", "remove": "Partie supprimée",
                         "conductor": "Pages du conducteur"}.get(op, "Parties"), [])
        if op == "size":
            changed = pr.set_group_size(k, n)
        elif op == "insert":
            changed = pr.insert_group(k)
        elif op == "remove":
            changed = pr.remove_group(k)
        elif op == "conductor":
            changed = pr.set_conductor_size(n)
        else:
            return
        if not changed:
            self.statusBar().showMessage("Rien à changer (une partie garde au moins une page).", 5000)
            self._parts_panel_refresh()
            return
        self._regrouped(changed, {"size": "Pages de la partie modifiées", "insert": "Partie ajoutée",
                                  "remove": "Partie supprimée", "conductor": "Pages du conducteur modifiées"}[op])

    def rebuilt_conductor(self) -> bool:
        """Parts in sequence displayed as a rebuilt full score."""
        pr = self.project
        return pr.is_parts() and bool(getattr(pr.score, "rebuild_conductor", False))

    def set_rebuild_conductor(self, on: bool):
        pr = self.project
        if bool(getattr(pr.score, "rebuild_conductor", False)) == bool(on):
            return
        pr.score.rebuild_conductor = bool(on)
        pr.modified = True
        try:
            pr.arrange_parts()   # realignment on the markers (or removal of the alignment rests)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        self._update_title()
        self._window = None
        self._force_scroll_sync = True   # same measure as the original after the display change
        self.refresh()
        self.statusBar().showMessage("Conducteur reconstitué à partir des parties : affichage continu, un clic sur "
                                     "une note montre sa page." if on else
                                     "Parties affichées séparément, avec leurs pages.", 8000)

    def start_part_at(self, page):
        from PySide6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getText(self, "Nouvelle partie", f"Nom de la partie qui commence à la page "
                                        f"{page.index + 1} (instrument) :", text=getattr(page, "part_name", "") or "")
        if not ok:
            return
        _s, _n, before = self._group_start(page)
        self._page_undo("Nouvelle partie", [])
        page.part_start = True
        page.part_name = name.strip()
        moved = [q for q in before if q.index >= page.index]
        self._regrouped(moved, f"Nouvelle partie à partir de la page {page.index + 1}")

    def join_previous_part(self, page):
        _s, _n, pgs = self._group_start(page)
        self._page_undo("Rattacher à la partie précédente", [])
        page.part_start = False
        page.part_name = ""
        self._regrouped(pgs, f"Pages {pgs[0].index + 1}-{pgs[-1].index + 1} rattachées à la partie précédente")

    def rename_part_group(self, page):
        from PySide6.QtWidgets import QInputDialog
        start, name, pgs = self._group_start(page)
        new, ok = QInputDialog.getText(self, "Renommer la partie", f"Partie des pages {pgs[0].index + 1} à "
                                       f"{pgs[-1].index + 1} :", text=name)
        if not ok or new.strip() == name:
            return
        self._page_undo("Renommer la partie", [])
        start.part_start = start.part_start or start is min(self.project.pages, key=lambda q: q.index)
        start.part_name = new.strip()
        self.project.modified = True
        self.project.arrange_parts()
        self.refresh_pages()
        self.refresh()
        self._update_title()
        self._parts_panel_refresh()

    def _parts_after_rotation(self):
        """Pages turned: the parts were looked for on pages upside down (no name read, wrong starts). They are looked
        for again, once the last page is turned."""
        pr = self.project
        if not (pr.is_parts() or pr.is_score_parts()):
            return
        if getattr(self, "_parts_job", None) is not None:
            self._parts_stale = True   # (search under way on the former images: done again at its end)
            return
        t = self.__dict__.get("_parts_timer")
        if t is None:
            t = self._parts_timer = QTimer(self)
            t.setSingleShot(True)
            t.timeout.connect(self._parts_again)
        t.start(1500)

    def _parts_again(self):
        """New search of the parts after a rotation; parts corrected by hand or already read: only proposed."""
        pr = self.project
        if not pr.pages or not (pr.is_parts() or pr.is_score_parts()):
            return
        st = pr.score.ui_state or {}
        if not st.get("parts_detected"):
            self.detect_parts()
        elif self.bg is None and st.get("parts_found") == pr.groups_signature() and not any(p.read for p in pr.pages):
            self.detect_parts(force=True)
        else:
            from ..i18n import tr
            self.toast.show_message(tr("Pages tournées : les débuts et les noms des parties peuvent être cherchés de "
                                       "nouveau."), 15000,
                                    action=(tr("Détecter les parties"), lambda: self.detect_parts(force=True)))

    def detect_parts(self, force: bool = False, only_starts: bool = False, asked: bool = False):
        """Part starts detected in the background ("several parts in sequence" project); force: even
        if groups were already made. Full score + parts: part pages (after the full score) then
        their starts; only_starts: pages of the already known parts (second file)."""
        pr = self.project
        if not (pr.is_parts() or pr.is_score_parts()) or not pr.pages or getattr(self, "_parts_job", None) is not None:
            return
        again = {"force": force, "only_starts": only_starts, "asked": True}
        if pr.is_score_parts():
            if not force and pr.score.ui_state.get("parts_detected") and not only_starts:
                return
            self.wait_preps()
            from concurrent.futures import ThreadPoolExecutor
            ex = ThreadPoolExecutor(max_workers=1, thread_name_prefix="parts")
            prog = self._parts_prog = [0, 0]

            def cb(k, n, prog=prog):
                prog[0], prog[1] = k, n
            if only_starts:
                fut = ex.submit(lambda: (pr.detect_part_starts(pr.part_pages(), progress=cb) if pr.part_pages() else []))
            else:
                fut = ex.submit(lambda: pr.detect_score_parts(progress=cb))
            self.busy().start("parts", "Recherche des parties séparées")
            self._parts_job, self._parts_args, self._parts_stale = (pr, fut, ex), again, False
            self.statusBar().showMessage("Recherche des parties séparées…")
            QTimer.singleShot(300, self._parts_poll)
            return
        if not force and (any(getattr(p, "part_start", False) for p in pr.pages[1:])
                          or pr.score.ui_state.get("parts_detected")):
            return
        if force and not asked and any(p.read for p in pr.pages) and ask(
                self, "Parties à la suite", "Refaire les groupes de pages ? Les pages déjà lues dont la partie "
                "change seront à relire.", yes="Refaire les groupes", no="Annuler") != QMessageBox.Yes:
            return
        self.wait_preps()
        from concurrent.futures import ThreadPoolExecutor
        pages = list(pr.pages)
        ex = ThreadPoolExecutor(max_workers=1, thread_name_prefix="parts")
        prog = self._parts_prog = [0, len(pages)]

        def cb(k, n, prog=prog):
            prog[0], prog[1] = k, n
        self._parts_job = (pr, ex.submit(pr.detect_part_starts, pages, cb), ex)
        self._parts_args, self._parts_stale = again, False
        self.busy().start("parts", "Recherche des débuts de parties", len(pages))
        self.statusBar().showMessage("Recherche des débuts de parties…")
        QTimer.singleShot(300, self._parts_poll)

    def _parts_poll(self):
        job = getattr(self, "_parts_job", None)
        if job is None:
            return
        pr, fut, ex = job
        if not fut.done():
            pg_ = getattr(self, "_parts_prog", None)
            if pg_:
                self.busy().update_job("parts", pg_[0], pg_[1])
            QTimer.singleShot(300, self._parts_poll)
            return
        self._parts_job = None
        self.busy().stop("parts")
        ex.shutdown(wait=False)
        if pr is not self.project:
            return
        if self.__dict__.pop("_parts_stale", False):
            self.detect_parts(**self._parts_args)   # pages turned meanwhile
            return
        try:
            starts = fut.result()
        except Exception as ex_:  # noqa: BLE001
            self.statusBar().showMessage(f"Recherche des parties impossible : {ex_}", 6000)
            return
        if not starts:
            return
        old = {id(p): (p.part_start, p.part_name) for p in pr.pages}
        # empty read name: the file's name (separate parts) is kept
        starts = [(p, n or (old.get(id(p), (False, ""))[1] if old.get(id(p), (False, ""))[0] else ""))
                  for p, n in starts]
        if pr.is_score_parts():
            # each added parts file starts at least one part
            have = {id(p) for p, _n in starts}
            starts += [(p, old[id(p)][1]) for p in pr.part_pages() if old.get(id(p), (False,))[0] and id(p) not in have]
            starts.sort(key=lambda t: t[0].index)
        pr.set_part_starts(starts)
        pr.check_groups(pr.__dict__.pop("_unsure_starts", ()))
        pr.score.ui_state["parts_detected"] = True
        changed = [p for p in pr.pages if old.get(id(p)) != (p.part_start, p.part_name)]
        groups = pr.page_groups()
        txt = "\n".join(f"Partie {k + 1} : {n or 'sans nom'} (pages {g[0].index + 1}–{g[-1].index + 1})"
                        for k, (_gid, n, g) in enumerate(groups))
        if hasattr(self, "notif_button"):
            self.notif_button.add("Parties à la suite", f"{len(groups)} partie(s) trouvée(s) :\n" + txt
                                  + "\nClic droit sur une miniature ▸ Parties à la suite pour corriger.")
        pool = pr.part_pages() if pr.is_score_parts() else pr.pages
        if changed and any(p.read for p in pool):
            self._regrouped([p for p in pool if p.read], f"{len(groups)} partie(s) détectée(s)")
        else:
            pr.check_groups()
            pr.arrange_parts()
            self.refresh_pages()
            self.statusBar().showMessage(f"{len(groups)} partie(s) détectée(s) — clic droit sur une miniature ▸ "
                                         "Parties à la suite pour corriger.", 8000)
        pr.score.ui_state["parts_found"] = pr.groups_signature()
        self._parts_panel_refresh()

    # ------------------------------------------------ rows of the Score panel
    def _rows_now(self) -> list:
        """What the rows of the panel are made of, to know when they have to be made again."""
        from .page_list import panel_rows
        return [x.index if what == "page" else sorted((k, str(v)) for k, v in x.items() if k != "open")
                for what, x in panel_rows(self.project)]

    def _rows_shown(self) -> list:
        """Same thing, as the list is now (a page may have been dragged)."""
        L = self.pages_list
        rows = [(L.row_data(L.item(k)), L.item(k).data(Qt.UserRole)) for k in range(L.count())]
        return [sorted((k, str(v)) for k, v in r.items() if k != "open") if r else i for r, i in rows]

    def _group_sets(self) -> tuple:
        """(parts opened in the reduced list, parts folded in the cards)."""
        return self.__dict__.setdefault("_open_groups", set()), self.__dict__.setdefault("_folded_groups", set())

    def _group_open(self, gid: str) -> bool:
        opened, folded = self._group_sets()
        return gid in opened if self.page_delegate.rows else gid not in folded

    def _toggle_group(self, gid: str, on=None):
        """Click on the row of a part: its pages are shown or folded."""
        opened, folded = self._group_sets()
        on = not self._group_open(gid) if on is None else on
        if self.page_delegate.rows:
            (opened.add if on else opened.discard)(gid)
        else:
            (folded.discard if on else folded.add)(gid)
        if not on:
            # (a page that is no longer seen must not be deleted or read with the selection)
            cur = self.current_page.index if self.current_page is not None else -1
            pages = next((r["pages"] for r in map(self.pages_list.row_data, map(self.pages_list.item, range(
                self.pages_list.count()))) if r.get("gid") == gid), [])
            for k in range(self.pages_list.count()):
                it = self.pages_list.item(k)
                if it.isSelected() and it.data(Qt.UserRole) in pages and it.data(Qt.UserRole) != cur:
                    it.setSelected(False)
        self._apply_page_visibility()

    def _reveal_page(self, page):
        """The displayed page can be seen in the panel: its part is opened, the list scrolls to it."""
        if page is None:
            return
        changed = page.image_file != self.__dict__.get("_revealed")
        self._revealed = page.image_file
        for k in range(self.pages_list.count()):
            it = self.pages_list.item(k)
            row = self.pages_list.row_data(it)
            if changed and row.get("kind") == "group" and page.index in row["pages"] and not self._group_open(row["gid"]):
                self._toggle_group(row["gid"], True)
            elif it.data(Qt.UserRole) == page.index:
                if changed and not it.isHidden():
                    self.pages_list.scrollToItem(it)
                return

    def _open_page_no(self, i: int):
        if 0 <= i < len(self.project.pages):
            self.show_page(self.project.pages[i])

    # ------------------------------------------------ Score panel: place, view, card
    PANEL_WIDTH = {"source": 300, "": 285}    # default width: Source mode, other modes
    PANEL_KEY = {"source": "pages_width_source", "": "score_panel_width_2"}   # settings (the width of the user)

    def _panel_width(self, kind: str) -> int:
        """Width of the panel left by the user, otherwise the default one. The width kept before the panel had
        its Errors tab is widened as the default one was (260 → 285)."""
        def kept(key):
            try:
                return int(self.settings.value(key, 0) or 0)
            except (TypeError, ValueError):
                return 0
        w = kept(self.PANEL_KEY[kind])
        if not w and not kind and kept("score_panel_width"):
            w = kept("score_panel_width") + 25
        return w or self.PANEL_WIDTH[kind]

    # ------------------------------------------------ Score panel: tabs of Corrections mode
    def _panel_tab(self) -> str:
        """Displayed tab: "pages" or "errors"; "" : no tabs (other modes, or list in its own window)."""
        if self.mode != "edition" or self._issues_detached:
            return ""
        return "errors" if self.settings.value("panel_tab", "pages") == "errors" else "pages"

    def _apply_panel_tab(self):
        tab = self._panel_tab()
        self.pages_title.set_tab(tab)
        self.panel_stack.setCurrentIndex(1 if tab == "errors" else 0)
        if tab == "errors":
            self._mark_issue()
        elif self.current_page is not None:
            self._revealed = None
            QTimer.singleShot(0, lambda: self._reveal_page(self.current_page))

    def show_panel_tab(self, tab: str):
        """Tab of the panel chosen by the user, found again at the next opening."""
        self.settings.setValue("panel_tab", tab)
        self._apply_panel_tab()

    def _panel_on_right(self) -> bool:
        return self.dockWidgetArea(self.pages_dock) == Qt.RightDockWidgetArea

    def _panel_moved(self):
        """Panel put at the left or at the right: the menu follows."""
        if getattr(self, "pages_side_act", None) is not None:
            self.pages_side_act.setChecked(self._panel_on_right())

    def _panel_dragged(self, floating: bool):
        """Panel dragged by its title bar: it keeps its width on the other side, and never stays loose
        (dropped outside the window)."""
        if floating:
            self._panel_w, self._panel_side = self.pages_dock.width(), self._panel_on_right()
            QTimer.singleShot(300, self._panel_dropped)
        elif getattr(self, "_panel_w", 0):
            w, self._panel_w = self._panel_w, 0
            QTimer.singleShot(0, lambda: self.resizeDocks([self.pages_dock], [w], Qt.Horizontal))

    def _panel_dropped(self, still: int = 0):
        """Dropped out of reach: Qt leaves the panel loose above the window. Put back on its side, once the
        end of the drag (and its animation) is over."""
        if not self.pages_dock.isFloating():
            return
        still = 0 if QApplication.mouseButtons() & Qt.LeftButton else still + 1
        if still < 4:
            QTimer.singleShot(300, lambda: self._panel_dropped(still))
        else:
            # in this order: setFloating alone leaves the panel out of the layout
            self.removeDockWidget(self.pages_dock)
            self.dock_score_panel(self._panel_side)
            self.pages_dock.setFloating(False)

    def dock_score_panel(self, right: bool):
        """Score panel at the right or at the left of the score, with the same width."""
        w = self.pages_dock.width()
        self.addDockWidget(Qt.RightDockWidgetArea if right else Qt.LeftDockWidgetArea, self.pages_dock)
        self.pages_dock.setVisible(self.mode != "home" and not self._pages_hidden)
        self.resizeDocks([self.pages_dock], [w], Qt.Horizontal)
        self._panel_moved()

    def show_score_panel(self, on: bool):
        """Score panel shown or hidden (View menu), in every mode."""
        self._keep_panel_width()
        self._pages_hidden = not on
        self.settings.setValue("pages_hidden", self._pages_hidden)
        self.pages_act.setChecked(on)
        self.pages_dock.setVisible(on and self.mode != "home")
        if on:
            self._pages_strip(self.mode)
        else:
            self.statusBar().showMessage("Volet Partition masqué : menu Affichage pour le retrouver.", 6000)
        self._refresh_checks()

    def _panel_menu(self, pos):
        m = QMenu(self)
        right = self._panel_on_right()
        m.addAction("Placer le volet à gauche" if right else "Placer le volet à droite",
                    lambda: self.dock_score_panel(not right))
        if self.mode == "edition" and not self._issues_detached:
            m.addAction("Ouvrir la liste des erreurs dans une fenêtre", self.detach_issues)
        m.addAction("Masquer le volet", lambda: self.show_score_panel(False))
        m.exec(pos)

    def _apply_pages_view(self, mode: str):
        """View of the pages chosen for this mode: cards in Source mode, reduced list elsewhere, by default."""
        if mode == "home":
            return
        rows = str(self.settings.value("pages_view_" + mode, "cards" if mode == "source" else "list")) == "list"
        if rows != self.page_delegate.rows:
            self.pages_list.set_rows(rows)
            self._apply_page_visibility()
        self.pages_title.set_view(rows)

    def _toggle_pages_view(self):
        self.settings.setValue("pages_view_" + self.mode, "cards" if self.page_delegate.rows else "list")
        self._apply_pages_view(self.mode)
        self._revealed = None
        QTimer.singleShot(0, lambda: self._reveal_page(self.current_page))

    def _refresh_card(self, states=None):
        """Card of the Score panel: what matters in the displayed mode."""
        from .. import page_state as PS
        if not hasattr(self, "pages_summary") or self.mode in ("", "home"):
            return
        states = self.page_states() if states is None else states
        n, right, filt, hidden = 0, None, "", 0
        off = self._kinds_off()
        if hasattr(self, "edition_pane"):
            self.edition_pane.display_b.set_hidden(len(off))
        if self.mode == "edition":
            n = len({(i.part_index, i.measure_index) for i in self._shown_issues()})   # measures
            if any(self._issue_kind(i) in off for i in getattr(self, "all_issues", None) or []):
                hidden = len(off)
            total, bad = self.__dict__.get("_issue_numbers", (0, 0))
            if total:
                right = int(100 * max(0, total - bad) // total)
            if self.timing_filter.currentData():
                filt = self.timing_filter.currentText().split(" (")[0]
        card = PS.mode_card(self.mode, states, measures=n, right=right, filter_name=filt, hidden=hidden)
        what = {PS.CONFIRM: "aux portées à vérifier", PS.REREAD: "à relire", PS.IMAGE: "dont l'image est à vérifier",
                PS.READY: "à lire", PS.FIX: "à corriger"}
        if card is None or not card.keys:
            tips = ("", "")
        elif card.measures:
            tips = ("Erreur précédente (Maj+F8)", "Erreur suivante (F8)")
        else:
            w = what[card.keys[0]] if len(card.keys) == 1 else "à traiter"
            tips = (f"Page précédente {w} (Maj+F8)", f"Page suivante {w} (F8)")
        self.pages_summary.set_card(card, tips)
        self.pages_title.set_errors(n)

    def panel_step(self, d: int):
        """Arrows of the card, F8 and Shift+F8: next or previous measure to correct, or page counted by the
        card. In Recognition mode, one system to confirm after the other."""
        from .. import page_state as PS
        self._refresh_card()
        card = self.pages_summary.card_data
        if card is None or not card.keys or card.measures:
            if self.mode == "edition":
                self.goto_issue(d)
            return
        states = self.page_states()
        cur = self.current_page.index if self.current_page is not None else -1
        if self.mode == "structure" and card.keys == (PS.CONFIRM,):
            stops = []
            for i in sorted(states):
                if states[i].has((PS.CONFIRM,)):
                    unsure = sorted(int(s) for s in getattr(self.project.pages[i], "uncertain_systems", None) or [])
                    stops += [(i, s) for s in unsure] or [(i, -1)]
            at = self.__dict__.get("_confirm_at") or (-1, -1)
            if at[0] != cur:
                at = (cur, -2)
            if stops:
                more = [x for x in stops if x > at] if d > 0 else [x for x in stops if x < at]
                i, si = (more[0] if d > 0 else more[-1]) if more else (stops[0] if d > 0 else stops[-1])
                self._confirm_at = (i, si)
                if si >= 0:
                    self._goto_system(self.project.pages[i], si)
                else:
                    self.show_page(self.project.pages[i])
            return
        i = PS.next_page(states, cur, card.keys, step=d, more=True)
        if i is not None:
            self.show_page(self.project.pages[i])

    def _move_pages(self, pages, where):
        """Moves the pages: rank (0: at the start), "up", "down", "ask"."""
        if self._page_locked_msg():
            return
        allp = list(self.project.pages)
        idx = sorted(allp.index(p) for p in pages)
        if where == "up":
            where = max(0, idx[0] - 1)
        elif where == "down":
            # in front of the page following the page after the block
            nxt = [i for i in range(len(allp)) if i > idx[-1]]
            where = nxt[1] if len(nxt) > 1 else len(allp)
        elif where == "ask":
            from PySide6.QtWidgets import QInputDialog
            n, ok = QInputDialog.getInt(self, "Déplacer", f"Placer avant la page n° (1 à {len(allp)} ; "
                                        f"{len(allp) + 1} : à la fin) :", 1, 1, len(allp) + 1)
            if not ok:
                return
            where = n - 1
        self._apply_page_move(lambda: self.project.move_pages(sorted(pages, key=allp.index), where), pages)

    def _pages_dragged(self):
        """Pages moved by drag and drop in the panel."""
        from .page_list import dropped_order
        shown = []
        for k in range(self.pages_list.count()):
            it = self.pages_list.item(k)
            row = self.pages_list.row_data(it)
            if row.get("kind") == "group":
                shown.append((row["gid"],))
            elif not row:
                shown.append(it.data(Qt.UserRole))
        allp = list(self.project.pages)
        if sorted(i for i in shown if not isinstance(i, tuple)) != list(range(len(allp))):
            return
        order = dropped_order(self.project, shown)
        if order == list(range(len(allp))):
            if self._rows_shown() != self.__dict__.get("_rows_sig"):
                QTimer.singleShot(0, self.refresh_pages)   # (dropped where it changes nothing: list as it was)
            return
        if self._page_locked_msg():
            QTimer.singleShot(0, self.refresh_pages)
            return
        sel = self._selected_pages()
        new = [allp[i] for i in order]
        self._apply_page_move(lambda: self.project.set_page_order(new), sel)

    def _apply_page_move(self, fn, keep_selected):
        cur = self.current_page
        self._page_undo("Déplacement de page(s)")
        if not fn():
            self.editor.undo_stack.pop()   # nothing moved
            self._update_undo_state()
            self.refresh_pages()
            return
        self._editor_after_pages()
        self.refresh_pages()
        for k in range(self.pages_list.count()):
            it = self.pages_list.item(k)
            if it.data(Qt.UserRole) >= 0:
                pg = self.project.pages[it.data(Qt.UserRole)]
                it.setSelected(any(pg is q for q in keep_selected))
        self.refresh()
        if cur is not None:
            self.show_page(cur)
        self._update_title()
        read = any(p.read for p in self.project.pages)
        self.statusBar().showMessage("Pages réordonnées" + (" ; les mesures lues suivent leurs pages." if read else "."),
                                     6000)

    def crop_page(self, page=None):
        """Crop a badly framed page: Crop tool of Source mode (non-destructive)."""
        page = page or self.current_page
        if page is None:
            return
        if hasattr(self, "source_pane"):
            if self.mode != "source":
                self.set_mode("source")
            self.show_page(page)
            self.source_pane.strip.set_tool("crop")
            return
        if self.current_page is not page:
            self.show_page(page)
        self.statusBar().showMessage("Rogner : tracez sur l'original le cadre à garder (Échap : annuler).", 10000)
        self.page_view.start_crop(lambda *r, p=page: self._crop_done(p, r))

    def _crop_done(self, page, rect):
        if self._page_locked_msg():
            return
        x0, y0, x1, y1 = rect
        if x1 - x0 < 0.05 or y1 - y0 < 0.05:
            self.statusBar().showMessage("Cadre trop petit : rognage annulé.", 4000)
            return
        if page.read and ask(   # (its measures are removed at once: said before)
                self, "Rogner", "Le résultat de lecture de cette page sera supprimé (la page sera relue)"
                + self._corrected_text([page]) + ". Continuer ? (Ctrl+Z pour revenir en arrière)", yes="Rogner", no="Annuler") != QMessageBox.Yes:
            return
        was_read = page.read
        self._page_undo("Rognage de page", [page])
        self.project.crop_page(page, rect)
        if was_read:
            page.source_dirty = True   # to re-read (state of the page)
        self._editor_after_pages()
        self.refresh_pages()
        self.show_page(page)
        self.refresh()
        self._update_title()

    def _split_pages(self, pages, how):
        if not self.leave_settings():
            return
        if self._page_locked_msg():
            return
        from ..omr.image import detect_multi_up
        import cv2
        if any(p.read for p in pages) and ask(
                self, "Découper", "Le résultat de lecture de ces pages sera supprimé" + self._corrected_text(pages)
                + ". Continuer ? (Ctrl+Z pour revenir en arrière)", yes="Découper", no="Annuler") != QMessageBox.Yes:
            return
        fixed = {2: [(0, 0, .5, 1), (.5, 0, 1, 1)], "h": [(0, 0, 1, .5), (0, .5, 1, 1)],
                 4: [(0, 0, .5, .5), (.5, 0, 1, .5), (0, .5, .5, 1), (.5, .5, 1, 1)]}
        done = 0
        first = None
        self._page_undo("Découpage de page(s)", pages)
        for p in pages:
            if how is None:
                g = self.project.load_page_gray(p)
                sc_ = 600.0 / max(g.shape)
                small = cv2.resize(g, (max(1, int(g.shape[1] * sc_)), max(1, int(g.shape[0] * sc_))),
                                   interpolation=cv2.INTER_AREA)
                crops = detect_multi_up(small)
            else:
                crops = fixed[how]
            if not crops:
                continue
            new = self.project.split_page(p, crops)
            first = first or new[0]
            done += 1
        if not done:
            self.statusBar().showMessage("Aucune feuille à plusieurs pages détectée.", 6000)
            return
        self._editor_after_pages()
        self.current_page = first
        self.refresh_pages()
        self.refresh()
        self._update_title()
        self.statusBar().showMessage(f"{done} feuille(s) découpée(s).", 6000)

    def _rotate_pages(self, pages, k):
        if not self.leave_settings():
            return
        if not pages or self._page_locked_msg():
            return
        self._page_undo("Rotation de page(s)", pages)
        for p in pages:
            if p.read:
                p.source_dirty = True   # to re-read (state of the page)
            self.project.rotate_page(p, k)
        self.refresh_pages()
        self.show_page(pages[0])
        self._update_title()
        self._parts_after_rotation()

    # ------------------------------------------------ corrections made on a page
    @staticmethod
    def _measure_sig(m) -> str:
        import hashlib
        import pickle
        try:
            return hashlib.md5(pickle.dumps(m, pickle.HIGHEST_PROTOCOL)).hexdigest()[:12]
        except Exception:  # noqa: BLE001
            return ""

    def _page_measures(self, page):
        out = []
        for q in self.project.score.parts:
            for m in q.measures:
                if m.bbox is not None and m.bbox.page == page.index:
                    out.append(m)
        return out

    def _ensure_sigs(self):
        """Fingerprint of the measures of each read page, taken at the end of its reading: it allows
        counting the measures corrected since (warnings before a re-read); copy of the reading, to
        reset the corrections."""
        if not self.project.score.parts:
            return
        todo = [p for p in self.project.pages if p.read and (not getattr(p, "read_sig", None)
                                                             or not getattr(p, "read_copy", ""))]
        if todo:
            self._take_read_copy(todo)

    def _take_read_copy(self, pages):
        """Fingerprint and copy of the measures of these pages as the reading gave them."""
        import base64
        import pickle
        import zlib
        sc = self.project.score
        for p in pages:
            if not p.read:
                continue
            p.read_sig = {m.id: self._measure_sig(m) for m in self._page_measures(p)}
            copy_ = {q.id: [m for m in q.measures if m.bbox is not None and m.bbox.page == p.index]
                     for q in sc.parts}
            try:
                p.read_copy = base64.b64encode(zlib.compress(pickle.dumps(copy_, pickle.HIGHEST_PROTOCOL),
                                                             6)).decode("ascii")
            except Exception:  # noqa: BLE001
                p.read_copy = ""

    def reset_label(self, pages=None) -> str:
        pages = self._target_pages() if pages is None else pages
        if len(pages) == 1:
            return f"Réinitialiser la page {pages[0].index + 1}"
        return f"Réinitialiser les {len(pages)} pages"

    def _selected_cells(self) -> list:
        """(part, measure) of the selection on the score: selected measures, or measures of the
        selected notes."""
        ed = self.editor
        cells = list(ed.selected_measures()) if hasattr(ed, "selected_measures") else []
        if not cells:
            for i in ed.selected_ids() if ed.selection else []:
                loc = ed.locate(i)
                if loc:
                    cells.append((loc[0], loc[1]))
            if not cells and ed.selection:
                loc = ed.locate()
                if loc:
                    cells.append((loc[0], loc[1]))
        return sorted(set(cells))

    def reset_selection(self, cells) -> None:
        """Reset limited to the selected measures: they go back to their reading (undoable)."""
        import base64
        import copy
        import pickle
        import zlib
        from ..model import renumber
        sc = self.project.score
        by_page: dict = {}
        for pi, mi in cells:
            m = sc.parts[pi].measures[mi]
            if m.bbox is not None:
                by_page.setdefault(m.bbox.page, []).append((pi, mi))
        todo = []
        for pg, lst in by_page.items():
            page = next((p for p in self.project.pages if p.index == pg), None)
            sig = getattr(page, "read_sig", None) or {}
            data = getattr(page, "read_copy", "") if page is not None else ""
            if not data:
                continue
            try:
                saved = pickle.loads(zlib.decompress(base64.b64decode(data)))
            except Exception:  # noqa: BLE001
                continue
            for pi, mi in lst:
                q = sc.parts[pi]
                m = q.measures[mi]
                if sig.get(m.id) == self._measure_sig(m):
                    continue   # not corrected
                old = next((x for x in saved.get(q.id, []) if x.id == m.id), None)
                if old is not None:
                    todo.append((q, mi, old))
        if not todo:
            QMessageBox.information(self, _tr("Réinitialiser"),
                                    _tr("Aucune correction dans les mesures sélectionnées."))
            return
        if ask(
                self, _tr("Réinitialiser les corrections"),
                _tr(f"Réinitialiser les {len(todo)} mesure(s) corrigée(s) de la sélection ? Elles reviennent à la "
                    "lecture d'origine (Ctrl+Z pour revenir en arrière)."), yes="Réinitialiser", no="Annuler", danger=True) != QMessageBox.Yes:
            return
        self.editor._snapshot("Réinitialiser les corrections")
        for q, mi, old in todo:
            q.measures[mi] = copy.deepcopy(old)
        renumber(sc)
        self.editor.select(None)
        self.project.modified = True
        self.refresh()
        self._update_title()
        self.statusBar().showMessage(f"Corrections réinitialisées : {len(todo)} mesure(s) revenue(s) à la lecture.",
                                     6000)

    def reset_corrections(self, pages=None, use_selection: bool = False):
        """Corrections mode: the measures of the targeted pages go back to their reading (the
        corrections made since are discarded; undoable). With a selection on the score: only the
        selected measures."""
        import base64
        import pickle
        import zlib
        from ..model import renumber
        if use_selection and pages is None:
            cells = self._selected_cells()
            if cells:
                self.reset_selection(cells)
                return
        pages = [p for p in (self._target_pages() if pages is None else pages) if p.read]
        if not pages or self.bg is not None:
            return
        no_copy = [p for p in pages if not getattr(p, "read_copy", "")]
        n = self._corrected_count(pages)
        if not n:
            QMessageBox.information(self, "Réinitialiser", "Aucune correction sur "
                                    + ("cette page." if len(pages) == 1 else "ces pages.")
                                    + (" (Pages lues avec une version précédente : leur état d'origine n'est pas "
                                       "connu.)" if no_copy else ""))
            return
        if ask(
                self, "Réinitialiser les corrections",
                f"{self.reset_label(pages)} ? {n} mesure(s) corrigée(s) reviennent à la lecture d'origine "
                "(Ctrl+Z pour revenir en arrière).", yes="Réinitialiser", no="Annuler", danger=True) != QMessageBox.Yes:
            return
        sc = self.project.score
        self.editor._snapshot("Réinitialiser les corrections")
        for p in sorted(pages, key=lambda x: x.index):
            data = getattr(p, "read_copy", "")
            if not data:
                continue
            try:
                saved = pickle.loads(zlib.decompress(base64.b64decode(data)))
            except Exception:  # noqa: BLE001
                continue
            for q in sc.parts:
                if q.id not in saved:
                    continue
                ks = [k for k, m in enumerate(q.measures) if m.bbox is not None and m.bbox.page == p.index]
                if ks:
                    q.measures[min(ks):max(ks) + 1] = saved[q.id]
                elif saved[q.id]:
                    at = next((k for k, m in enumerate(q.measures)
                               if m.bbox is not None and m.bbox.page > p.index), len(q.measures))
                    q.measures[at:at] = saved[q.id]
        renumber(sc)
        self.editor.select(None)
        self.project.modified = True
        self.refresh()
        self._update_title()
        self.statusBar().showMessage(f"Corrections réinitialisées : {n} mesure(s) revenue(s) à la lecture.", 6000)

    def _corrected_count(self, pages) -> int:
        n = 0
        for p in pages or ():
            sig = getattr(p, "read_sig", None) or {}
            if not (p.read and sig):
                continue
            cur = {m.id: m for m in self._page_measures(p)}
            n += sum(1 for k, m in cur.items() if sig.get(k) != self._measure_sig(m))
            n += sum(1 for k in sig if k not in cur)
        return n

    def _corrected_text(self, pages) -> str:
        n = self._corrected_count(pages)
        return f" ({n} mesure(s) corrigée(s) seront perdues)" if n else ""

    def _page_files(self, pages) -> list:
        """Image files of a page (image, retouched original, restored image, thumbnail)."""
        pr = self.project
        out = []
        for p in pages or ():
            out += [os.path.join(pr.workdir, p.image_file), os.path.join(pr.workdir, "orig_" + p.image_file),
                    pr.restored_path(p), os.path.join(pr.workdir, "thumb_" + p.image_file)]
        return out

    def _page_undo(self, label: str, pages=()):
        """Undo (Ctrl+Z) of an operation on the pages: complete state set aside."""
        self.editor.workdir = self.project.workdir
        self.editor.snapshot_pages(label, self._page_files(pages))
        self._update_undo_state()

    def _update_undo_state(self):
        lbl0 = self.editor.last_label(False)
        if lbl0 != getattr(self, "_undo_label_seen", None) or \
                len(getattr(self.editor, "history", []) or []) != getattr(self, "_undo_len_seen", -1):
            import time as _t
            self._undo_label_seen = lbl0
            self._undo_len_seen = len(getattr(self.editor, "history", []) or [])
            self._undo_changed_at = _t.time()   # next bubble: "Undo"
        for act, redo in ((self.undo_act, False), (self.redo_act, True)):
            lbl = self.editor.last_label(redo)
            act.setEnabled(bool(lbl))
            act.setToolTip(("Rétablir" if redo else "Annuler") + (f" : {lbl}" if lbl else " (rien à "
                           + ("rétablir" if redo else "annuler") + ")"))

    def _editor_after_pages(self):
        """After an operation on the pages: editor selection emptied (vanished elements)."""
        self.editor.selection = None
        self.editor.extra = []
        self.editor.anchor = None
        self.editor.measure_sel = []

    def _delete_pages(self, pages):
        if not self.leave_settings():
            return
        if self._page_locked_msg():
            return
        if ask(self, "Supprimer", f"Supprimer {len(pages)} page(s) et les mesures "
                                "reconnues correspondantes" + self._corrected_text(pages)
                                + " ? (Ctrl+Z pour revenir en arrière)", yes="Supprimer", no="Annuler", danger=True) != QMessageBox.Yes:
            return
        self._page_undo("Suppression de pages", pages)
        for p in sorted(pages, key=lambda p: -p.index):
            self.project.delete_page(p)
        self.current_page = self.project.pages[0] if self.project.pages else None
        self.refresh_pages()
        self.refresh()

    def apply_rules_now(self):
        """Consistency rules (slurs, full score) on the score as it is: useful for a project read with
        a previous version."""
        from .. import conductor_rules as CR
        sc = self.project.score

        def op():
            self.editor._snapshot("Règles de cohérence")
            n = CR.apply_general(sc)
            res = CR.apply_all(sc) if sc.kind == "score" else {}
            self._rules_result = (n, res)
            return True
        if self._edit_op(op):
            n, res = self._rules_result
            det = ", ".join(f"{k} {v}" for k, v in res.items() if v)
            self.statusBar().showMessage(f"Règles appliquées : liaisons/soufflets retirés {n}"
                                         + (f" ; {det}" if det else "") + ".", 8000)

    def _toggle_restored(self, *_):
        if self.current_page is not None:
            self.show_page(self.current_page, keep_view=True)
            if not os.path.exists(self.project.restored_path(self.current_page)):
                self.statusBar().showMessage("Cette page n'a pas été restaurée par le réseau (scan de bonne "
                                             "qualité, ou restauration désactivée).", 5000)

    def _sys_dialog(self):
        """Systems window embedded in Recognition mode (otherwise None)."""
        if getattr(self, "mode", "") != "structure":
            return None
        d_ = getattr(self.structure_pane, "dialog", None)
        return d_ if getattr(d_, "systems", None) and hasattr(d_, "next_sys") else None

    def _pre_read_dialog(self):
        """Instruments window of a full score before reading (Recognition mode)."""
        if getattr(self, "mode", "") != "structure":
            return None
        from .system_instruments import ScoreInstrumentsDialog
        d_ = getattr(self.structure_pane, "dialog", None)
        return d_ if isinstance(d_, ScoreInstrumentsDialog) else None

    def _post_parts_report(self):
        """Full score + parts: report of the comparison with the parts (bell)."""
        rep = self.project.__dict__.pop("parts_report", None)
        if rep is None or not rep.pairs:
            return
        n = rep.replaced + rep.rhythm_part
        self.notify_details("Conducteur corrigé par les parties", "\n".join(rep.lines()),
                            f"Conducteur comparé aux parties : {n} mesure(s) reprise(s), "
                            f"{rep.accidentals} altération(s), {rep.pitches} note(s).")

    def correct_with_parts_now(self):
        """Recognition ▸ Correct the full score with the parts: all full-score measures compared again
        (undoable)."""
        pr = self.project
        if not pr.is_score_parts() or not pr.score.aux_parts:
            QMessageBox.information(self, "Conducteur amélioré avec des parties", "Aucune partie séparée lue : ajoutez les parties "
                                    "(mode Source ▸ Ajouter, puis « Ajouter comme parties séparées ») et lisez-les.")
            return
        if ask(self, "Conducteur amélioré avec des parties", "Comparer de nouveau tout le conducteur aux parties ? "
                                "Les mesures corrigées à la main peuvent être modifiées (Ctrl+Z pour annuler).", yes="Comparer", no="Annuler") \
                != QMessageBox.Yes:
            return
        self.editor._snapshot("Correction par les parties")
        pr.correct_with_parts(force=True)
        if "parts_report" not in pr.__dict__:
            self.statusBar().showMessage("Rien à corriger.", 5000)
        self._post_parts_report()
        self.refresh()
        self._update_title()

    def _apply_page_visibility(self):
        """Rows of the Score panel shown in this mode. Full score + parts: the separate part pages are not
        offered in Corrections and Export modes (they only serve to correct the full score). The pages of
        a folded part are hidden; the ignored pages are in Source mode only."""
        if not hasattr(self, "pages_list"):
            return
        pr, L = self.project, self.pages_list
        mode = getattr(self, "mode", "")
        hide = mode in ("edition", "export") and pr.is_score_parts()
        folded: set = set()
        for k in range(L.count()):
            it = L.item(k)
            row = L.row_data(it)
            if row:
                if row["kind"] == "group":
                    on = self._group_open(row["gid"])
                    if not on:
                        folded.update(row["pages"])
                    if row["open"] != on:
                        it.setData(self.page_delegate.KIND, {**row, "open": on})
                off = hide if row["kind"] in ("group", "caption") else mode != "source"
            else:
                i = it.data(Qt.UserRole)
                page = pr.pages[i] if isinstance(i, int) and 0 <= i < len(pr.pages) else None
                off = bool(pr.is_part_page(page) if hide and page is not None else i in folded and not hide)
            if L.isRowHidden(k) != off:
                L.setRowHidden(k, off)

    def _nav_pages(self):
        pr = self.project
        if getattr(self, "mode", "") in ("edition", "export") and pr.is_score_parts():
            return [p for p in pr.pages if not pr.is_part_page(p)] or list(pr.pages)
        return list(pr.pages)

    def go_page(self, delta: int):
        pre = self._pre_read_dialog()
        if pre is not None and hasattr(pre, "step_system"):
            # before reading: from system to system (and from page to page)
            pre.step_system(self, delta)
            return
        d_ = self._sys_dialog()
        if d_ is not None and self._pre_read_dialog() is None:
            # Recognition mode: a single navigation, from system to system (and from page to page)
            (d_.next_sys if delta > 0 else d_.prev_sys).click()
            QTimer.singleShot(0, self._update_page_nav)
            return
        pages = self._nav_pages()
        if not pages:
            return
        k = pages.index(self.current_page) if self.current_page in pages else 0
        k = max(0, min(len(pages) - 1, k + delta))
        if pages[k] is self.current_page:
            return
        # the selection stays on the old page: it is left
        self.editor.select(None)
        self.show_page(pages[k])
        self._show_selection(False)
        self._update_page_nav()

    def _update_page_nav(self):
        pages = self._nav_pages()
        k = pages.index(self.current_page) if self.current_page in pages else -1
        d_ = self._sys_dialog()
        txt = f"Page {k + 1} / {len(pages)}" if k >= 0 else " — "
        pre = self._pre_read_dialog()
        if pre is not None:
            # before reading: all pages can be browsed (preview of the detected staves)
            d_ = None
            if k >= 0:
                all_ = list(self.project.pages)
                ii = getattr(pre, "_preview", pre._page)   # page displayed in the window
                if 0 <= ii < len(all_) and all_[ii] in pages:
                    k = pages.index(all_[ii])
                n_ = pre.system_count(self, ii) if hasattr(pre, "system_count") else 0
                s_ = int(getattr(pre, "_cur_sys", 0) or 0) + 1
                txt = f"Page {k + 1}/{len(pages)} · syst. {s_}" + (f"/{n_}" if n_ else "")
        if d_ is not None:
            pos = getattr(d_, "pos_lbl", None)
            try:
                sys_txt = pos.text() if pos is not None else ""
            except RuntimeError:
                sys_txt = ""
            if isinstance(getattr(d_, "_page", None), int) and len(d_.systems) <= 1:
                # before reading a full score: only the 1st music system serves as the model
                sys_txt = ""
                txt = f"Page {d_._page + 1} · 1er système"
            if sys_txt:
                txt = f"Page {k + 1} · {sys_txt}"
                po = getattr(d_, "page_of", None)
                if po is not None and hasattr(d_, "systems"):
                    # "Page 3/18 · syst. 2/4": system on the page
                    try:
                        all_ = d_.pages_of_all() if hasattr(d_, "pages_of_all") else \
                            [po(j) for j in range(len(d_.systems))]
                        js = [j for j, pg_ in enumerate(all_) if pg_ == all_[d_.k]]
                        txt = f"Page {k + 1}/{len(pages)} · syst. {js.index(d_.k) + 1}/{len(js)}"
                    except Exception:  # noqa: BLE001
                        pass
        if d_ is None and pre is None and k >= 0 and getattr(self, "mode", "") in ("edition", "export") \
               :
            # page of what? part (parts in sequence) or full score (full score + parts)
            pr_ = self.project
            try:
                if pr_.is_parts():
                    for _gid, name_, grp in pr_.page_groups():
                        if self.current_page in grp:
                            txt = f"{name_ or 'Partie'} · page {grp.index(self.current_page) + 1} / {len(grp)}"
                            break
                elif pr_.is_score_parts() and len(pages) < len(pr_.pages):
                    txt = f"Conducteur · page {k + 1} / {len(pages)}"
            except Exception:  # noqa: BLE001
                pass
        for lab in getattr(self, "_page_num_labels", []):
            lab.setText(txt)
        if hasattr(self, "prev_page_act"):
            if d_ is not None:
                self.prev_page_act.setEnabled(d_.prev_sys.isEnabled())
                self.next_page_act.setEnabled(d_.next_sys.isEnabled())
            elif pre is not None:
                n_ = pre.system_count(self, getattr(pre, "_preview", pre._page)) \
                    if hasattr(pre, "system_count") else 0
                s_ = int(getattr(pre, "_cur_sys", 0) or 0)
                self.prev_page_act.setEnabled(k > 0 or s_ > 0)
                self.next_page_act.setEnabled(0 <= k < len(pages) - 1 or s_ < n_ - 1)
            else:
                self.prev_page_act.setEnabled(k > 0)
                self.next_page_act.setEnabled(0 <= k < len(pages) - 1)

    def leave_settings(self) -> bool:
        """Image settings of Source mode not applied yet: applied or dropped before anything else (False: the user
        stays on them)."""
        pane = getattr(self, "source_pane", None)
        return pane is None or getattr(self, "mode", "") != "source" or pane.leave_settings()

    def show_page(self, page, keep_view=False):
        cur = self.current_page
        if page is not None and cur is not None and page is not cur and page.image_file != cur.image_file \
                and any(cur is p for p in self.project.pages) and not self.leave_settings():
            self._select_page_row(cur)
            return
        self.page_states_later()
        self.current_page = page
        self._update_page_nav()
        if getattr(self, "mode", "") == "source":
            self.source_pane.refresh()
        elif getattr(self, "mode", "") == "structure" and not (keep_view and getattr(self, "_same_content", False)):
            # the mode bar drives the page: panels of the page, systems window opened on the first system of
            # the page
            from .modes import PartPanel, PartsPanel, ReadingPanel
            d_ = self.structure_pane.dialog
            pr_ = self.project
            if pr_.is_score_parts() and self.bg is None and page is not None and \
                    pr_.is_part_page(page) != isinstance(d_, PartsPanel):
                QTimer.singleShot(0, self._enter_structure)   # full score ↔ separate parts
            elif self.bg is not None and isinstance(d_, ReadingPanel):
                QTimer.singleShot(0, self._structure_follow)   # (page already checked: its instruments)
            elif isinstance(d_, (PartPanel, ReadingPanel)):
                QTimer.singleShot(0, d_.show_current)
            elif self._pre_read_dialog() is not None and page in self.project.pages:
                k_ = list(self.project.pages).index(page)
                sp_ = self.structure_pane
                ov_ = getattr(sp_, "overview", None)
                all_ = ov_ is not None and ov_.isVisible()
                if not (keep_view and all_):   # (same page shown again after a change of the list: the overview stays)
                    if all_:
                        sp_.show_view("page")   # chosen page (thumbnail, bar): displayed with its staves
                    QTimer.singleShot(0, lambda d=d_, k_=k_: d.preview_page(self, k_))
            elif self.project.score.parts and (self.bg is None or self._read_dialog() is not None):
                same_ = keep_view or page is cur
                QTimer.singleShot(0, self._enter_structure if same_ else lambda: self._enter_structure(keep=False))
        if page is None:
            self.page_view.show_page(None, None, self.project.score)
            self.page_label.setText("  Original")
            self._update_overlay()
            return
        bad = frozenset((i.part_index, i.measure_index) for i in self.issues)
        crashlog.breadcrumb(f"affichage de la page {page.index + 1}")
        self.page_view.show_page(self._shown_image(page), page, self.project.score, bad, keep_view)
        if hasattr(self, "_zoom_timer"):
            self._zoom_from_page = True   # page change: small staff-space difference ignored
            self._zoom_timer.start()
        self.page_label.setText(f"  Original — page {page.index + 1} / {len(self.project.pages)}"
                                f"   (Ctrl+molette : zoom, glisser : déplacer, clic : sélectionner)")
        sel_idx = {it.data(Qt.UserRole) for it in self.pages_list.selectedItems()}
        if not (len(sel_idx) > 1 and page.index in sel_idx):   # selection of several pages kept
            self._select_page_row(page)
        self._reveal_page(page)
        if self.editor.selection:
            self.page_view.select(self.editor.selection)
        # large score (full score): the recognised score follows the displayed page
        # (hidden in Source and Recognition modes: engraved on arriving in Corrections mode)
        win = self._score_window()
        if (win is not None and win != getattr(self, "_window", None)) or \
                self._score_parts() != getattr(self, "_parts_shown", None):
            if self.mode in ("source", "structure"):
                self._score_late = True
            else:
                self._render_score()
        self._update_overlay()
        if self.overview():
            self._overview_follow()
        if self.__dict__.get("_ahead_of") != (page.index, self.mode):     # (not after each edit of the page)
            self._ahead_of = (page.index, self.mode)
            self._ahead_later()

    # ------------------------------------------------------------ neighbouring pages prepared
    def _ahead_later(self):
        """The pages where the arrows lead are prepared once the user stops for a moment on this one."""
        t = self.__dict__.get("_ahead_timer")
        if t is None:
            t = self._ahead_timer = QTimer(self)
            t.setSingleShot(True)
            t.timeout.connect(self._prepare_ahead)
        self._ahead_todo = None
        t.start(400)

    def _pages_ahead(self) -> list:
        """Pages where the user can go from the displayed one: next and previous page with an error, then the
        pages just after and just before."""
        here = self.current_page.index
        errors = {self._issue_page(i.part_index, i.measure_index) for i in self._issue_path()}
        after, before = [k for k in errors if k > here], [k for k in errors if 0 <= k < here]
        out = [min(after)] if after else []
        out += [max(before)] if before else []
        out += [k for k in (here + 1, here - 1) if 0 <= k < len(self.project.pages)]
        return list(dict.fromkeys(out))[:3]

    def _prepare_ahead(self):
        """Corrections mode, full score: image and engraving of the next pages, one page at a time."""
        pr = self.project
        if self.mode != "edition" or self.bg is not None or self.current_page is None or not pr.score.parts or \
                pr.is_parts() or self.overview() or self._score_parts() is not None or self._window is None or \
                self.player.playing:
            return
        if self._ahead_todo is None:
            self._ahead_todo = self._pages_ahead()
        if not self._ahead_todo:
            return
        k = self._ahead_todo.pop(0)
        self.page_view.ahead(self._shown_image(pr.pages[k]))
        w = self._page_window(k)
        if w:
            self.score_view.ahead(pr.score, w)
        self._ahead_timer.start(150)

    def _shown_image(self, page) -> str:
        """Image of the page displayed in Corrections mode: restored one if it exists and is asked for."""
        rp = self.project.restored_path(page)
        want = getattr(self, "restored_act", None) is not None and self.restored_act.isChecked()
        return rp if want and os.path.exists(rp) else self.project.page_image_path(page)

    def _page_window(self, index: int) -> range | None:
        """Measures of a page of the original; None: none."""
        idx = {i for p in self.project.score.parts for i, m in enumerate(p.measures)
               if m.bbox is not None and m.bbox.page == index}
        return range(min(idx), max(idx) + 1) if idx else None

    def _select_page_row(self, page):
        for i in range(self.pages_list.count()):
            it = self.pages_list.item(i)
            it.setSelected(it.data(Qt.UserRole) == page.index)

    # ============================================================ refresh
    LARGE_SCORE = 1500  # beyond this (staves × measures), only the displayed page is engraved

    def _score_parts(self):
        """Engraved parts: None (all); parts in sequence (without a rebuilt full score): those of the
        part (group of pages) of the displayed page."""
        pr = self.project
        sc = pr.score
        ids = getattr(self, "_view_ids", None)
        if ids and sc.parts and (not pr.is_parts() or self.rebuilt_conductor()):
            # part chosen in the "View" list (or W key): that one alone
            idx = [k for k, p in enumerate(sc.parts) if p.id in ids]
            if idx:
                return idx
        if not pr.is_parts() or self.rebuilt_conductor() or not sc.parts:
            return None
        page = self.current_page
        gid = pr.group_of_page().get(page.index) if page is not None else None
        if gid is None:
            loc = self.editor.current()
            if loc:
                gid = getattr(sc.parts[loc[0]], "group", "")
        idx = [k for k, p in enumerate(sc.parts) if getattr(p, "group", "") == gid]
        return idx or None

    REBUILT_FULL = 1500   # rebuilt full score: engraved entirely up to this number (staves × measures)

    def _rebuilt_window(self, sc, n):
        """Rebuilt full score: everything, or an excerpt around the selection (kept as long as the
        selection stays in it: clicks do not re-engrave the score)."""
        if len(sc.parts) * n <= self.REBUILT_FULL:
            return None
        size = max(8, min(n, 1200 // max(1, len(sc.parts))))
        loc = self.editor.current()
        if loc:
            c = loc[1]
        else:
            ms = self.editor.selected_measures() or []
            c = ms[0][1] if ms else getattr(self, "_rb_anchor", 0)
        self._rb_anchor = c
        cur = getattr(self, "_window", None)
        if isinstance(cur, range) and len(cur) == size and cur.start <= c < cur.stop \
                and (c >= cur.start + 1 or cur.start == 0) and (c <= cur.stop - 2 or cur.stop >= n):
            return cur
        start = max(0, min(n - size, c - size // 3))
        return range(start, start + size)

    # ------------------------------------------------ overview of a part
    OVERVIEW_ZOOM = 36      # (60 %)

    def overview(self) -> bool:
        """A single part is shown (list of the Corrections bar, W): all its measures, on lines as wide as the
        view, whatever the page of the original."""
        return bool(getattr(self, "_view_ids", None)) and bool(self.project.score.parts)

    def _overview_changed(self, before: bool):
        """The overview has just been opened or closed: it has a zoom of its own, not linked to the original."""
        now = self.overview()
        self._overview_page = self._overview_mi = self._overview_size = None
        if now == before:
            return
        if now:
            self._zoom_outside = self.score_view.zoom
            z = int(self.settings.value("overview_zoom", self.OVERVIEW_ZOOM))
            self.score_view.zoom = max(15, min(ZOOM_MAX, z))
        else:
            self.score_view.zoom = self.__dict__.pop("_zoom_outside", None) or self.score_view.zoom
            self._sync_zoom()
        self.selection_bar.set_zoom(self.score_view.zoom)

    def _zoom_linked(self) -> bool:
        return self.zoom_link and not self.overview()

    def _box_of_measure(self, pi: int, mi: int):
        """Place of a measure on the original; a staff that is not printed there: the measure in another part.
        Parts in sequence: each part has its own pages, a measure added to line it up with the others (rest that is
        not printed) is shown at the nearest printed measure of the same part, never on the page of another one."""
        sc = self.project.score
        if self.project.is_parts():
            ms = sc.parts[pi].measures
            return min(((abs(k - mi), k, m.bbox) for k, m in enumerate(ms) if m.bbox is not None),
                       key=lambda x: x[:2], default=(0, 0, None))[2]
        for p in [sc.parts[pi]] + sc.parts:
            if mi < len(p.measures) and p.measures[mi].bbox is not None:
                return p.measures[mi].bbox
        return None

    def _selected_cell(self):
        """(part, measure) of what is selected, whatever it is (note, measure, marking, clef…)."""
        ed = self.editor
        try:
            loc = ed.locate(ed.selection) if ed.selection else None
        except Exception:  # noqa: BLE001
            loc = None
        if loc:
            return loc[0], loc[1]
        ms = ed.selected_measures()
        if ms:
            return ms[-1]
        at = ed.selected_attribute()
        if at:
            return at[1], at[2]
        sd = ed.selected_direction()
        return (sd[0], sd[1]) if sd else None

    def _overview_follow(self):
        """Another page of the original chosen by the user: the overview goes to its first measure (or to the
        selection). Nothing moves when the page changed because of a click in the overview."""
        import time as _t
        page = self.current_page
        idx = page.index if page is not None else None
        if idx is None or idx == getattr(self, "_overview_page", None):
            return
        self._overview_page = idx
        if _t.time() - getattr(self, "_page_prog_scroll", 0) < 0.4:
            return
        sc = self.project.score
        shown = self._score_parts() or range(len(sc.parts))
        cell = self._selected_cell()
        mi = cell[1] if cell and cell[0] in shown else None
        box = self._box_of_measure(cell[0], mi) if mi is not None else None
        if box is None or box.page != idx:
            on_page = [i for p in sc.parts for i, m in enumerate(p.measures) if m.bbox is not None and m.bbox.page == idx]
            if not on_page:
                return
            mi = min(on_page)
        self._overview_mi = mi
        self.score_view.scroll_to_measure(mi)

    def _keep_overview_place(self):
        """Other width or other zoom: the lines are cut elsewhere, the measures that were in view stay there."""
        size = (self.score_view.width(), self.score_view.zoom)
        old, self._overview_size = getattr(self, "_overview_size", None), size
        if old is not None and old != size and getattr(self, "_overview_mi", None) is not None:
            self.score_view.scroll_to_measure(self._overview_mi)

    def _score_window(self):
        sc = self.project.score
        if not sc.parts or not sc.parts[0].measures:
            return None
        n = max(len(p.measures) for p in sc.parts)
        if self.project.is_parts():
            # parts in sequence: continuous engraving from measure 1 to the end (horizontal scrolling);
            # rebuilt full score: all parts, otherwise the part of the displayed page, without the rests added
            # to equalise the lengths
            shown = self._score_parts()
            ks = list(range(len(sc.parts))) if shown is None else shown
            last = -1
            for k in ks:
                ms = sc.parts[k].measures
                j = len(ms)
                while j and self.project._is_pad(ms[j - 1]):
                    j -= 1
                last = max(last, j - 1)
            one_part = bool(getattr(self, "_view_ids", None)) and shown is not None
            end = n if ((self.rebuilt_conductor() and not one_part) or last < 0) else last + 1
            # (large score: engraved in pieces in the background, see ScoreView)
            return None if end >= n else range(0, end)
        if self.overview():
            return None
        if self.rebuilt_conductor():
            return self._rebuilt_window(sc, n)
        # like PhotoScore: only the music of the displayed page is engraved
        page = self.current_page
        shown = self._page_window(page.index) if page is not None else None
        if shown is not None:
            return shown
        if page is not None and any(m.bbox is not None for p in sc.parts for m in p.measures):
            # page without recognised measures (no staff found, not read yet): nothing engraved, instead
            # of the first measures of the piece
            return range(0, 0)
        if len(sc.parts) * n <= self.LARGE_SCORE:
            return None  # score without pages (imported MusicXML…): everything
        loc = self.editor.current()
        c = loc[1] if loc else 0
        return range(max(0, c - 6), min(n, c + 6))

    def _render_continuous(self) -> bool:
        """Engraving on a single continuous line (parts in sequence), except for the overview of a part."""
        return self.project.is_parts() and not self.overview()

    def _render_score(self):
        self._score_late = False
        sc = self.project.score
        prev = getattr(self, "_window", None)
        self._window = self._score_window()
        self._parts_shown = self._score_parts()
        self.score_view.render(sc, self._window, self._parts_shown, self._render_continuous(),
                               overview=self.overview())
        self._show_bad()
        self.score_view.set_selection(self.editor.selection, False)
        if self.overview():
            self._keep_overview_place()
        if self._window != prev or getattr(self, "_force_scroll_sync", False):
            self._force_scroll_sync = False
            self._sync_score_scroll()
        try:
            self._sync_view_combo()
        except Exception:  # noqa: BLE001
            pass
    def refresh(self, rerender=True):
        if getattr(self, "_in_refresh", False):
            # called during a refresh (the gauge lets events through): will be redone afterwards
            prev = getattr(self, "_refresh_again", None)
            self._refresh_again = bool(prev) or rerender
            return
        self._in_refresh = True
        self._refresh_again = None
        try:
            self._refresh(rerender)
        finally:
            self._in_refresh = False
        from . import time_recheck
        time_recheck.note_base(self)   # time signatures in force: reference of the next edit
        again = self._refresh_again
        self._refresh_again = None
        if again is not None:
            QTimer.singleShot(0, lambda: self.refresh(rerender=bool(again)))

    def _compute_checks(self, sc, g_=None, edited: bool = False):
        """edited: only the measures changed by the last edits are checked again, when the editor knows them."""
        columns = self.editor.take_touched()
        self.issues, self._all_suspects = self._live_checks.run(sc, columns if edited else None)
        self._gauge(g_, 80, "Gravure de la partition…")
        self._sort_checks(sc)

    def _sort_checks(self, sc):
        """Errors found, those declared correct set apart; list of the errors."""
        from ..page_state import is_ok
        from ..score_checks import split_accepted
        parts = sc.parts
        self.suspects, self.ok_issues = [], []   # ok: declared correct (✓), no longer counted nor marked
        for i in self._all_suspects:
            if getattr(i, "conflicts", None):   # (accepted one by one, in all their parts at once)
                left, done = split_accepted(sc, i)
            else:
                ok = is_ok(sc, parts[i.part_index].measures[i.measure_index], self._issue_kind(i))
                left, done = (None, i) if ok else (i, None)
            if left is not None:
                self.suspects.append(left)
            if done is not None:
                self.ok_issues.append(done)
        self.all_issues = list(self.issues) + list(self.suspects)
        self._fill_issue_list(sc)
        QTimer.singleShot(0, self._refresh_checks)

    def _deferred_checks(self):
        """After an edit: the checks (rhythm, accidentals) once the score is displayed, so that the
        change appears without waiting for them."""
        self._checks_pending = False
        try:
            self._compute_checks(self.project.score, edited=True)
            self._show_bad()
        except Exception:  # noqa: BLE001
            traceback.print_exc()

    def _refresh(self, rerender=True):
        sc = self.project.score
        g_ = getattr(self, "_refresh_gauge", None)
        # edit (note, pitch…): the score is engraved first, the checks follow just after
        fast = bool(getattr(self, "_fast_refresh", False)) and rerender
        # same score drawn again (zoom, window): nothing to check
        same = bool(getattr(self, "_same_content", False)) and not getattr(self, "_checks_pending", False) \
            and self._live_checks.current(sc)
        if not fast and not same:
            self._compute_checks(sc, g_)
        if rerender and self.mode in ("source", "structure"):
            self._score_late = True   # (hidden: engraved on arriving in Corrections mode)
        elif rerender:
            prev = getattr(self, "_window", None)
            self._window = self._score_window()
            self._parts_shown = self._score_parts()
            self.score_view.render(sc, self._window, self._parts_shown, self._render_continuous(), quick=fast,
                                   overview=self.overview())
            if self.overview():
                self._keep_overview_place()
            if self._window != prev or getattr(self, "_force_scroll_sync", False):
                self._force_scroll_sync = False
                self._sync_score_scroll()  # other page: realign; modification: the view does not move
        if fast:
            if not getattr(self, "_checks_pending", False):
                self._checks_pending = True
                QTimer.singleShot(60, self._deferred_checks)
        else:
            self._show_bad()
        try:
            self._sync_view_combo()
        except Exception:  # noqa: BLE001
            pass
        voices = {}
        for _, _, _, e in sc.all_events():
            if e.voice > 1:
                for eid in e.element_ids():
                    voices[eid] = min(e.voice, 4)
        self.score_view.set_voices(voices)
        if self.editor.selection and not self.editor.selection_valid():
            self.editor.select(None)
        self._show_selection(False)
        if self.current_page is None and self.project.pages:
            self.current_page = self.project.pages[0]
        self.show_page(self.current_page, keep_view=True)
        self._update_inspector()
        self.undo_act.setEnabled(self.editor.can_undo())
        self._update_undo_state()
        self.redo_act.setEnabled(self.editor.can_redo())
        n_meas = len(sc.parts[0].measures) if sc.parts else 0
        win = getattr(self, "_window", None)
        extrait = (f" — affichage des mesures {win.start + 1} à {win.stop} (page de l'original)"
                   if win is not None and len(win) else "")
        self.selection_bar.set_summary(f"{len(sc.parts)} portée(s), {n_meas} mesure(s){extrait}")
        self.selection_bar.set_zoom(self.score_view.zoom)

    def _issue_page(self, pi: int, mi: int) -> int:
        """Page of a measure: that of its staff, otherwise that of another one (-1: none)."""
        parts = self.project.score.parts
        bb = next((q.measures[mi].bbox for q in [parts[pi]] + list(parts)
                   if mi < len(q.measures) and q.measures[mi].bbox is not None), None)
        return bb.page if bb is not None else -1

    def _mark_issue(self, scroll: bool = True):
        """Row of the selected measure lit in the list of the errors, if it is there."""
        loc = self.editor.current()
        r = self.timing_list.row_of(loc[0], loc[1]) if loc else -1
        if r < 0:
            self.timing_list.setCurrentItem(None)
            return
        self.timing_list.setCurrentRow(r)
        if scroll:
            self.timing_list.scrollToItem(self.timing_list.item(r), QAbstractItemView.PositionAtCenter)

    def _fill_issue_list(self, sc):
        """Errors tab: filter and list, page by page, in the order of the arrows and of F8. A measure corrected
        or declared correct leaves the list, which does not move otherwise."""
        multi = len(sc.parts) > 1
        # wrong measures, all types combined (gauge, corrected)
        rank = {"": 0, "alt": 1, "oth": 2}
        all_cells: dict = {}
        kinds_of: dict = {}
        for i in (self.all_issues or []):
            key = (i.part_index, i.measure_index)
            c_ = self._issue_cat(i)
            if key not in all_cells or rank[c_] < rank[all_cells[key]]:
                all_cells[key] = c_
            kinds_of.setdefault(self._issue_kind(i), set()).add(key)
        from ..stats import counted
        n_counted = counted(sc, all_cells)
        total = sum(n_counted) if multi else (n_counted[0] if n_counted else 0)   # (silent measures left out)
        self._issue_numbers = (total, len(all_cells))
        # displayed list (filter)
        place = self.timing_list.verticalScrollBar().value()
        self.timing_list.clear()
        from collections import Counter

        from .issues_panel import short_text
        by_measure: dict = {}
        for iss in self._shown_issues():
            by_measure.setdefault((iss.part_index, iss.measure_index), []).append(iss)
        page = {k: self._issue_page(*k) for k in by_measure}
        order = sorted(by_measure, key=lambda k: (page[k], k[1], k[0]))
        on_page = Counter(page.values())
        shown_page = -1
        for pi, mi in order:
            if page[(pi, mi)] != shown_page:
                shown_page = page[(pi, mi)]
                head = QListWidgetItem(_tr(f"Page {shown_page + 1}"))
                head.setFlags(Qt.NoItemFlags)
                head.setData(Qt.UserRole + 1, {"page": shown_page + 1, "count": on_page[shown_page]})
                self.timing_list.addItem(head)
            part = sc.parts[pi]
            m = part.measures[mi]
            lbl_ = (getattr(part, "display_label", "") or "").strip()
            name = lbl_ or _tr((part.abbreviation or part.name) if multi else (part.name or "Mesure"))
            lst = by_measure[(pi, mi)]
            cats = {self._issue_cat(i) for i in lst}
            cat = "" if "" in cats else ("alt" if "alt" in cats else "oth")
            first = next(i for i in lst if self._issue_cat(i) == cat)
            data = {"m": m.number, "part": name, "desc": short_text(first), "color": self.ISSUE_COLORS[cat].name()}
            it = QListWidgetItem(f"{name} · m. {m.number} · {data['desc']}")
            it.setToolTip("\n".join(_tr_issue(i.describe(sc)) for i in lst))
            it.setData(Qt.UserRole, (pi, mi, lst[0].voice))
            it.setData(Qt.UserRole + 1, data)
            self.timing_list.addItem(it)
        self.timing_list.doItemsLayout()
        self._mark_issue(scroll=False)
        self.timing_list.verticalScrollBar().setValue(place)
        # "Show" drop-down list: each type with its number of measures, coloured chip
        from .issues_panel import _dot_icon
        off = self._kinds_off()
        seen = {kk: ks for kk, ks in kinds_of.items() if kk not in off}
        counts = {"": len({k for ks in seen.values() for k in ks}),
                  "*": len({k for kk, ks in seen.items() if kk != "rhythm" for k in ks})}
        counts.update({k: len(v) for k, v in kinds_of.items()})
        from ..score_checks import KIND_LABELS
        labels = {"": "Toutes les erreurs", "*": "À vérifier (tous)", **KIND_LABELS}
        cb = self.timing_filter
        cb.blockSignals(True)
        for k_ in range(cb.count()):
            key = cb.itemData(k_)
            cb.view().setRowHidden(k_, key in off)      # (hidden by the Display button)
            cb.setItemText(k_, f"{_tr(labels.get(key, key))} ({counts.get(key, 0)})")
            cat = None if key in ("", "*") else ("" if key == "rhythm" else
                                                  ("alt" if str(key) in ("accidentals", "repeated_accidental") else "oth"))
            if cat is not None:
                cb.setItemIcon(k_, _dot_icon(self.ISSUE_COLORS[cat]))
        # (whole names in the list, even in a narrow panel; room for the dot and the scroll bar)
        cb.view().setMinimumWidth(60 + max(cb.fontMetrics().horizontalAdvance(cb.itemText(k_)) for k_ in range(cb.count())))
        cb.blockSignals(False)
        self.timing_dock.setWindowTitle("Erreurs")
        self._update_page_stats()   # (state of the pages, card)

    def _timing_filter_changed(self, *_):
        self.settings.setValue("timing_filter", self.timing_filter.currentData())
        self.refresh(rerender=False)

    def _issue_kind(self, i) -> str:
        return getattr(i, "kind", "") or "rhythm"

    # error colours: rhythm in red, accidentals in blue, the rest in purple (orange is reserved for the
    # selection)
    ISSUE_COLORS = {"": QColor(211, 47, 47), "alt": QColor(30, 100, 220), "oth": QColor(142, 36, 170)}

    def _issue_cat(self, i) -> str:
        k = self._issue_kind(i)
        if k == "rhythm":
            return ""
        return "alt" if k in ("accidentals", "repeated_accidental") else "oth"

    def _bad_cells(self) -> list:
        """(measure, staff, category) of the displayed errors (filter), the most serious per measure:
        rhythm, then accidentals, then the rest."""
        from ..timing import value_symbols
        rank = {"": 0, "alt": 1, "oth": 2}
        best: dict = {}
        labels: dict = {}
        ids: dict = {}
        shown = self._shown_issues()
        for i in shown:
            key = (i.measure_index, i.part_index)
            c = self._issue_cat(i)
            if key not in best or rank[c] < rank[best[key]]:
                best[key] = c
            if c == "" and not getattr(i, "kind", "") and getattr(i, "expected", None):
                # rhythm: duration in excess (+) or missing (−) in each voice
                d = i.found - i.expected
                if d:
                    labels.setdefault(key, []).append([min(i.voice, 4), ("+" if d > 0 else "−") + value_symbols(d)])
            if c == "alt":
                ids.setdefault(key, []).extend(getattr(i, "ids", None) or [])
        if not self.error_marks_on():
            labels, ids = {}, {}   # (Display panel, Preferences: indications on the score off)
        out = []
        # (conflicts of accidentals: each one has its own button, on its line)
        can = {(i.measure_index, i.part_index) for i in shown if self._can_be_ok(i)
               and not (self.error_marks_on() and getattr(i, "conflicts", None))}
        for (mi, pi), c in sorted(best.items()):
            lb = sorted(labels.get((mi, pi), [])) if c == "" else []
            out.append((mi, pi, c, lb, ids.get((mi, pi), []), (mi, pi) in can))
        return out

    def _accidental_links(self) -> list:
        """Conflicts of accidentals displayed: {key, ids of the notes to join by a line}."""
        if not self.error_marks_on():
            return []
        found = {c.key: c for i in self._shown_issues() for c in getattr(i, "conflicts", None) or []}
        return [{"key": k, "ids": [nid for _, nid in c.notes]} for k, c in found.items()]

    def _show_bad(self):
        self.score_view.set_bad(self._bad_cells(), self._accidental_links())

    # ------------------------------------------------ "Measure correct"
    def _can_be_ok(self, i) -> bool:
        from ..page_state import TIMED_KINDS
        return self._issue_kind(i) not in TIMED_KINDS

    def measure_errors(self, pi: int, mi: int, ok: bool = False) -> list:
        """Errors of the measure that can be declared correct; ok: those that were."""
        src = getattr(self, "ok_issues" if ok else "all_issues", None) or []
        return [i for i in src if (i.part_index, i.measure_index) == (pi, mi) and
                (ok or (self._can_be_ok(i) and self._issue_kind(i) not in self._kinds_off()))]

    def declare_measure(self, pi: int, mi: int, ok: bool = True):
        """"Measure correct": the errors reported on it (never those about its length) are not errors, until
        the measure is changed or read again. ok False: checked again."""
        from ..page_state import declare_ok
        from ..score_checks import accept_conflicts, check_conflicts_again
        sc = self.project.score
        found = self.measure_errors(pi, mi, not ok)
        if not found or not (0 <= pi < len(sc.parts) and 0 <= mi < len(sc.parts[pi].measures)):
            return
        m = sc.parts[pi].measures[mi]
        self.editor._snapshot("Mesure correcte" if ok else "Mesure à contrôler à nouveau", cells=[(pi, mi)])
        conflicts = [c for i in found for c in getattr(i, "conflicts", None) or []]
        if ok:
            declare_ok(sc, m, [self._issue_kind(i) for i in found if not getattr(i, "conflicts", None)])
            accept_conflicts(sc, conflicts)
        else:
            sc.measures_ok.pop(m.id, None)
            check_conflicts_again(sc, conflicts)
        self._after_declared("Mesure déclarée correcte : elle sera contrôlée à nouveau si vous la modifiez." if ok
                             else "La mesure est à nouveau contrôlée.")

    def accept_accidentals(self, key: str):
        """✓ on the line of a conflict of accidentals: its notes are right, in all the parts concerned."""
        from ..score_checks import accept_conflicts
        c = next((c for i in self.all_issues for c in getattr(i, "conflicts", None) or [] if c.key == key), None)
        if c is None:
            return
        self.editor._snapshot("Altérations acceptées", cells=sorted({(pi, c.measure_index) for pi, _ in c.notes}))
        accept_conflicts(self.project.score, [c])
        self._after_declared("Altérations acceptées : elles seront contrôlées à nouveau si vous modifiez ces notes.")

    def _after_declared(self, message: str):
        sc = self.project.score
        self.project.modified = True
        self._compute_checks(sc, edited=True)
        self._show_bad()
        if self.current_page is not None:
            self.show_page(self.current_page, keep_view=True)
        self._update_title()
        self._update_undo_state()
        self.statusBar().showMessage(message, 5000)

    def _fill_ok_menu(self, menu, pi: int, mi: int) -> bool:
        """"Measure correct" at the top of a context menu, when an error is reported there."""
        done = False
        if self.measure_errors(pi, mi):
            self._act(menu, "Mesure correcte ✓", lambda: self.declare_measure(pi, mi))
            done = True
        if self.measure_errors(pi, mi, ok=True):
            self._act(menu, "Contrôler à nouveau cette mesure", lambda: self.declare_measure(pi, mi, False))
            done = True
        return done

    def _issue_list_menu(self, pos):
        it = self.timing_list.itemAt(pos)
        if it is None or it.data(Qt.UserRole) is None:
            return
        pi, mi, voice = it.data(Qt.UserRole)
        menu = QMenu(self.timing_list)
        self._act(menu, "Afficher la mesure", lambda: self._timing_activated(it))
        self._fill_ok_menu(menu, pi, mi)
        menu.exec(self.timing_list.viewport().mapToGlobal(pos))

    def _kinds_off(self) -> set:
        """Types of errors that are not shown (Display button of Corrections mode, Preferences)."""
        c = getattr(self, "_kinds_off_cache", None)
        if c is None:
            import json as _json
            try:
                c = set(_json.loads(str(self.settings.value("issue_kinds_off", "[]") or "[]")))
            except Exception:  # noqa: BLE001
                c = set()
            self._kinds_off_cache = c
        return c

    def set_kinds_off(self, off) -> None:
        """Types of errors to hide everywhere: score, list, F8, state of the pages. Kept between sessions."""
        import json as _json
        if set(off) == self._kinds_off():
            return
        self.settings.setValue("issue_kinds_off", _json.dumps(sorted(off), ensure_ascii=False))
        self._kinds_off_cache = None
        if self.timing_filter.currentData() in self._kinds_off():
            self.timing_filter.blockSignals(True)
            self.timing_filter.setCurrentIndex(0)
            self.timing_filter.blockSignals(False)
        self.refresh(rerender=False)
        self.page_states_later()

    def error_marks_on(self) -> bool:
        """Durations in excess or missing and wrong accidentals marked on the score."""
        return str(self.settings.value("error_marks", "true")).lower() in ("true", "1")

    def set_error_marks(self, on: bool) -> None:
        if bool(on) != self.error_marks_on():
            self.settings.setValue("error_marks", "true" if on else "false")
            self._show_bad()

    def _shown_issues(self) -> list:
        """Errors displayed: types chosen, temporary filter of the list."""
        f = self.timing_filter.currentData() if getattr(self, "timing_filter", None) is not None else ""
        off = self._kinds_off()
        out = []
        for i in getattr(self, "all_issues", None) or []:
            k = self._issue_kind(i)
            if k not in off and (not f or (k != "rhythm" if f == "*" else k == f)):
                out.append(i)
        return out

    def _update_inspector(self):
        ed = self.editor
        tup = ed.selected_tuplet()
        if tup:
            a, n = tup[0][2].tuplet or (0, 0)
            self.selection_bar.set_info(f"<b>N-olet {a}:{n}</b> ({len(tup)} notes) — Suppr : le supprimer ; "
                                 "Entrée ou clic droit : le modifier")
            return
        at = ed.selected_attribute()
        if at:
            kind, pi, mi = at
            part = self.project.score.parts[pi]
            clef, key, time = self.project.score.attributes_at(part, mi)
            txt = {"clef": f"Clé : {clef.label()}", "key": f"Armure : {key:+d}",
                   "time": f"Chiffrage : {time_text(time)}"}[kind]
            self.selection_bar.set_info(f"<b>{txt}</b> (mesure {part.measures[mi].number}) — double-clic ou Entrée : "
                                 "modifier" + (" ; Suppr : supprimer ce changement" if mi > 0 else ""))
            return
        ids = ed.selected_ids()
        if len(ids) > 1:
            self.selection_bar.set_info(f"<b>{len(ids)} éléments sélectionnés</b> — durée, altération, articulation, "
                                 "voix, suppression s'appliquent à tous ; N-olet : regroupe la sélection")
            return
        bl = self.editor.selected_barline()
        if bl is not None:
            m = self.project.score.parts[bl[0]].measures[bl[1]]
            self.selection_bar.set_info(f"<b>Barre de mesure</b> — fin de la mesure {m.number}<br>"
                                 "Suppr : la supprimer (toutes les portées)<br>"
                                 "Alt+clic sur une note : ajouter une barre après cette note")
            return
        mk = self.editor.selected_mark()
        if mk and mk[0] == "tone":
            from .. import tones as T
            part = self.project.score.parts[mk[1]]
            self.selection_bar.set_info(f"<b>{T.change_text(T.tone_at(part, mk[2]))}</b> (mesure "
                                 f"{part.measures[mk[2]].number}) — double-clic ou Entrée : modifier ; "
                                 "Suppr : supprimer ce changement")
            return
        loc = self.editor.current()
        if not loc:
            self.selection_bar.set_info("")
            return
        pi, mi, e, n = loc
        part = self.project.score.parts[pi]
        m = part.measures[mi]
        clef, key, time = self.project.score.attributes_at(part, mi)
        from ..shared_staves import spans_on
        names = next((" / ".join(self.project.score.parts[k].full_name() for k in s.members)
                      for s in spans_on(self.project.score, mi, mi) if s.host == pi), part.full_name())
        lines = [f"<b>{names}</b> — mesure {m.number}",
                 f"Clé : {clef.label()} — armure : {key:+d} — {time_text(time)}"]
        if e is not None:
            lines.append(f"Voix {e.voice} — {e.label()}")
            if n is not None and self.editor.selection == n.id:
                acc_fr = {"sharp": "dièse", "flat": "bémol", "natural": "bécarre", "double-sharp": "double dièse",
                          "flat-flat": "double bémol"}
                lines.append(f"Note sélectionnée : <b>{n.pitch.label()}</b>"
                             + (f" (altération écrite : {acc_fr.get(n.accidental, n.accidental)})"
                                if n.accidental else ""))
            dirs = [dr.label() for _, dr in self.editor.attached_directions(e)]
            if e.fermata:
                dirs.append("Point d'orgue")
            if e.trill:
                dirs.append("Trille")
            if e.short_trill:
                dirs.append("Trille courte")
            if e.tremolo:
                dirs.append(f"Trémolo {e.tremolo} barre{'s' if e.tremolo > 1 else ''}")
            if dirs:
                lines.append("Indications : " + ", ".join(dirs))
        else:
            sd = self.editor.selected_direction()
            n_sd = len(self.editor.selected_directions())
            if n_sd > 1:
                lines.append(f"<b>{n_sd} indications sélectionnées</b> (Suppr : les retirer)")
            elif sd is not None:
                lines.append(f"Indication : <b>{sd[2].label()}</b> (Suppr : la retirer)")
            else:
                lines.append("Mesure sélectionnée (cliquez sur une note pour la corriger)")
        if part.number or part.transpose_chromatic:
            from .layout_dialogs import describe_transposition
            from .. import dictionaries as dic
            lines.insert(1, f"Partie {part.number or '—'} — {dic.display_key(part.instrument_key)} ({describe_transposition(part.transpose_chromatic)})")
        self.selection_bar.set_info("<br>".join(lines))

    # ============================================================ selection
    def select(self, element_id, scroll_score=True, from_page=False):
        if element_id and element_id.startswith("bar:"):
            self.select_barline(element_id, from_page)
            return
        self.editor.select(element_id or None)
        self._show_selection(scroll_score, from_page)
        if self.pending and element_id:
            self._apply_pending()

    def _show_selection(self, scroll_score=True, from_page=False):
        """Updates the display of the selection (single, multiple, tuplet, clef / key signature /
        time signature, marking) in both views."""
        ed = self.editor
        sel = ed.selection
        if self.project.is_parts():
            try:
                loc_a = ed.locate(sel) if sel else None
            except Exception:  # noqa: BLE001
                loc_a = None
            w_ = getattr(self, "_window", None)
            if loc_a and isinstance(w_, range) and loc_a[1] not in w_:
                self._rb_anchor = loc_a[1]   # selection outside the engraved excerpt: the excerpt follows it
        if self.project.is_parts() and (self._score_window() != getattr(self, "_window", None)
                                        or self._score_parts() != getattr(self, "_parts_shown", None)):
            self._render_score()   # parts in sequence: selection in another part (or outside the excerpt)
        # element on another page: the page first (large score: only the displayed page is engraved; the
        # selection sent before targeted an absent measure)
        try:
            loc0 = ed.locate(sel) if sel else None
        except Exception:  # noqa: BLE001
            loc0 = None
        if loc0 and not from_page:
            pi0, mi0, e0, n0 = loc0
            bb0 = (n0.bbox if n0 is not None and n0.bbox else None) or (e0.bbox if e0 else None) or \
                self.project.score.parts[pi0].measures[mi0].bbox
            if bb0 is not None and 0 <= bb0.page < len(self.project.pages):
                pg0 = self.project.pages[bb0.page]
                if self.current_page is not pg0:
                    # the original changes page (top of the page): the recognised score, where the user just
                    # clicked, must not realign to the top of the page
                    import time as _t
                    self._page_prog_scroll = _t.time()
                    self.show_page(pg0)
        msel = ed.selected_measures()
        self.score_view.set_measure_selection([[mi, pi] for pi, mi in msel] or None)
        self.score_view.set_bar_selection(None)
        tup = ed.selected_tuplet()
        attr = ed.selected_attribute()
        sd = ed.selected_direction()
        ids = ed.selected_ids()
        info = {"ids": ids, "scroll": scroll_score}
        ecl = ed.selected_event_clef()
        if ecl is not None:
            info = {"eclef": ecl[2].element_ids()[0], "ids": []}
        elif tup:
            info = {"tuplet": {"tid": self._tuplet_tid, "ids": [e.element_ids()[0] for _, _, e in tup]}}
        elif attr:
            ad = self._attr_display
            # (absolute measure: set_selection_info converts it to the displayed window)
            info = {"attr": dict(ad, mi=ad["absmi"])} if ad and "absmi" in ad else {}
        elif len(ed.selected_directions()) > 1:
            ws_ = self.score_view.window_start
            dirs_ = []
            for pi_, mi_, d_ in ed.selected_directions():
                disp_ = self._direction_display(pi_, mi_, d_)
                if disp_:
                    dirs_.append(dict(disp_, mi=disp_["mi"] - ws_))
            info = {"dirs": dirs_}
        elif sd is not None:
            disp = self._dir_display or self._direction_display(sd[0], sd[1], sd[2])
            info = {"dir": dict(disp, anchor=self._direction_anchor(sd[0], sd[1], sd[2]))} if disp else {}
        elif (sel or "").startswith("mark:tone:") and ed.selected_mark():
            info = {"dir": {"mi": ed.selected_mark()[2], "si": ed.selected_mark()[1], "cls": "dir", "k": 0}}
        elif (sel or "").startswith("mark:") and ed.selected_marks():
            info = {"marks": [{"kind": k, "mi": mi} if k == "volta" else {"kind": k, "ids": e.element_ids()}
                              for k, _, mi, e in ed.selected_marks() if e is not None or k == "volta"], "ids": []}
        elif ed.selected_spanner() is not None:
            kind, a, b = sel.split(":", 2)
            info = {"spanner": {"kind": kind, "start": a, "end": b}}
        elif ed.selected_part() is not None:
            info = {"part": ed.selected_part()}
        self.score_view.set_selection_info(info)
        page_ids = [e.element_ids()[0] for _, _, e in tup] if tup else \
            ([sel] if sd is not None or (sel or "").startswith("mark:tone:") else ids)
        primary = page_ids[-1] if page_ids else None
        loc = ed.locate(primary) if primary else None
        if loc:
            pi, mi, e, n = loc
            bb = (n.bbox if n is not None and n.bbox else None) or (e.bbox if e else None) or \
                (sd[2].bbox if sd is not None else None) or self.project.score.parts[pi].measures[mi].bbox
            if bb is not None and 0 <= bb.page < len(self.project.pages):
                page = self.project.pages[bb.page]
                import time as _t
                if not from_page:
                    # the original may scroll to show the element: the recognised score, where the user just
                    # clicked, must not move in return
                    self._page_prog_scroll = _t.time()
                if self.current_page is not page:
                    self.show_page(page)
                if not from_page:
                    self._page_prog_scroll = _t.time()
                crashlog.breadcrumb("sélection : original")
                # the original (top area) always shows the selected object, even when clicking in the
                # recognised score (ensureVisible: only scrolls if it is hidden)
                if not any(i in self.page_view.items_by_id for i in page_ids if i):
                    # element without a position on the page (read by HOMR): its measure
                    mb = self.project.score.parts[pi].measures[mi].bbox
                    self.page_view.select_box(mb if mb is not None and mb.page == bb.page else bb,
                                              center=not from_page)
                elif tup:
                    self.page_view.select_group(page_ids, center=not from_page)
                else:
                    self.page_view.select_many(page_ids, center=not from_page)
                crashlog.breadcrumb("sélection : original fait")
            else:
                self._show_cell_on_page(from_page)
        else:
            self._show_cell_on_page(from_page)
        if self.insert_mode:
            self._update_caret()
        self._update_inspector()
        self._update_palette()

    def _show_cell_on_page(self, from_page=False, cell=None):
        """Selection without a place of its own on the original (marking, clef, staff not printed there…): in the
        overview of a part and in the rebuilt full score, its measure is framed, on its page; elsewhere, nothing."""
        shown = (self.overview() or self.rebuilt_conductor()) and not from_page
        cell = (cell or self._selected_cell()) if shown else None
        box = self._box_of_measure(*cell) if cell else None
        if box is None or not 0 <= box.page < len(self.project.pages):
            self.page_view.select(None)
            return
        import time as _t
        self._page_prog_scroll = _t.time()
        page = self.project.pages[box.page]
        if self.current_page is not page:
            self.show_page(page)
        self.page_view.select_box(box)

    def _update_palette(self):
        """Lights up the palette buttons corresponding to the selection."""
        ed = self.editor
        active = set()
        try:
            loc = ed.current() if ed.selection and ed.selection_valid() else None
        except Exception:  # noqa: BLE001
            loc = None
        e = loc[2] if loc else None
        if e is not None:
            active.add(f"voice{e.voice}")
            if not e.grace:
                active.add(e.duration_type)
            if e.dots == 1:
                active.add("dot")
            elif e.dots == 2:
                active.add("dot")  # double dot: same button (double-click)
            if e.is_rest:
                active.add("rest")
            else:
                notes = [loc[3]] if loc[3] is not None else e.notes
                accs = {n.accidental for n in notes}
                if len(accs) == 1 and next(iter(accs)) in ("sharp", "flat", "natural", "double-sharp", "flat-flat"):
                    active.add({"double-sharp": "sharp", "flat-flat": "flat"}.get(next(iter(accs)), next(iter(accs))))
                if any(n.tie_start for n in e.notes):
                    active.add("tie")
                if e.slur_start:
                    active.add("slur")
                if e.grace:
                    active.add("grace" if e.grace_slash else "appo")
                if e.notehead:
                    active.add("notehead")
                if e.gliss_start:
                    active.add("gliss")
                if e.lyrics:
                    active.add("lyrics")
                for a in ARTICULATIONS:
                    if getattr(e, a, False):
                        active.add(a)
            if e.tuplet:
                active.add("tuplet")
        elif self.insert_mode:
            active.add(f"voice{getattr(self, 'input_voice', 1)}")
        self.note_bar.show_state(active, self.insert_mode)
        self.object_bar.show_state(active)

    def select_barline(self, bar_id, from_page=False):
        """Selection of a barline (end of measure): Delete deletes it, Alt+click adds one at the
        clicked place, in all staves."""
        self.editor.select(bar_id)
        bl = self.editor.selected_barline()
        self.score_view.set_selection(None, False)
        self.score_view.set_measure_selection(None)
        if bl is None:
            self.score_view.set_bar_selection(None)
            self.page_view.select(None)
            self._update_inspector()
            return
        pi, mi = bl
        self.score_view.set_bar_selection(mi)
        bb = self.project.score.parts[pi].measures[mi].bbox
        if bb is not None and 0 <= bb.page < len(self.project.pages):
            page = self.project.pages[bb.page]
            if self.current_page is not page:
                import time as _t
                self._page_prog_scroll = _t.time()
                self.show_page(page)
            self.page_view.select(bar_id, center=not from_page)
        else:
            self._show_cell_on_page(from_page, (pi, mi))
        self._update_inspector()

    def remove_selected_barline(self):
        bl = self.editor.selected_barline()
        if bl is None:
            return
        if self.editor.remove_barline(*bl):
            self.statusBar().showMessage("Barre de mesure supprimée (toutes les portées).", 3000)
            self._after_bar_edit()
        else:
            self.statusBar().showMessage("Impossible de supprimer la dernière barre.", 3000)

    def insert_barline_at(self, pi, mi, after_id):
        if not after_id:
            self.statusBar().showMessage("Alt+clic à droite d'une note pour y placer la barre.", 4000)
            return
        if self.editor.insert_barline(pi, mi, after_id):
            self.statusBar().showMessage("Barre de mesure ajoutée (toutes les portées). Alt+clic pour en "
                                         "ajouter d'autres.", 4000)
            self._after_bar_edit()

    def _after_bar_edit(self):
        self.project.modified = True
        self._update_title()
        self.refresh()
        self.select(self.editor.selection, scroll_score=False)

    def _mark_menu(self):
        ed = self.editor
        mk = ed.selected_mark()
        if not mk:
            return
        kind = mk[0]
        menu = QMenu(self)
        if kind in ("trill", "mordent"):
            menu.addSection("Trille")
            a = self._act(menu, "Trille (tr)", lambda: self._edit_op(ed.switch_mark, "trill"), checkable=True)
            a.setChecked(kind == "trill")
            a = self._act(menu, "Trille courte (pralltriller)", lambda: self._edit_op(ed.switch_mark, "mordent"),
                          checkable=True)
            a.setChecked(kind == "mordent")
        elif kind in ("breath", "caesura"):
            menu.addSection("Respiration")
            a = self._act(menu, "Respiration (,)", lambda: self._edit_op(ed.switch_mark, "breath"), checkable=True)
            a.setChecked(kind == "breath")
            a = self._act(menu, "Césure (//)", lambda: self._edit_op(ed.switch_mark, "caesura"), checkable=True)
            a.setChecked(kind == "caesura")
        elif kind == "volta":
            menu.addSection("Volta")
            pi, mi = mk[1], mk[2]
            m = self.project.score.parts[pi].measures[mi]

            def renum(n):
                ed.selection = m.events[0].element_ids()[0] if m.events else m.id
                self._edit_op(ed.set_ending, n)
            for n in ("1", "2", "3", "1, 2"):
                a = self._act(menu, f"{n}.", lambda _=False, n=n: renum(n), checkable=True)
                a.setChecked(m.ending == n)
            self._act(menu, "Autre numéro…", lambda: self._volta_other(renum, m.ending))
        elif kind == "tone":
            menu.addSection("Changement de ton d'instrument")
            self._act(menu, "Modifier…\tEntrée", self.change_tone)
        menu.addSeparator()
        self._act(menu, "Supprimer\tSuppr", self.delete_selection)
        self._popup(menu)

    def _volta_other(self, renum, cur):
        txt, ok = QInputDialog.getText(self, "Volta", "Numéro(s) de la volta (ex. « 1, 2, 3 ») :", text=cur or "")
        if ok and txt.strip():
            renum(txt.strip())

    def _bar_context_menu(self):
        bl = self.editor.selected_barline()
        if bl is None:
            return
        pi, mi = bl
        menu = QMenu(self)
        menu.addSection(f"Barre de fin de la mesure {self.project.score.parts[pi].measures[mi].number}")
        self._act(menu, "Supprimer la barre (toutes les portées)\tSuppr", self.remove_selected_barline)
        self._act(menu, "Repère après la barre (lettre, chiffre, numéro de mesure)…", self.edit_rehearsal)
        from .. import movements
        if movements.at(self.project.score, mi + 1) is not None:
            self._act(menu, "Titre du mouvement qui suit…", self.insert_movement)
            self._act(menu, "Supprimer le changement de mouvement", self.remove_movement)
        elif mi + 1 < len(self.project.score.parts[pi].measures):
            self._act(menu, "Changement de mouvement après la barre…", self.insert_movement)
        menu.addSeparator()
        menu.addAction("Alt+clic sur une note : ajouter une barre après elle").setEnabled(False)
        self._popup(menu)

    def _on_score_command(self, cmd, arg):
        if cmd == "rendered":
            if getattr(self, "_pending_gauge", None) is not None:
                QTimer.singleShot(50, self._close_gauge)
            return
        if cmd == "scrolled":
            self._follow_score_scroll(arg)
            return
        if cmd == "wheelzoom":
            self.zoom_score(1.15 if arg == "1" else 1 / 1.15)
            return
        if cmd not in ("hover", "ghost"):
            crashlog.breadcrumb(f"partition : {cmd} {arg[:100]}")
        if cmd in ("barline", "barcontext"):
            mi = int(arg) + self.score_view.window_start
            sc = self.project.score
            # displayed part (a single part: its own, not the first of the score)
            shown_ = getattr(self, "_parts_shown", None)
            order_ = list(shown_) if shown_ is not None else list(range(len(sc.parts)))
            pi = next((k for k in order_ if 0 <= k < len(sc.parts) and mi < len(sc.parts[k].measures)), None)
            if pi is not None:
                self.select("bar:" + sc.parts[pi].measures[mi].id, scroll_score=False)
                if cmd == "barcontext":
                    self._bar_context_menu()
            return
        if cmd == "select":
            self._dir_display = self._attr_display = None
            self.select(arg or None, scroll_score=False)
            self._clicked_for_sound(arg)
        elif cmd == "ctrlselect":
            if self.editor.selected_measures():
                loc = self.editor.locate(arg)
                if loc:
                    self.editor.toggle_measure(loc[0], loc[1])
                    self._show_selection(False)
                    return
            self.editor.toggle_in_selection(arg)
            self._show_selection(False)
        elif cmd == "shiftselect":
            self.editor.extend_to(arg)
            self._show_selection(False)
        elif cmd in ("tuplet", "tupcontext", "tupedit"):
            info = json.loads(arg) or {}
            if self.editor.select_tuplet(info.get("ids", [])):
                self._tuplet_tid = info.get("tid")
                self._show_selection(False)
                if cmd != "tuplet":
                    self._tuplet_menu()
        elif cmd in ("marksel", "markcontext"):
            info = json.loads(arg) or {}
            kind = info.get("kind", "")
            eid = info.get("id", "")
            if kind == "volta":
                mi = int(info["mi"]) + self.score_view.window_start
                eid = self.editor.volta_at(mi)
            if self.editor.select_mark(kind, eid):
                self._show_selection(False)
                names = {"trill": "Trille", "mordent": "Trille courte", "breath": "Respiration",
                         "caesura": "Césure", "volta": "Volta"}
                if kind == "fermata":
                    self.statusBar().showMessage("Point d'orgue sélectionné : Suppr pour le supprimer.", 6000)
                else:
                    self.statusBar().showMessage(f"{names.get(kind, kind)} sélectionnée : Suppr pour la supprimer, "
                                                 "clic droit pour la modifier.", 6000)
                if cmd == "markcontext":
                    self._mark_menu()
        elif cmd in ("attr", "attrcontext", "attredit"):
            info = json.loads(arg)
            mi = int(info["mi"]) + self.score_view.window_start
            if info.get("inlayer") and info.get("kind") == "clef" and info.get("next") \
                    and self.editor.select_event_clef(info["next"]):
                # clef change in the middle of the measure (carried by the chord that follows it)
                self._attr_display = None
                self._show_selection(False)
                if cmd in ("attredit", "attrcontext"):
                    self.change_clef()   # clef palette: replaces it
                else:
                    self.statusBar().showMessage("Changement de clé sélectionné : Suppr pour le supprimer, "
                                                 "double-clic pour le remplacer.", 6000)
                return
            if info.get("inlayer") and info.get("kind") == "clef":
                # clef change drawn before the barline: it belongs to the next measure
                p_ = self.project.score.parts[int(info["si"])] if int(info["si"]) < len(self.project.score.parts) \
                    else None
                if p_ is not None and mi + 1 < len(p_.measures) and p_.measures[mi + 1].clef is not None:
                    mi += 1
            elif info.get("kind") in ("time", "key"):
                # courtesy time or key signature at the end of a system: the change of the next measure (start
                # of the next system) is selected, to be able to delete it (otherwise the click designated the
                # time signature at the start of the piece)
                si_ = int(info["si"])
                p_ = self.project.score.parts[si_] if si_ < len(self.project.score.parts) else None
                if p_ is not None and mi + 1 < len(p_.measures):
                    a_ = info["kind"]
                    cur, nx = p_.measures[mi], p_.measures[mi + 1]
                    if getattr(cur, a_) is None and getattr(nx, a_) is not None and (nx.new_system or nx.new_page):
                        mi += 1
            if self.editor.select_attribute(info["kind"], int(info["si"]), mi):
                # highlighting: clicked element, located in the displayed window
                self._attr_display = dict(info, absmi=int(info["mi"]) + self.score_view.window_start)
                self._show_selection(False)
                if cmd == "attredit":
                    self.edit_selected_attribute()
                elif cmd == "attrcontext":
                    self.edit_selected_attribute()  # right-click: direct editing window
        elif cmd in ("dirsel", "dircontext", "diredit"):
            info = json.loads(arg)
            mi = int(info["mi"]) + self.score_view.window_start
            did = self._direction_from_display(int(info["si"]), mi, info["cls"], int(info["k"]))
            if did and did.startswith("mark:tone:"):
                # change of key of the instrument ("in F")
                if self.editor.select_mark("tone", did[10:]):
                    self._dir_display = self._attr_display = None
                    self._show_selection(False)
                    if cmd == "diredit":
                        self.change_tone()
                    elif cmd == "dircontext":
                        self._mark_menu()
                    else:
                        self.statusBar().showMessage("Changement de ton sélectionné : Suppr pour le supprimer, "
                                                     "double-clic pour le modifier.", 6000)
                return
            multi_ = [d.id for _, _, d in self.editor.selected_directions()]
            if did and cmd == "dirsel" and info.get("ctrl"):
                # Ctrl+click: marking added to the selected markings (or removed)
                n_ = self.editor.toggle_direction(did)
                self._dir_display = None
                self._show_selection(False)
                if n_ > 1:
                    self.statusBar().showMessage(
                        f"{n_} indications sélectionnées : Suppr pour les supprimer, une nuance de la palette "
                        "(ou double-clic) pour les remplacer.", 5000)
                did = None
            elif did and cmd != "dirsel" and len(multi_) > 1 and did in multi_:
                # right-click or double-click on one of the selected markings: the selection is kept
                self.editor.selection = did
                self._dir_display = None
                self._show_selection(False)
            elif did:
                self.editor.select(did)
                self._dir_display = dict(info, mi=mi)
                self._show_selection(False)
            if did:
                if cmd == "diredit":
                    self.edit_selected_text()
                elif cmd == "dircontext":
                    sd = self.editor.selected_direction()
                    if sd is not None and sd[2].kind == "rehearsal":
                        self.edit_rehearsal()
                    elif sd is not None and sd[2].kind not in ("wedge", "octave"):
                        self.edit_selected_text()  # right-click: direct editing window
                    else:
                        self.context_menu()
        elif cmd == "measure":
            mi, si = (int(x) for x in arg.split(","))
            mi += self.score_view.window_start
            sc = self.project.score
            if 0 <= si < len(sc.parts) and 0 <= mi < len(sc.parts[si].measures):
                self._dir_display = self._attr_display = None
                self.editor.select_measures([(si, mi)])
                self._show_selection(False)
                self.statusBar().showMessage("Mesure sélectionnée : Maj+← → ou Ctrl+clic pour en ajouter d'autres ; "
                                             "clic droit : opérations sur les mesures.", 5000)
        elif cmd == "rptmeasure":
            # click on a measure repeat sign: the measure, or the two measures of the ⁒⁒ sign
            mi, si = (int(x) for x in arg.split(","))
            mi += self.score_view.window_start
            sc = self.project.score
            if 0 <= si < len(sc.parts) and 0 <= mi < len(sc.parts[si].measures):
                ms = sc.parts[si].measures
                items = [(si, mi)]
                n = ms[mi].repeat_bars or 0
                if n >= 2:
                    a = mi
                    while a > 0 and ms[a - 1].repeat_bars == n:
                        a -= 1
                    b0 = a + ((mi - a) // n) * n
                    items = [(si, k) for k in range(b0, min(len(ms), b0 + n)) if ms[k].repeat_bars == n] or items
                self._dir_display = self._attr_display = None
                self.editor.select_measures(items)
                self._show_selection(False)
                self.statusBar().showMessage("Mesure répétée sélectionnée : Suppr pour la vider, Ctrl+C pour la copier, "
                                             "clic droit : opérations sur les mesures.", 5000)
        elif cmd == "shiftmeasure":
            mi, si = (int(x) for x in arg.split(","))
            mi += self.score_view.window_start
            sc = self.project.score
            if 0 <= si < len(sc.parts) and 0 <= mi < len(sc.parts[si].measures):
                self.editor.measure_range_to(si, mi)
                self._show_selection(False)
        elif cmd in ("lyricsel", "lyricedit"):
            info = json.loads(arg)
            loc = self.editor.locate(info.get("id", ""))
            if loc and loc[2] is not None:
                verses = sorted({ly.verse for ly in loc[2].lyrics})
                k = int(info.get("k", 0) or 0)
                verse = verses[k] if 0 <= k < len(verses) else k + 1
                self.select(info["id"], scroll_score=False)
                if cmd == "lyricedit":
                    self.edit_lyrics(verse)
                else:
                    self.statusBar().showMessage(f"Paroles (couplet {verse}) : double-clic ou clic droit pour les "
                                                 "modifier.", 4000)
        elif cmd in ("ctrlmeasure", "measurecontext"):
            mi, si = (int(x) for x in arg.split(","))
            mi += self.score_view.window_start
            sc = self.project.score
            if 0 <= si < len(sc.parts) and 0 <= mi < len(sc.parts[si].measures):
                if cmd == "ctrlmeasure":
                    self.editor.toggle_measure(si, mi)
                    self._show_selection(False)
                elif (si, mi) in self.editor.selected_measures():
                    self._measures_menu()
                else:
                    self._ctx_measure = (si, mi)
                    self.context_menu()
        elif cmd == "measureok":
            mi, si = (int(x) for x in arg.split(","))
            self.declare_measure(si, mi + self.score_view.window_start)
        elif cmd == "accidentalsok":
            self.accept_accidentals(arg)
        elif cmd in ("spanmove",):
            info = json.loads(arg)
            if self._edit_op(self.editor.move_spanner_end, info.get("which"), info.get("id")):
                self.statusBar().showMessage("Soufflet / liaison modifié.", 3000)
        elif cmd in ("spanner", "spancontext"):
            info = json.loads(arg)
            if self.editor.select_spanner(info.get("kind"), info.get("start"), info.get("end")):
                self._show_selection(False)
                kind = "de phrasé" if info.get("kind") == "slur" else "de prolongation"
                self.statusBar().showMessage(f"Liaison {kind} sélectionnée : Suppr pour la supprimer.", 4000)
                if cmd == "spancontext":
                    menu = QMenu(self)
                    menu.addSection(f"Liaison {kind}")
                    self._act(menu, "Supprimer la liaison\tSuppr", self.delete_selection)
                    self._popup(menu)
        elif cmd == "partcontext":
            si, mi = (int(x) for x in arg.split(","))
            if mi >= 0:
                mi += self.score_view.window_start
            if self.editor.select_part(si):
                self._show_selection(False)
                self._part_context(si, mi)
        elif cmd in ("partsel", "partedit"):
            si = int(arg)
            if self.editor.select_part(si):
                self._show_selection(False)
                name = self.project.score.parts[si].name
                self.statusBar().showMessage(f"Instrument « {name} » : clic droit pour le modifier.",
                                             4000)
                if cmd == "partedit":
                    self.edit_part(si)
        elif cmd == "rectdirs":
            # selection rectangle around markings only: the dynamics and hairpins it contains
            ws_ = self.score_view.window_start
            ids_ = [self._direction_from_display(int(d["si"]), int(d["mi"]) + ws_, d["cls"], int(d["k"]))
                    for d in json.loads(arg)]
            n_ = self.editor.select_directions([i for i in ids_ if i])
            if n_:
                self._dir_display = self._attr_display = None
                self._show_selection(False)
                self.statusBar().showMessage(
                    f"{n_} indication(s) sélectionnée(s) : Suppr pour les supprimer, une nuance de la palette "
                    "(ou double-clic) pour les remplacer.", 5000)
        elif cmd == "rectselect":
            ids = [i for i in json.loads(arg) if self.editor.locate(i)]
            if ids:
                ed = self.editor
                ordered = [i for i in ed.order_ids(ids)] if hasattr(ed, "order_ids") else ids
                ed.select(ordered[0])
                ed.selection = ordered[-1]
                ed.extra = ordered[:-1]
                ed.anchor = ordered[0]
                self._dir_display = self._attr_display = None
                self._show_selection(False)
                self.statusBar().showMessage(f"{len(ids)} élément(s) sélectionné(s).", 3000)
        elif cmd == "groupedit":
            self.edit_staff_groups(int(arg))
        elif cmd == "noteedit":
            # double-click on a note or a rest: insert mode from it
            if self.editor.locate(arg):
                self.select(arg, scroll_score=False)
                if not self.insert_mode:
                    self.set_insert_mode(True)
                else:
                    self._update_caret()
        elif cmd == "headedit":
            self.edit_info()
        elif cmd == "mrestedit":
            mi, si = (int(x) for x in arg.split(","))
            mi += self.score_view.window_start
            sc = self.project.score
            if 0 <= si < len(sc.parts) and 0 <= mi < len(sc.parts[si].measures):
                self.select(sc.parts[si].measures[mi].id, scroll_score=False)
                self.score_view.set_measure_selection([mi, si])
                self.change_multirest()
        elif cmd == "insclick":
            self._insert_click(json.loads(arg))
        elif cmd == "context":
            msel = self.editor.selected_measures()
            loc = self.editor.locate(arg) if arg else None
            if msel and loc and (loc[0], loc[1]) in msel:
                self._measures_menu()
                return
            if arg and arg not in self.editor.selected_ids():
                self.select(arg, scroll_score=False)
            self.context_menu()
        elif cmd == "altclick":
            a = json.loads(arg)
            if self.editor.selected_barline() is not None:
                self.insert_barline_at(int(a["si"]), int(a["mi"]) + self.score_view.window_start, a.get("after"))
                return
            if self.insert_mode:
                return
            self.duplicate_to(int(a["si"]), int(a["mi"]) + self.score_view.window_start, a.get("pos"),
                              a.get("after"), a.get("near"))
        elif cmd == "key":
            k = json.loads(arg)
            self.handle_key(k["key"], k.get("code", ""), k["ctrl"], k["shift"], k["alt"])

    def keyPressEvent(self, ev):  # noqa: N802
        mods = ev.modifiers()
        if (mods & (Qt.ControlModifier | Qt.AltModifier) or getattr(self, "mode", "") not in ("edition", "")) \
                and self._menu_shortcut(ev.keyCombination()):
            return   # (outside Corrections mode: single letters of the menus, Source mode tools)
        text = ev.text() if ev.text() and ev.text().isprintable() else ""
        if text and not text.isascii() and mods & Qt.AltModifier:
            text = ""   # macOS: Option changes the character (Option+= gives "≠"): the key itself is taken
        if self.handle_key(text or _qt_key_name(ev.key()), _qt_code(ev), bool(mods & Qt.ControlModifier),
                           bool(mods & Qt.ShiftModifier), bool(mods & Qt.AltModifier), qt_key=ev.key()):
            return
        super().keyPressEvent(ev)

    def _menu_shortcut(self, combo) -> bool:
        """Menu shortcut that Qt did not trigger (Ctrl+Alt+letter under Windows, taken for AltGr): it
        is triggered here."""
        seq = QKeySequence(combo)
        for a in self.findChildren(QAction):
            if a.isEnabled() and not a.shortcut().isEmpty() and a.shortcut().matches(seq) == QKeySequence.ExactMatch:
                a.trigger()
                return True
        return False

    def handle_key(self, key, code, ctrl, shift, alt, qt_key=None) -> bool:
        if getattr(self, "mode", "edition") != "edition":
            return False   # editing keys: only in Edit mode
        crashlog.breadcrumb(f"touche : {'Ctrl+' if ctrl else ''}{'Maj+' if shift else ''}{'Alt+' if alt else ''}"
                            f"{key!r} {code}")
        ed = self.editor
        k = key
        if k in ("Escape", "Esc") and getattr(self, "_chord", ()):
            self._chord = ()
            self.statusBar().showMessage("Raccourci annulé.", 2000)
            return True
        if k in ("Shift", "Control", "Alt", "Meta", "AltGraph", "CapsLock"):
            return False  # lone modifier key: wait for the next one
        # two-step shortcuts (Shift+R then 3, like in Dorico)
        pending = getattr(self, "_chord", ())
        res = self.keymap.resolve(pending, k, code, ctrl, shift, alt)
        if pending:
            self._chord = ()
            if res and res[0] == "prefix":
                self._chord = res[1]
                self.statusBar().showMessage("Raccourci : touche suivante…", 3000)
            elif res:
                self._key_action(res[1])
            else:
                self.statusBar().showMessage("Aucun raccourci ne commence ainsi.", 2000)
            return True
        if res and res[0] == "prefix":
            self._chord = res[1]
            self.statusBar().showMessage("Raccourci : touche suivante…", 3000)
            return True
        if res and res[0] == "action" and alt and k in ("ArrowLeft", "Left", "ArrowRight", "Right",
                                                       "ArrowUp", "Up", "ArrowDown", "Down"):
            # Alt+arrow assigned to an action (move the note…): before the arrows
            self._key_action(res[1])
            return True
        if k in ("Enter", "Return") and not (ctrl or alt or shift) and not self.insert_mode \
                and ed.selected_direction() is None and ed.selected_tuplet() is None \
                and ed.selected_attribute() is None and not ed.is_multi() \
                and ed.current() and ed.current()[2] is not None:
            # Enter on a note or a rest: input from there
            self.set_insert_mode(True)
            return True
        if k in ("Escape", "Esc"):
            if self.pending:
                self._clear_pending("Placement annulé.")
            elif self.insert_mode:
                self.set_insert_mode(False)
            else:
                self.select(None)
            return True
        if k in ("ArrowLeft", "Left", "ArrowRight", "Right") and shift and alt:
            # Alt+Shift+arrow: lengthen / shorten the selected hairpin or slur by one note (with Ctrl: from
            # the start)
            d = 1 if k in ("ArrowRight", "Right") else -1
            if ed.selected_spanner() is not None or (ed.selected_direction() is not None and
                                                    ed.selected_direction()[2].kind == "wedge"):
                if not self._edit_op(ed.shift_spanner, d if not ctrl else -d, not ctrl):
                    self.statusBar().showMessage("Impossible d'aller plus loin.", 2000)
                return True
            # like Dorico: lengthen / shorten the notes by the grid value
            if not ctrl:
                if not self._edit_op(ed.change_length, d * self.grid_quarters()):
                    self.statusBar().showMessage("Durée impossible avec cette grille (n-olet, ou figure qui ne "
                                                 "s'écrit pas en une note).", 3000)
                elif self.insert_mode:
                    self._update_caret()
                return True
        if alt and not ctrl and k in ("[", "]"):
            self.selection_bar.step_grid(-1 if k == "[" else 1)
            from ..model import TYPE_LABELS_FR
            self.statusBar().showMessage(f"Grille rythmique : {TYPE_LABELS_FR.get(self.selection_bar.grid_value(), '')}",
                                         2000)
            return True
        if k in ("ArrowLeft", "Left", "ArrowRight", "Right") and not (shift or ctrl or alt) \
                and ed.selected_direction() is not None and ed.selected_direction()[2].kind != "wedge":
            # selected marking: ←/→ attach it to the previous / next note
            if self._edit_op(ed.move_direction, 1 if k in ("ArrowRight", "Right") else -1):
                self._dir_display = None
                self._show_selection(False)
            return True
        if k in ("ArrowLeft", "Left", "ArrowRight", "Right") and shift and not ctrl and ed.selected_measures():
            if ed.extend_measures(1 if k in ("ArrowRight", "Right") else -1):
                self._show_selection(False)
            return True
        if k in ("ArrowLeft", "Left", "ArrowRight", "Right") and shift and not ctrl and not self.insert_mode:
            # Shift+arrow: extends the selection
            if ed.extend(-1 if k in ("ArrowLeft", "Left") else 1):
                self._show_selection(True)
            return True
        if k in ("ArrowLeft", "Left"):
            if ctrl:
                return False
            self._goto(ed.caret_back() if self.insert_mode else ed.neighbour(-1))
            return True
        if k in ("ArrowRight", "Right"):
            if self.insert_mode and not ctrl:
                # insert mode: the cursor advances by the rhythmic grid value
                before = len(ed.undo_stack)
                nxt = ed.advance_caret(self.grid_quarters())
                if len(ed.undo_stack) != before:
                    self.project.modified = True
                    self.refresh()
                self._goto(nxt)
                return True
            self._goto(ed.neighbour(1))
            return True
        if k in ("ArrowUp", "Up", "ArrowDown", "Down") and shift and not alt and not ctrl \
                and not self.insert_mode and len(self.project.score.parts) > 1:
            # Shift+↑ ↓: extends the selection to the note at the same time on the neighbouring staff
            if ed.extend_vertical(-1 if k in ("ArrowUp", "Up") else 1):
                self._show_selection(True)
            return True
        if k in ("ArrowUp", "Up", "ArrowDown", "Down"):
            act_ = self.keymap.action_for(k, code, ctrl, shift, alt)
            if act_ in ("staff_up", "staff_down", "octave_up", "octave_down"):
                # model shortcut: note at the same position on the neighbouring staff; octave (Dorico:
                # Ctrl+Alt+↑ ↓, MuseScore and Sibelius: Ctrl+↑ ↓)
                self._key_action(act_)
                return True
            # like Dorico: Alt+↑↓ diatonic pitch, Alt+Shift+↑↓ chromatic, Ctrl+Alt+↑↓ (or Ctrl+↑↓) octave; ↑↓
            # alone: neighbouring note of the chord
            up = k in ("ArrowUp", "Up")
            sgn = 1 if up else -1
            if alt and shift:
                self.run(ed.move_chromatic, sgn)
            elif alt:
                self.run(ed.move_pitch, (7 if ctrl else 1) * sgn)
            elif ctrl:
                self.run(ed.move_pitch, 7 * sgn)
            elif not shift and self._in_chord():
                # chord note: neighbouring note of the chord; beyond the outermost note, staff above / below
                nb = ed.chord_neighbour(sgn)
                if nb:
                    self._goto(nb)
                else:
                    self._goto(ed.part_neighbour(-1 if up else 1))
                    if self.insert_mode:
                        self._update_caret()
            elif shift != (len(self.project.score.parts) > 1):
                # full score: ↑↓ staff above / below, like Dorico (Shift+↑↓: neighbouring note of the chord);
                # part: the reverse
                self._goto(ed.part_neighbour(-1 if up else 1))
                if self.insert_mode:
                    self._update_caret()
            else:
                nb = ed.chord_neighbour(sgn)
                if nb:
                    self._goto(nb)
            return True
        if k == "Backspace" and self.insert_mode:
            if self._edit_op(ed.remove_event):
                self._update_caret()
            return True
        act = self.keymap.action_for(k, code, ctrl, shift, alt)
        if act:
            self._key_action(act)
            return True
        if len(k) == 1 and k.upper() in "ABCDEFG" and not alt and not ctrl:
            step = k.upper()
            if shift:
                self.run(ed.add_to_chord, step)
            elif self.insert_mode:
                self._insert(step, self.rest_input)
            else:
                self.run(ed.insert_note_after, step)
            return True
        if k in ("Delete", "Backspace", "Del"):
            self.delete_selection()
            return True
        if k in ("Enter", "Return", "F2") and not ctrl:
            self._key_action("edit")
            return True
        return False

    def _key_action(self, act):
        """Action designated by a shortcut (or by a button / a menu)."""
        ed = self.editor
        has_sel = bool(ed.selection) and ed.selection_valid()
        if act == "insert_mode":
            self.set_insert_mode(not self.insert_mode)
        elif act == "input_voice2":
            self.toggle_input_voice()
        elif act.startswith("dur_"):
            t = act[4:]
            if self.insert_mode:
                self._set_input_duration(t)
                if self.rest_input:
                    self._insert("C", True)
            elif has_sel and ed.current() and ed.current()[2] is not None:
                self.run(ed.set_duration, t)
            else:
                # nothing selected: insert mode with this duration (click to place the note)
                self.input_dtype, self.input_dots = t, 0
                self.set_insert_mode(True)
        elif act == "dot":
            if self.insert_mode:
                self._set_input_duration(dots=0 if self.input_dots else 1)
            else:
                self.run(ed.toggle_dot, 1)
        elif act == "rest":
            if self.insert_mode:
                self.set_rest_input(not self.rest_input)
            elif has_sel and ed.current() and ed.current()[2] is not None:
                self.run(ed.toggle_rest)
            else:
                self.rest_input = True
                self.set_insert_mode(True)
        elif act == "ddot":
            if self.insert_mode:
                self._set_input_duration(dots=0 if self.input_dots == 2 else 2)
            else:
                self.run(ed.toggle_dot, 2)
        elif act in ("sharp", "flat", "natural"):
            self.run(ed.set_accidental, act)
        elif act in ("dsharp", "dflat"):
            self.run(ed.set_accidental, "double-sharp" if act == "dsharp" else "flat-flat")
        elif act == "tie":
            self.run(ed.toggle_tie)
        elif act == "slur":
            self.slur()
        elif act in ("grace", "grace_appo"):
            kind = "slash" if act == "grace" else "appo"
            if self.insert_mode:
                self.set_grace_input("" if self.grace_input == kind else kind)
            elif has_sel and ed.current() and ed.current()[2] is not None:
                cur = ed.current()[2]
                same = cur.grace and cur.grace_slash == (kind == "slash")
                self.run(ed.set_grace, "" if same else kind)
            else:
                self.grace_input = kind
                self.set_insert_mode(True)
        elif act == "gliss":
            self.run(ed.toggle_gliss)
        elif act == "lyrics":
            self.edit_lyrics()
        elif act == "tuplet":
            self._tuplet_menu()
        elif act == "copy":
            self.copy_passage()
        elif act == "cut":
            self.cut_passage()
        elif act in ("octave_up", "octave_down"):
            self.run(ed.move_pitch, 7 if act == "octave_up" else -7)
        elif act in ("staff_up", "staff_down"):
            self._goto(ed.part_neighbour(-1 if act == "staff_up" else 1))
            if self.insert_mode:
                self._update_caret()
        elif act == "paste":
            self.paste_passage()
        elif act in ("dup_next", "dup_prev", "move_next", "move_prev"):
            self.to_neighbour(1 if act.endswith("next") else -1, act.startswith("move"))
        elif act == "repeat":
            self.run(ed.repeat_event)
            if self.insert_mode:
                self._update_caret()
        elif act.startswith("tup") and act[3:].isdigit():
            self.apply_tuplet(int(act[3:]))
        elif act in ARTICULATIONS:
            self.run(ed.toggle_articulation, act)
        elif act.startswith("int_"):
            self._interval_action(act)
        elif act in ("cresc", "dim"):
            self.wedge("crescendo" if act == "cresc" else "diminuendo")
        elif act.startswith("voice"):
            self.run(ed.set_voice, int(act[-1]))
        elif act == "swap_voices":
            self.swap_voices()
        elif act == "align_voices":
            self.align_voices()
        elif act == "flip":
            if not self._edit_op(ed.flip):
                self.statusBar().showMessage("Inverser : sélectionnez une note ou une indication.", 3000)
            else:
                self._dir_display = None
        elif act in ("note_left", "note_right"):
            self.move_note(-1 if act == "note_left" else 1)
        elif act == "rebeam":
            self.rebeam()
        elif act in ("mrepeat1", "mrepeat2"):
            self._measure_repeat(int(act[-1]))
        elif act == "line_break":
            self.toggle_line_break()
        elif act == "toggle_view":
            self.toggle_view()
        elif act == "rehearsal":
            if self.insert_mode and (self.keymap.shortcut("rehearsal") or "").upper() == "SHIFT+A":
                self.run(ed.add_to_chord, "A")   # during input, Shift+A always adds A to the chord
            else:
                self.edit_rehearsal()
        elif act.startswith("user:"):
            self._run_user_binding(act[5:])
        elif act == "edit":
            if ed.selected_direction() is not None:
                self.edit_selected_text()
            elif ed.selected_attribute() is not None:
                self.edit_selected_attribute()
            elif (ed.selected_mark() or ("",))[0] == "tone":
                self.change_tone()
            elif ed.selected_tuplet() is not None:
                self._tuplet_menu()
            elif not self.insert_mode and has_sel and ed.current() and ed.current()[2] is not None:
                # note or rest selected: insert mode from it
                self.set_insert_mode(True)
        elif act == "delete":
            self.delete_selection()
        elif act == "delete_rest":
            self.delete_selection(True)
        elif act == "jump_bar":
            self.show_jump_bar()
        elif act == "play":
            self.toggle_play()
        elif act == "play_start":
            self.play(from_start=True)
        elif act == "play_p":
            self.toggle_play()
        elif act == "mixer":
            self.show_mixer()
        if self.insert_mode:
            self.note_bar.set_insert_mode(True, self.input_dtype, self.input_dots, self.rest_input, self.grace_input)
        self._update_palette()

    # ------------------------------------------------- placement on click
    def _set_pending(self, fn, label=""):
        self.pending = fn
        self.score_view.set_placing(True)
        self.statusBar().showMessage((label + " : " if label else "") +
                                     "cliquez sur la note ou la mesure où placer l'objet (Échap : annuler).")

    def _clear_pending(self, msg=""):
        self.pending = None
        self.score_view.set_placing(False)
        if msg:
            self.statusBar().showMessage(msg, 3000)

    def _apply_pending(self):
        if not self.pending or not self.editor.current():
            return
        fn = self.pending
        self._clear_pending()
        fn()

    def slur(self):
        if not self.editor.current():
            self._set_pending(self.slur, "Liaison de phrasé")
            return
        n_undo = len(self.editor.undo_stack)
        msg = self.editor.slur_action()
        if msg:
            self.statusBar().showMessage(msg, 6000)
        if len(self.editor.undo_stack) != n_undo:
            self.project.modified = True
            self._update_title()
            self.refresh()
            self.select(self.editor.selection, scroll_score=False)

    def wedge(self, kind):
        if not self.editor.current():
            self._set_pending(lambda: self.wedge(kind), "Soufflet")
            return
        n_undo = len(self.editor.undo_stack)
        msg = self.editor.wedge_action(kind)
        if msg:
            self.statusBar().showMessage(msg, 6000)
        if len(self.editor.undo_stack) != n_undo:
            self._after_edit()

    def _page_context(self, eid):
        sd = self.editor.selected_direction()
        if sd is not None and sd[2].kind != "wedge":
            self.edit_selected_text()
        else:
            self.context_menu()

    # ------------------------------------------------- paroles
    def edit_lyrics(self, verse=None):
        """Lyrics input from the selected note (Dorico: Shift+L)."""
        loc = self.editor.current()
        if not loc or loc[2] is None or loc[2].is_rest:
            self.statusBar().showMessage("Sélectionnez la note sous laquelle écrire les paroles.", 4000)
            return
        if self.insert_mode:
            self.set_insert_mode(False)
        e = loc[2]
        if e.grace:
            nxt = self.editor.next_note(e.element_ids()[0])
            if nxt:
                self.select(nxt, scroll_score=True)
                e = self.editor.locate(nxt)[2]
        if verse:
            self.lyrics_bar.verse.blockSignals(True)
            self.lyrics_bar.verse.setValue(int(verse))
            self.lyrics_bar.verse.blockSignals(False)
        self._lyric_target = e.element_ids()[0]
        self._lyric_show()

    def _lyric_show(self):
        tid = self._lyric_target
        loc = self.editor.locate(tid) if tid else None
        if not loc or loc[2] is None:
            self._lyrics_close()
            return
        pi, mi, e, _ = loc
        ly = self.editor.lyric_of(tid, self.lyrics_bar.verse.value())
        part = self.project.score.parts[pi]
        self.lyrics_bar.show_for(ly.text if ly else "", f"{part.name}, mesure {part.measures[mi].number}")

    def _lyric_commit(self, text, key):
        ed = self.editor
        tid = self._lyric_target
        verse = self.lyrics_bar.verse.value()
        if not tid or not ed.locate(tid):
            self._lyrics_close()
            return
        if key == "esc":
            self._lyrics_close()
            return
        if key == "back":
            prev = ed.next_note(tid, -1)
            if prev:
                self._lyric_target = prev
                self.select(prev, scroll_score=True)
                self._lyric_show()
            return
        text = text.strip()
        prev = ed.next_note(tid, -1)
        pl = ed.lyric_of(prev, verse) if prev else None
        joined = bool(pl and pl.syllabic in ("begin", "middle"))
        if key == "-":
            syl = "middle" if joined else "begin"
        else:
            syl = "end" if joined else "single"
        old = ed.lyric_of(tid, verse)
        if text and (old is None or (old.text, old.syllabic, old.extend) != (text, syl, key == "_")):
            ed.set_lyric(tid, verse, text, syl, extend=(key == "_"))
            self._after_edit()
        elif not text and key == "-" and old is not None and old.syllabic != syl:
            ed.set_lyric(tid, verse, old.text, syl, old.extend)
            self._after_edit()
        if key == "enter":
            self._lyrics_close()
            return
        nxt = ed.next_note(tid, 1)
        if not nxt:
            self.statusBar().showMessage("Dernière note de la partie : saisie des paroles terminée.", 4000)
            self._lyrics_close()
            return
        self._lyric_target = nxt
        self.select(nxt, scroll_score=True)
        self._lyric_show()

    def _lyrics_close(self):
        self._lyric_target = None
        self.lyrics_bar.hide()
        self.score_view.setFocus()

    def _refresh_fast(self):
        """Refresh after an edit: the score first, the checks just after."""
        self._fast_refresh = True
        try:
            self.refresh()
        finally:
            self._fast_refresh = False

    def _after_edit(self, fast: bool = False):
        self.project.modified = True
        self._update_title()
        from . import time_recheck
        time_recheck.check_edit(self)
        if fast:
            self._refresh_fast()
        else:
            self.refresh()
        self._show_selection(False)

    # ------------------------------------------------- dynamics, texts, menus
    def _fill_expression_menu(self, dyn_menu, text_menu):
        from .. import dictionaries as dic
        dyn_menu.clear()
        for v in dic.load().get("dynamics", []):
            self._act(dyn_menu, v, lambda _=False, v=v: self.run(self.editor.set_dynamic, v))
        dyn_menu.addSeparator()
        self._act(dyn_menu, "Retirer les nuances et soufflets", lambda: self.run(self.editor.set_dynamic, None))
        text_menu.clear()
        for kind, label in (("tempo", "Tempo"), ("technique", "Technique de jeu"), ("text", "Texte libre"),
                            ("dyntext", "Nuance en texte")):
            text_menu.addMenu(self.text_menu(kind, label, parent=text_menu))

    def text_menu(self, kind: str, title: str = "", parent=None) -> QMenu:
        """Menu of the terms of a dictionary (tempo, technique, free text, dynamic as text)."""
        from .. import dictionaries as dic
        cat = {"tempo": "tempos", "technique": "techniques", "text": "texts", "dyntext": "dynamic_words"}[kind]
        menu = QMenu(title or dic.CATEGORY_LABELS[cat], parent or self)
        items = dic.load().get(cat, [])
        langs = {"it": "Italien", "fr": "Français", "de": "Allemand", "en": "Anglais"}
        if kind in ("tempo", "technique"):
            for lg, lname in langs.items():
                sub = [it for it in items if it.get("lang") == lg]
                if not sub:
                    continue
                sm = menu.addMenu(lname)
                if kind == "tempo":
                    for typ, tl in (("relative", "Mouvement"), ("gradual", "Changement progressif")):
                        part = [it for it in sub if it.get("type") == typ]
                        if part:
                            sm.addSection(tl)
                        for it in part:
                            self._act(sm, it["term"], lambda _=False, it=it: self.run(
                                self.editor.add_text, "tempo", it["term"], it.get("type", ""), int(it.get("bpm") or 0)))
                else:
                    for it in sub:
                        self._act(sm, it["term"], lambda _=False, it=it: self.run(
                            self.editor.add_text, kind, it["term"]))
            other = [it for it in items if it.get("lang") not in langs]
            for it in other:
                self._act(menu, it["term"], lambda _=False, it=it: self.run(self.editor.add_text, kind, it["term"]))
        else:
            for it in items:
                term = it if isinstance(it, str) else it.get("term", "")
                self._act(menu, term, lambda _=False, t=term: self.run(self.editor.add_text, kind, t))
        menu.addSeparator()
        self._act(menu, "Autre…", lambda: self._ask_text(kind))
        return menu

    TEXT_KINDS = {"tempo": ("tempos", "Tempo"), "technique": ("techniques", "Technique de jeu"),
                  "text": ("texts", "Texte"), "dyntext": ("dynamic_words", "Nuance en texte")}

    def text_entries(self, kinds):
        """Dictionary terms for the "Add a text" window: [(kind, term, function)]."""
        from .. import dictionaries as dic
        out = []
        for kind in kinds:
            for it in dic.load().get(self.TEXT_KINDS[kind][0], []):
                term = it if isinstance(it, str) else it.get("term", "")
                if term:
                    args = (it.get("type", ""), int(it.get("bpm") or 0)) if kind == "tempo" else ()
                    out.append((kind, term, lambda k=kind, t=term, a=args: self._add_term(k, t, *a)))
        return out

    def _add_term(self, kind, term, *tempo):
        """Text placed on the selected note, and first of the last ones used."""
        self.run(self.editor.add_text, kind, term, *tempo)
        last = [(kind, term)] + [x for x in self._recent_texts() if x != (kind, term)]
        self.settings.setValue("recent_texts", json.dumps(last[:8], ensure_ascii=False))

    def _recent_texts(self) -> list:
        """[(kind, term)], last used first."""
        try:
            return [(str(k), str(t)) for k, t in json.loads(str(self.settings.value("recent_texts", "") or "[]"))
                    if k in self.TEXT_KINDS]
        except (ValueError, TypeError):
            return []

    def add_text_window(self):
        """Notation ▸ Text… and right-click: the window of the T button, next to it."""
        b = self.object_bar.buttons.get("tb_text")
        self.text_picker("tb_text", b if b is not None and b.isVisible() else None)

    def text_picker(self, name, button=None):
        """"Add a text" (T button, menus) or "Add a tempo" window: search field and last terms used."""
        from ..i18n import tr
        from .text_picker import TextPicker
        last = getattr(self, "_last_menu", None)
        if last is not None and getattr(last, "name", None) == name and not getattr(last, "pinned", False):
            import time as _t
            if last.isVisible() or _t.monotonic() - getattr(last, "closed_at", 0.0) < 0.35:
                last.close()
                self._last_menu = None
                return
        only_tempo = name == "tb_tempo"
        kinds = ["tempo"] if only_tempo else ["tempo", "technique", "text", "dyntext"]
        found = self.text_entries(kinds)
        fns = {(k, t): fn for k, t, fn in found}

        def shown(k, t):
            return (tr(self.TEXT_KINDS[k][1]), t,
                    fns.get((k, t)) or (lambda: self._add_term(k, t)))   # (typed text: not in the dictionaries)
        sd = self.editor.selected_direction()
        extra = [("Modifier le texte sélectionné…", self.edit_selected_text)] \
            if sd is not None and sd[2].kind != "wedge" else []
        pk = TextPicker(self, "Ajouter un tempo" if only_tempo else "Ajouter un texte", [shown(k, t) for k, t, _ in found],
                        [shown(k, t) for k, t in self._recent_texts() if k in kinds],
                        lambda t: self._add_term("tempo" if only_tempo else "text", t), extra)
        pk.search.setPlaceholderText("Tapez : allegro, rit, lent…" if only_tempo else "Tapez : rit, sourd, solo…")
        pk.name = name
        pk.on_right = lambda term, n=name: self._text_term_shortcut(n, term)
        if not hasattr(self, "_palettes"):
            self._palettes = []
        self._palettes = [x for x in self._palettes if x.isVisible()] + [pk]
        from PySide6.QtCore import QPoint
        p = button.mapToGlobal(QPoint(-pk.width() - 4, 0)) if button is not None else QCursor.pos()
        pk.popup_at(p)
        self._last_menu = pk

    def _menu_of(self, action, menu):
        """Menu (or submenu) containing the action."""
        if action in menu.actions():
            return menu
        for a in menu.actions():
            if a.menu() is not None:
                m = self._menu_of(action, a.menu())
                if m is not None:
                    return m
        return None

    def _text_term_shortcut(self, name, term):
        """Shortcut of a term of the tree choice: same entry as in the old menu."""
        menu = self._object_panel(name, None, show=False)
        if menu is None:
            return

        def find(m):
            for a in m.actions():
                if a.menu() is not None:
                    r = find(a.menu())
                    if r is not None:
                        return r
                elif _atext(a).split("\t")[0] == term:
                    return a, m
            return None
        r = find(menu)
        if r is None:
            self.statusBar().showMessage("Pas de raccourci possible pour ce terme.", 4000)
            return
        self._menu_entry_shortcut(*r)

    def _ask_text(self, kind):
        txt, ok = QInputDialog.getText(self, "Texte", "Texte à ajouter :")
        if ok and txt.strip():
            self.run(self.editor.add_text, kind, txt.strip())

    def context_menu(self):
        """Editing menu (right-click) of the selected element."""
        ed = self.editor
        if ed.selected_barline() is not None:
            self._bar_context_menu()
            return
        if ed.selected_tuplet() is not None:
            self._tuplet_menu()
            return
        if ed.selected_attribute() is not None:
            self._attr_menu()
            return
        if (ed.selected_mark() or ("",))[0] == "tone":
            self._mark_menu()
            return
        menu = QMenu(self)
        sd = ed.selected_direction()
        if sd is not None:
            menu.addSection(sd[2].label())
            if sd[2].kind != "wedge":
                self._act(menu, "Modifier le texte…\tEntrée", self.edit_selected_text)
            self._act(menu, "Supprimer cette indication", lambda: self.run(ed.delete))
            menu.addSeparator()
            self._fill_edit_menu(menu.addMenu("Édition"), ctx=True)
            self._popup(menu)
            return
        loc = ed.current()
        at_ = getattr(self, "_ctx_measure", None) or (tuple(loc[:2]) if loc else None)
        self._ctx_measure = None
        if at_ is not None and not ed.is_multi() and self._fill_ok_menu(menu, *at_):
            menu.addSeparator()
        if not loc or loc[2] is None:
            self._act(menu, "Remplacer par une pause de mesure", lambda: self.run(ed.set_measure_rest))
            self._act(menu, "Pause de plusieurs mesures…", self.change_multirest)
            self._act(menu, "Insérer une mesure vide après", lambda: self.run(ed.insert_measure, True))
            self._act(menu, "Clé…", lambda: self._object_panel("tb_clef", None))
            self._act(menu, "Armure…", lambda: self._object_panel("tb_key", None))
            self._act(menu, "Chiffrage…", lambda: self._object_panel("tb_time", None))
            menu.addSeparator()
            self._fill_edit_menu(menu.addMenu("Édition"), ctx=True)
            self._popup(menu)
            return
        pi, mi, e, n = loc
        if ed.is_multi():
            menu.addSection(f"{len(ed.selected_ids())} éléments sélectionnés")
            self._lazy_filter_menu(menu.addMenu("Filtre"))
            self._lact(menu, "copy", "Copier", self.copy_passage)
            self._lact(menu, "cut", "Couper", self.cut_passage)
            self._lact(menu, "paste", "Coller (à partir du premier élément)", self.paste_passage)
            menu.addSeparator()
        else:
            menu.addSection(e.label())
            self._lact(menu, "copy", "Copier", self.copy_passage)
            self._lact(menu, "cut", "Couper", self.cut_passage)
            if ed.can_paste():
                self._lact(menu, "paste", "Coller ici", self.paste_passage)
            self._lact(menu, "repeat", "Répéter après", lambda: self.run(ed.repeat_event))
            menu.addSeparator()
            if e.is_rest and not e.grace:
                # silence: the measure as a measure rest, or a rest of several measures
                m_ = self.project.score.parts[pi].measures[mi]
                notes_ = any(not x.is_rest for x in m_.events)
                self._act(menu, "Remplacer la mesure par une pause de mesure"
                          + (" (efface ses notes)" if notes_ else ""), lambda: self.run(ed.set_measure_rest))
                self._act(menu, "Pause de plusieurs mesures…", self.change_multirest)
                menu.addSeparator()
        from . import menus as M
        M.fill_notes_menu(self, menu, e)
        bm = menu.addMenu("Ligatures")
        M.sym(self._act(bm, "Grouper sous une ligature", lambda: self.run(ed.beam_group)), "beam_join")
        M.sym(self._act(bm, "Dégrouper (couper la ligature)", lambda: self.run(ed.beam_ungroup)), "beam_split")
        self._act(bm, "Recalculer les ligatures de la mesure", self.rebeam)
        menu.addSeparator()
        M.fill_indications(self, menu, e)
        attached = ed.attached_directions(e)
        if attached:
            im = menu.addMenu("Indications de cette note")
            for _, dr in attached:
                self._act(im, f"Supprimer « {dr.label()} »", lambda _=False, d=dr.id: self.run(ed.remove_direction, d))
        menu.addSeparator()
        self._act(menu, "Insérer une barre de mesure après\tCtrl+B", lambda: self.run(ed.split_measure_after))
        self._lact(menu, "delete", "Supprimer", lambda: self.run(ed.delete))
        self._lact(menu, "delete_rest", "Supprimer en gardant un silence", lambda: self.run(ed.delete, True))
        menu.addSeparator()
        self._fill_edit_menu(menu.addMenu("Édition"), ctx=True)
        self._popup(menu)

    def _popup(self, menu):
        """Context menu opened after the view call returns (WebChannel): opened during the display
        update of a selection, it closed immediately."""
        pos = QCursor.pos()
        self._ctx_menu = menu  # keeps the menu alive until it opens

        def show(m=menu, p=pos):
            try:
                m.exec(p)
            finally:
                self._dispose_menu(m)
        QTimer.singleShot(0, show)

    def _dispose_menu(self, menu):
        """Ephemeral menu closed: its entries (created on the window) and its submenus are destroyed;
        otherwise thousands of actions accumulate and slow everything down."""
        try:
            for sub in menu.findChildren(QMenu):
                for a in sub.actions():
                    if a.parent() is self:
                        a.deleteLater()
            for a in menu.actions():
                if a.parent() is self:
                    a.deleteLater()
            menu.deleteLater()
        except RuntimeError:
            pass
        if getattr(self, "_ctx_menu", None) is menu:
            self._ctx_menu = None

    # ------------------------------------------------- passages, measures, filter
    def copy_passage(self):
        msg = self.editor.copy_selection()
        self.statusBar().showMessage((msg + " : Ctrl+V pour coller (sélectionnez d'abord la note ou la mesure "
                                      "de départ).") if msg else "Rien à copier : sélectionnez des notes ou des "
                                     "mesures.", 5000)

    def cut_passage(self):
        """Cut: copy of the selection, then notes replaced by rests (measures: emptied, they stay in
        place), like Dorico."""
        ed = self.editor
        msg = ed.copy_selection()
        if not msg:
            self.statusBar().showMessage("Rien à couper : sélectionnez des notes ou des mesures.", 4000)
            return
        if ed.selected_measures():
            ok = self._edit_op(ed.clear_measures)
        else:
            n0 = len(ed.undo_stack)
            self.run(ed.delete, True)   # (multiple selection included, like Ctrl+Delete)
            ok = len(ed.undo_stack) != n0
        if ok:
            self.statusBar().showMessage(msg.replace("copié", "coupé")
                                         + " : Ctrl+V pour coller (sélectionnez d'abord la note ou la mesure de "
                                         "départ).", 5000)

    def paste_passage(self):
        if not self.editor.can_paste():
            self.statusBar().showMessage("Le presse-papiers de PartiScan est vide (Ctrl+C sur une sélection).", 4000)
            return
        if not self.editor.current():
            self.statusBar().showMessage("Sélectionnez la note ou la mesure où coller.", 4000)
            return
        if self._edit_op(self.editor.paste):
            self.statusBar().showMessage("Collé.", 3000)

    def to_neighbour(self, direction: int, move: bool = False):
        """Ctrl+D / Ctrl+Shift+D: duplicate, Alt+M / Alt+N: move the selection to the next / previous
        instrument, same measure, same position."""
        ed = self.editor
        if not ed.current() and ed.selected_direction() is None:
            self.statusBar().showMessage("Sélectionnez d'abord des notes, une indication ou des mesures.", 4000)
            return
        res = {}

        def op():
            res["msg"] = ed.to_neighbour_part(direction, move)
            return bool(res["msg"]) and res["msg"] != "position introuvable"
        if self._edit_op(op):
            self.statusBar().showMessage(res["msg"] + ".", 3000)
            self._show_selection(False)
        else:
            msg = res.get("msg")
            self.statusBar().showMessage(
                "Pas de note ou de silence qui commence à cette position dans l'autre instrument."
                if msg == "position introuvable" else
                "Impossible : pas d'instrument " + ("suivant." if direction > 0 else "précédent."), 4000)

    def toggle_line_break(self):
        """Places or removes a line break before the selected measure."""
        ed = self.editor
        if not self._edit_op(ed.toggle_line_break):
            self.statusBar().showMessage("Saut de ligne : sélectionnez une mesure (ou une note), après la 1re.", 4000)
            return
        msg = getattr(ed, "last_message", "")
        ed.last_message = ""
        if not self.score_view.original_layout:
            msg += " Visible avec la mise en page d'origine (Affichage)."
        self.statusBar().showMessage(msg, 5000)

    def _measure_repeat(self, n: int):
        """Measure repeat sign on the selected measures (or that of the note)."""
        if not self._edit_op(self.editor.set_measure_repeat, n):
            self.statusBar().showMessage(
                "Mesure répétée : sélectionnez une ou plusieurs mesures (ou une note), après "
                + ("la 1re mesure." if n == 1 else "les deux premières mesures."), 4000)

    def _measures_menu(self):
        ed = self.editor
        cur = ed.selected_measures()
        if not cur:
            return
        menu = QMenu(self)
        nums = [self.project.score.parts[pi].measures[mi].number for pi, mi in cur]
        menu.addSection(f"{len(cur)} mesure(s) : {', '.join(nums[:8])}{'…' if len(nums) > 8 else ''}")
        self._lact(menu, "copy", "Copier les mesures", self.copy_passage)
        if ed.can_paste():
            self._lact(menu, "paste", "Coller à partir de cette mesure", self.paste_passage)
        menu.addSeparator()
        self._act(menu, "Transposer…", self.transpose_measures)
        self._act(menu, "Chiffrage à partir de la 1re mesure…", self.change_time)
        self._act(menu, "Supprimer les mesures\tSuppr", lambda: self._edit_op(ed.delete_measures))
        self._act(menu, "Vider (pauses de mesure)", lambda: self._edit_op(ed.clear_measures))
        self._act(menu, "Recalculer les ligatures", self.rebeam)
        first_ = min(mi for _, mi in cur)
        has_br = any(first_ < len(p.measures) and (p.measures[first_].new_system or p.measures[first_].new_page)
                     for p in self.project.score.parts)
        a = self._lact(menu, "line_break", "Retirer le saut de ligne avant la mesure" if has_br
                       else "Saut de ligne avant la mesure", self.toggle_line_break)
        a.setEnabled(first_ > 0)
        rm = menu.addMenu("Mesure répétée (⁒)")
        first = min(mi for _, mi in cur)
        a = self._lact(rm, "mrepeat1", "Répète la mesure précédente", lambda: self._measure_repeat(1))
        a.setEnabled(first >= 1)
        a = self._lact(rm, "mrepeat2", "Répète les deux mesures précédentes", lambda: self._measure_repeat(2))
        a.setEnabled(first >= 2)
        if any(self.project.score.parts[pi].measures[mi].repeat_bars for pi, mi in cur):
            self._act(rm, "Retirer le signe (garder les notes)", lambda: self._edit_op(ed.set_measure_repeat, 0))
            self._act(rm, "Convertir en pauses de mesure", lambda: self._edit_op(ed.filter_delete, "mrepeat"))
        menu.addSeparator()
        self._lazy_filter_menu(menu.addMenu("Filtre"))
        menu.addSeparator()
        self._fill_edit_menu(menu.addMenu("Édition"), ctx=True)
        self._popup(menu)

    def transpose_measures(self):
        if not self.editor.selected_measures():
            return
        self.transpose()

    FILTERS = [("notes", "Notes"), ("rests", "Silences"), ("dynamics", "Nuances et soufflets"),
               ("texts", "Textes"), ("tempos", "Tempos"), ("slurs", "Liaisons de phrasé"), ("tuplets", "N-olets"),
               ("articulations", "Articulations"), ("breaths", "Respirations et césures"),
               ("fermatas", "Points d'orgue")]

    def _lazy_filter_menu(self, menu):
        """Context menu filter: counted only when the submenu opens."""
        menu.addAction("…").setEnabled(False)

        def fill(m=menu):
            if m.property("filled"):
                return
            m.setProperty("filled", True)
            m.clear()
            self._filter_menu(m)
        menu.aboutToShow.connect(fill)

    def _filter_menu(self, menu):
        """Filter in the manner of Dorico: keep one category of elements of the selection (passage or
        measures) to modify it, or delete it."""
        ed = self.editor
        from . import menus as M
        M.header(menu, "Sélectionner seulement")
        for key, label in self.FILTERS[:3] + [("grace", "Notes ornementales"), ("cues", "Répliques (petites notes)"),
                                              ("mrepeat", "Mesures répétées (⁒)"),
                                              ("slurs", "Liaisons de phrasé"), ("articulations", "Articulations"),
                                              ("breaths", "Respirations et césures"), ("fermatas", "Points d'orgue")]:
            n = len(ed.range_dynamic_ids()) if key == "dynamics" else ed.filter_count(key)
            a = self._act(menu, f"{label} ({n})", lambda _=False, k=key: self._filter_select(k))
            a.setEnabled(n > 0)
        vm = menu.addMenu("Voix")
        for v in (1, 2, 3, 4):
            n = ed.filter_count(f"voice{v}")
            a = self._act(vm, f"Voix {v} ({n})", lambda _=False, k=f"voice{v}": self._filter_select(k))
            a.setEnabled(n > 0)
        # deletion: in a submenu with a red bin (same labels as above: a click there deleted the dynamics
        # instead of selecting them)
        from .icons import flat_icon
        bin_ = flat_icon("trash", "#e05545")
        menu.addSeparator()
        menu_del = menu.addMenu("Supprimer de la sélection")
        if bin_ is not None:
            menu_del.setIcon(bin_)
        for key, label in self.FILTERS + [("grace", "Notes ornementales"), ("cues", "Répliques (→ silences)"),
                                          ("mrepeat", "Mesures répétées (→ pauses de mesure)")]:
            if key == "rests":
                continue
            n = ed.filter_count(key)
            a = self._act(menu_del, f"{label} ({n})", lambda _=False, k=key: self._filter_delete(k))
            a.setEnabled(n > 0)
            if bin_ is not None:
                a.setIcon(bin_)
        dv = menu_del.addMenu("Voix")
        if bin_ is not None:
            dv.setIcon(bin_)
        for v in (2, 3, 4):
            n = ed.filter_count(f"voice{v}")
            a = self._act(dv, f"Voix {v} ({n})", lambda _=False, k=f"voice{v}": self._filter_delete(k))
            a.setEnabled(n > 0)
            if bin_ is not None:
                a.setIcon(bin_)
        n = ed.filter_count("dynamics")
        if n:
            menu.addSection("Modifier")
            dm = menu.addMenu("Remplacer les nuances par…")
            from .. import dictionaries as dic
            for v in dic.load().get("dynamics", []):
                self._act(dm, v, lambda _=False, v=v: self._filter_set_dynamic(v))

    def _tremolo_pair_menu(self, menu, e=None):
        """Tremolo between the selected note and the next one (two notes of the same value, displayed
        with the doubled value, total duration unchanged)."""
        menu.setToolTipsVisible(True)
        for k, lbl in ((1, "1 barre"), (2, "2 barres"), (3, "3 barres"), (0, "Retirer")):
            a = self._act(menu, lbl, lambda _=False, k=k: self._tremolo_pair(k), checkable=e is not None and k > 0)
            if e is not None and k > 0:
                a.setChecked(bool(e.tremolo_pair) and int(e.tremolo or 0) == k)
            a.setToolTip("Saisir deux notes de même valeur (deux noires pour un trémolo d'une blanche), "
                         "sélectionner la première, puis choisir le nombre de barres.")

    def _tremolo_pair(self, k):
        if self.run(self.editor.set_tremolo_pair, k) is False:
            self.statusBar().showMessage(
                "Trémolo entre deux notes : sélectionnez la première de deux notes de même valeur, dans la même "
                "mesure et la même voix (deux noires pour un trémolo d'une blanche).", 6000)

    def _filter_select(self, key):
        crashlog.breadcrumb(f"filtre : sélectionner {key}")
        n = self.editor.filter_select(key)
        self._show_selection(False)
        if key == "mrepeat":
            self.statusBar().showMessage(f"{n} mesure(s) répétée(s) sélectionnée(s) : clic droit → Mesure répétée → "
                                         "Convertir en pauses de mesure, ou « Vider ».", 6000)
            return
        if key == "dynamics":
            self.statusBar().showMessage(f"{n} nuance(s) et soufflet(s) sélectionné(s) : Suppr pour les supprimer, "
                                         "une nuance de la palette (ou double-clic) pour remplacer les nuances.", 6000)
            return
        if key == "breaths":
            self.statusBar().showMessage(f"{n} respiration(s) et césure(s) sélectionnée(s) : Suppr pour les "
                                         "supprimer (les notes restent).", 6000)
            return
        if key == "slurs":
            self.statusBar().showMessage(f"{n} liaison(s) de phrasé sélectionnée(s) : Suppr pour les supprimer ; "
                                         "Alt+Maj+← → pour allonger ou raccourcir la première.", 6000)
            return
        self.statusBar().showMessage(f"{n} élément(s) sélectionné(s) : les modifications (durée, altération, "
                                     "articulation, nuance, Suppr…) s'appliquent à tous.", 6000)

    def _filter_delete(self, key):
        crashlog.breadcrumb(f"filtre : supprimer {key}")
        n = self._edit_op(self.editor.filter_delete, key)
        if n:
            self.statusBar().showMessage("Éléments supprimés de la sélection.", 4000)

    def _filter_set_dynamic(self, value):
        ed = self.editor
        if ed.filter_select("notes"):
            # one dynamic per event that had one; otherwise on the first
            self.run(ed.set_dynamic, value)

    def edit_filter(self):
        ed = self.editor
        if not (ed.selected_measures() or ed.is_multi()):
            self.statusBar().showMessage("Filtre : sélectionnez d'abord un passage (Maj+clic) ou des mesures "
                                         "(double-clic, puis Maj+← →).", 5000)
            return
        menu = QMenu(self)
        self._filter_menu(menu)
        self._popup(menu)

    def duplicate_to(self, pi, mi, pos, after_id, near_id=None):
        sd = self.editor.selected_direction()
        if sd is not None:
            if sd[2].kind == "wedge":
                self.statusBar().showMessage("Alt+clic : les soufflets ne se copient pas ainsi.", 4000)
                return
            if self.editor.duplicate_direction_at(pi, mi, near_id or after_id):
                self._dir_display = None
                self.statusBar().showMessage("Indication copiée (Alt+clic pour la copier encore).", 3000)
                self._after_edit()
            return
        if not self.editor.current() or self.editor.current()[2] is None:
            self.statusBar().showMessage("Alt+clic : sélectionnez d'abord l'élément à copier.", 4000)
            return
        if self.editor.duplicate_at(pi, mi, pos, after_id):
            self.statusBar().showMessage("Élément copié.", 3000)
            self._after_edit()

    def _page_double_click(self, eid):
        self._dir_display = None
        self.select(eid, scroll_score=True, from_page=True)
        if self.editor.selected_direction() is not None:
            self.edit_selected_text()

    def _page_alt_click(self, x, y):
        """Alt+click on the original: copy at the clicked measure, staff and pitch."""
        sc = self.project.score
        page = self.current_page
        if page is None:
            return
        best = None
        for pi, part in enumerate(sc.parts):
            for mi, m in enumerate(part.measures):
                bb = m.bbox
                if bb is not None and bb.page == page.index and bb.x <= x <= bb.x + bb.w:
                    # in the measure, or above / below (notes on ledger lines)
                    dist = max(0.0, bb.y - y, y - (bb.y + bb.h))
                    cy = bb.y + bb.h / 2
                    key = (dist, abs(cy - y))
                    if best is None or key < best[0]:
                        best = (key, pi, mi)
        if best is None or best[0][0] > 4 * (page.staff_space or 20):
            return
        _, pi, mi = best
        m = sc.parts[pi].measures[mi]
        pos = None
        staff = min(page.staves, key=lambda st: abs((st.lines[0] + st.lines[-1]) / 2 - y), default=None)
        if staff is not None:
            top, bot = staff.lines[0], staff.lines[-1]
            if bot > top:
                pos = round((bot - y) / ((bot - top) / 8))
        after = None
        for e in m.events:
            if e.bbox is not None and e.bbox.x + e.bbox.w / 2 < x:
                after = e.element_ids()[0]
        if self.editor.selected_barline() is not None:
            self.insert_barline_at(pi, mi, after)
            return
        self.duplicate_to(pi, mi, pos, after)


    def _score_layout_dialog(self, lay):
        """Full score before reading: instruments window connected to the staves of the first page
        (None: staves not located, old window)."""
        pr = self.project
        if not getattr(lay, "boxes", None) or getattr(lay, "page", -1) < 0 or not lay.specs:
            return None
        from .page_viewer import PageViewer, gray_to_qimage
        from .system_instruments import ScoreInstrumentsDialog
        pages = list(pr.pages)
        viewer = PageViewer(lambda i: gray_to_qimage(pr.load_page_gray(pages[i])), len(pages), lay.page,
                            header=False)   # zoom at the bottom, as in Corrections mode
        return ScoreInstrumentsDialog(self, lay.specs, lay.reason, viewer, lay.page, lay.boxes,
                                      doubts=getattr(lay, "doubts", None) or [],
                                      absent=getattr(lay, "absent", None))

    def _page_preview_args(self) -> dict:
        """Preview of the pages for a settings window (full-score instruments)."""
        pr = self.project
        if pr is None or not pr.pages:
            return {}
        from .page_viewer import gray_to_qimage
        pages = list(pr.pages)
        start = pages.index(self.current_page) if self.current_page in pages else 0
        return {"page_loader": lambda i: gray_to_qimage(pr.load_page_gray(pages[i])),
                "page_count": len(pages), "page_start": start}

    def _ask_layout_before_reading(self, force_dialog: bool = False, kind: str = "") -> bool:
        """Before the first reading: separate part (and number of staves of the instrument) or full
        score (instruments)? Returns False if cancelled. A single instrument detected: no window."""
        pr = self.project
        if (pr.score.kind or pr.score.parts) and not force_dialog:
            return True
        lay = getattr(self, "_detected_layout", None) if force_dialog else None
        if lay is None:
            def job():
                lay_ = pr.detect_layout()
                return lay_, (pr.detect_profile() if not pr.score.quality else None)
            lay, prof = self.run_waiting(job, "Détection des portées et des instruments…")
            if prof is not None and not pr.score.quality:
                pr.set_profile(*prof)
        self._detected_layout = lay
        if lay.kind == "part" and not force_dialog:
            pr.set_layout("part", None, lay.staves)
            return True
        if lay.kind == "score" and not force_dialog and not kind and not getattr(lay, "doubts", None) \
                and lay.specs and getattr(lay, "boxes", None) and len(lay.specs) == len(lay.boxes):
            # no doubt about the staves and instruments: direct reading
            pr.set_layout("score", lay.specs, 0)
            self._remember_detected(lay)
            self.statusBar().showMessage(
                f"Conducteur : {len(lay.specs)} instruments reconnus sans doute "
                "(mode 2. Reconnaissance, avant la lecture, pour les vérifier).", 10000)
            return True
        dlg = self._score_layout_dialog(lay) if (kind or lay.kind) == "score" else None
        if dlg is None:
            dlg = InstrumentsDialog(self, kind or lay.kind, lay.specs, lay.reason, lay.staves,
                                    **self._page_preview_args())
        if dlg.exec() != QDialog.Accepted:
            return False
        self._store_staff_edits(dlg)
        kind, specs = dlg.result_layout()
        pr.set_layout(kind, specs if kind == "score" else None, dlg.staves())
        if kind == "score" and hasattr(dlg, "staff_edits") and specs:
            # input kept: the window reuses it if it comes back
            pr.remember_layout(dlg.staff_edits()[0], dlg.n_staves, specs)
        if kind == "part":
            self.statusBar().showMessage(f"Partie séparée. Profil : {self._profile_text()} "
                                         "(Apprentissage ▸ Profil pour le changer).", 8000)
        return True

    def _remember_detected(self, lay):
        """Instruments detected without doubt (direct reading): kept like those validated in the
        window (a complete re-read starts again from this list)."""
        try:
            if lay is not None and lay.specs and not (self.project.score.layout_choices or {}).get("specs"):
                self.project.remember_layout(int(getattr(lay, "page", 0) or 0),
                                             len(getattr(lay, "boxes", []) or []), lay.specs)
        except Exception:  # noqa: BLE001 — simple memorisation
            pass

    def _store_staff_edits(self, dlg):
        """Staves added / deleted in the full-score window: stored on the analysed page (a staff
        added then deleted disappears)."""
        if not hasattr(dlg, "staff_edits"):
            return
        pr = self.project
        pg_, add_, rem_ = dlg.staff_edits()
        pages_ = list(pr.pages)
        if not (0 <= pg_ < len(pages_)) or not (add_ or rem_):
            return
        page = pages_[pg_]
        man = list(getattr(page, "manual_staves", None) or []) + add_
        keep_rem = []
        for r in rem_:
            cy = lambda b: (b[1] + b[3]) / 2  # noqa: E731
            hit = [m for m in man if r[1] <= cy(m) <= r[3]]
            if hit:
                man = [m for m in man if m not in hit]   # staff added by hand, removed
            else:
                keep_rem.append(r)
        page.manual_staves = man
        page.removed_staves = list(getattr(page, "removed_staves", None) or []) + keep_rem
        pr.modified = True

    def _reread_keeping_systems(self, page, plan=None, snap=None, n0=None):
        """Re-read of a page whose systems were changed by hand: the systems that did not change get
        back their measures (corrections included) once the reading is over (_restore_kept_systems);
        the undo steps of the reading are merged into the one of the change of systems. plan: the
        unchanged systems (system_edits.skip_plan), whose notes are not read again (faster); if one of
        them cannot be put back, the whole page is read again."""
        from .. import system_edits as SE
        if snap is None:
            try:
                snap = SE.page_snapshot(self.project.score, page)
            except Exception:  # noqa: BLE001 — re-read without keeping the corrections
                traceback.print_exc()
                snap = None
        if snap is None:
            plan = None
        page.skip_systems = list(plan or [])
        if not hasattr(self, "_keep_systems"):
            self._keep_systems = {}
        if snap is not None and "checks" not in snap:
            # checks of the staff assignment: kept for the systems that do not change (_restore_kept_systems)
            snap["checks"] = [list(e) for e in (getattr(page, "checked_cells", None) or [])]
        self._keep_systems[page.index] = (snap, len(self.editor.undo_stack) if n0 is None else n0, len(plan or []))
        self._reread_t0 = __import__("time").time()
        self._skip_read_undo = True
        self.statusBar().showMessage(f"Relecture de la page {page.index + 1} avec les systèmes corrigés…", 6000)
        self.read_pages([page])
        self.__dict__.pop("_skip_read_undo", None)
        if self.bg is None:
            self._keep_systems.pop(page.index, None)   # reading not started
            page.skip_systems = []
        self._update_launch()

    def _restore_kept_systems(self, idx):
        """End of the re-read of pages whose systems were changed by hand: unchanged systems back
        as they were, a single undo step."""
        keep = getattr(self, "_keep_systems", None) or {}
        pages = list(self.project.pages)
        if not idx:
            for p_ in pages:   # (reading cancelled: no system left aside for the next reading)
                if getattr(p_, "skip_systems", None):
                    p_.skip_systems = []
        if not keep:
            return
        from .. import system_edits as SE
        for i in idx:
            ent = keep.pop(i, None)
            if ent is None or not (0 <= i < len(pages)):
                continue
            snap, n0, n_skip = (tuple(ent) + (0,))[:3]
            pages[i].skip_systems = []
            n = 0
            if snap is not None:
                try:
                    n = SE.restore_unchanged(self.project.score, pages[i], snap)
                except Exception:  # noqa: BLE001
                    traceback.print_exc()
            try:
                from ..crashlog import log as _log
                _log(f"relecture des systèmes modifiés, page {i + 1} : {n_skip} système(s) non relu(s), {n} remis "
                     f"en place ; {__import__('time').time() - getattr(self, '_reread_t0', 0):.1f} s")
            except Exception:  # noqa: BLE001
                pass
            from ..shared_staves import restore
            restore(self.project.score, [i])
            if n < n_skip and snap is not None:
                # a system not re-read could not be put back (measures changed since): whole page read again
                from PySide6.QtCore import QTimer as _QT
                page_ = pages[i]
                self.statusBar().showMessage(f"Page {i + 1} : relecture complète (un système inchangé n'a pas pu "
                                             "être remis en place)…", 8000)
                _QT.singleShot(0, lambda p_=page_, s_=snap, k_=n0: self._reread_keeping_systems(p_, None, s_, k_))
                continue
            if snap is not None:
                self._restore_checks(pages[i], snap)
            st = self.editor.undo_stack
            if 0 < n0 <= len(st):
                del st[n0:]    # one Ctrl+Z: back to before the change of systems
            self._update_undo_state()
            self._systems_msg = (f"Page {i + 1} relue avec les systèmes corrigés" +
                                 (f" : {n} système(s) inchangé(s) gardent leurs corrections" if n else "") +
                                 " (Ctrl+Z pour revenir en arrière).")
            self.statusBar().showMessage(self._systems_msg, 10000)

    @staticmethod
    def _restore_checks(page, snap):
        """After the re-read of the changed systems: the checks made on the systems that did not change
        (cells checked in the overview) are kept; "Page checked" too when no system of the page is left
        uncertain."""
        old = snap.get("checks") or []
        kept = snap.get("kept") or {}
        if not old:
            return
        cc = [list(e) for e in (getattr(page, "checked_cells", None) or [])]
        for e in old:
            if len(e) != 2:
                continue
            if e[0] == -1:
                if not getattr(page, "uncertain_systems", None) and e not in cc:
                    cc.append(list(e))
            elif e[0] in kept:
                e2 = [kept[e[0]], e[1]]
                if e2 not in cc:
                    cc.append(e2)
        page.checked_cells = cc

    def realign_on_systems(self):
        """Edit ▸ Staves ▸ Realign the parts on the systems: the measures of each column come back to the
        same system of the page in every part (parts shifted by a re-cut system)."""
        pr = self.project
        if pr is None or not pr.score.parts:
            return
        from .. import system_align
        if not system_align.on_systems(pr.score):
            self.statusBar().showMessage("Réalignement sur les systèmes : conducteur ou instrument sur plusieurs portées "
                                         "seulement.", 5000)
            return
        if not system_align.misaligned_columns(pr.score, list(pr.pages)) \
                and not system_align.shifted_columns(pr.score, list(pr.pages)):
            self.statusBar().showMessage("Les parties sont déjà alignées sur les systèmes.", 5000)
            return
        self.editor._snapshot("Réaligner les parties sur les systèmes")
        n = pr.realign_systems()
        self._after_edit()
        self.statusBar().showMessage(f"Parties réalignées sur les systèmes ({n} mesure(s) décalée(s) remises en "
                                     "place).", 8000)

    def shift_measures(self):
        """Edit ▸ Shift measures: the content of the selected parts (notes or measures of one or
        several parts) moves back or forward by n measures from the first selected measure; the
        other parts do not move."""
        from PySide6.QtWidgets import (QButtonGroup, QDialog, QDialogButtonBox, QLabel, QRadioButton, QSpinBox,
                                       QVBoxLayout)
        ed = self.editor
        tgt = ed.shift_target()
        if tgt is None:
            self.statusBar().showMessage("Décaler les mesures : sélectionnez d'abord une note ou une mesure (Ctrl+clic "
                                         "ou Maj+clic dans d'autres parties pour en décaler plusieurs).", 6000)
            return
        pis, mi = tgt
        sc = self.project.score
        names = ", ".join(sc.parts[pi].full_name() for pi in pis)
        num = sc.parts[pis[0]].measures[mi].number
        dlg = QDialog(self)
        dlg.setWindowTitle("Décaler les mesures")
        lay = QVBoxLayout(dlg)
        lab = QLabel(f"<b>{names}</b><br>à partir de la mesure {num} :")
        lab.setTextFormat(Qt.RichText)
        lay.addWidget(lab)
        spin = QSpinBox()
        spin.setRange(1, 999)
        spin.setValue(1)
        spin.setSuffix(" mesure(s)")
        lay.addWidget(spin)
        r1 = QRadioButton("Vers la droite : insérer des mesures de pause avant cette mesure")
        r2 = QRadioButton("Vers la gauche : supprimer les mesures qui précèdent cette mesure")
        r1.setChecked(True)
        grp = QButtonGroup(dlg)
        grp.addButton(r1)
        grp.addButton(r2)
        lay.addWidget(r1)
        lay.addWidget(r2)
        note = QLabel("Les autres parties ne bougent pas ; les parties sont complétées en fin par des pauses.")
        note.setWordWrap(True)
        note.setStyleSheet("color:gray;")
        lay.addWidget(note)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        if dlg.exec() != QDialog.Accepted:
            return
        n = spin.value() if r1.isChecked() else -spin.value()
        if n < 0:
            if mi + n < 0:
                QMessageBox.warning(self, "Décaler les mesures", f"Il n'y a que {mi} mesure(s) avant la mesure {num}.")
                return
            lost = [(pi, k) for pi in pis for k in range(mi + n, mi)
                    if any(not e_.is_rest for e_ in sc.parts[pi].measures[k].events)]
            if lost and ask(
                    self, "Décaler les mesures",
                    f"{len(lost)} des mesures supprimées contiennent des notes. Les supprimer quand même ?", yes="Supprimer quand même", no="Annuler", danger=True) \
                    != QMessageBox.Yes:
                return
        if self._edit_op(ed.shift_measures, pis, mi, n):
            self.project.modified = True
            if self.rebuilt_conductor():
                # rebuilt full score: alignment measures redone from the markers
                try:
                    self.project.arrange_parts()
                except Exception:  # noqa: BLE001
                    traceback.print_exc()
                self.refresh()
            self._update_title()
            self.statusBar().showMessage(
                f"{names} : musique décalée de {abs(n)} mesure(s) vers la {'droite' if n > 0 else 'gauche'} à partir "
                f"de la mesure {num}.", 6000)

    # ------------------------------------------------ display: full score or one part
    def view_entries(self) -> list:
        """"View" list of Corrections mode: [(label, part identifiers or None for the full score)].
        Parts in sequence: one entry per part (group of pages); full score: one per instrument
        (divisi staves and 2nd staff of a piano included)."""
        pr = self.project
        sc = pr.score
        if len(sc.parts) < 2:
            return []
        out = [("Conducteur", None)]
        if pr.is_parts():
            seen: dict = {}
            for p in sc.parts:
                g = getattr(p, "group", "")
                if g not in seen:
                    seen[g] = len(out)
                    out.append((p.full_name(), [p.id]))
                else:
                    out[seen[g]][1].append(p.id)
            return out
        from ..layout import is_extra_staff
        for p in sc.parts:
            if len(out) > 1 and (is_extra_staff(p.name) or " portée " in p.name):
                out[-1][1].append(p.id)
            else:
                out.append((p.full_name(), [p.id]))
        return out

    def set_view(self, ids):
        """Displays the full score (ids None) or only the given part (identifiers of its staves)."""
        pr = self.project
        ids = list(ids) if ids else None
        if pr.is_parts() and not self.rebuilt_conductor():
            before = self.overview()
            if ids is None:
                self._view_ids = None
                self._overview_changed(before)
                self.set_rebuild_conductor(True)
                self._sync_view_combo()
                return
            # parts displayed separately: the page of the part
            pi = next((k for k, p in enumerate(pr.score.parts) if p.id in ids), None)
            gid = getattr(pr.score.parts[pi], "group", "") if pi is not None else None
            page = next((pg for pg in sorted(pr.pages, key=lambda q: q.index)
                         if pr.group_of_page().get(pg.index) == gid), None)
            self._view_ids = ids
            self._overview_changed(before)
            if page is not None and page is not self.current_page:
                self.show_page(page)
            self._window = None
            self.refresh()
            self._sync_view_combo()
            return
        if ids == getattr(self, "_view_ids", None):
            return
        before = self.overview()
        self._view_ids = ids
        self._overview_changed(before)
        self._window = None
        self._force_scroll_sync = True
        if ids:
            # the original: the page of the chosen part (at the current measure)
            try:
                sc_ = pr.score
                ks = [k for k, p in enumerate(sc_.parts) if p.id in ids]
                loc = self.editor.current()
                here = self.current_page.index if self.current_page is not None else -1
                mi0 = loc[1] if loc else 0 if pr.is_parts() else min(
                    (j for p in sc_.parts for j, m in enumerate(p.measures)
                     if m.bbox is not None and m.bbox.page == here), default=0)
                if loc and loc[0] not in ks and ks:
                    # selection in another part: at the same measure of the chosen part (otherwise the
                    # original went back to the page of the selection)
                    ms_ = sc_.parts[ks[0]].measures
                    ev_ = ms_[mi0].events[0] if mi0 < len(ms_) and ms_[mi0].events else None
                    self.editor.select(ev_.element_ids()[0] if ev_ is not None and ev_.element_ids() else None)
                pg_ = None
                for k in ks:
                    ms_ = sc_.parts[k].measures
                    # (full score: a staff that is not printed at this place does not turn the page)
                    b_ = (None if pr.is_parts() else self._box_of_measure(k, mi0)) or next((ms_[j].bbox for j in list(range(min(mi0, len(ms_) - 1), -1, -1))
                               + list(range(mi0 + 1, len(ms_))) if 0 <= j < len(ms_) and ms_[j].bbox is not None),
                              None)
                    if b_ is not None:
                        pg_ = next((q for q in pr.pages if q.index == b_.page), None)
                        break
                if pg_ is not None and pg_ is not self.current_page:
                    self.show_page(pg_)
            except Exception:  # noqa: BLE001
                pass
        self.refresh()
        self._sync_view_combo()
        if ids:
            names = [p.full_name() for p in pr.score.parts if p.id in ids]
            self.statusBar().showMessage(f"Vue d'ensemble : {names[0] if names else ''} (W : conducteur).", 4000)
        else:
            self.statusBar().showMessage("Conducteur affiché (W sur une note : sa partie).", 4000)

    def toggle_view(self):
        """W key (like Dorico): from the full score to the part of the selected note, and back."""
        entries = self.view_entries()
        if not entries:
            return
        cur = getattr(self, "_view_ids", None)
        pr = self.project
        if pr.is_parts() and not self.rebuilt_conductor():
            cur = ["?"]   # a part is displayed: W shows the full score
        if cur:
            self.set_view(None)
            return
        loc = self.editor.current()
        pi = loc[0] if loc else None
        if pi is None:
            rg = self.editor.selected_part_range()
            pi = rg[0] if rg else None
        if pi is None:
            self.statusBar().showMessage("W : sélectionnez d'abord une note de la partie à afficher.", 4000)
            return
        pid = pr.score.parts[pi].id
        ids = next((e[1] for e in entries if e[1] and pid in e[1]), None)
        if ids:
            self.set_view(ids)

    def _sync_view_combo(self):
        cb = getattr(getattr(self, "edition_pane", None), "view_combo", None)
        if cb is None:
            return
        entries = self.view_entries()
        from ..i18n import LANG, tr
        from ..i18n_instruments import translate
        cb.blockSignals(True)
        try:
            cb.clear()
            for lab, ids in entries:
                # label in the interface language (the part identifiers stay the entry's data)
                cb.addItem(tr(lab) if ids is None else (translate(lab, LANG[0]) or lab), ids)
            cur = getattr(self, "_view_ids", None)
            pr = self.project
            if pr.is_parts() and not self.rebuilt_conductor():
                shown = self._score_parts() or []
                ids_ = {pr.score.parts[k].id for k in shown}
                k = next((i for i, (_, e) in enumerate(entries) if e and ids_ & set(e)), 0)
            else:
                k = next((i for i, (_, e) in enumerate(entries) if e == cur), 0) if cur else 0
            cb.setCurrentIndex(k)
        finally:
            cb.blockSignals(False)
        lab_ = getattr(self.edition_pane, "view_label", None)
        for w_ in (cb, lab_):
            if w_ is not None:
                w_.setVisible(bool(entries))

    # ------------------------------------------------ rehearsal marks (letters, digits, numbers)
    # ------------------------------------------------- changes of movement
    def _movement_measure(self):
        """Measure where the change of movement goes: after the selected barline, otherwise the
        measure of the selection (note, measure, change of movement)."""
        ed = self.editor
        bl = ed.selected_barline()
        if bl is not None:
            return bl[1] + 1
        sd = ed.selected_direction()
        if sd is not None:
            return sd[1]
        loc = ed.current()
        if loc:
            return loc[1]
        ms = ed.selected_measures() or []
        return ms[0][1] if ms else None

    def insert_movement(self):
        """Barline ▸ Change of movement: the measure after the barline starts a new movement, with its
        title; the movements of the Export mode follow the score."""
        from .. import movements
        sc = self.project.score
        mi = self._movement_measure()
        n = len(sc.parts[0].measures) if sc.parts else 0
        if mi is None or not (0 <= mi < n):
            self.statusBar().showMessage("Changement de mouvement : sélectionnez une barre de mesure (ou une note "
                                         "de la première mesure du mouvement).", 5000)
            return
        cur = movements.at(sc, mi)
        num = sc.parts[0].measures[mi].number
        secs = movements.sections(sc)
        k = sum(1 for x in secs if x["start"] < mi) if secs else (1 if mi > 0 else 0)
        default = cur[1].value if cur is not None else f"Mouvement {k + 1}"
        title, ok = QInputDialog.getText(self, "Changement de mouvement",
                                         _tr(f"Titre du mouvement qui commence à la mesure {num} :"), text=default)
        if not ok:
            return
        first = None
        if mi > 0 and movements.at(sc, 0) is None:
            first, ok = QInputDialog.getText(self, "Changement de mouvement",
                                             "Titre du premier mouvement (mesure 1) :",
                                             text=movements.default_first_title(sc))
            if not ok:
                return
        if self._edit_op(self.editor.set_movement, mi, title, first):
            self.statusBar().showMessage("Changement de mouvement : les mouvements du mode Export suivent maintenant "
                                         "la partition (clic sur le titre puis Suppr pour le retirer).", 6000)

    def remove_movement(self):
        from .. import movements
        sc = self.project.score
        ed = self.editor
        sd = ed.selected_direction()
        mi = self._movement_measure()
        cur = (sd[0], sd[2]) if sd is not None and sd[2].kind == "movement" else \
            (movements.at(sc, mi) if mi is not None else None)
        if cur is None:
            self.statusBar().showMessage("Aucun changement de mouvement ici : cliquez sur le titre du mouvement "
                                         "ou sélectionnez la barre qui le précède.", 5000)
            return
        ed.select(cur[1].id)
        if self._edit_op(ed.delete):
            self.statusBar().showMessage("Changement de mouvement supprimé.", 4000)

    def edit_rehearsal(self):
        """Notation ▸ Rehearsal mark: letter, digit or measure number at the start of the measure of each
        selected part (one note or one measure per part)."""
        from PySide6.QtWidgets import QInputDialog
        ed = self.editor
        sd = ed.selected_direction()
        if sd is not None and sd[2].kind == "rehearsal":
            # selected rehearsal mark (clicked): modified or removed
            pi_, mi_, dr_ = sd
            val, ok = QInputDialog.getText(self, "Repère", "Repère (vide : retirer le repère) :", text=dr_.value)
            if ok and self._edit_op(ed.set_rehearsal, {pi_: mi_}, val):
                self.project.modified = True
                self._update_title()
                self.refresh()
            return
        tg = ed.align_targets()
        bl = ed.selected_barline()
        if bl is not None:
            # selected barline: the mark at the start of the following measure
            pb, mb = bl
            sc_ = self.project.score
            shown_ = getattr(self, "_parts_shown", None)
            # the barline crosses all displayed staves: the mark in each one
            ks_ = list(shown_) if shown_ is not None else list(range(len(sc_.parts)))
            if pb not in ks_:
                ks_ = [pb]
            tg = {k: mb + 1 for k in ks_ if 0 <= k < len(sc_.parts) and mb + 1 < len(sc_.parts[k].measures)}
            if not tg:
                self.statusBar().showMessage("Repère : la barre finale n'est suivie d'aucune mesure.", 5000)
                return
        if not tg:
            self.statusBar().showMessage("Repère : sélectionnez une note, une mesure ou une barre de mesure (Ctrl+clic dans d'autres "
                                         "parties pour y poser le même repère).", 6000)
            return
        sc = self.project.score
        cur = ""
        for pi, mi in tg.items():
            cur = next((d.value for d in sc.parts[pi].measures[mi].directions if d.kind == "rehearsal"), "") or cur
        clear = None
        if sc.kind == "score" and len(sc.parts) > 1:
            # full score: the mark is a system mark, written once above the top staff (displayed); the same
            # measure loses it in the other staves
            shown_ = getattr(self, "_parts_shown", None)
            ks_ = sorted(k for k in (shown_ if shown_ is not None else range(len(sc.parts)))
                         if 0 <= k < len(sc.parts))
            mi0 = tg[min(tg)]
            top = ks_[0] if ks_ else min(tg)
            if mi0 < len(sc.parts[top].measures):
                clear = {k: mi0 for k in range(len(sc.parts)) if k != top and mi0 < len(sc.parts[k].measures)}
                tg = {top: mi0}
        names = ", ".join(f"{sc.parts[pi].full_name()} (mes. {sc.parts[pi].measures[mi].number})"
                          for pi, mi in sorted(tg.items()))
        val, ok = QInputDialog.getText(self, "Repère", f"{names}\n\nRepère (lettre « A », chiffre « 12 », numéro "
                                       "de mesure) — vide : retirer le repère :", text=cur)
        if not ok:
            return
        if self._edit_op(ed.set_rehearsal, tg, val, clear):
            self.project.modified = True
            self._update_title()
            self.refresh()

    def align_on_rehearsals(self):
        """Edit ▸ Align the parts on the rehearsal marks: each mark (same text in at least two parts)
        falls in the same measure of all these parts."""
        from PySide6.QtWidgets import (QButtonGroup, QDialog, QDialogButtonBox, QLabel, QRadioButton,
                                       QVBoxLayout)
        ed = self.editor
        marks = {k: v for k, v in ed.rehearsal_marks().items() if len(v) >= 2}
        if not marks:
            QMessageBox.information(self, "Aligner sur les repères",
                                    "Aucun repère commun à deux parties : posez-en d'abord (Notation ▸ Repère…), "
                                    "le même texte dans chaque partie.")
            return
        off = [k for k, v in marks.items() if len(set(v.values())) > 1]
        dlg = QDialog(self)
        dlg.setWindowTitle("Aligner les parties sur les repères")
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel(f"{len(marks)} repère(s) commun(s), dont {len(off)} à aligner : "
                             + ", ".join(sorted(marks)[:20])))
        r1 = QRadioButton("Sur la partie la plus avancée : mesures de pause ajoutées avant le repère dans les autres")
        r2 = QRadioButton("Sur la partie la moins avancée : mesures retirées avant le repère dans les autres "
                          "(de préférence des mesures de silence)")
        r1.setChecked(True)
        grp = QButtonGroup(dlg)
        grp.addButton(r1)
        grp.addButton(r2)
        lay.addWidget(r1)
        lay.addWidget(r2)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        if not off:
            QMessageBox.information(self, "Aligner sur les repères", "Les repères sont déjà alignés.")
            return
        if dlg.exec() != QDialog.Accepted:
            return
        mode = "insert" if r1.isChecked() else "delete"
        try:
            done, moved, lost = ed.align_on_marks(mode)
        except Exception as ex:  # noqa: BLE001
            traceback.print_exc()
            QMessageBox.warning(self, "Aligner sur les repères", f"Opération impossible : {ex}")
            return
        if not moved:
            self.statusBar().showMessage("Rien à changer.", 4000)
            return
        self._after_edit()
        self.project.modified = True
        if self.rebuilt_conductor():
            try:
                self.project.arrange_parts()
            except Exception:  # noqa: BLE001
                traceback.print_exc()
        self._update_title()
        self.refresh()
        msg = (f"{done} repère(s) aligné(s) : {moved} mesure(s) "
               f"{'ajoutée(s)' if mode == 'insert' else 'retirée(s)'}")
        if lost:
            msg += f", dont {lost} avec des notes (Ctrl+Z pour annuler)"
        self.statusBar().showMessage(msg + ".", 8000)

    def align_parts_on_selection(self):
        """Edit ▸ Realign the parts: one note selected in each part (Ctrl+click), at the same moment
        of the music; the parts are realigned so that these notes fall in the same measure."""
        from PySide6.QtWidgets import (QButtonGroup, QDialog, QDialogButtonBox, QLabel, QRadioButton,
                                       QVBoxLayout)
        ed = self.editor
        tg = ed.align_targets()
        if len(tg) < 2:
            self.statusBar().showMessage("Réaligner : sélectionnez une note dans chaque partie à recaler (clic sur la "
                                         "première, Ctrl+clic sur les autres), au même moment de la musique.", 7000)
            return
        sc = self.project.score
        rows = "<br>".join(f"{sc.parts[pi].full_name()} : mesure {sc.parts[pi].measures[mi].number}"
                           for pi, mi in sorted(tg.items()))
        dlg = QDialog(self)
        dlg.setWindowTitle("Réaligner les parties")
        lay = QVBoxLayout(dlg)
        lab = QLabel("Notes sélectionnées (elles tomberont dans la même mesure) :<br>" + rows)
        lab.setTextFormat(Qt.RichText)
        lay.addWidget(lab)
        r1 = QRadioButton("Sur la partie la plus avancée : mesures de pause ajoutées avant la note dans les autres")
        r2 = QRadioButton("Sur la partie la moins avancée : mesures retirées avant la note dans les autres "
                          "(de préférence des mesures de silence)")
        r1.setChecked(True)
        grp = QButtonGroup(dlg)
        grp.addButton(r1)
        grp.addButton(r2)
        lay.addWidget(r1)
        lay.addWidget(r2)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        if dlg.exec() != QDialog.Accepted:
            return
        mode = "insert" if r1.isChecked() else "delete"
        ops, lost = ed.align_plan(mode)
        if not ops:
            self.statusBar().showMessage("Les notes sélectionnées sont déjà dans la même mesure.", 5000)
            return
        if lost and ask(
                self, "Réaligner les parties",
                f"{lost} des mesures à retirer contiennent des notes (pas assez de mesures de silence avant les "
                "notes sélectionnées). Les retirer quand même ?", yes="Retirer quand même", no="Annuler", danger=True) != QMessageBox.Yes:
            return
        if self._edit_op(ed.apply_align, mode, ops):
            self.project.modified = True
            if self.rebuilt_conductor():
                try:
                    self.project.arrange_parts()
                except Exception:  # noqa: BLE001
                    traceback.print_exc()
                self.refresh()
            self._update_title()
            n = sum(op[2] if mode == "insert" else len(op[1]) for op in ops)
            self.statusBar().showMessage(
                f"Parties réalignées : {n} mesure(s) {'ajoutée(s)' if mode == 'insert' else 'retirée(s)'}.", 6000)

    def split_staff(self):
        """Edit ▸ Split the instruments of the selected staff: a staff is added below for the 2nd
        instrument."""
        if self.editor.current() is None and self.editor.selected_part_range() is None:
            self.statusBar().showMessage("Séparer les instruments : sélectionnez d'abord une note ou une mesure de "
                                         "la portée.", 5000)
            return
        loc = self.editor.current()
        pi = loc[0] if loc else self.editor.selected_part_range()[0]
        name = self.project.score.parts[pi].full_name()
        n_before = len(self.project.score.parts)
        if self.editor.split_part(pi):
            added = len(self.project.score.parts) - n_before
            # full-score parts: redone from the score (consistent re-read)
            self.project.specs = None
            self.project.modified = True
            self._update_title()
            self.refresh()
            names = [f"« {self.project.score.parts[pi + k].full_name()} »" for k in range(added + 1)]
            self.statusBar().showMessage(f"{name} séparé en {', '.join(names[:-1])} et {names[-1]}.", 6000)

    def _group_staves(self, symbol):
        """Measures ▸ Staff groups: the staves of the selection (measures or notes over several staves,
        Shift+click / Shift+↓) form a group."""
        if len(self.project.score.parts) < 2:
            self.statusBar().showMessage("Les groupes de portées concernent les conducteurs.", 4000)
            return
        if self.editor.selected_part_range() is None:
            self.statusBar().showMessage("Groupes de portées : sélectionnez d'abord des mesures sur les portées à "
                                         "grouper (clic sur une mesure, puis Maj+clic sur la dernière portée).", 6000)
            return
        if self.editor.group_selected_staves(symbol):
            self.project.modified = True
            self._update_title()
            self.refresh()
            self.statusBar().showMessage("Groupe de portées ajouté.", 3000)

    def _ungroup_staves(self):
        if self.editor.ungroup_selected_staves():
            self.project.modified = True
            self._update_title()
            self.refresh()
            self.statusBar().showMessage("Groupe de portées retiré.", 3000)
        else:
            self.statusBar().showMessage("Aucun groupe de portées dans la sélection.", 4000)

    def edit_staff_groups(self, staff_index=None):
        """Staff groups: brackets, braces and joined barlines."""
        sc = self.project.score
        if len(sc.parts) < 2:
            QMessageBox.information(self, "Groupes de portées",
                                    "Les groupes de portées concernent les conducteurs (plusieurs instruments).")
            return
        from .layout_dialogs import StaffGroupsDialog
        si = staff_index if isinstance(staff_index, int) and not isinstance(staff_index, bool) else None
        dlg = StaffGroupsDialog(self, sc.parts, sc.staff_groups, si)
        if dlg.exec() != QDialog.Accepted:
            return
        if self.editor.set_staff_groups(dlg.groups()):
            self.project.modified = True
            self._update_title()
            self.refresh()

    # ------------------------------------------------- apprentissage
    def _update_learning_menu(self):
        n = sum(1 for c in self.project.score.corrections if not c.get("learned") and "bbox" in c)
        self.learn_corr_act.setText(_tr(f"Intégrer les corrections de cette partition ({n})"))
        self.learn_corr_act.setEnabled(n > 0)

    def edit_profile(self):
        from .learning_dialogs import ProfileDialog
        sc = self.project.score
        detected = ""
        if self.project.pages:
            detected = self.project.detect_profile()[1]
        dlg = ProfileDialog(self, sc.kind or "part", sc.style or "modern", sc.quality or detected or "good", detected)
        if dlg.exec() != QDialog.Accepted:
            return
        kind, style, quality = dlg.values()
        if kind != (sc.kind or "part") and sc.parts:
            QMessageBox.information(self, "Profil", "Le type de partition a changé : relisez les pages pour "
                                    "l'appliquer (Reconnaissance ▸ Relire toute la partition).")
        sc.kind = kind
        self.project.set_profile(style, quality)
        self._update_title()
        self.statusBar().showMessage(f"Profil : {self._profile_text()}", 6000)

    def _profile_text(self):
        from ..quality import profile_label
        return profile_label(self.project.profile_key())

    def learn_corrections(self):
        from .. import learning as L
        key = self.project.profile_key()
        try:
            added, n = L.learn_from_corrections(self.project, key)
        except Exception as ex:  # noqa: BLE001
            traceback.print_exc()
            QMessageBox.warning(self, "Apprentissage", f"Échec : {ex}")
            return
        self.project.modified = True
        self._update_title()
        QMessageBox.information(self, "Apprentissage",
                                f"{n} correction(s) intégrée(s) au profil « {self._profile_text()} » : "
                                f"{added} exemple(s) ajouté(s).\n\nLes prochaines lectures de ce profil en "
                                "tiendront compte (Reconnaissance ▸ Relire toute la partition pour en profiter ici).")

    def _run_task(self, title, fn, *args, done=None, **kw):
        from .learning_dialogs import Worker
        dlg = QProgressDialog(_tr(title + "…"), _tr("Arrêter"), 0, 0, self)
        dlg.setWindowTitle(title)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        w = Worker(fn, *args, **kw)
        self._task = (w, dlg)

        def prog(a, b, m):
            if b:
                dlg.setMaximum(b)
                dlg.setValue(a)
            if m:
                dlg.setLabelText(m)

        def finished(res, err):
            dlg.close()
            w.wait()
            self._task = None
            if getattr(self, "_close_after_task", False):
                return
            if err:
                QMessageBox.critical(self, title, "Échec :\n\n" + err[-1500:])
            elif done:
                done(res)
        w.progress.connect(prog)
        w.done.connect(finished)
        dlg.canceled.connect(lambda: setattr(w, "cancel", True))
        w.start()

    def learn_reference(self):
        from .learning_dialogs import ReferenceDialog, describe_reference_result, learn_reference_task
        dlg = ReferenceDialog(self, self._last_dir())
        if dlg.exec() != QDialog.Accepted:
            return
        self._set_last_dir(dlg.pdf.text())
        self._run_task("Apprentissage", learn_reference_task, *dlg.values(),
                       done=lambda res: QMessageBox.information(self, "Apprentissage",
                                                                describe_reference_result(res)))

    def tune_profile(self):
        from .. import learning as L
        key = self.project.profile_key()
        pd = L.get_profile(key, create=False)
        n = len(pd.references) if pd else 0
        if not n:
            QMessageBox.information(self, "Réglage", f"Le profil « {self._profile_text()} » n'a pas encore de "
                                    "partition de référence.\nUtilisez Apprentissage ▸ Apprendre d'une partition "
                                    "de référence.")
            return
        minutes, ok = QInputDialog.getInt(self, "Réglage des seuils", f"{n} partition(s) de référence pour ce "
                                          "profil.\nDurée maximale du réglage (minutes) :", 15, 1, 240)
        if not ok:
            return

        def done(t):
            if t.get("error"):
                QMessageBox.information(self, "Réglage", t["error"])
                return
            msg = (f"Exactitude sur {t['docs']} partition(s) : {t['before']:.1%} → {t['after']:.1%}\n"
                   + ("Seuils modifiés : " + ", ".join(t["changed"]) if t["changed"]
                      else "Aucun réglage n'a amélioré le résultat."))
            QMessageBox.information(self, "Réglage", msg)
        self._run_task("Réglage des seuils", L.optimize_params, key, None, budget_s=minutes * 60, done=done)

    def manage_learning(self):
        from .learning_dialogs import LearningManager
        LearningManager(self, self._last_dir()).exec()

    def edit_dictionaries(self):
        if DictionariesDialog(self).exec() == QDialog.Accepted:
            self.statusBar().showMessage("Dictionnaires enregistrés. Relisez les pages pour les appliquer.", 6000)

    def _in_chord(self) -> bool:
        loc = self.editor.current()
        return bool(loc and loc[2] is not None and loc[3] is not None and len(loc[2].notes) > 1)

    def _goto(self, eid):
        if eid:
            self.select(eid)

    def edit_instrument_rules(self):
        from .rules_dialogs import InstrumentRulesDialog
        dlg = InstrumentRulesDialog(self, self.instrument_rules)
        if dlg.exec() == QDialog.Accepted:
            self.instrument_rules = dlg.result_rules()
            self.settings.setValue("instrument_rules", self.instrument_rules.to_json())
            self.statusBar().showMessage("Réglages enregistrés : ils s'appliquent aux prochaines lectures.", 4000)

    def _rules_off(self) -> set:
        v = str(self.settings.value("cond_rules_off", "") or "")
        return {x for x in v.split(",") if x}

    def _load_rules_off(self):
        from .. import conductor_rules
        conductor_rules.DISABLED.clear()
        conductor_rules.DISABLED.update(self._rules_off())

    def _exclusions(self) -> set:
        v = str(self.settings.value("exclude_objects", "") or "")
        return {x for x in v.split(",") if x}

    def open_logs(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        d = crashlog.log_dir()
        reports = sorted(f for f in os.listdir(d) if f.startswith("crash-")) if os.path.isdir(d) else []
        QMessageBox.information(
            self, "Journaux",
            f"Les journaux de PartiScan sont dans :\n{d}\n\n{len(reports)} rapport(s) de plantage"
            + (f", le dernier : {reports[-1]}" if reports else "") +
            ".\n\nIls contiennent les erreurs, les versions des logiciels et les dernières actions "
            "(aucun contenu de partition).")
        QDesktopServices.openUrl(QUrl.fromLocalFile(d))

    def report_error(self, message, path):
        """Python error intercepted: the user is warned, without closing PartiScan."""
        import time
        now = time.time()
        if now - getattr(self, "_last_error_box", 0) < 15:
            return
        self._last_error_box = now
        QTimer.singleShot(0, lambda: QMessageBox.warning(
            self, "Erreur",
            f"Une erreur interne s'est produite :\n{message[:300]}\n\nUn rapport a été enregistré :\n{path}\n\n"
            "Vous pouvez continuer ; enregistrez votre projet par précaution."))

    def run(self, op, *args):
        crashlog.breadcrumb(f"édition : {getattr(op, '__name__', op)} {args!r:.80}")
        if self.bg is not None:
            loc = self.editor.current()
            locked = self._bg_locked()
            try:
                m_ = self.project.score.parts[loc[0]].measures[loc[1]] if loc else None
            except (IndexError, TypeError):
                m_ = None
            if m_ is not None and m_.bbox is not None and m_.bbox.page in locked:
                self.statusBar().showMessage("Cette page est en cours de reconnaissance.", 4000)
                return
        bar_ok = (getattr(op, "__name__", "") in ("set_key", "set_time", "set_tone") and self.editor.attribute_target()) or \
            (getattr(op, "__name__", "") == "set_barline"
             and self.editor.selected_barline() is not None)
        if not self.editor.current() and not bar_ok:
            if getattr(op, "__name__", "") not in ("delete", "move_pitch", "remove_event", "undo", "redo"):
                self._set_pending(lambda: self.run(op, *args))
            else:
                self.statusBar().showMessage("Sélectionnez d'abord un élément de la partition.", 3000)
            return
        try:
            if getattr(op, "__name__", "") in MULTI_OPS and \
                    (self.editor.is_multi() or self.editor.selected_measures()):
                changed = self.editor.apply(op, *args)
            else:
                changed = op(*args)
        except Exception as ex:  # noqa: BLE001
            traceback.print_exc()
            QMessageBox.warning(self, "Édition", f"Opération impossible : {ex}")
            return
        msg_ = getattr(self.editor, "last_message", "")
        if msg_:
            self.editor.last_message = ""
            self.statusBar().showMessage(msg_, 5000)
        if changed and getattr(op, "__name__", "") in ("move_pitch", "move_chromatic", "set_accidental"):
            # pitch changed (arrows, accidental): the new note is heard (as a click on it)
            sel_ = self.editor.selection
            if sel_ and not self.editor.is_multi():
                QTimer.singleShot(0, lambda s_=sel_: self.audition(s_))
        if changed:
            self.project.modified = True
            self._update_title()
            from . import time_recheck
            time_recheck.check_edit(self)   # time signature changed: pages already read checked again
            self._refresh_fast()
            self._show_selection(True)
        return bool(changed)

    def _keypad_action(self, name):
        ed = self.editor
        table = {
            "dot": (ed.toggle_dot, 1), "ddot": (ed.toggle_dot, 2), "triplet": (ed.toggle_tuplet, 3, 2),
            "rest": (ed.toggle_rest,), "mrest": (ed.set_measure_rest,), "tie": (ed.toggle_tie,),
            "multirest": None,
            "sharp": (ed.set_accidental, "sharp"), "flat": (ed.set_accidental, "flat"),
            "natural": (ed.set_accidental, "natural"), "dsharp": (ed.set_accidental, "double-sharp"),
            "dflat": (ed.set_accidental, "flat-flat"), "noacc": (ed.set_accidental, None),
            "slur": None,
            "staccato": (ed.toggle_articulation, "staccato"), "accent": (ed.toggle_articulation, "accent"),
            "tenuto": (ed.toggle_articulation, "tenuto"), "marcato": (ed.toggle_articulation, "marcato"),
            "staccatissimo": (ed.toggle_articulation, "staccatissimo"), "voice4": (ed.set_voice, 4),
            "int3": (ed.add_interval, 3),
            "fermata": (ed.toggle_articulation, "fermata"), "voice1": (ed.set_voice, 1),
            "trill": (ed.toggle_articulation, "trill"), "trem1": (ed.set_tremolo, 1),
            "short_trill": (ed.toggle_articulation, "short_trill"),
            "trem2": (ed.set_tremolo, 2), "trem3": (ed.set_tremolo, 3), "notrem": (ed.set_tremolo, 0),
            "voice2": (ed.set_voice, 2), "voice3": (ed.set_voice, 3), "int2": (ed.add_interval, 2),
            "int4": (ed.add_interval, 4), "int7": (ed.add_interval, 7), "delete": (ed.delete,),
        }
        if name.startswith("dyn_"):
            self.run(ed.set_dynamic, name[4:])
        elif name == "nodyn":
            self.run(ed.set_dynamic, None)
        elif name in ("cresc", "dim"):
            self.wedge("crescendo" if name == "cresc" else "diminuendo")
        elif name in ("tempo", "technique", "freetext", "dyntext"):
            self._popup(self.text_menu({"freetext": "text"}.get(name, name)))
        elif name == "multirest":
            self.change_multirest()
        elif name == "slur":
            self.slur()
        elif name in table:
            fn, *args = table[name]
            self.run(fn, *args)
        else:
            self.run(ed.set_duration, name)

    # ------------------------------------------------- suppression
    def delete_selection(self, keep_rest: bool = False):
        ed = self.editor
        if ed.selected_measures():
            n = len({mi for _, mi in ed.selected_measures()})
            if self._edit_op(ed.delete_measures):
                self.statusBar().showMessage(f"{n} mesure(s) supprimée(s) dans toutes les portées (Ctrl+Z pour "
                                             "annuler ; clic droit ▸ Vider pour garder les mesures).", 5000)
            return
        if ed.selected_event_clef() is not None:
            if self._edit_op(ed.remove_event_clef):
                self.statusBar().showMessage("Changement de clé supprimé (les notes gardent leur place sur la "
                                             "portée).", 4000)
            return
        if ed.selected_mark() is not None:
            if ed.selected_mark()[0] == "tone":
                self.run(ed.remove_mark)   # (refused on a page being read)
                if ed.selected_mark() is None:
                    self.statusBar().showMessage("Changement de ton supprimé.", 3000)
            elif self._edit_op(ed.remove_mark):
                self.statusBar().showMessage("Signe supprimé.", 3000)
            return
        if ed.selected_barline() is not None:
            self.remove_selected_barline()
        elif ed.selected_tuplet() is not None:
            self._edit_op(ed.set_tuplet_ratio, None)
        elif ed.selected_spanner() is not None:
            if self._edit_op(ed.remove_spanner):
                self.statusBar().showMessage("Liaison supprimée.", 3000)
        elif ed.selected_attribute() is not None:
            kind, pi_, mi_ = ed.selected_attribute()
            ad = self._attr_display or {}
            clicked = int(ad.get("absmi", mi_)) if ad else mi_
            p_ = self.project.score.parts[pi_]
            reminder = kind in ("clef", "key") and clicked > mi_ and clicked < len(p_.measures) and \
                (p_.measures[clicked].new_system or p_.measures[clicked].new_page)
            if reminder:
                # clef / key signature restated at the start of a line (not a change): it only disappears with
                # the system break
                if self._edit_op(ed.remove_system_break, clicked):
                    self.statusBar().showMessage(
                        f"Clé de rappel en début de ligne : saut de système avant la mesure "
                        f"{p_.measures[clicked].number} supprimé.", 6000)
            elif not self._edit_op(ed.remove_attribute_change):
                self.statusBar().showMessage("La clé, l'armure ou le chiffrage du début ne se supprime pas : "
                                             "modifiez-le (double-clic).", 5000)
        else:
            self.run(ed.delete, keep_rest)

    def _edit_op(self, op, *args) -> bool:
        """Operation that does not go through a selected note (tuplet, key signature…)."""
        try:
            changed = op(*args)
        except Exception as ex:  # noqa: BLE001
            traceback.print_exc()
            QMessageBox.warning(self, "Édition", f"Opération impossible : {ex}")
            return False
        if changed:
            self._after_edit(fast=True)
        return bool(changed)

    # ------------------------------------------------- mode insertion
    def set_insert_mode(self, on: bool):
        ed = self.editor
        if on and not (ed.selection and ed.locate(ed.selection)):
            # no selection: start of the first measure of the displayed page
            sc = self.project.score
            pg = self.current_page.index if self.current_page else 0
            for p in sc.parts:
                m = next((m for m in p.measures if m.bbox and m.bbox.page == pg), p.measures[0] if p.measures else None)
                if m is not None:
                    ed.select(m.events[0].element_ids()[0] if m.events else m.id)
                    break
            else:
                self.statusBar().showMessage("Ouvrez d'abord une partition.", 3000)
                return
        self.insert_mode = on
        if not on:
            self.input_voice = 1
            self.rest_input = False
            self.grace_input = ""
        self.note_bar.set_insert_mode(on, self.input_dtype, self.input_dots, self.rest_input, self.grace_input)
        self.score_view.set_insert_mode(on, self.rest_input)
        self._update_palette()
        if on:
            self.statusBar().showMessage(
                "Mode insertion : durée 1-7 (ou la barre de gauche), point « . », lettres A-G : note après le "
                "curseur, Maj+lettre : ajout à l'accord, 0 ou R : silence, ←/→ : déplacer le curseur, "
                "Retour arrière : supprimer, Échap ou N : quitter.")
        else:
            self.statusBar().showMessage("Mode insertion terminé.", 3000)
        self._show_selection(False)
        self._update_caret()

    def _update_caret(self):
        if not self.insert_mode:
            self.score_view.set_caret(None)
            return
        loc = self.editor.locate(self.editor.selection) if self.editor.selection else None
        if not loc:
            self.score_view.set_caret(None)
            return
        pi, mi, e, _ = loc
        self.score_view.set_caret({"mi": mi, "si": pi} if e is None else {"id": e.element_ids()[0]})

    def _set_input_duration(self, dtype=None, dots=None):
        if dtype is not None:
            self.input_dtype = dtype
            self.input_dots = 0
        if dots is not None:
            self.input_dots = dots
        self.note_bar.set_insert_mode(True, self.input_dtype, self.input_dots, self.rest_input)
        self.statusBar().showMessage(f"Durée de saisie : {TYPE_LABELS_FR.get(self.input_dtype, self.input_dtype)}"
                                     + (" pointée" if self.input_dots else ""), 3000)

    def _insert(self, step: str, rest: bool = False):
        v = getattr(self, "input_voice", 1)
        self.run(self.editor.insert_note_after, step, rest, self.input_dtype, self.input_dots,
                 "" if rest else self.grace_input, v if v != 1 else None)

    def toggle_input_voice(self):
        """Insert mode: the following notes are entered in voice 2 (at the time of the selected note,
        then after each other), or back in voice 1."""
        if not self.insert_mode:
            self.set_insert_mode(True)
            if not self.insert_mode:
                return
        ed = self.editor
        self.input_voice = 2 if getattr(self, "input_voice", 1) == 1 else 1
        loc = ed.locate(ed.selection) if ed.selection else None
        if self.input_voice == 1 and loc and loc[2] is not None and loc[2].voice != 1:
            # back to voice 1: the cursor goes to the voice 1 note at (or just before) this time
            pi, mi, e, _ = loc
            m = self.project.score.parts[pi].measures[mi]
            from fractions import Fraction
            t = Fraction(0)
            for x in m.voice_events(e.voice):
                if x is e:
                    break
                if not x.grace:
                    t += x.quarters()
            best, u = None, Fraction(0)
            for x in m.voice_events(1):
                if u > t:
                    break
                best = x
                if not x.grace:
                    u += x.quarters()
            if best is not None:
                ed.select(best.element_ids()[0])
                self._show_selection(False)
                self._update_caret()
        sc_ = self.keymap.shortcut("input_voice2")
        self.statusBar().showMessage(
            (f"Saisie dans la voix 2 : la note tapée se place sous la note sélectionnée, les suivantes à la suite. "
             f"{sc_ or 'Même raccourci'} : retour à la voix 1.") if self.input_voice == 2
            else "Saisie dans la voix 1.", 5000)
        self._update_palette()

    def set_grace_input(self, kind: str):
        """Insert mode: grace note input (Dorico: "/"), until the key is pressed again."""
        self.grace_input = kind
        if kind:
            self.rest_input = False
        self.note_bar.set_insert_mode(self.insert_mode, self.input_dtype, self.input_dots, self.rest_input, kind)
        self.score_view.set_insert_mode(self.insert_mode, self.rest_input)
        lbl = {"slash": "petites notes barrées", "appo": "appoggiatures"}.get(kind)
        sc = self.keymap.shortcut("grace" if kind != "appo" else "grace_appo")
        self.statusBar().showMessage(f"Saisie de {lbl} : choisissez la durée puis la note ; {sc or 'la même touche'}"
                                     " pour revenir aux notes normales." if lbl else "Saisie de notes normales.", 5000)

    def set_rest_input(self, on: bool):
        self.rest_input = bool(on)
        self.note_bar.set_insert_mode(self.insert_mode, self.input_dtype, self.input_dots, self.rest_input)
        self.score_view.set_insert_mode(self.insert_mode, self.rest_input)
        self.statusBar().showMessage("Saisie de silences : choisissez la durée (barre de gauche ou clavier) ou "
                                     "cliquez dans la portée." if self.rest_input else "Saisie de notes.", 4000)

    def _insert_click(self, a):
        """Insert mode: click in a staff → note (or rest) at that place."""
        sc = self.project.score
        pi = int(a.get("si", 0))
        mi = int(a.get("mi", 0)) + self.score_view.window_start
        if not (0 <= pi < len(sc.parts)) or not (0 <= mi < len(sc.parts[pi].measures)):
            return
        clef, _, _ = sc.attributes_at(sc.parts[pi], mi)
        dia = clef.bottom_line_diatonic() + int(a.get("pos", 4))
        if self._edit_op(self.editor.insert_at, pi, mi, a.get("after"), None if self.rest_input else dia,
                         self.input_dtype, self.input_dots, self.rest_input, self.grace_input):
            self._update_caret()

    # ------------------------------------------------- barres d'outils
    def _note_tool(self, name):
        ed = self.editor
        if name == "insert":
            self.set_insert_mode(not self.insert_mode)
        elif name == "delete":
            self.delete_selection()
        elif name in ("whole", "half", "quarter", "eighth", "16th", "32nd"):
            self._key_action("dur_" + name)
        elif name == "dot":
            self._key_action("dot")
        elif name in ("ddot", "dsharp", "dflat"):
            self._key_action(name)
        elif name == "rest":
            self._key_action("rest")
        elif name == "tuplet":
            self._tuplet_menu()
        elif name in ("natural", "flat", "sharp", "noacc"):
            self.run(ed.set_accidental, None if name == "noacc" else name)
        elif name == "beam_join":
            self.run(ed.beam_group)
        elif name == "beam_split":
            self.run(ed.beam_ungroup)
        elif name == "tie":
            self.run(ed.toggle_tie)
        elif name == "slur":
            self.slur()
        elif name in ARTICULATIONS:
            self.run(ed.toggle_articulation, name)
        elif name == "intervals":
            self._interval_menu()
        elif name.startswith("voice"):
            self.run(ed.set_voice, int(name[-1]))
        elif name in ("grace", "appo"):
            self._key_action("grace" if name == "grace" else "grace_appo")
        elif name == "notehead":
            menu = QMenu(self)
            menu.addSection("Forme de tête")
            for shape, lbl in NOTEHEAD_MENU:
                self._act(menu, lbl, lambda _=False, sh=shape: self.run(ed.set_notehead, sh))
            self._popup(menu)
        elif name == "gliss":
            self.run(ed.toggle_gliss)
        elif name == "lyrics":
            self.edit_lyrics()
        if self.insert_mode:
            self.note_bar.set_insert_mode(True, self.input_dtype, self.input_dots, self.rest_input, self.grace_input)
        self._update_palette()

    # ------------------------------------------------- intervalles
    def _interval_action(self, act):
        if act == "int_custom":
            self.custom_interval()
        elif act.startswith("int_up"):
            self.run(self.editor.add_interval, int(act[6:]) - 1)
        elif act.startswith("int_dn"):
            self.run(self.editor.add_interval, -(int(act[6:]) - 1))

    def _interval_menu(self):
        from PySide6.QtWidgets import QMenu
        from ..keymap import INTERVAL_NAMES
        menu = QMenu(self)
        menu.addSection("Au-dessus")
        for n in range(2, 9):
            self._lact(menu, f"int_up{n}", f"+{n}  {INTERVAL_NAMES[n]}", lambda _=False, n=n: self._interval_action(f"int_up{n}"))
        menu.addSection("Au-dessous")
        for n in range(2, 9):
            self._lact(menu, f"int_dn{n}", f"−{n}  {INTERVAL_NAMES[n]}", lambda _=False, n=n: self._interval_action(f"int_dn{n}"))
        menu.addSeparator()
        self._lact(menu, "int_custom", "Intervalle personnalisé…", self.custom_interval)
        btn = self.note_bar.buttons.get("intervals")
        if btn is not None and btn.isVisible():
            from PySide6.QtCore import QPoint
            menu.popup(btn.mapToGlobal(QPoint(btn.width() + 2, 0)))
            self._last_menu = menu
        else:
            self._popup(menu)

    def custom_interval(self):
        from PySide6.QtWidgets import QComboBox, QDialogButtonBox, QFormLayout, QSpinBox
        from ..keymap import INTERVAL_NAMES
        dlg = QDialog(self)
        dlg.setWindowTitle("Intervalle personnalisé")
        f = QFormLayout(dlg)
        sp = QSpinBox()
        sp.setRange(2, 22)
        sp.setValue(int(self.settings.value("custom_interval", 3)))
        lab = QLabel()
        sp.valueChanged.connect(lambda v: lab.setText(INTERVAL_NAMES.get(v, f"{v}e")))
        lab.setText(INTERVAL_NAMES.get(sp.value(), f"{sp.value()}e"))
        f.addRow("Intervalle :", sp)
        f.addRow("", lab)
        dir_ = QComboBox()
        dir_.addItems(["au-dessus", "au-dessous"])
        dir_.setCurrentIndex(int(self.settings.value("custom_interval_down", 0)))
        f.addRow("Direction :", dir_)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        f.addRow(bb)
        if dlg.exec() != QDialog.Accepted:
            return
        self.settings.setValue("custom_interval", sp.value())
        self.settings.setValue("custom_interval_down", dir_.currentIndex())
        steps = sp.value() - 1
        self.run(self.editor.add_interval, -steps if dir_.currentIndex() else steps)

    # ------------------------------------------------- preferences
    def edit_preferences(self):
        from .preferences import PreferencesDialog
        dlg = PreferencesDialog(self, self.keymap, sv.FONTS["text"], sv.FONTS["music"],
                                str(self.settings.value("musescore_version", "4.70")),
                                sv.SPACING["system"], sv.SPACING["staff"],
                                {a: str(self.settings.value(f"{a}_path", "") or "") for a in self.APPS},
                                str(self.settings.value("auto_recognize", "true")).lower() in ("true", "1"),
                                self._exclusions(),
                                self.edit_instrument_rules,
                                int(self.settings.value("parallel_pages", 0) or 0),
                                self._rules_off(), str(self.settings.value("theme", "system") or "system"),
                                str(self.settings.value("language", "auto") or "auto"),
                                str(self.settings.value("accent", "") or ""),
                                str(self.settings.value("net_file", "") or ""),
                                str(self.settings.value("lowres_file", "") or ""))
        if dlg.exec() != QDialog.Accepted:
            return
        restart = False   # a setting changed that is fully applied at the start only
        self.keymap = dlg.result_keymap()
        self.settings.setValue("keymap", self.keymap.to_json())
        self._refresh_key_labels()
        self.note_bar.set_shortcuts(self.keymap)
        self.settings.setValue("musescore_version", dlg.musescore_version())
        if dlg.render_choice() != str(self.settings.value("score_render", "mixte") or "mixte"):
            self.settings.setValue("score_render", dlg.render_choice())
            restart = True
        for a, v in dlg.app_paths().items():
            self.settings.setValue(f"{a}_path", v)
        self.settings.setValue("auto_recognize", dlg.auto_recognize())
        if hasattr(dlg, "tour_offer"):
            self.settings.setValue("tour_offer", "true" if dlg.tour_offer.isChecked() else "false")
            if getattr(dlg, "tour_restart", False):
                self.tours.reset()
                QTimer.singleShot(300, lambda: self.tours.start_general())
        if hasattr(dlg, "native_title"):
            self.settings.setValue("native_titlebar", "true" if dlg.native_title.isChecked() else "false")
        self.settings.setValue("split_pages", dlg.split_pages_on())
        self.settings.setValue("drop_no_music", dlg.no_music_on())
        self.settings.setValue("ask_pages_from", dlg.ask_pages_value())
        if hasattr(dlg, "advanced"):
            self.settings.setValue("advanced_mode", "true" if dlg.advanced.isChecked() else "false")
            self._apply_mode_menus(getattr(self, "mode", "") or "home")
        pad, trim, staves, hide = dlg.export_options()
        self.settings.setValue("export_pad", pad)
        self.settings.setValue("export_trim", trim)
        self.settings.setValue("export_staves", staves)
        self.settings.setValue("export_hide", hide)
        from .. import musicxml_export as _MX
        _MX.set_export_options(pad, trim, staves, hide)
        self.settings.setValue("parallel_pages", dlg.parallel_pages())
        from .. import accel as _AC
        try:
            from ..omr import homr_reader as _HRG
            self.settings.setValue("homr_gpu", dlg.homr_gpu_on())
            _HRG.set_gpu_homr(dlg.homr_gpu_on())
        except Exception:  # noqa: BLE001
            pass
        if dlg.gpu_on() != _AC.GPU_ON[0]:
            self.settings.setValue("use_gpu", dlg.gpu_on())
            _AC.set_gpu(dlg.gpu_on())
            self.statusBar().showMessage("Carte graphique : réglage pris en compte pour les prochaines lectures "
                                         "(entièrement au prochain démarrage).", 6000)
        self.settings.setValue("net_file", dlg.net_file())
        from ..omr import symbol_net as _SN
        _SN.set_model(dlg.net_file())
        self.settings.setValue("lowres_file", dlg.lowres_file())
        from ..omr import restore as _R
        _R.set_lowres_model(dlg.lowres_file())
        self._set_restore_mode(dlg.restore_mode())
        from .. import parallel_read
        parallel_read.USER_MAX[0] = dlg.parallel_pages()
        self.settings.setValue("cond_rules_off", ",".join(sorted(dlg.rules_off())))
        old_lang = str(self.settings.value("language", "auto") or "auto")
        old_theme = str(self.settings.value("theme", "system") or "system")
        self.settings.setValue("theme", dlg.theme_choice())
        old_accent = str(self.settings.value("accent", "") or "")
        self.settings.setValue("accent", dlg.accent_choice())
        self.settings.setValue("language", dlg.language_choice())
        from .. import theme as _theme
        _theme.apply(QApplication.instance(), dlg.theme_choice(), dlg.accent_choice() or "#2093fe")
        if self._mixer is not None and self._mixer.isVisible():
            self._mixer.rebuild()
        default_ = _theme.ACCENTS[0][1]   # (never chosen: the first colour of the list)
        if dlg.theme_choice() != old_theme or dlg.language_choice() != old_lang or \
                (dlg.accent_choice() or default_).lower() != (old_accent or default_).lower():
            restart = True
        self._load_rules_off()
        self.settings.setValue("exclude_objects", ",".join(sorted(dlg.exclusions())))
        tf, mf = dlg.fonts()
        self.settings.setValue("text_font", tf)
        self.settings.setValue("music_font", mf)
        sys_sp, st_sp = dlg.spacing()
        self.settings.setValue("system_spacing", sys_sp)
        self.settings.setValue("staff_spacing", st_sp)
        respaced = self._apply_spacing(sys_sp, st_sp, rerender=False)
        if not self._apply_fonts(tf, mf) and respaced:
            self.refresh()
        self.statusBar().showMessage(f"Préférences enregistrées (raccourcis : modèle {self.keymap.preset}).", 4000)
        if restart and ask(self, "Redémarrer PartiScan ?", "Le thème, la couleur, la langue et le rendu de la partition "
                           "s'appliquent entièrement après un redémarrage.", yes="Redémarrer maintenant",
                           no="Plus tard") == QMessageBox.Yes:
            self.restart_app()

    def restart_app(self):
        """Closes PartiScan (usual questions about the unsaved project and the running task) and starts it
        again on the same project: __main__.relaunch, once everything is closed."""
        self.restart_wanted = True
        if not self.close() and not getattr(self, "_close_after_task", False):
            self.restart_wanted = False   # closing given up

    # ------------------------------------------------- export to engraving software
    APPS = {
        "dorico": ("Dorico", r"Steinberg\Dorico*\Dorico*.exe", "dorico"),
        "musescore": ("MuseScore", r"MuseScore*\bin\MuseScore*.exe", "musescore"),
        "sibelius": ("Sibelius", r"Avid\Sibelius*\Sibelius*.exe", "sibelius"),
    }

    def export_path(self, app: str) -> str:
        """Exchange file: Documents/PartiScan/<Software>/<title>.musicxml."""
        import re
        from PySide6.QtCore import QStandardPaths
        docs = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation) or os.path.expanduser("~")
        folder = os.path.join(docs, "PartiScan", self.APPS[app][0])
        os.makedirs(folder, exist_ok=True)
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", (self.project.score.title or "partition").strip()) or "partition"
        return os.path.normpath(os.path.join(folder, name[:80] + ".musicxml"))

    def find_app(self, app: str) -> str | None:
        """Software executable: saved path (Preferences), otherwise search in the registry (App
        Paths) and in Program Files; the most recent version."""
        import glob
        import re
        from .. import app_locator
        label, pattern, prefix = self.APPS[app]
        saved = str(self.settings.value(f"{app}_path", "") or "")
        if saved and app_locator.exists(saved):
            return saved
        if app_locator.platform() != "windows":
            # macOS: .app bundles in Applications; Linux: command, AppImage or Flatpak
            return app_locator.find(app)
        found = []
        try:
            import winreg
            for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    k = winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths")
                except OSError:
                    continue
                i = 0
                while True:
                    try:
                        name = winreg.EnumKey(k, i)
                    except OSError:
                        break
                    i += 1
                    if name.lower().startswith(prefix):
                        try:
                            v = winreg.QueryValue(k, name).strip('"')
                        except OSError:
                            v = ""
                        if v and os.path.isfile(v):
                            found.append(v)
        except ImportError:
            pass
        for pf in {os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramW6432", ""),
                   os.environ.get("ProgramFiles(x86)", "")}:
            if pf:
                found += glob.glob(os.path.join(pf, pattern))
        found = [f for f in found if os.path.basename(f).lower().startswith(prefix)
                 and "crash" not in f.lower() and "update" not in f.lower()]
        if not found:
            return None

        def ver(f):
            nums = re.findall(r"\d+", f)
            return [int(n) for n in nums]
        return max(found, key=ver)


    def export_to(self, app: str):
        """Saves the score as MusicXML and opens it in Dorico, MuseScore or Sibelius (new score)."""
        from PySide6.QtCore import QProcess, QUrl
        from PySide6.QtGui import QDesktopServices
        label = self.APPS[app][0]
        sc = self.project.score
        if not sc.parts or not any(p.measures for p in sc.parts):
            self.statusBar().showMessage("Rien à exporter.", 3000)
            return
        if not self._export_anyway(f"Exporter vers {label}"):
            return
        path = self.export_path(app)
        try:
            save_musicxml(self._export_score(), path)
        except Exception as ex:  # noqa: BLE001
            QMessageBox.critical(self, f"Exporter vers {label}", f"Échec de l'enregistrement :\n{ex}")
            return
        # MusicXML compliance: checked at each export
        try:
            if path.lower().endswith((".musicxml", ".xml")):
                from ..xml_check import check_musicxml
                with open(path, encoding="utf-8") as fh_:
                    ok_, msgs_, meth_ = check_musicxml(fh_.read())
                if not ok_:
                    self.notify_details(f"Export vers {label} : conformité",
                                        "\n".join(msgs_[:8] + ["", f"Contrôle : {meth_}"]),
                                        f"Fichier exporté : {len(msgs_)} défaut(s) de conformité MusicXML.")
        except Exception:  # noqa: BLE001
            pass
        from .. import app_locator
        exe = self.find_app(app)
        if exe is None:
            QMessageBox.information(self, f"Exporter vers {label}",
                                    f"{label} n'a pas été trouvé automatiquement. Indiquez son programme ; "
                                    "il est retenu pour la suite (Préférences ▸ Applications).")
            exe, _ = QFileDialog.getOpenFileName(self, f"Programme {label}", app_locator.start_dir(),
                                                 app_locator.file_filter())
            if not exe:
                QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))
                return
            self.settings.setValue(f"{app}_path", exe)
        prog, args = app_locator.command(exe, path)
        cwd = os.path.dirname(exe) if os.path.isabs(exe) and not exe.endswith(".app") else os.path.dirname(path)
        res = QProcess.startDetached(prog, args, cwd)
        ok = res[0] if isinstance(res, tuple) else bool(res)
        if not ok:
            QMessageBox.warning(self, f"Exporter vers {label}", f"Impossible de lancer {label} :\n{exe}\n\n"
                                f"Le fichier est ici :\n{path}")
            self.settings.remove(f"{app}_path")
            return
        crashlog.breadcrumb(f"export vers {label}")
        self.statusBar().showMessage(f"Exporté vers {label} : {path}", 8000)


    def copy_for_musescore(self):
        """Complete score to the clipboard, in MuseScore format (and as MusicXML for other
        software)."""
        from PySide6.QtCore import QByteArray, QMimeData
        from ..musescore_clip import MIME_MS3, MIME_MS4, staff_list
        sc = self.project.score
        if not sc.parts or not any(p.measures for p in sc.parts):
            self.statusBar().showMessage("Rien à copier.", 3000)
            return
        sc = self._export_score()
        ver = str(self.settings.value("musescore_version", "4.70"))
        md = QMimeData()
        md.setData(MIME_MS3 if ver.startswith("3") else MIME_MS4, QByteArray(staff_list(sc, ver).encode("utf-8")))
        from ..musicxml_export import export_xml
        xml = export_xml(sc).encode("utf-8")
        md.setData("application/vnd.recordare.musicxml+xml", QByteArray(xml))
        md.setData("application/vnd.recordare.musicxml", QByteArray(xml))
        QApplication.clipboard().setMimeData(md)
        n = max(len(p.measures) for p in sc.parts)
        self.statusBar().showMessage(f"{len(sc.parts)} portée(s), {n} mesures copiées. Dans MuseScore : sélectionnez "
                                     "la première mesure puis Ctrl+V (version réglée dans Préférences ▸ Applications).",
                                     10000)

    def _apply_fonts(self, text_font, music_font, rerender=True):
        changed = sv.FONTS["music"] != music_font
        sv.FONTS["text"], sv.FONTS["music"] = text_font, music_font
        self.score_view.set_text_font(text_font)
        if changed and rerender:
            self.refresh()
        return changed and rerender

    def _apply_spacing(self, system, staff, rerender=True) -> bool:
        def num(v, d):
            try:
                return max(0, min(48, int(v)))
            except (TypeError, ValueError):
                return d
        new = {"system": num(system, sv.DEFAULT_SYSTEM_SPACING), "staff": num(staff, sv.DEFAULT_STAFF_SPACING)}
        changed = new != sv.SPACING
        sv.SPACING.update(new)
        if changed and rerender:
            self.refresh()
        return changed

    def _volta_actions(self, menu):
        ed = self.editor
        for n in ("1", "2", "3"):
            self._act(menu, f"Début de volta {n}. à la mesure sélectionnée", lambda _=False, n=n: self.run(ed.set_ending, n))
        self._act(menu, "Début de volta (autre numéro)…", self._custom_ending)
        menu.addSeparator()
        self._act(menu, "Fin de la volta à cette mesure (crochet fermé)", lambda: self.run(ed.set_ending_end, "stop"))
        self._act(menu, "Fin de la volta à cette mesure (crochet ouvert)",
                  lambda: self.run(ed.set_ending_end, "discontinue"))
        self._act(menu, "Retirer la volta qui commence ici", lambda: self.run(ed.set_ending, ""))

    def _custom_ending(self):
        v, ok = QInputDialog.getText(self, "Volta", "Numéro(s) de la volta (ex. 1, 2) :", text="1, 2")
        if ok and v.strip():
            self.run(self.editor.set_ending, v.strip())

    def _object_panel(self, name, button, show=True):
        from PySide6.QtCore import QPoint
        from .dialogs import CLEFS, KEYS
        ed = self.editor
        if name in ("gliss", "lyrics"):
            self._key_action(name)
            return
        if name == "rehearsal":
            self.edit_rehearsal()
            return
        if show and name in ("tb_tempo", "tb_text"):
            self.text_picker(name, button)
            return
        from .icons import palette_icon
        from .symbol_palette import icon_color
        fg = icon_color()
        # 2nd click on the button: the open palette closes
        last = getattr(self, "_last_menu", None)
        if show and last is not None and getattr(last, "name", None) == name and not getattr(last, "pinned", False):
            import time as _t
            if last.isVisible() or _t.monotonic() - getattr(last, "closed_at", 0.0) < 0.35:
                last.close()
                self._last_menu = None
                return

        def ic(a, ico):
            if ico is not None:
                a.setIcon(ico)
            return a
        menu = QMenu(self)
        if name == "tb_clef":
            menu.addSection("Clé (à la mesure sélectionnée)")
            for label, c in CLEFS:
                ic(self._act(menu, label, lambda _=False, c=c: self._set_clef(c)),
                   palette_icon("clef", (c.sign, c.line, c.octave_change), fg))
        elif name == "tb_key":
            menu.addSection("Armure (mesure sélectionnée, ou après la barre sélectionnée)")
            for f, label in sorted(KEYS, key=lambda kv: (kv[0] < 0, abs(kv[0]))):
                a = ic(self._act(menu, label, lambda _=False, f=f: self.run(ed.set_key, f, True)),
                       palette_icon("key", f, fg))
                # major and minor keys under the symbol
                if "(" in label:
                    maj, _, mi = label[label.index("(") + 1:].rstrip(")").partition("/")
                    a.setProperty("caption", f"{maj.strip()} / {mi.strip()}")
            menu.addSection("Changement de ton d'instrument (cors, trompettes…)")
            self._act(menu, "Changement de ton d'instrument…", self.change_tone)
        elif name == "tb_time":
            menu.addSection("Chiffrage (mesure sélectionnée, ou après la barre sélectionnée)")
            for b, t in ((2, 4), (3, 4), (4, 4), (2, 2), (3, 8), (6, 8), (9, 8), (12, 8), (5, 4), (7, 8)):
                ic(self._act(menu, f"{b}/{t}", lambda _=False, b=b, t=t: self.run(ed.set_time, b, t)),
                   palette_icon("time", (b, t), fg))
            a = self._act(menu, "X (mesures de longueur libre)", lambda: self.run(ed.set_time, *FREE_TIME))
            ic(a, palette_icon("time", FREE_TIME, fg))
            a.setProperty("caption", "X")
            a.setToolTip("Chiffrage libre, jusqu'au chiffrage suivant : ces mesures n'ont plus de longueur prévue "
                         "(cadence, récitatif…)")
            self._act(menu, "Autre…", self.change_time)
        elif name == "tb_tempo":
            menu = self.text_menu("tempo")
        elif name == "tb_dyn":
            self._fill_expression_menu(menu, QMenu(self))
            for a in menu.actions():
                if not a.isSeparator():
                    ic(a, palette_icon("dyn", a.text().split("\t")[0].strip(), fg))
            menu.addSeparator()
            ic(self._act(menu, "Soufflet crescendo (première note puis dernière)\t<", lambda: self.wedge("crescendo")),
               icon("cresc", fg))
            ic(self._act(menu, "Soufflet diminuendo (première note puis dernière)\t>",
                         lambda: self.wedge("diminuendo")), icon("dim", fg))
            sub = menu.addMenu("Nuance en texte (cresc., dim.)")
            sub.addActions(self.text_menu("dyntext").actions())
        elif name == "tb_orn":
            ic(self._act(menu, "Trille (tr)", lambda: self.run(ed.toggle_articulation, "trill")), icon("trill", fg))
            ic(self._act(menu, "Trille courte (pralltriller)", lambda: self.run(ed.toggle_articulation, "short_trill")),
               icon("short_trill", fg))
        elif name == "tb_trem":
            for k, lbl, ic in ((1, "Trémolo 1 barre (croches)", "trem1"), (2, "Trémolo 2 barres (doubles)", "trem2"),
                               (3, "Trémolo 3 barres (triples)", "trem3"), (0, "Retirer le trémolo", "notrem")):
                a = self._act(menu, lbl, lambda _=False, k=k: self.run(ed.set_tremolo, k))
                ico = icon(ic, fg)
                if ico is not None:
                    a.setIcon(ico)
            self._tremolo_pair_menu(menu.addMenu("Trémolo entre deux notes"))
        elif name == "tb_hold":
            ic(self._act(menu, "Point d'orgue", lambda: self.run(ed.toggle_articulation, "fermata")), icon("fermata", fg))
            ic(self._act(menu, "Respiration (après la note)", lambda: self.run(ed.toggle_articulation, "breath")),
               icon("breath", fg))
            ic(self._act(menu, "Césure (après la note)", lambda: self.run(ed.toggle_articulation, "caesura")),
               icon("caesura", fg))
        elif name == "tb_bar":
            self._act(menu, "Ajouter une barre après la note\tCtrl+B", lambda: self.run(ed.split_measure_after))
            self._act(menu, "Supprimer la barre de fin de mesure\tCtrl+Maj+B",
                      lambda: self.remove_selected_barline() if ed.selected_barline() is not None
                      else self.run(ed.merge_with_next))
            menu.addSection("Type de barre (fin de la mesure sélectionnée)")
            for label, style in (("Simple", "regular"), ("Double", "light-light"), ("Finale", "light-heavy"),
                                 ("Reprise (fin)", "repeat-end"), ("Reprise (début de mesure)", "repeat-start")):
                ic(self._act(menu, label, lambda _=False, st=style: self.run(ed.set_barline, st)),
                   palette_icon("bar", style, fg))
            menu.addSection("Volta (1re, 2e fois…)")
            for n in ("1.", "2.", "3."):
                ic(self._act(menu, f"Début de volta {n} à la mesure sélectionnée",
                             lambda _=False, n=n: self.run(ed.set_ending, n.rstrip("."))),
                   palette_icon("volta", (n, False), fg))
            ic(self._act(menu, "Fin de la volta à cette mesure (crochet fermé)",
                         lambda: self.run(ed.set_ending_end, "stop")), palette_icon("volta", ("", True), fg))
            ic(self._act(menu, "Fin de la volta à cette mesure (crochet ouvert)",
                         lambda: self.run(ed.set_ending_end, "discontinue")), palette_icon("volta", ("", False), fg))
            self._act(menu, "Début de volta (autre numéro)…", self._custom_ending)
            self._act(menu, "Retirer la volta qui commence ici", lambda: self.run(ed.set_ending, ""))
            menu.addSection("Mouvements")
            self._act(menu, "Changement de mouvement ici…", self.insert_movement)
            self._act(menu, "Supprimer le changement de mouvement", self.remove_movement)
        elif name == "tb_text":
            for kind, label in (("technique", "Technique de jeu"), ("text", "Texte libre"),
                                ("tempo", "Tempo"), ("dyntext", "Nuance en texte")):
                menu.addMenu(self.text_menu(kind, label, parent=menu))
            menu.addSeparator()
            self._act(menu, "Modifier le texte sélectionné…\tEntrée", self.edit_selected_text)
        elif name == "tb_measure":
            self._act(menu, "Insérer une mesure avant", lambda: self.run(ed.insert_measure, False))
            self._act(menu, "Insérer une mesure après", lambda: self.run(ed.insert_measure, True))
            self._act(menu, "Supprimer la mesure", lambda: self.run(ed.delete_measure))
            menu.addSeparator()
            ic(self._act(menu, "Pause de mesure", lambda: self.run(ed.set_measure_rest)), icon("mrest", fg))
            ic(self._act(menu, "Pause de plusieurs mesures…\tCtrl+M", self.change_multirest), icon("multirest", fg))
        menu.setProperty("panel", name)
        if not show:
            return menu
        if any(not a.icon().isNull() for a in menu.actions()):
            # illustrated choices: palette of musical symbols
            from .symbol_palette import SymbolPalette
            title = dict(OBJECT_TOOLS_LABELS).get(name, "")
            pal = SymbolPalette(menu, self, title=title, name=name)
            pal.on_right = lambda a, m=menu: self._menu_entry_shortcut(a, self._menu_of(a, m))
            if not hasattr(self, "_palettes"):
                self._palettes = []
            self._palettes = [x for x in self._palettes if x.isVisible()] + [pal]  # pinned palettes kept
            if button is not None:
                pal.popup_left_of(button)
            else:
                pal.popup_at(QCursor.pos())
            self._last_menu = pal
            return
        w = menu.sizeHint().width()
        if button is not None:
            menu.popup(button.mapToGlobal(QPoint(-w - 2, 0)))
        else:
            menu.popup(QCursor.pos())
        self._last_menu = menu

    # ------------------------------------------------- n-olets
    def _tuplet_menu(self):
        ed = self.editor
        tup = ed.selected_tuplet()
        multi = ed.is_multi()
        if not tup and not ed.current():
            self.statusBar().showMessage("Sélectionnez une note, plusieurs notes ou un n-olet.", 3000)
            return
        menu = QMenu(self)
        if tup:
            a, n = tup[0][2].tuplet or (3, 2)
            menu.addSection(f"N-olet {a}:{n} ({len(tup)} notes)")
        elif multi:
            menu.addSection(f"Regrouper les {len(ed.selected_ids())} notes sélectionnées en n-olet")
        else:
            menu.addSection("N-olet à partir de la note sélectionnée")

        def apply(a, n, base=""):
            if tup or multi:
                self._edit_op(ed.set_tuplet_ratio, a, n, base)
            else:
                self.run(ed.toggle_tuplet, a, n, base)
        for a, n, lbl in TUPLETS:
            # right-click: redefine the shortcut ("tupN" action of the shortcut model)
            self._lact(menu, f"tup{a}", lbl, lambda _=False, a=a, n=n: apply(a, n))
        self._act(menu, "N-olet personnalisé…", lambda: self._custom_tuplet(apply))
        if tup:
            menu.addSeparator()
            self._act(menu, "Supprimer le n-olet\tSuppr", lambda: self._edit_op(ed.set_tuplet_ratio, None))
        self._popup(menu)

    def apply_tuplet(self, a):
        """Ctrl+digit: direct tuplet (Ctrl+3: triplet…), on the note, the selection or the selected
        tuplet."""
        ed = self.editor
        n = next((nn for aa, nn, _ in TUPLETS if aa == a), None)
        if n is None:
            return
        if ed.selected_tuplet() or ed.is_multi():
            self._edit_op(ed.set_tuplet_ratio, a, n)
        else:
            self.run(ed.toggle_tuplet, a, n)

    def _custom_tuplet(self, apply):
        """Ratio and note value chosen by the user; the value of the selected note is proposed."""
        from .tuplet_dialog import TupletDialog
        ed = self.editor
        tup = ed.selected_tuplet()
        if tup:
            e = tup[0][2]
        else:
            loc = ed.locate((ed.selected_ids() or [ed.selection])[0])
            e = loc[2] if loc else None
        ratio = tuple(e.tuplet) if e is not None and e.tuplet else (3, 2)
        base = (e.tuplet_base or e.duration_type) if e is not None else "eighth"
        dlg = TupletDialog(self, *ratio, base)
        if dlg.exec():
            apply(*dlg.values())

    # ------------------------------------------------- clef, key signature, time signature
    def _attr_menu(self):
        at = self.editor.selected_attribute()
        if not at:
            return
        kind, pi, mi = at
        menu = QMenu(self)
        menu.addSection({"clef": "Clé", "key": "Armure", "time": "Chiffrage"}[kind])
        self._act(menu, "Modifier…\tEntrée", self.edit_selected_attribute)
        if mi > 0:
            self._act(menu, "Supprimer ce changement\tSuppr", self.delete_selection)
        else:
            ad = self._attr_display or {}
            cm = int(ad.get("absmi", 0)) if ad else 0
            p_ = self.project.score.parts[pi]
            if kind in ("clef", "key") and 0 < cm < len(p_.measures) and \
                    (p_.measures[cm].new_system or p_.measures[cm].new_page):
                self._act(menu, "Rappel en début de ligne : supprimer le saut de système\tSuppr",
                          self.delete_selection)
        self._popup(menu)

    def edit_selected_attribute(self):
        at = self.editor.selected_attribute()
        if not at:
            return
        kind, pi, mi = at
        m = self.project.score.parts[pi].measures[mi]
        self.editor.select(m.id)  # the change applies to the measure of the change
        {"clef": self.change_clef, "key": self.change_key, "time": self.change_time}[kind]()

    # ------------------------------------------------- texts
    def _direction_display(self, si, mi, d):
        """Display marker {mi, si, cls, k} of a marking (inverse of _direction_from_display), or None."""
        cands = {"dynamic": ["dynam"], "wedge": ["hairpin"]}.get(d.kind, ["dir", "tempo"])
        n = len(self.project.score.parts[si].measures[mi].directions) + 2
        for cls in cands:
            for k in range(n):
                if self._direction_from_display(si, mi, cls, k) == d.id:
                    return {"mi": mi, "si": si, "cls": cls, "k": k}
        return None

    def _direction_anchor(self, pi, mi, d):
        """Note (or rest) to which the marking is attached, for the attachment line; None: start of
        the measure."""
        if not d.event_id:
            return None
        for e in self.project.score.parts[pi].measures[mi].events:
            if e.id == d.event_id:
                return e.element_ids()[0]
        return None

    def _direction_from_display(self, si, mi, cls, k):
        from ..musicxml_export import directions_in_export_order
        sc = self.project.score
        if not (0 <= si < len(sc.parts)) or not (0 <= mi < len(sc.parts[si].measures)):
            return None
        from ..musicxml_export import split_subito
        dirs = []
        for d_ in directions_in_export_order(sc.parts[si].measures[mi]):
            pos_ = split_subito(d_.value)[1] if d_.kind == "dynamic" else ""
            if pos_:
                # "sub." is engraved as a separate text: it designates the same dynamic
                from types import SimpleNamespace
                word = SimpleNamespace(kind="text", id=d_.id, bpm=0, tempo_type="", value="sub.")
                dirs += [word, d_] if pos_ == "before" else [d_, word]
            else:
                dirs.append(d_)
        if cls == "dynam":
            # dynamics, and dynamics as text ("cresc.", "dim."): Verovio engraves them as <dynam>
            dirs = [d for d in dirs if d.kind in ("dynamic", "dyntext")]
        elif cls == "hairpin":
            dirs = [d for d in dirs if d.kind == "wedge" and d.value != "stop"]
        elif cls == "octave":
            dirs = [d for d in dirs if d.kind == "octave" and not d.value.startswith("stop")]
        elif cls == "reh":
            dirs = [d for d in dirs if d.kind == "rehearsal"]
        else:
            # Verovio: a tempo with a metronome mark becomes <tempo>, the other texts <dir>
            def is_tempo(d):
                return d.kind == "tempo" and d.bpm and d.tempo_type != "gradual"
            dirs = [d for d in dirs if d.kind not in ("dynamic", "dyntext", "wedge", "octave", "rehearsal")
                    and (is_tempo(d) == (cls == "tempo"))]
            m_ = sc.parts[si].measures[mi]
            if cls == "dir" and mi > 0 and m_.tone:
                # change of key of the instrument ("in F"): written before the texts of the measure
                from types import SimpleNamespace
                dirs.insert(0, SimpleNamespace(id="mark:tone:" + m_.id))
        return dirs[k].id if 0 <= k < len(dirs) else None

    def edit_selected_text(self):
        sds = self.editor.selected_directions()
        if len(sds) > 1:
            # several markings: the dynamics among them get the chosen dynamic
            dyn = [d for _, _, d in sds if d.kind == "dynamic"]
            if not dyn:
                self.statusBar().showMessage("Soufflets sélectionnés : Suppr pour les supprimer.", 4000)
                return
            from .. import dictionaries as dic
            items = dic.load().get("dynamics", [])
            cur = items.index(dyn[0].value) if dyn[0].value in items else 0
            v, ok = QInputDialog.getItem(self, "Nuance", _tr(f"Nuance des {len(dyn)} nuances sélectionnées :"),
                                         items, cur, True)
            if ok and v.strip() and self.editor.set_directions_value(v):
                self._after_edit()
            return
        sd = self.editor.selected_direction()
        if sd is None:
            self.statusBar().showMessage("Sélectionnez d'abord un texte (tempo, technique, nuance…).", 3000)
            return
        dr = sd[2]
        if dr.kind in ("wedge", "octave"):
            return
        if dr.kind == "movement":
            self.insert_movement()   # (title of the movement)
            return
        if dr.kind == "dynamic":
            from .. import dictionaries as dic
            items = dic.load().get("dynamics", [])
            cur = items.index(dr.value) if dr.value in items else 0
            v, ok = QInputDialog.getItem(self, "Nuance", "Nuance :", items, cur, True)
        else:
            v, ok = QInputDialog.getText(self, "Texte", dr.label() + " :", text=dr.value)
        if ok and v.strip():
            did = dr.id
            if self.editor.edit_direction(did, v):
                self.editor.select(did)
                self._after_edit()

    def undo(self):
        self._undo_redo(False)

    def redo(self):
        self._undo_redo(True)

    def _undo_redo(self, redo: bool):
        from . import reading_guard as guard
        if getattr(self, "mode", "") == "source" and self.source_pane.panel.has_held():
            self.source_pane.panel.drop()   # settings not applied yet: forgotten first
            self.statusBar().showMessage("Annulé : réglages non appliqués", 3000)
            return
        why = guard.undo_refused(self, redo)
        if why:
            self.statusBar().showMessage(why, 6000)
            return
        idx = self.current_page.index if self.current_page is not None else 0
        d_ = self.structure_pane.dialog if getattr(self, "mode", "") == "structure" else None
        if d_ is not None and hasattr(d_, "discard"):
            if not redo and not d_.flush():
                # ticks waiting (number of staves that does not match): forgotten first
                d_.discard()
                key = d_.kept_key() if hasattr(d_, "kept_key") else None
                if key is not None:
                    self._drop_kept(key)
                self._panel_after_undo((getattr(self, "_detected_layout", None),
                                        self.project.score.__dict__.get("_first_instruments")))
                self.statusBar().showMessage("Annulé : portées mal attribuées", 3000)
                return
            d_.discard()
        was_ = (getattr(self, "_detected_layout", None), self.project.score.__dict__.get("_first_instruments"))
        self.editor.page_restored = False
        with guard.score_lock(self):
            lbl = self.editor.redo() if redo else self.editor.undo()
        if not lbl:
            self._update_undo_state()
            return
        self.project.modified = True
        if self.bg is not None:
            if lbl == "Instruments du système":
                guard.drop(self, ("order", ""))
            for i in self._bg_locked() - guard.busy(self):
                guard.keep_edit(self, self.project.pages[i])
        if getattr(self.editor, "page_restored", False):
            # restored pages (new objects): displayed page, caches and detections redone
            pages = list(self.project.pages)
            self.current_page = pages[min(idx, len(pages) - 1)] if pages else None
            self._sys_group = self._pre_group = None
            self.__dict__.pop("_staff_boxes", None)
            if not self.project.score.parts:
                self._detected_layout = None
            self._editor_after_pages()
            self.refresh_pages()
            self.refresh()
            if self.current_page is not None:
                self.show_page(self.current_page)
            self.update_modes()
        else:
            self.refresh_pages()
            if d_ is not None and getattr(self, "_sys_dialog_open", False):
                self._sys_dialog_dirty = True   # instruments panel displayed: score redrawn when it closes
            else:
                self._refresh_fast()
            if d_ is not None:
                self._panel_after_undo(was_)
                from . import names
                names.refresh(self)
        self._update_undo_state()
        self.statusBar().showMessage(("Rétabli : " if redo else "Annulé : ") + lbl, 3000)

    # ============================================================ wrong measures
    def _timing_activated(self, item):
        if item.data(Qt.UserRole) is None:      # (row of a page)
            return
        pi, mi, voice = item.data(Qt.UserRole)
        self._select_measure(pi, mi, voice)

    def detach_issues(self):
        """List of the errors in a window of its own (second screen…); closed, it goes back to its tab."""
        if self._issues_detached:
            return
        self._issues_detached = True
        g = self.panel_stack.mapToGlobal(self.panel_stack.rect().topRight())
        self.timing_dock.setWidget(self._issues_tw)
        self._issues_tw.show()
        self.timing_dock.setWindowTitle("Erreurs")
        self.timing_dock.setFloating(True)
        self.timing_dock.resize(380, 600)
        self.timing_dock.move(g)
        self.timing_dock.show()
        self.timing_dock.raise_()
        self._apply_panel_tab()

    def attach_issues(self):
        """The list goes back to its tab of the Score panel."""
        if not self._issues_detached:
            return
        self._issues_detached = False
        self.timing_dock.hide()
        self.panel_stack.insertWidget(1, self._issues_tw)
        self.timing_dock.setWidget(QWidget())
        self._apply_panel_tab()

    def show_issues(self):
        """View menu ▸ List of measures to correct: Errors tab of the Score panel, shown again if need be."""
        if self.mode != "edition":
            self.set_mode("edition")
            if self.mode != "edition":
                return
        if self._issues_detached:
            self.timing_dock.show()
            self.timing_dock.raise_()
            return
        if self._pages_hidden:
            self.show_score_panel(True)
        self.show_panel_tab("errors")
        self.timing_list.setFocus()

    def show_jump_bar(self):
        """Jump bar (J, like Dorico): search for a command or go to a measure, a page, a part."""
        from .jump_bar import JumpBar
        if getattr(self, "mode", "edition") != "edition" and self.project.score.parts:
            self.set_mode("edition")
        jb = getattr(self, "_jump_bar", None)
        if jb is None:
            jb = self._jump_bar = JumpBar(self)
        ep = getattr(self, "edition_pane", None)
        jb.popup(getattr(ep, "jump_b", None))

    def _select_measure(self, pi, mi, voice=1):
        m = self.project.score.parts[pi].measures[mi]
        evs = [e for e in m.events if e.voice == voice] or m.events
        self.select(evs[0].element_ids()[0] if evs else m.id)
        self.score_view.set_measure_selection([mi, pi])

    def _issue_path(self) -> list:
        """Errors that F8, the arrows and the blue button go through: those of the type chosen in the list,
        otherwise the ones counted in the state of the pages."""
        if self.timing_filter.currentData():
            out = self._shown_issues()
            if out:
                return out
        out = self._counted_issues()
        if self.overview():         # (the part shown first)
            shown = self._score_parts() or ()
            out = [i for i in out if i.part_index in shown] or out
        return out

    def next_issue_of_page(self, d: int = 1):
        """"Next error" (blue button, F8, arrows of the Score panel): next measure to correct on the
        displayed page, then on the next page with some; d -1: the previous one."""
        sc = self.project.score

        def page_of(i):
            return self._issue_page(i.part_index, i.measure_index)

        def at(i):
            return i.measure_index, i.part_index
        order = sorted((i for i in self._issue_path() if i.part_index < len(sc.parts)),
                       key=lambda i: (page_of(i), *at(i)), reverse=d < 0)
        if not order:
            return
        here = self.current_page.index if self.current_page is not None else -1
        loc = self.editor.current()
        cur = (loc[1], loc[0]) if loc else (-1, -1)
        mine = [i for i in order if page_of(i) == here]
        if cur not in [at(i) for i in mine] and mine:
            nxt = mine[0]   # nothing to correct is selected on this page: from its first one (or its last one)
        else:
            nxt = next((i for i in mine if (at(i) > cur if d > 0 else at(i) < cur)), None) or \
                next((i for i in order if (page_of(i) - here) * d > 0), order[0])
        self._select_measure(nxt.part_index, nxt.measure_index, nxt.voice)
        r = self.timing_list.row_of(nxt.part_index, nxt.measure_index)
        if r >= 0:
            self.timing_list.setCurrentRow(r)

    def goto_issue(self, direction):
        if not self._issue_path():
            self.statusBar().showMessage("Aucune erreur signalée.", 3000)
            return
        self.next_issue_of_page(direction)

    # ============================================================ dialogues
    def _part_context(self, si, mi):
        """Right-click on an instrument name. Read full score: the staff of this system goes to a free
        instrument just before or after (staff_reassign), or systems instruments window; the instrument can be
        edited in every case. Not while pages are being read."""
        if self.bg is not None:
            from .reading_guard import NAMES_LATER
            self.statusBar().showMessage(NAMES_LATER, 8000)
            return
        sc = self.project.score
        ed = self.editor
        sysr = ed.system_of(mi) if mi >= 0 and sc.kind == "score" and len(sc.parts) > 1 else None
        p = sc.parts[si]
        menu = QMenu(self)
        if sysr and ed.system_staves(*sysr):
            if ed.staff_visible(si, *sysr) and not self.project.is_parts():
                from . import staff_reassign
                ms = sc.parts[0].measures
                menu.addSection(f"Portée des mesures {ms[sysr[0]].number} à {ms[sysr[1]].number} : affecter à")
                staff_reassign.add_choices(self, menu, si, sysr)
                menu.addSeparator()
                self._group_entries(menu, p, sysr)
            else:
                menu.addSection(p.full_name())
            self._act(menu, "Instruments du système…", lambda: self.system_instruments(mi))
        else:
            menu.addSection(p.full_name())
        self._act(menu, "Modifier l'instrument…", lambda: self.edit_part(si))
        self._popup(menu)

    def _group_entries(self, menu, part, sysr):
        """Right-click on the name of a staff shared by several instruments."""
        grp = next((g for g in self._system_groups(sysr) if g[0] is part), None)
        if grp is None:
            return
        host, guests, split = grp
        menu.addSection(" / ".join(q.full_name() for q in self.project.score.parts if q is host or q in guests))
        for txt, v in (("Toutes les notes à tous les instruments du groupe", False),
                       ("Voix du haut / voix du bas", True)):
            a = self._act(menu, txt, lambda _=False, v_=v: self.group_systems([sysr], host, guests, v_), checkable=True)
            a.setChecked(split == v)
        self._act(menu, "Dégrouper", lambda: self.group_systems([sysr], host, guests, on=False))
        menu.addSeparator()

    def system_instruments(self, mi):
        """Instruments present on each system (checkbox window, original page next to it); move from
        one system to another in the window; each change is applied at once. While pages are being read: only in
        Recognition mode."""
        if self.bg is not None:
            from .reading_guard import NAMES_LATER
            self.statusBar().showMessage(NAMES_LATER, 8000)
            return
        dlg = self._make_system_dialog(mi)
        if dlg is None:
            QMessageBox.information(self, "Instruments du système", "Aucune portée lue.")
            return
        dlg.own_window = True
        self._sys_dialog_open, self._sys_dialog_dirty = True, False
        undo_ = QShortcut(QKeySequence.Undo, dlg)   # (window of its own: the menus cannot be reached)
        undo_.activated.connect(lambda: (dlg.discard(), self.undo(), dlg._load()))
        try:
            dlg.exec()
            dlg.leave()
        finally:
            self._sys_dialog_open = False
            if self._sys_dialog_dirty:
                self.refresh()
        self.page_states_later()

    def _make_system_dialog(self, mi):
        """Systems instruments window, opened on the system of measure mi (None: no staff read)."""
        from .system_instruments import SystemInstrumentsDialog
        from .page_viewer import PageViewer, gray_to_qimage
        from .. import dictionaries as dic
        pr = self.project
        ed = self.editor
        from .reading_guard import free_systems
        systems = free_systems(self)   # (without the pages being read)
        if not systems:
            return None
        cur = ed.system_of(mi)
        start = systems.index(cur) if cur in systems else 0
        pages = list(pr.pages)
        viewer = PageViewer(lambda i: gray_to_qimage(pr.load_page_gray(pages[i])), len(pages), 0,
                            header=False)   # zoom at the bottom, as in Corrections mode
        names = [dic.display_name(x["name"]) for x in dic.load().get("instruments", [])]
        # a system is found again by its place on the original (page, top of its first staff): a re-read or
        # a change of the score while the window is open shifts the measure numbers of the systems
        keys = [self._system_key(r) for r in systems]

        def cur(k):
            return self._find_system(keys[k], systems[k])

        def cur_fresh(k):
            # applying: the systems looked for again on the score as it is now (a re-read since the display can
            # have moved the measures; a stale range covered two systems: "16 staves requested for 32")
            self._sys_keys_memo = None
            return cur(k)

        def info(k):
            r_ = cur(k)
            d_ = self._system_info(r_, viewer)
            self._sync_page_to(self._system_page(r_))   # mode bar: page of the system
            return d_

        def apply(k, rows, staves=None, groups=None):
            return self._panel_apply(dlg, cur_fresh(k), keys[k], rows, staves, groups)

        def copy(k, rows, scope, groups=None):
            r_ = cur_fresh(k)
            return self._apply_and_verify(r_, rows, scope, groups=groups), self._copy_counts(r_).get(scope, 0)

        def keep(k, rows, n):
            r_ = cur_fresh(k)
            self.keep_counts(keys[k], rows, n, self._system_page(r_), self._system_rank(r_))
        dlg = SystemInstrumentsDialog(self, systems, start, info,
                                      apply, viewer, names,
                                      edit=lambda q: self.edit_part(pr.score.parts.index(q)),
                                      page_of=lambda k: self._system_page(cur(k)),
                                      delete=self._delete_instrument, copy=copy,
                                      reach=lambda k: self._copy_counts(cur(k)), parts=self._panel_parts,
                                      keep=keep, kept=lambda k: self.kept_counts(keys[k]), left=self._panel_left)
        dlg.project_ref, dlg.system_keys = pr, keys

        def pages_of_all():
            known = self._system_keys()
            return [self._system_page(self._find_system(k2, r, known)) for k2, r in zip(keys, systems)]
        dlg.pages_of_all = pages_of_all
        dlg.alike_fn = lambda k, h, gs, grouped=False: self._alike_systems(cur(k), h, gs, grouped)
        dlg.group_fn, dlg.cur_range = self.group_systems, cur_fresh
        dlg.staff_name = lambda k, h: self._staff_name(cur(k), h)
        dlg.kept_key = lambda k=None: keys[dlg.k if k is None else k]
        return dlg

    def _order_later(self, order):
        """Order of the instruments chosen in the panel during a reading: kept for its end (the pages being read
        have the former one)."""
        from . import reading_guard as guard
        ids = [q.id for q in order]
        if [q.id for q in self.project.score.parts if q.id in set(ids)] == ids:
            guard.drop(self, ("order", ""))
            return

        def later():
            ed = self.editor
            roots = [q for q in (guard.part_of(self, i) for i in ids) if q is not None]
            cur = [q for q in self.project.score.parts if ed.divisi_root(q.name)[1] == 1]
            # (instruments that arrived since: under the one they follow now)
            for k, q in enumerate(cur):
                if q not in roots:
                    roots.insert(roots.index(cur[k - 1]) + 1 if k else 0, q)
            ed._snapshot("Ordre des instruments", marks=True)
            ed.reorder_parts(roots)
            self._instruments_changed()
        if guard.pending(self, ("order", "")) != ids:
            guard.defer(self, ("order", ""), "ordre des instruments", later, ids)

    def _system_rank(self, r) -> int:
        """Rank of system r on its page."""
        pg = self._system_page(r)
        on = [rr for rr in self.editor.system_ranges() if self.editor.system_staves(*rr) and self._system_page(rr) == pg]
        return on.index(r) if r in on else 0

    def order_conflict(self, part, before) -> tuple | None:
        """(page, instrument) where part is printed on the other side of an instrument that it would pass if it
        went above before (None: at the end) in the list, although it is well placed now; None: no objection."""
        sc, ed = self.project.score, self.editor
        bases = [q for q in sc.parts if ed.divisi_root(q.name)[1] == 1]
        i = bases.index(part)
        j = len(bases) if before is None else bases.index(before)
        passed = bases[j:i] if j < i else bases[i + 1:j]
        for r in ed.system_ranges():
            order = [sc.parts[k] for k in ed.system_staves(*r)]
            if any(q is part for q in order):
                at = next(k for k, q in enumerate(order) if q is part)
                for k, q in enumerate(order):
                    if any(q is x for x in passed) and (k < at) == (j < i):
                        return self._system_page(r), q
        return None

    def move_instrument(self, part, before) -> bool:
        """Order of the instruments of the score: part goes above before (None: at the end). Its staves do not
        change: the order must stay that of the pages. Undoable."""
        from ..layout import specs_from_score
        sc, ed = self.project.score, self.editor
        bad = self.order_conflict(part, before)
        if bad is not None:
            above = sc.parts.index(bad[1]) < sc.parts.index(part)
            self.statusBar().showMessage(
                f"Page {bad[0] + 1}, « {part.full_name()} » est imprimé "
                + ("au-dessous" if above else "au-dessus") + f" de « {bad[1].full_name()} » : l'ordre de la liste "
                "suit celui des pages.", 10000)
            return False
        if self.bg is not None:
            from . import reading_guard as guard
            a, b = part.id, before.id if before is not None else None

            def later():
                p_, b_ = guard.part_of(self, a), guard.part_of(self, b)
                return p_ is not None and (b is None or b_ is not None) and self.move_instrument(p_, b_)
            guard.defer(self, ("order", a), f"« {part.full_name()} » déplacé dans la liste", later)
            return False
        bases = [q for q in sc.parts if ed.divisi_root(q.name)[1] == 1 and q is not part]
        k = len(bases) if before is None else next(i for i, q in enumerate(bases) if q is before)
        self._panel_left()
        ed._snapshot("Ordre des instruments", marks=True)
        ed.reorder_parts(bases[:k] + [part] + bases[k:])
        if self.project.specs is not None:
            self.project.specs = specs_from_score(sc)
        self._instruments_changed()
        return True

    def merge_instruments(self, dst, src, ask: bool = True) -> bool:
        """src and dst are one and the same instrument: dst receives the staves of src (instrument_merge). ask:
        refusal said in a window (otherwise a message: end of a reading)."""
        from .. import instrument_merge as IM
        from ..layout import specs_from_score
        if self.bg is not None:
            from . import reading_guard as guard
            a, b = dst.id, src.id
            try:
                IM.check(self.editor, dst, src)
            except ValueError as ex:
                QMessageBox.warning(self, "Fusionner deux instruments", str(ex))
                return False

            def later():
                d_, s_ = guard.part_of(self, a), guard.part_of(self, b)
                return d_ is not None and s_ is not None and self.merge_instruments(d_, s_, ask=False)
            guard.defer(self, ("merge", b), f"« {src.full_name()} » fusionné avec « {dst.full_name()} »", later)
            return False
        self._panel_left()
        try:
            res = IM.merge(self.editor, dst, src)
        except ValueError as ex:
            if ask:
                QMessageBox.warning(self, "Fusionner deux instruments", str(ex))
            else:
                from ..i18n import tr as _tr
                self.notify("Fusionner deux instruments", f"« {src.full_name()} », « {dst.full_name()} ». " + _tr(str(ex)))
                self.toast.show_message("« " + src.full_name() + " » : " + _tr(str(ex)), 12000)
            return False
        if self.project.specs is not None:
            self.project.specs = specs_from_score(self.project.score)
        self._instruments_changed()
        self.statusBar().showMessage(f"Instruments fusionnés : « {res.name} » a reçu {res.systems} système(s) "
                                     "(Ctrl+Z pour annuler).", 8000)
        return True

    def _instruments_changed(self):
        self._sys_keys_memo = None
        self.project.modified = True
        self._update_title()
        self._update_undo_state()
        self._refresh_or_panel()
        self.page_states_later()

    def _refresh_or_panel(self):
        """Score redrawn; instruments panel displayed: only when it closes (it stays open, on the same system)."""
        if getattr(self, "_sys_dialog_open", False):
            self._sys_dialog_dirty = True
            self.refresh_pages()
        else:
            self.refresh()

    def _delete_instrument(self, part) -> bool:
        """Instrument created by mistake: its measures merged into another instrument (on the systems
        where that one has no staff) or deleted. Undoable."""
        from PySide6.QtWidgets import QInputDialog
        sc = self.project.score
        if part not in sc.parts or len(sc.parts) < 2:
            return False
        pi = sc.parts.index(part)
        ed = self.editor
        n_sys = sum(1 for r in ed.system_ranges() if ed.staff_visible(pi, *r))
        others = [(k, q) for k, q in enumerate(sc.parts) if k != pi]
        # proposed first: the neighbours in the score
        others.sort(key=lambda t: abs(t[0] - pi))
        choices = ["Supprimer ses mesures"] + [f"Fondre dans « {q.full_name()} »" for _k, q in others]
        txt, ok = QInputDialog.getItem(
            self, "Supprimer l'instrument",
            f"« {part.full_name()} » a une portée sur {n_sys} système(s).\n\nQue deviennent ses mesures ?\n"
            "(Fondre : elles passent à l'instrument choisi sur les systèmes où il n'a pas de portée ; "
            "ailleurs elles sont supprimées. Ctrl+Z pour revenir en arrière.)", choices, 1 if others else 0, False)
        if not ok:
            return False
        k = choices.index(txt)
        into = others[k - 1][1] if k > 0 else None
        if self.bg is not None:
            from . import reading_guard as guard
            a, b = part.id, into.id if into is not None else None

            def later():
                p_, d_ = guard.part_of(self, a), guard.part_of(self, b)
                return p_ is not None and (b is None or d_ is not None) and self._delete_part(p_, d_)
            guard.defer(self, ("delete", a), f"« {part.full_name()} » supprimé", later)
            return False
        return self._delete_part(part, into)

    def _delete_part(self, part, into=None) -> bool:
        """Instrument deleted; into: the one that receives its measures (None: deleted as well)."""
        sc = self.project.score
        dst = sc.parts.index(into) if into is not None else None
        moved, lost = self.editor.delete_part(sc.parts.index(part), dst)
        self._instruments_changed()
        self.statusBar().showMessage(f"Instrument « {part.full_name()} » supprimé"
                                     + (f" : {moved} système(s) fondu(s)" if moved else "")
                                     + (f", {lost} système(s) de mesures supprimé(s)" if lost and dst is not None
                                        else (f" avec ses mesures ({lost} système(s))" if lost else "")) + ".", 6000)
        return True

    def _system_key(self, r):
        """(page, top) of system r on the original: top of its highest read staff."""
        sc = self.project.score
        best = None
        for pi in self.editor.system_staves(*r):
            for i in range(r[0], min(r[1] + 1, len(sc.parts[pi].measures))):
                b = sc.parts[pi].measures[i].bbox
                if b is not None and (best is None or (b.page, b.y) < best):
                    best = (b.page, b.y)
        return best

    def _find_system(self, key, old, known=None):
        """Current measures of the system found at key (page, top) — the system of the same page whose
        top is the nearest; old if it cannot be found. known: _system_keys(), when many are looked for at once."""
        if key is None:
            return old
        cands = []
        for r, k2 in self._system_keys() if known is None else known:
            if k2 is not None and k2[0] == key[0]:
                cands.append((abs(k2[1] - key[1]), r))
        return min(cands)[1] if cands else old

    def _system_keys(self) -> list:
        """[(system, key)] of the score, kept while the score does not change (the systems window
        looked for every system again at each page change: several seconds on a large score)."""
        ed = self.editor
        sc = self.project.score
        st = ed.undo_stack
        # (measures replaced by a re-read without an undo step: their ids change)
        sig = (id(sc), id(sc.parts), tuple((id(p.measures), len(p.measures)) for p in sc.parts),
               hash(tuple(tuple(map(id, p.measures)) for p in sc.parts)),   # (quick: asked for each system)
               len(st), id(st[-1]) if st else None, len(ed.redo_stack))
        memo = self.__dict__.get("_sys_keys_memo")
        if memo is not None and memo[0] == sig:
            return memo[1]
        out = [(r, self._system_key(r)) for r in ed.system_ranges() if ed.system_staves(*r)]
        self._sys_keys_memo = (sig, out)
        return out

    def _system_page(self, r) -> int:
        """Index of the page where system r (measures m0..m1) is; 0 if unknown."""
        m0, m1 = r
        for q in self.project.score.parts:
            for m in q.measures[m0:m1 + 1]:
                if m.bbox is not None:
                    return m.bbox.page
        return 0

    def _sync_page_to(self, idx: int):
        """Displayed page followed without reopening the systems window (page number of the bar,
        selected thumbnail)."""
        pages = list(self.project.pages)
        if not (0 <= idx < len(pages)) or pages[idx] is self.current_page:
            return
        self.page_states_later()
        self.current_page = pages[idx]
        self._update_page_nav()
        self.pages_list.blockSignals(True)
        for i in range(self.pages_list.count()):
            it = self.pages_list.item(i)
            it.setSelected(it.data(Qt.UserRole) == idx)
            if it.data(Qt.UserRole) == idx:
                self.pages_list.scrollToItem(it)
        self.pages_list.blockSignals(False)

    def _system_info(self, r, viewer) -> dict:
        """Data of the instruments window for system r (and markers on the page)."""
        sc = self.project.score
        ed = self.editor
        m0, m1 = r
        vis = ed.system_staves(m0, m1)

        counts, lus = self._system_counts(r)
        rows = [(q, q.full_name(), counts.get(pi, 0), " ".join(x for x in lus.get(pi, []) if x))
                for pi, q in enumerate(sc.parts) if ed.divisi_root(q.name)[1] == 1]

        def first_bbox(pi, rr):
            return next((sc.parts[pi].measures[i].bbox for i in range(rr[0], rr[1] + 1)
                         if sc.parts[pi].measures[i].bbox is not None), None)
        b0 = first_bbox(vis[0], r)
        pages = list(self.project.pages)
        pidx = next((k for k, pg in enumerate(pages) if pg.index == b0.page), 0)
        marks = []
        for k, pi in enumerate(vis):
            bbs = [sc.parts[pi].measures[i].bbox for i in range(m0, m1 + 1) if sc.parts[pi].measures[i].bbox]
            x0, y0 = min(b.x for b in bbs), min(b.y for b in bbs)
            x1, y1 = max(b.x + b.w for b in bbs), max(b.y + b.h for b in bbs)
            marks.append((x0, y0, x1 - x0, y1 - y0, str(k + 1)))
        # staves of this system detected but without any measure (their instrument was not found at the
        # reading): offered in the window as staves to assign (they are read at the re-read)
        unread = self._unread_staves(r, vis, pages[pidx])
        viewer.show_page(pidx)
        viewer.set_marks(pidx, marks, focus=(marks[0][0], marks[0][1], marks[-1][2],
                                             marks[-1][1] + marks[-1][3] - marks[0][1]))
        on_page = [rr for rr in ed.system_ranges() if ed.system_staves(*rr)
                   and (first_bbox(ed.system_staves(*rr)[0], rr) or b0).page == b0.page]
        no = on_page.index(r) + 1 if r in on_page else 1
        same = [rr for rr in on_page if rr != r and len(ed.system_staves(*rr)) == len(vis)]
        alls = self._similar_systems(r, "all")
        after = self._similar_systems(r, "after")
        return {"title": f"Page {pidx + 1}, système {no} (mesures {sc.parts[0].measures[m0].number}"
                         f"–{sc.parts[0].measures[m1].number})",
                "rows": rows, "groups": self._system_groups(r), "n_staves": len(vis), "same": len(same), "same_after": len(after),
                "same_all": len(alls), "unread": unread, **self._panel_structure(r, vis, pages[pidx], marks)}

    def _panel_structure(self, r, vis, page, marks) -> dict:
        """Staves drawn by hand on the page since its reading that belong to system r ("manual": x, y, w, h), and
        names of the staves already chosen for its next reading ("forced")."""
        if not getattr(page, "read", False):
            return {}
        mids = [(st.lines[0] + st.lines[-1]) / 2 for st in page.staves if len(st.lines) > 1]
        si = self._staff_system(r, page)
        out = []
        for x0, y0, x1, y1 in page.manual_staves or []:
            m = (y0 + y1) / 2
            if any(abs(m - v) < (y1 - y0) / 2 for v in mids):
                continue   # read since
            near = min((st for st in page.staves if len(st.lines) > 1),
                       key=lambda st: abs((st.lines[0] + st.lines[-1]) / 2 - m), default=None)
            if near is not None and near.system == si:
                out.append([x0, y0, x1 - x0, y1 - y0])
        forced = next((e[1] for e in (page.forced_systems or []) if e and e[0] == si), None)
        return {"manual": out, "forced": forced}

    def _staff_system(self, r, page):
        """System of the reading (StaffInfo.system) of the measures r on the page, or None."""
        sc = self.project.score
        sts = list(getattr(page, "staves", None) or [])
        ids = [sts[m.staff_index].system for pi in self.editor.system_staves(*r)
               for m in sc.parts[pi].measures[r[0]:r[1] + 1]
               if m.bbox is not None and m.bbox.page == page.index and 0 <= m.staff_index < len(sts)]
        return max(set(ids), key=ids.count) if ids else None

    def _remember_forced(self, r):
        """Instruments of system r as they are now, kept for the next reading of its page."""
        from ..shared_staves import remember
        page = self.project.pages[self._system_page(r)]
        si = self._staff_system(r, page)
        if si is None:
            return
        remember(self.project.score, page, si, *r)
        groups = self._staff_groups(r)
        names = []
        for g in groups:
            root, n = self.editor.divisi_root(g[0].name)
            names.append(g[0].full_name() if n == 1 else "+" + root)
        rest = [e for e in (page.forced_systems or []) if e and e[0] != si]
        n_read = sum(1 for st in page.staves if st.system == si)
        # (two instruments on one staff, or a staff without instrument: left to the reading)
        ok = all(len(g) == 1 for g in groups) and len(names) == n_read
        page.forced_systems = rest + ([[si, names]] if ok else [])

    def _unread_staves(self, r, vis, page) -> list:
        """Staves of the page in the system of r that have no measure (x, y, w, h)."""
        sc = self.project.score
        m0, m1 = r
        used = {sc.parts[pi].measures[i].staff_index for pi in vis for i in range(m0, m1 + 1)
                if sc.parts[pi].measures[i].bbox is not None and sc.parts[pi].measures[i].bbox.page == page.index}
        staves = list(getattr(page, "staves", None) or [])
        sys_ids = [staves[k].system for k in used if 0 <= k < len(staves)]
        if not sys_ids:
            return []
        sid = max(set(sys_ids), key=sys_ids.count)
        out = []
        for k, st in enumerate(staves):
            if k in used or st.system != sid or len(st.lines) < 2:
                continue
            sp = (st.lines[-1] - st.lines[0]) / max(1, len(st.lines) - 1)
            out.append([float(st.x0), float(st.lines[0] - sp), float(st.x1 - st.x0),
                        float(st.lines[-1] - st.lines[0] + 2 * sp)])
        # staves deleted before the reading and put back since: not among those of the reading
        from ..page_state import restored_staves
        mine = [st for st in staves if st.system == sid and len(st.lines) >= 2]
        for x0, y0, x1, y1 in restored_staves(page):
            c = (y0 + y1) / 2
            if mine and min(st.lines[0] for st in mine) - 6 * (y1 - y0) <= c <= \
                    max(st.lines[-1] for st in mine) + 6 * (y1 - y0) and \
                    min(staves, key=lambda st: abs(sum(st.lines) / max(1, len(st.lines)) - c)).system == sid:
                out.append([float(min(st.x0 for st in mine)), float(y0),
                            float(max(st.x1 for st in mine) - min(st.x0 for st in mine)), float(y1 - y0)])
        return out

    def _staff_labels(self, r) -> list:
        """Names read in front of the staves of system r, top to bottom."""
        sc = self.project.score
        pages = list(self.project.pages)
        out = []
        for pi in self.editor.system_staves(*r):
            m = next((m for m in sc.parts[pi].measures[r[0]:r[1] + 1] if m.bbox is not None), None)
            lab = ""
            if m is not None and 0 <= m.bbox.page < len(pages):
                sts = getattr(pages[m.bbox.page], "staves", None) or []
                if 0 <= m.staff_index < len(sts):
                    lab = sts[m.staff_index].label or ""
            out.append(lab)
        return out

    def _wanted_by_labels(self, rr, objs, by_label):
        """[(part, staves)] for the similar system rr: the staves named like those of the applied system take
        the same instrument, the others the instrument at their position; None if that gives an instrument
        twice (position kept)."""
        sc = self.project.score
        per_staff = [o for o, c in objs for _ in range(c)]
        labs = self._staff_labels(rr)
        if len(labs) != len(per_staff):
            return None
        got = []
        from ..layout import role_key
        for lb_, o in zip(labs, per_staff):
            k_ = role_key(lb_) if lb_ else ""
            got.append(by_label.get(k_, o) if k_ else o)
        if got == per_staff:
            return None
        multi = {id(o) for o, c in objs if c > 1}
        out = []
        for o in got:
            if out and out[-1][0] is o and id(o) in multi:
                out[-1][1] += 1
            else:
                out.append([o, 1])
        if len({id(o) for o, _ in out}) != len(out):
            return None
        return [(sc.parts.index(o), c) for o, c in out]

    def _forced_names(self, objs) -> list:
        """Names of the staves of a system for PageImage.forced_systems: [(part, number of staves)] → one
        name per staff, "+name" for the other staves of the same instrument."""
        out = []
        for obj, cnt in objs:
            nm = obj.full_name()
            out += [nm] + ["+" + nm] * (cnt - 1)
        return out

    def _staff_groups(self, r) -> list:
        """Parts of system r grouped by staff, from top to bottom: [[part, …], …] (two instruments
        sharing a staff: one group)."""
        ed = self.editor
        sc = self.project.score
        out, keys = [], []
        for pi_ in ed.system_staves(*r):
            q = sc.parts[pi_]
            b = next((q.measures[i].bbox for i in range(r[0], min(r[1] + 1, len(q.measures)))
                      if q.measures[i].bbox is not None), None)
            k = (b.page, q.measures[next(i for i in range(r[0], r[1] + 1) if q.measures[i].bbox is b)].staff_index) \
                if b is not None else None
            if k is not None and k in keys:
                out[keys.index(k)].append(q)
            else:
                keys.append(k)
                out.append([q])
        return out

    def _follow_substitutions(self, r, old_staves, respell: bool = True) -> int:
        """After a change of the instrument of some staves of system r ("Percussion" → "Drum set"): the
        following systems with as many staves whose staff at the same place still has the old
        instrument receive the new one too; the other staves stay as they are. respell False: the caller gives the
        pitches again itself. Returns the number of systems changed."""
        ed = self.editor
        self._sys_keys_memo = None
        new_g = self._staff_groups(r)
        if len(sum(new_g, [])) != len(old_staves):
            return 0
        # old groups: same staves as now (the parts of the window replaced one for one)
        old_g, k_ = [], 0
        for g in new_g:
            old_g.append(old_staves[k_:k_ + len(g)])
            k_ += len(g)
        subst = {}
        for o, n in zip(old_g, new_g):
            if len(o) == 1 and len(n) == 1 and o[0] is not n[0]:
                if subst.get(id(o[0]), n[0]) is not n[0]:
                    return 0   # (an instrument split between two others: no rule to follow)
                subst[id(o[0])] = (o[0], n[0])
        if not subst:
            return 0
        from . import reading_guard as guard
        guard.follow_later(self, r, old_g, subst)   # (pages being read: as soon as they are checked)
        return self._follow_on([rr for rr in ed.system_ranges() if rr[0] > r[0] and ed.system_staves(*rr)
                                and guard.free(self, rr)], old_g, subst, respell)

    def _follow_on(self, ranges, old_g, subst, respell: bool = True) -> int:
        """Changes of instruments subst ({id(part): (former, new)}) taken by those of the systems that have as many
        staves as old_g and still the former instrument at the same place. Returns the number of systems changed."""
        ed = self.editor
        sc = self.project.score
        n_done = 0
        for rr in ranges:
            g = self._staff_groups(rr)
            if len(g) != len(old_g):
                continue
            if any(id(q) in subst for h, gs, _sp in self._system_groups(rr) for q in (h, *gs)):
                continue   # (grouped by hand on that system)
            flat, changed = [], False
            for cur, o in zip(g, old_g):
                if len(cur) == 1 and len(o) == 1 and cur[0] is o[0] and id(o[0]) in subst:
                    flat.append(subst[id(o[0])][1])
                    changed = True
                else:
                    flat.extend(cur)
            if not changed or len({id(x) for x in flat}) != len(flat):
                continue
            try:
                ed.set_system_instruments(rr[0], rr[1], [(sc.parts.index(x), 1) for x in flat], record=False,
                                          respell=respell)
                self._remember_forced(rr)
                n_done += 1
            except ValueError:
                continue
        self._sys_keys_memo = None
        return n_done

    def _similar_systems(self, r, scope: str) -> list:
        """Systems similar to r (same number of staves), r excluded: scope "page" (same page),
        "after" (the following ones), "all" (all)."""
        ed = self.editor
        sc = self.project.score
        vis = ed.system_staves(*r)
        if not vis or scope in ("one", "", None, False):
            return []

        def page_of(rr):
            v = ed.system_staves(*rr)
            return next((sc.parts[v[0]].measures[i].bbox.page for i in range(rr[0], rr[1] + 1)
                         if v and sc.parts[v[0]].measures[i].bbox is not None), None)
        p0 = page_of(r)
        out = []
        from .reading_guard import free
        for rr in ed.system_ranges():
            if rr == r or len(ed.system_staves(*rr)) != len(vis) or not free(self, rr):
                continue
            if scope in ("page", True) and page_of(rr) != p0:
                continue
            if scope == "after" and rr[0] < r[0]:
                continue
            out.append(rr)
        return out

    def _named_systems(self, r, scope) -> list:
        """Systems with another number of staves than r where staves have the same names as in r but another
        instrument: [(system, [(part, staves)])] (see system_names.plan); scope as in _similar_systems."""
        from .. import system_names as SN
        from .reading_guard import free
        ed = self.editor
        parts = self.project.score.parts
        if scope in ("one", "", None, False):
            return []
        src = self._staff_groups(r)
        labs = self._staff_labels(r)
        if any(len(g) != 1 for g in src) or len(labs) != len(src) or not any(labs):
            return []
        src = [g[0] for g in src]
        page = self._system_page(r)
        out = []
        for rr in ed.system_ranges():
            if rr == r or (scope == "after" and rr[0] < r[0]) or not free(self, rr) or \
                    (scope in ("page", True) and self._system_page(rr) != page):
                continue
            cur = self._staff_groups(rr)
            if not cur or len(cur) == len(src) or any(len(g) != 1 for g in cur):
                continue
            wanted = SN.plan(labs, src, self._staff_labels(rr), [g[0] for g in cur], parts)
            if wanted is not None:
                out.append((rr, wanted))
        return out

    def _copy_counts(self, r) -> dict:
        """Systems that a copy of the instruments of r would reach, for each choice of the panel."""
        named = [rr for rr, _w in self._named_systems(r, "all")]
        page = self._system_page(r)
        n = {"all": len(named), "after": sum(1 for rr in named if rr[0] > r[0]),
             "page": sum(1 for rr in named if self._system_page(rr) == page)}
        return {s: len(self._similar_systems(r, s)) + n[s] for s in ("page", "after", "all")}

    def _copy_by_names(self, r, scope, groups=None) -> list:
        """Gives the instruments of r to the staves with the same names of the systems that have another number
        of staves. Returns the names read, to be learned."""
        ed = self.editor
        sc = self.project.score
        read = []
        for rr, wanted in self._named_systems(r, scope):
            read += ed.set_system_instruments(rr[0], rr[1], [(sc.parts.index(p), n) for p, n in wanted], record=False)
            if groups is not None:
                self._set_system_groups(rr, groups)
            self._remember_forced(rr)
        self._sys_keys_memo = None
        return read

    def _apply_and_verify(self, r, all_rows, page_all: bool, staves=None, learned=None, groups=None) -> str:
        """Instruments window applied to system r. The page is not considered checked for all that: only the
        user confirms it (blue button)."""
        try:
            page = list(self.project.pages)[self._system_page(r)]
        except Exception:  # noqa: BLE001
            page = None
        n0 = len(self.project.score.parts)
        new_names = [str(nm) for obj, nm, cnt, _p in all_rows if obj is None]
        from .reading_guard import score_lock
        with score_lock(self):
            err = self._apply_system(r, all_rows, page_all, staves, learned, groups)
        if not err:
            if new_names and len(self.project.score.parts) > n0:
                # new instrument: the following readings take it into account (list of the score's parts)
                self.project.specs = None
                if page is not None:
                    self.project.confirm_named(new_names, (page.index,))
            self.page_states_later()
        return err

    def _apply_system(self, r, all_rows, page_all: bool, staves=None, learned=None, groups=None) -> str:
        """Applies the instruments window to system r; returns an error message or "". page_all: also to the
        similar systems ("page", "after", "all"). staves: the staves of the system are not those of its reading
        any more ({"page", "added": drawn [x, y, w, h], "before": those already stored, "removed": [(page, x0,
        y0, x1, y1)], "n": staves of the panel, "count": how many the reading did not have}) — everything is stored on the page
        for its next reading, the notes of the score do not change. learned: list that receives the
        names to learn (learned at once otherwise). groups: instruments that share the staff of another one,
        [(rank of the host in all_rows, ranks of its guests, upper / lower voices)]; None: as they are."""
        from .. import dictionaries as dic
        from ..layout import spec_from_label, specs_from_score
        pr = self.project
        sc = pr.score
        ed = self.editor
        from . import reading_guard as guard
        if not guard.free(self, r):
            return guard.PAGE_BUSY
        m0, m1 = r
        vis = ed.system_staves(m0, m1)
        old_staves = [sc.parts[pi_] for pi_ in vis]   # (before a new instrument shifts the ranks)
        # parts of the window taken again from the score by their identifier: an undo (refused application,
        # Ctrl+Z) replaces the part objects by copies, the window kept the old ones — equal in value, they were
        # put in the score a second time (all the staves doubled: "9 staves requested for 17")
        ids_ = {id(p) for p in sc.parts}
        by_id = {getattr(p, "id", None): p for p in sc.parts}
        all_rows = [((by_id.get(getattr(o, "id", None), o) if o is not None and id(o) not in ids_ else o),
                     n, c, (by_id.get(getattr(pv, "id", None), pv) if pv is not None and id(pv) not in ids_
                            else pv)) + tuple(rest)
                    for o, n, c, pv, *rest in all_rows]
        # other systems: similar ones on the page (page_all=True / "page"), following ones, all
        same = self._similar_systems(r, "page" if page_all is True else page_all) if page_all else []
        # instruments grouped or ungrouped, nothing else: the staves are not given again
        only_groups = groups is not None and not staves and not page_all and self._same_as_score(r, all_rows)
        ed._snapshot("Instruments du système", marks=True)
        batch, ed._batch = ed._batch, True
        names_read = []
        try:
            objs, order = [], []
            prev_obj = None
            from ..tones import piece_keys
            piece = piece_keys(sc)
            for obj, name, cnt, _prev in all_rows:
                if obj is None:
                    sp = spec_from_label(name, name)
                    at = (sc.parts.index(prev_obj) + 1) if prev_obj is not None else 0
                    while at < len(sc.parts) and prev_obj is not None and \
                            ed.divisi_root(sc.parts[at].name)[0] == prev_obj.full_name():
                        at += 1
                    part = ed.insert_part(at, sp.name, like=sc.parts.index(prev_obj) if prev_obj else None)
                    tc, td = sp.transposition()
                    part.number, part.instrument, part.instrument_key, part.octave = (sp.number, sp.instrument,
                                                                                sp.instrument_key, sp.octave)
                    part.transpose_chromatic, part.transpose_diatonic = tc, td
                    st_ = getattr(name, "settings", None)
                    if st_:
                        # settings of the Instrument window: transposition, label (character), keys
                        from .. import dictionaries as _dic
                        part.transpose_chromatic, part.transpose_diatonic = st_["chromatic"], st_["diatonic"]
                        tk_ = next(((t, o) for t in _dic.TRANSPOSING_KEYS for o in range(-3, 4)
                                    if _dic.transposition_of(t, o) == (st_["chromatic"], st_["diatonic"])), None)
                        if tk_ is not None:
                            part.instrument_key, part.octave = tk_
                        part.display_label = st_.get("label", "") or ""
                        part.tones = [dict(t) for t in st_.get("tones") or []]
                        part.no_key = bool(st_.get("no_key"))
                    from .. import tones as _T
                    _T.follow_piece(sc, part, piece)
                    obj = part
                prev_obj = obj
                order.append(obj)
                if cnt:
                    objs.append((obj, cnt))
            # order of the list (instruments moved by dragging) kept in the score
            if self.bg is None:
                ed.reorder_parts(order)
            else:
                self._order_later(order)
            grouped = None if groups is None else [(order[h], [order[g] for g in gs], sp) for h, gs, sp in groups]
            if staves:
                self._store_structure(r, staves, objs, grouped)
            from ..layout import role_key
            by_label = None
            if same and not staves:
                # similar systems: each staff goes to the instrument of the staff with the same name here ("1 Not."
                # → the first notary), by position only when its name is not one of this system's names
                per_staff = [o for o, c in objs for _ in range(c)]
                labs_r = self._staff_labels(r)
                if len(labs_r) == len(per_staff):
                    cnt_ = {}
                    for lb_, o in zip(labs_r, per_staff):
                        k_ = role_key(lb_) if lb_ else ""
                        if k_:
                            cnt_.setdefault(k_, set()).add(id(o))
                    by_label = {}
                    single = {id(o) for o, c in objs if c == 1}
                    for lb_, o in zip(labs_r, per_staff):
                        k_ = role_key(lb_) if lb_ else ""
                        if k_ and len(cnt_[k_]) == 1 and id(o) in single:
                            by_label[k_] = o
            same_keys = [self._system_key(x) for x in same]
            skipped = []
            for rr, key_ in zip([r] + same, [None] + same_keys) if not staves else ():
                if rr != r:
                    # the systems are looked for again (place on the original): applying the previous ones can
                    # change the measure ranges of the systems, and a stale range covered two systems ("15 staves
                    # requested for 28")
                    self._sys_keys_memo = None
                    rr = self._find_system(key_, rr)
                    if len(ed.system_staves(*rr)) != sum(c for _o, c in objs):
                        skipped.append(rr)
                        continue
                wanted = [(sc.parts.index(o), c) for o, c in objs]
                before = [[q.id for q in g] for g in self._staff_groups(rr)] if rr != r else []
                if rr != r and by_label:
                    w2 = self._wanted_by_labels(rr, objs, by_label)
                    if w2 is not None:
                        wanted = w2
                self._applying_rr = rr
                try:
                    if not only_groups:
                        names_read += ed.set_system_instruments(rr[0], rr[1], wanted, record=False, respell=rr[0] < m0)
                    if grouped is not None:
                        self._set_system_groups(rr, grouped)
                    self._remember_forced(rr)
                    if rr != r:
                        self._copied_by_position(rr, before, by_label or {}, self._staff_labels(r))
                except ValueError as ex_:
                    if rr == r:
                        raise
                    skipped.append(rr)   # similar system that is not one after all: left as it is
                    try:
                        crashlog.log(f"système semblable ignoré : {ex_} ; mesures {rr[0]}–{rr[1]}")
                    except Exception:  # noqa: BLE001
                        pass
            if page_all and not staves:
                names_read += self._copy_by_names(r, "page" if page_all is True else page_all, grouped)
            if skipped:
                self.statusBar().showMessage(
                    f"{len(skipped)} système(s) semblable(s) laissé(s) tel(s) quel(s) : nombre de portées différent.",
                    8000)
            elif not page_all and not staves and not only_groups:
                n_f = self._followed_n = self._follow_substitutions(r, old_staves, respell=False)   # (_finish below)
                if n_f:
                    self.statusBar().showMessage(
                        f"Changement d'instrument repris sur {n_f} système(s) suivant(s) semblable(s) où la portée "
                        "avait le même instrument (Ctrl+Z pour annuler).", 10000)
        except ValueError as ex:
            ed._batch = batch
            ed.undo()
            try:
                vis_ = ed.system_staves(*r)
                rr_ = getattr(self, "_applying_rr", None) or r
                crashlog.log(f"instruments du système refusés : {ex} ; mesures {r[0]}–{r[1]} (refus sur "
                             f"{rr_[0]}–{rr_[1]}, portées {[sc.parts[i].full_name() for i in ed.system_staves(*rr_)]}, "
                             f"systèmes {ed.system_ranges()[:40]}) ; portées "
                             f"{[sc.parts[i].full_name() for i in vis_]} ; demandées "
                             f"{[(getattr(o, 'name', n), c) for o, n, c, *_ in all_rows if c]} ; {staves or ''}")
            except Exception:  # noqa: BLE001
                pass
            return str(ex)
        finally:
            ed._batch = batch
        for pi in range(len(sc.parts)):
            ed._finish(pi, range(m0, len(sc.parts[pi].measures)))
        if self.bg is not None and not staves:
            now = [q for g in self._staff_groups(r) for q in g]
            changed = {q.id for a, b in zip(old_staves, now) if a is not b for q in (a, b)} \
                if len(now) == len(old_staves) else {q.id for q in old_staves} ^ {q.id for q in now}
            if changed:
                guard.by_hand(self, changed, (self._system_page(r),))
        for lb, pi in dict.fromkeys(names_read):   # one application = one assignment
            q = sc.parts[pi]
            if ed.divisi_root(q.name)[1] == 1:
                if learned is None:
                    dic.learn_label(lb, q.instrument or q.name)
                else:
                    learned.append((lb, q.instrument or q.name))
        if pr.specs is not None and len(pr.specs) != len(sc.parts):
            pr.specs = specs_from_score(sc)
        elif pr.specs:
            for sp_, q in zip(pr.specs, sc.parts):
                sp_.labels = list(q.labels)
        pr.modified = True
        if getattr(self, "_sys_dialog_open", False):
            # instruments window open: score redrawn when it closes (the full rendering at each system made
            # moving to the next one very slow)
            self._sys_dialog_dirty = True
        else:
            self.refresh()
        self._update_title()
        self._update_undo_state()
        self.statusBar().showMessage("Noté sur la page, repris à sa relecture (bouton bleu)." if staves else
                                     "Instruments du système mis à jour.", 5000)
        return ""

    def _copied_by_position(self, rr, before, by_label, src_labels=None):
        """System rr received a copy: a staff whose instrument changed without its name being read there is only
        likely (same place) — the page is to confirm."""
        from ..layout import role_key
        from ..system_names import match_names
        now = [[q.id for q in g] for g in self._staff_groups(rr)]
        labs = self._staff_labels(rr)
        named = match_names(src_labels or [], labs)
        if len(now) == len(before) == len(labs) and not any(
                a != b and role_key(lb or "") not in by_label and named[k] != k
                for k, (a, b, lb) in enumerate(zip(before, now, labs))):
            return
        page = self.project.pages[self._system_page(rr)]
        why = f"Instruments copiés sans nom lu (système {self._system_rank(rr) + 1})"
        if why not in page.confirm:
            page.confirm = list(page.confirm) + [why]

    def _store_structure(self, r, staves: dict, objs, groups=None):
        """Staves drawn, deleted or read without instrument: kept on the page with the instruments chosen, for
        its next reading."""
        from ..page_state import structure
        page = self.project.pages[staves["page"]]

        def box(b):
            x, y, w, h = b
            return [int(x), int(y), int(x + w), int(y + h)]
        old = [box(b) for b in staves["before"]]
        page.manual_staves = [b for b in (page.manual_staves or []) if [int(v) for v in b] not in old] + \
            [box(b) for b in staves["added"]]
        page.removed_staves = list(page.removed_staves or []) + \
            [[int(v) for v in b[1:]] for b in staves["removed"]]
        si = self._staff_system(r, page)
        if si is not None:
            page.forced_systems = [e for e in (page.forced_systems or []) if e and e[0] != si] + \
                [[si, self._forced_names(objs)]]
            if groups is not None:
                from ..shared_staves import set_page_groups
                set_page_groups(page, si, [[h.full_name(), [g.full_name() for g in gs], sp, 0.0]
                                           for h, gs, sp in groups])
        ys = [m.bbox.y + m.bbox.h / 2 for pi in self.editor.system_staves(*r)
              for m in self.project.score.parts[pi].measures[r[0]:r[0] + 1] if m.bbox is not None]
        seen = dict(page.reread or {})
        if staves["count"] and not staves["removed"]:
            seen.update(kind="staves", n=int(staves["count"]), struct=structure(page))
        seen["ys"] = list(seen.get("ys", [])) + ([float(min(ys))] if ys else [])
        page.reread = seen

    def show_learned_labels(self):
        """Staff labels learned by reassignment ("Vons" → Violon…)."""
        from .. import dictionaries as dic
        d = dic.learned()
        if not d:
            QMessageBox.information(self, "Noms d'instruments appris",
                                    "Aucun nom appris pour l'instant.\nClic droit sur le nom d'un instrument "
                                    "d'un conducteur : dans la fenêtre des instruments, le nom lu devant une "
                                    "portée attribuée à un instrument est appris pour les pages suivantes et "
                                    "les autres partitions.")
            return
        lines = "\n".join(f"{k}  →  {v}" for k, v in sorted(d.items()))
        r = ask(self, "Noms d'instruments appris",
                                 f"{len(d)} nom(s) appris :\n\n{lines}\n\nTout oublier ?",
                                 QMessageBox.Yes | QMessageBox.No, QMessageBox.No, yes="Tout oublier", no="Garder")
        if r == QMessageBox.Yes:
            dic.forget_labels()



    def edit_part(self, pi=None):
        """Name and transposition of an instrument (right-click on its name)."""
        sc = self.project.score
        if pi is None:
            pi = self.editor.selected_part()
        if pi is None:
            loc = self.editor.current()
            pi = loc[0] if loc else (0 if sc.parts else None)
        if pi is None or not (0 <= pi < len(sc.parts)):
            return
        p = sc.parts[pi]
        from .. import tones as _T
        _T.declare_changes(p)   # changes of key found by the reading: shown in the window, and removable there
        snd = dict(getattr(p, "sound", None) or {})
        from . import reading_guard as guard
        now = (p.name, p.transpose_chromatic, p.transpose_diatonic, getattr(p, "display_label", "") or "",
               _T.part_tones(p) if p.tones else None, bool(getattr(p, "no_key", False)))
        r = dialogs.ask_part(self, *(guard.pending(self, ("part", p.id)) or now), sound=snd, part=p,
                             preview=lambda s_, p_=p: self.preview_part_sound(p_, s_),
                             preset_names=self.player.preset_names)
        self.player.stop()
        # (pages read while the window was open: the instrument may have another rank, or be a copy)
        p = guard.part_of(self, p.id)
        if p is None:
            return
        pi = self.project.score.parts.index(p)
        if r is not None and snd != (getattr(p, "sound", None) or {}):
            p.sound = snd
            self.project.modified = True
            if self._mixer is not None and self._mixer.isVisible():
                self._mixer.rebuild()
        if r and self.bg is not None:
            # name, transposition: at the end (the pages being read have the former ones)
            if (*r[:4], r[4] or None, *r[5:]) == now:
                guard.drop(self, ("part", p.id))
                return

            def later(i=p.id):
                q = guard.part_of(self, i)
                if q is None or not self.editor.set_part(self.project.score.parts.index(q), *r):
                    return False
                self._instruments_changed()
            guard.defer(self, ("part", p.id), f"« {p.full_name()} » devient « {r[0]} »" if r[0] != p.name else
                        f"réglages de « {p.full_name()} »", later, tuple(r))
            return
        if r and self.editor.set_part(pi, *r):
            self.project.modified = True
            self._refresh_or_panel()
            self._update_title()

    def edit_info(self, detected: str = "", note: str = ""):
        """Project information: title, composer… and project type (part, full score, full score
        rebuilt from parts, full score improved with parts)."""
        sc = self.project.score
        if not detected and not sc.parts:
            lay = getattr(self, "_detected_layout", None)
            detected = {"score": "score", "part": "part"}.get(getattr(lay, "kind", ""), "")
        r = dialogs.ask_info(self, sc, getattr(sc, "project_type", ""), detected, note)
        if not r:
            return
        meta, ptype = r
        self.editor.set_metadata(**meta)
        self.project.modified = True
        if not sc.parts and ptype != getattr(sc, "project_type", ""):
            self._apply_project_type(ptype)
        self.refresh()
        self.refresh_pages()
        self._update_title()
        self.update_modes()

    def _need_selection(self):
        loc = self.editor.current()
        if not loc:
            QMessageBox.information(self, "PartiScan", "Sélectionnez d'abord une note ou une mesure.")
        return loc

    def _set_clef(self, c):
        # the notes keep their written place on the staff (the pitches always follow the clefs of the score)
        self.run(self.editor.set_clef, c)

    def change_clef(self):
        loc = self._need_selection()
        if not loc:
            return
        # clef palette (symbols), at the click location
        self._object_panel("tb_clef", None)

    def change_key(self):
        loc = self.editor.attribute_target() or self._need_selection()
        if not loc:
            return
        _, key, _ = self.project.score.attributes_at(self.project.score.parts[loc[0]], loc[1])
        r = dialogs.ask_key(self, key)
        if r:
            self.run(self.editor.set_key, r[0], r[1])

    def change_multirest(self):
        loc = self._need_selection()
        if not loc:
            return
        m = self.project.score.parts[loc[0]].measures[loc[1]]
        v, ok = QInputDialog.getInt(self, "Pause de plusieurs mesures",
                                    "Nombre de mesures de pause\n(1 = pause simple, développée) :",
                                    max(2, m.multi_rest), 1, 999)
        if ok:
            self.run(self.editor.set_multirest, v)

    def change_tone(self):
        """Change of key of the instrument (natural horn in E → in F) at the selected measure, or after
        the selected barline."""
        from .. import tones as T
        ed = self.editor
        loc = ed.attribute_target()
        if not loc:
            self._need_selection()
            return
        sc = self.project.score
        p = sc.parts[loc[0]]
        mi = loc[1]
        r = dialogs.ask_tone(self, T.part_tones(p), T.tone_at(p, mi - 1 if mi > 0 else 0),
                             T.no_key_at(p, mi), T.tone_at(p, mi) if mi > 0 and p.measures[mi].tone else None)
        if r:
            self.run(ed.set_tone, *r)

    def change_time(self):
        bar = self.editor.attribute_target() if self.editor.selected_barline() else None
        loc = bar or self._need_selection()
        if not loc:
            return
        sc = self.project.score
        _, _, t = sc.attributes_at(sc.parts[loc[0]], loc[1])
        if loc[1] != 0 or bar:
            r = dialogs.ask_time(self, t)
            if r:
                self.run(self.editor.set_time, *r)
            return
        # first measure: pickup option; inserted after notes → they form the pickup
        e = loc[2]
        m0 = sc.parts[loc[0]].measures[0]
        evs = m0.voice_events(e.voice) if e is not None else []
        after_notes = e is not None and evs and evs[0] is not e
        from ..timing import measure_quarters
        cur_pickup = sc.pickup if sc.pickup is not None else (0 < measure_quarters(m0) < sc.expected_quarters(sc.parts[loc[0]], 0))
        note = ("Le chiffrage est placé avant la note sélectionnée : les notes qui la précèdent formeront l'anacrouse."
                if after_notes else "")
        r = dialogs.ask_time(self, t, True if after_notes else cur_pickup, note)
        if r:
            n, d, pk = r
            self._edit_op(self.editor.set_time_with_pickup, n, d, pk,
                          e.element_ids()[0] if (after_notes and pk) else None)

    # ------------------------------------------------- shortcuts by right-click
    def _install_shortcut_editing(self):
        """Right-click on a toolbar button or a menu entry: define its shortcut (one or two steps).
        Menu shortcuts: "menu_shortcuts" settings; palette entries and buttons without a model
        action: "user_shortcuts"."""
        def load(key):
            try:
                return json.loads(self.settings.value(key, "") or "{}")
            except (ValueError, TypeError):
                return {}
        self._menu_sc = load("menu_shortcuts")
        # menu entries renamed (0.54.0) or moved to another menu (0.60.1): shortcuts set by right-click follow them
        renamed = (("capture d'écran", "copie d'écran"), ("Un fichier par instrument", "Un fichier par partie"),
                   ("Ajouter une section (mouvement)", "Ajouter un mouvement"),
                   ("Parties exportées/Toutes", "Parties exportées/Tout cocher"),
                   ("Parties exportées/Aucune", "Parties exportées/Tout décocher")) + MOVED_ENTRIES
        moved = {}
        for pid_, seq_ in self._menu_sc.items():
            new_ = pid_
            for a_, b_ in renamed:
                new_ = new_.replace(a_, b_)
            moved[new_] = seq_
        if moved != self._menu_sc:
            self._menu_sc = moved
            self.settings.setValue("menu_shortcuts", json.dumps(moved, ensure_ascii=False))
        self._user_sc = load("user_shortcuts")
        # lists of terms of the Notation menu, now in the "Add a text" window: same terms, same shortcuts
        old_ = "menu:Notation/Textes/"
        if any(k.startswith(old_) for k in self._user_sc):
            self._user_sc = {("panel:tb_text/" + k[len(old_):] if k.startswith(old_) else k): v
                             for k, v in self._user_sc.items()}
            self.settings.setValue("user_shortcuts", json.dumps(self._user_sc, ensure_ascii=False))
        self.keymap.set_extra({"user:" + k: v for k, v in self._user_sc.items()})
        for pid, a in self._menubar_actions():
            if pid in self._menu_sc and not a.property("km"):
                a.setShortcut(QKeySequence(self._menu_sc[pid]))
                a.setShortcutContext(Qt.WindowShortcut)

    def _menubar_actions(self):
        """[(identifier, action)] of all entries of the menu bar."""
        from .reading_commands import shortcut_name
        out = []

        def walk(menu, path):
            for a in menu.actions():
                if a.isSeparator() or a.data() == "header":
                    continue
                t = shortcut_name(a)
                if a.menu() is not None:
                    walk(a.menu(), path + [t])
                else:
                    out.append(("menu:" + "/".join(path + [t]), a))
        for top in self.menuBar().actions():
            walk(top.menu(), [_atext(top).replace("&", "")])
        return out

    @staticmethod
    def _menu_chain(menu):
        """Menus from the root to "menu" (titles), and the root."""
        chain = []
        m = menu
        while m is not None:
            chain.append(m)
            parent = None
            ma = m.menuAction()
            for o in (ma.associatedObjects() if hasattr(ma, "associatedObjects") else ma.associatedWidgets()):
                if isinstance(o, QMenu) and o != m:
                    parent = o
                    break
            m = parent
        chain.reverse()
        return chain

    def _menu_entry_shortcut(self, a, menu):
        for w_ in QApplication.topLevelWidgets():
            if isinstance(w_, QMenu) and w_.isVisible():
                w_.close()
        text = _atext(a).replace("&", "").split("\t")[0]
        km = a.property("km")
        if km:
            self._edit_keymap_shortcut(km, text)
            return
        chain = self._menu_chain(menu)
        root = chain[0]
        titles = [_atext(m.menuAction()).replace("&", "") for m in chain]
        lazy = any(m.property("lazy") for m in chain)
        if root.property("panel"):
            pid = "panel:" + root.property("panel") + "/" + "/".join(titles[1:] + [text])
            self._edit_user_shortcut(pid, text)
            return
        in_bar = any(x == root.menuAction() for x in self.menuBar().actions())
        if in_bar:
            from .reading_commands import shortcut_name
            pid = "menu:" + "/".join(titles + [shortcut_name(a)])
            if lazy:
                self._edit_user_shortcut(pid, text)
            else:
                self._edit_menu_shortcut(pid, a, text)
            return
        self.statusBar().showMessage("Raccourci : faites un clic droit sur la même entrée dans la barre de "
                                     "menus ou dans les palettes.", 5000)

    def _button_shortcut(self, name):
        tips = NoteToolbar.TIPS
        if name in tips and name != "intervals":
            act, label = tips[name]
            self._edit_keymap_shortcut(act, label.split(" :")[0].split(" —")[0])
        else:
            self._edit_user_shortcut("button:" + name, name)

    def _ask_free(self, seq, own):
        """Shortcut already taken? Offers to remove it from the other action. False: abort."""
        from ..keymap import LABELS, normalize_seq
        if not seq:
            return True
        other = self.keymap.action_with(seq)
        qt_other = None
        n = normalize_seq(seq)
        for pid, a in self._menubar_actions():
            sc = a.shortcut().toString(QKeySequence.PortableText)
            if sc and pid != own and normalize_seq(sc) == n:
                qt_other = (pid, a)
        if other == own or (other is None and qt_other is None):
            return True
        name = (LABELS.get(other) or other.split("/", 1)[-1]) if other else qt_other[0].split("/")[-1]
        r = ask(self, "Raccourci déjà utilisé",
                                 f"« {seq} » est déjà utilisé par « {name} ».\nLe lui retirer ?", yes="Le lui retirer", no="Annuler")
        if r != QMessageBox.Yes:
            return False
        if other and other.startswith("user:"):
            self._user_sc.pop(other[5:], None)
            self.settings.setValue("user_shortcuts", json.dumps(self._user_sc, ensure_ascii=False))
            self.keymap.set_extra({"user:" + k: v for k, v in self._user_sc.items()})
        elif other:
            self.keymap.mapping[other] = ""
            self.keymap._index()
        if qt_other:
            qt_other[1].setShortcut(QKeySequence())
            self._menu_sc[qt_other[0]] = ""
            self.settings.setValue("menu_shortcuts", json.dumps(self._menu_sc, ensure_ascii=False))
        return True

    def _edit_keymap_shortcut(self, act, label):
        from .shortcut_dialog import ask_shortcut
        seq = ask_shortcut(self, label, self.keymap.shortcut(act))
        if seq is None or not self._ask_free(seq, act):
            return
        self.keymap.mapping[act] = seq
        self.keymap._index()
        self.settings.setValue("keymap", self.keymap.to_json())
        self._refresh_key_labels()
        self.note_bar.set_shortcuts(self.keymap)
        self.statusBar().showMessage(f"Raccourci de « {label} » : {_sc_readable(seq)}.", 4000)

    def _edit_menu_shortcut(self, pid, a, label):
        from .shortcut_dialog import ask_shortcut
        cur = a.shortcut().toString(QKeySequence.PortableText)
        seq = ask_shortcut(self, label, cur, menu=True)
        if seq is None or not self._ask_free(seq, pid):
            return
        a.setShortcut(QKeySequence(seq))
        a.setShortcutContext(Qt.WindowShortcut)
        self._menu_sc[pid] = seq
        self.settings.setValue("menu_shortcuts", json.dumps(self._menu_sc, ensure_ascii=False))
        self.statusBar().showMessage(f"Raccourci de « {label} » : {_sc_readable(seq)}.", 4000)

    def _edit_user_shortcut(self, pid, label):
        from .shortcut_dialog import ask_shortcut
        seq = ask_shortcut(self, label, self._user_sc.get(pid, ""))
        if seq is None or not self._ask_free(seq, "user:" + pid):
            return
        if seq:
            self._user_sc[pid] = seq
        else:
            self._user_sc.pop(pid, None)
        self.settings.setValue("user_shortcuts", json.dumps(self._user_sc, ensure_ascii=False))
        self.keymap.set_extra({"user:" + k: v for k, v in self._user_sc.items()})
        self.statusBar().showMessage(f"Raccourci de « {label} » : {_sc_readable(seq)}.", 4000)

    def _run_user_binding(self, pid):
        """Shortcut defined on a button or a recreated palette / menu entry."""
        kind, _, rest = pid.partition(":")
        if kind == "button":
            self._note_tool(rest)
            return
        if kind == "panelopen":
            b = self.object_bar.buttons.get(rest)
            if b is not None:
                self._object_panel(rest, b)
            return
        if kind == "panel":
            name, _, path = rest.partition("/")
            menu = self._object_panel(name, None, show=False)
            if menu is None:
                return
            for m in [menu]:
                m.setProperty("panel", name)
            target = self._find_in_menu(menu, path.split("/"))
            if target is not None:
                target.trigger()
            menu.deleteLater()
            return
        if kind == "menu":
            for p, a in self._menubar_actions():
                if p == pid:
                    a.trigger()
                    return
            # menu recreated on opening (dynamics, texts): fill it then search
            parts = rest.split("/")
            for top in self.menuBar().actions():
                if _atext(top).replace("&", "") == parts[0]:
                    a = self._find_in_menu(top.menu(), parts[1:], fill=True)
                    if a is not None:
                        a.trigger()
                    return

    @staticmethod
    def _find_in_menu(menu, path, fill=False):
        m = menu
        for k, t in enumerate(path):
            if fill:
                m.aboutToShow.emit()
            found = None
            for a in m.actions():
                if _atext(a).replace("&", "").split("\t")[0] == t:
                    found = a
                    break
            if found is None:
                return None
            if k == len(path) - 1:
                return found if found.menu() is None else None
            if found.menu() is None:
                return None
            m = found.menu()
        return None

    def move_note(self, d: int):
        """Moves the note within its measure, or all the selected notes, by the grid value (like Dorico)."""
        if not self._edit_op(self.editor.move_note, d * self.grid_quarters()):
            self.statusBar().showMessage("Déplacement impossible (bord de la mesure, n-olet ou pause de mesure).",
                                         3000)
        elif self.insert_mode:
            self._update_caret()

    def rebeam(self):
        """Recomputes the beams of the selected measures (otherwise of the note's measure)."""
        n = len(self.editor.selected_measures()) or 1
        if self._edit_op(self.editor.rebeam):
            self.statusBar().showMessage(f"Ligatures recalculées ({n} mesure(s)).", 4000)
        else:
            self.statusBar().showMessage("Recalculer les ligatures : sélectionnez des mesures ou une note.", 4000)

    def align_voices(self):
        if not self._edit_op(self.editor.align_voices):
            self.statusBar().showMessage("Aligner : sélectionnez (Ctrl+clic) deux notes de voix différentes dans "
                                         "une même mesure.", 5000)

    def swap_voices(self):
        r = self._edit_op(self.editor.swap_voices)
        if not r:
            self.statusBar().showMessage("Inverser les voix : sélectionnez un passage ou des mesures qui "
                                         "contiennent exactement deux voix.", 5000)
        else:
            self.statusBar().showMessage("Voix inversées.", 3000)

    def transpose_any(self):
        """Transpose: the selected measures, otherwise the score or one part."""
        if self.editor.selected_measures():
            self.transpose_measures()
        else:
            self.transpose()

    def remove_tremolo(self):
        loc = self.editor.current()
        if loc and loc[2] is not None and loc[2].tremolo_pair:
            self._tremolo_pair(0)
        else:
            self.run(self.editor.set_tremolo, 0)

    def transpose(self):
        if not self.project.score.parts:
            return
        ed = self.editor
        has_sel = bool(ed.selected_measures() or (ed.selection and ed.locate()))
        loc_ = ed.locate() if ed.selection else None
        n_ = loc_[3] if loc_ and len(loc_) > 3 and loc_[3] is not None else None
        r = dialogs.ask_transpose(self, [p.name for p in self.project.score.parts], selection=has_sel,
                                  start_pitch=n_.pitch if n_ is not None else None)
        if r:
            steps, semis, pi = r
            if pi == "sel":
                self._edit_op(ed.transpose_selection, steps, semis)
                return
            if self.editor.transpose(steps, semis, pi):
                self.project.modified = True
                self.refresh()

    # ============================================================ affichage
    def set_view_layout(self, key: str, init: bool = False):
        """Layout: original at the top and recognised score at the bottom ("stacked"), or side by
        side, original on the left ("side")."""
        key = "side" if key == "side" else "stacked"
        orient = Qt.Horizontal if key == "side" else Qt.Vertical
        self.selection_bar.set_layout(key)
        if not init:
            self.settings.setValue("view_layout", key)
        if self.splitter.orientation() == orient:
            return
        self.splitter.setOrientation(orient)
        self._restore_split()

    def _split_key(self) -> str:
        return "split_side" if self.splitter.orientation() == Qt.Horizontal else "split_stacked"

    def _save_split(self):
        sz = self.splitter.sizes()
        if len(sz) == 2 and sum(sz) > 100:
            self.settings.setValue(self._split_key(), round(sz[0] / sum(sz), 3))

    def _pages_strip(self, mode: str):
        """Width of the Score panel: one for Source mode (where pages are worked on), another one for the
        other modes; each is kept as the user leaves it."""
        if self.mode != mode or self.pages_dock.isHidden():
            return
        kind = "source" if mode == "source" else ""
        self._pages_kind = kind
        self.resizeDocks([self.pages_dock], [self._panel_width(kind)], Qt.Horizontal)
        self._panel_got = -1
        QTimer.singleShot(0, lambda: setattr(self, "_panel_got", self.pages_dock.width()))

    def _keep_panel_width(self):
        """Keeps the width chosen by the user, not the one a mode that needs more room has left to it."""
        kind = getattr(self, "_pages_kind", None)
        if kind is not None and not self.pages_dock.isHidden() and \
                self.__dict__.get("_panel_got", -1) not in (-1, self.pages_dock.width()):
            self._panel_got = self.pages_dock.width()
            self.settings.setValue(self.PANEL_KEY[kind], self.pages_dock.width())

    def toggle_concentration(self, on=None):
        """Focus mode (Corrections): the score and the palettes only; Score and Errors panels, mode
        bar and original hidden. Back: same command."""
        cur = bool(getattr(self, "_concentration", None))
        on = (not cur) if on is None else bool(on)
        if on and self.mode != "edition":
            on = False
        if on == cur:
            b_ = getattr(getattr(self, "edition_pane", None), "focus_b", None)
            if b_ is not None:
                b_.setChecked(on)
            return
        if on:
            ws = [self.pages_dock, self.timing_dock, self.main_toolbar]
            orig = self.splitter.widget(0) if self.splitter.count() else None
            if orig is not None:
                ws.append(orig)
            self._concentration = [(w_, w_.isVisible()) for w_ in ws]
            for w_ in ws:
                w_.setVisible(False)
        else:
            for w_, vis in self._concentration or []:
                w_.setVisible(vis)
            self._concentration = None
            if self.mode == "edition":
                QTimer.singleShot(0, self._restore_split)
        b_ = getattr(getattr(self, "edition_pane", None), "focus_b", None)
        if b_ is not None:
            b_.setChecked(on)
        a_ = getattr(self, "concentration_act", None)
        if a_ is not None:
            a_.setChecked(on)
        self.statusBar().showMessage("Partition reconnue agrandie : Ctrl+F11 pour revenir." if on else "", 4000)

    def _restore_split(self):
        """Original / recognised score split stored (default: the original takes a third at the top,
        45% side by side)."""
        sz = self.splitter.sizes()
        tot = sum(sz)
        if len(sz) != 2 or tot < 100:
            return
        side = self.splitter.orientation() == Qt.Horizontal
        try:
            f = float(self.settings.value(self._split_key(), 0.45 if side else 0.33))
        except (TypeError, ValueError):
            f = 0.45 if side else 0.33
        f = min(0.85, max(0.12, f))
        if abs(sz[0] - tot * f) > 4:
            self.splitter.setSizes([int(tot * f), tot - int(tot * f)])

    def _zoom_slider(self, v: int):
        """Zoom slider: absolute value; linked zoom: the original takes the scale giving this staff
        size, the recognised score follows."""
        page = self.current_page
        sp = getattr(page, "staff_space", 0.0) if page is not None else 0.0
        if self._zoom_linked() and sp:
            target = v * 0.18 / sp
            cur = self.page_view.scale_factor() or 1.0
            if abs(target / cur - 1) > 0.01:
                self.page_view.zoom_by(target / cur)
            return
        v = min(ZOOM_MAX, int(v))
        if v != self.score_view.zoom:
            self.score_view.zoom = int(v)
            if self.overview():
                self.settings.setValue("overview_zoom", int(v))
            self._schedule_render()

    def grid_quarters(self):
        from ..model import TYPE_QUARTERS
        return TYPE_QUARTERS.get(self.selection_bar.grid_value(), Fraction(1, 2))

    def zoom_fit(self, _again: bool = True):
        """Zoom of the recognised score such that the whole displayed page fits in the view (the
        engraved height varies roughly as the square of the zoom)."""
        view_h = max(100, self.score_view.height() - 20)

        def got(h):
            try:
                h = float(h or 0)
            except (TypeError, ValueError):
                return
            if h <= 0:
                return
            import math
            z = self.score_view.zoom * math.sqrt(view_h * 0.96 / h)
            z = int(max(15, min(ZOOM_MAX, z)))
            if abs(z - self.score_view.zoom) <= 1:
                return
            self.selection_bar.set_zoom(z)
            self._zoom_slider(z)
            if _again:  # 2nd adjustment once the page is re-engraved
                QTimer.singleShot(1500, lambda: self.zoom_fit(False))
        self.score_view.page().runJavaScript(
            "(function(){const p=document.getElementById('pages');return p?p.scrollHeight:0;})()", 0, got)

    def zoom_score(self, f):
        if self._zoom_linked() and self._linked_zoom() is not None:
            self.page_view.zoom_by(f)  # both views keep the same scale
            return
        self.score_view.zoom = max(15, min(ZOOM_MAX, int(self.score_view.zoom * f)))
        self.selection_bar.set_zoom(self.score_view.zoom)
        if self.overview():
            self.settings.setValue("overview_zoom", self.score_view.zoom)
        self._schedule_render()

    def _schedule_render(self):
        """A single rendering once the zoom is stable (wheel, slider), not one per notch."""
        if not hasattr(self, "_render_timer"):
            self._render_timer = QTimer(self)
            self._render_timer.setSingleShot(True)
            self._render_timer.timeout.connect(self._render_after_zoom)
        self._render_timer.start(250)

    def _render_after_zoom(self):
        self._force_scroll_sync = True
        self._refresh_view()

    def _refresh_view(self, **kw):
        """Same content drawn again (window resized, zoom): the panels of Recognition mode stay as they are."""
        self._same_content = True
        try:
            self.refresh(**kw)
        finally:
            self._same_content = False

    def _page_zoom_limit(self):
        """Maximum scale of the original in linked zoom: the one giving 200% to the recognised
        score."""
        page = getattr(self, "current_page", None)
        sp = getattr(page, "staff_space", 0.0) if page is not None else 0.0
        if not (getattr(self, "zoom_link", False) and sp):
            return None
        return ZOOM_MAX * 0.18 / sp

    def _linked_zoom(self):
        """Zoom of the recognised score giving the same staff space as the original."""
        page = self.current_page
        sp = getattr(page, "staff_space", 0.0) if page is not None else 0.0
        if not sp:
            return None
        return max(15, min(ZOOM_MAX, int(round(self.page_view.scale_factor() * sp / 0.18))))

    def _page_zoom_changed(self):
        self._zoom_from_page = False   # zoom requested on the original: followed exactly
        self._zoom_timer.start()

    def _sync_zoom(self):
        if not self._zoom_linked():
            return
        z = self._linked_zoom()
        cur = self.score_view.zoom
        if getattr(self, "_zoom_from_page", False) and getattr(self.player, "playing", False):
            # page turned by the playback: the recognised score keeps its zoom (a second engraving at each page
            # with another staff space made the score jump while listening)
            return
        if getattr(self, "_zoom_from_page", False) and z is not None and cur and \
                abs(z - cur) <= max(1, 0.08 * cur):
            # another page with a barely different staff space: no new engraving (long for a large score, and
            # the recognised score lost its place)
            return
        if z is not None and z != self.score_view.zoom:
            crashlog.breadcrumb(f"zoom lié : {self.score_view.zoom} → {z}")
            self.score_view.zoom = z
            self.selection_bar.set_zoom(z)
            self._schedule_render()

    def toggle_zoom_link(self):
        self.zoom_link = self.zoom_link_act.isChecked()
        self.settings.setValue("zoom_link", self.zoom_link)
        self._sync_zoom()

    def toggle_align(self):
        self.score_view.align_measures = self.align_act.isChecked()
        self.settings.setValue("align_measures", "true" if self.score_view.align_measures else "false")
        self._force_scroll_sync = True
        self.refresh()

    def toggle_one_line(self):
        self._force_scroll_sync = True
        self.score_view.one_line = self.one_line_act.isChecked()
        self.settings.setValue("score_one_line", "true" if self.score_view.one_line else "false")
        self.refresh()
        self._sync_score_scroll()

    def _sync_score_scroll(self):
        """The recognised score follows the scrolling of the original (same first measure visible on
        the left; full score: same staff at the top)."""
        import time as _t
        if self.overview():
            self._overview_follow()
            return
        if getattr(self, "_play_turning", False):
            return  # page turned by the playback: the score is placed by the notes heard
        if _t.time() - getattr(self, "_page_prog_scroll", 0) < 0.4:
            return  # scrolling of the original driven by the recognised score
        if not hasattr(self, "_scroll_timer"):
            from PySide6.QtCore import QTimer
            self._scroll_timer = QTimer(self)
            self._scroll_timer.setSingleShot(True)
            self._scroll_timer.timeout.connect(self._do_sync_score_scroll)
        self._scroll_timer.start(60)

    def _do_sync_score_scroll(self):
        if self.overview():
            return self._overview_follow()
        page = self.current_page
        sc = self.project.score
        if page is None or not sc.parts:
            return
        vis = self.page_view.mapToScene(self.page_view.viewport().rect()).boundingRect()
        conductor = sc.kind == "score" or self.rebuilt_conductor()
        # vertical extent of each measure (system) on the page
        ext: dict[int, list] = {}
        for p in sc.parts:
            for mi, m in enumerate(p.measures):
                b = m.bbox
                if b is not None and b.page == page.index:
                    e_ = ext.setdefault(mi, [b.y, b.y + b.h, b])
                    e_[0], e_[1] = min(e_[0], b.y), max(e_[1], b.y + b.h)
        best = None
        for mi, (y0, y1, b) in ext.items():
            if y1 < vis.top() or y0 > vis.bottom():
                continue  # system out of view
            if b.x + b.w <= vis.left() + 4:
                continue
            frac = max(0.0, (vis.left() - b.x) / b.w) if b.w else 0.0
            key = (y0 > vis.top() + 0.5 * vis.height() and y1 > vis.bottom(), round(y0 / 50), mi)
            if best is None or key < best[0]:
                best = (key, mi, frac)
        if best is None:
            return
        w_ = getattr(self, "_window", None)
        if self.project.is_parts() and isinstance(w_, range) and best[1] not in w_ \
                and not getattr(self, "_in_window_shift", False):
            # engraved excerpt of a large score: the measure of the original is outside the excerpt, which
            # follows it
            self._rb_anchor = best[1]
            self._in_window_shift = True
            try:
                self._render_score()
            finally:
                self._in_window_shift = False
        si, fy = None, 0.0
        if conductor:
            # highest visible staff: same staff at the top of the recognised score
            for k, p in enumerate(sc.parts):
                b = p.measures[best[1]].bbox if best[1] < len(p.measures) else None
                if b is None or b.page != page.index:
                    continue
                if b.y + b.h > vis.top():
                    si, fy = k, max(0.0, min(1.0, (vis.top() - b.y) / b.h)) if b.h else 0.0
                    break
        self.score_view.scroll_to_measure(best[1], best[2], si, fy)

    def _follow_score_scroll(self, arg: str):
        """Scrolling of the recognised score: the original follows (the top-left measure of the
        bottom view brought to the top left of the top view; full score: the top staff too)."""
        try:
            parts_ = arg.split(",")
            mi = int(parts_[0]) + getattr(self.score_view, "window_start", 0)
            frac = float(parts_[1])
            si = int(parts_[2]) if len(parts_) > 2 else None
            fy = float(parts_[3]) if len(parts_) > 3 else 0.0
        except ValueError:
            return
        if self.overview():
            self._overview_mi = mi      # (the original only follows the clicks)
            return
        self.score_view.note_view(mi)   # engraving in pieces: the one in view first
        page = self.current_page
        sc = self.project.score
        if page is None or not sc.parts:
            return
        shown_ = getattr(self, "_parts_shown", None)
        boxes = [p.measures[mi].bbox for k_, p in enumerate(sc.parts)
                 if (shown_ is None or k_ in shown_) and mi < len(p.measures) and p.measures[mi].bbox is not None]
        rebuilt = self.rebuilt_conductor()
        if rebuilt:
            # rebuilt full score: the original shows the part of the selection (otherwise that of the top
            # staff of the view)
            loc_ = self.editor.current()
            if loc_ and loc_[0] < len(sc.parts) and mi < len(sc.parts[loc_[0]].measures) \
                    and sc.parts[loc_[0]].measures[mi].bbox is not None:
                si, fy = loc_[0], 0.0
            # a part whose measure is on the displayed page keeps it: otherwise the original went from the
            # page of one part to that of another at each scroll, and the recognised score, which follows
            # it, sent it back (the original "trembled")
            here = [k_ for k_, p in enumerate(sc.parts) if mi < len(p.measures)
                    and (shown_ is None or k_ in shown_)
                    and p.measures[mi].bbox is not None and p.measures[mi].bbox.page == page.index]
            if here and si not in here:
                si, fy = here[0], fy if si is None else 0.0
            if shown_ is not None and si not in shown_:
                # a single part displayed: the original is always its own
                si = next((k_ for k_ in shown_ if k_ < len(sc.parts) and mi < len(sc.parts[k_].measures)
                           and sc.parts[k_].measures[mi].bbox is not None), si)
                fy = 0.0
        if rebuilt and si is not None and 0 <= si < len(sc.parts) and mi < len(sc.parts[si].measures) \
                and sc.parts[si].measures[mi].bbox is not None:
            boxes = [sc.parts[si].measures[mi].bbox]   # rebuilt full score: the page of the top staff
        if not boxes:
            return
        import time as _t
        if not any(b_.page == page.index for b_ in boxes):
            pg = next((pg for pg in self.project.pages if pg.index == boxes[0].page), None)
            if pg is None:
                return
            self._page_prog_scroll = _t.time()
            self.show_page(pg, keep_view=True)
            page = pg
        cands = [b_ for b_ in boxes if b_.page == page.index]
        vis = self.page_view.mapToScene(self.page_view.viewport().rect()).boundingRect()
        b = min(cands, key=lambda b_: abs((b_.y + b_.h / 2) - vis.center().y()))
        if (sc.kind == "score" or rebuilt) and si is not None and si < len(sc.parts) \
                and mi < len(sc.parts[si].measures):
            bs = sc.parts[si].measures[mi].bbox
            if bs is not None and bs.page == page.index:
                b = bs
        x = b.x + frac * b.w
        self._page_prog_scroll = _t.time()
        hs, vs = self.page_view.horizontalScrollBar(), self.page_view.verticalScrollBar()
        k = self.page_view.transform().m11() or 1.0
        dead = 6   # small rounding differences: no back and forth

        def _move(bar, delta):
            if abs(delta) > dead:
                bar.setValue(bar.value() + delta)
        _move(hs, int(round((x - vis.left()) * k)) - 24)
        if (sc.kind == "score" or rebuilt) and si is not None:
            y = b.y + fy * b.h
            _move(vs, int(round((y - vis.top()) * k)) - 24)
        else:
            _move(vs, int(round((b.y - vis.top()) * k)) - 30)

    def toggle_layout(self):
        self.score_view.original_layout = self.layout_act.isChecked()
        self.refresh()

    def toggle_overlay(self):
        self.page_view.show_overlay = self.overlay_act.isChecked()
        self.show_page(self.current_page, keep_view=True)

    def showEvent(self, ev):  # noqa: N802
        super().showEvent(ev)
        if not getattr(self, "_shown_once", False):
            self._shown_once = True
            # the rendering engine does not yet have its size or its smoothing at the first display:
            # re-engraved as after a resize
            QTimer.singleShot(700, self._nudge_views)
            QTimer.singleShot(2000, self._nudge_views)
            QTimer.singleShot(2500, self._check_profiles_after_update)
            QTimer.singleShot(3500, lambda: getattr(self, "tours", None) and self.tours.offer_at_start())

    def _check_profiles_after_update(self):
        """After an engine update, training profiles created with the old version may hinder the
        reading: offer to re-check them on their reference scores (once per version)."""
        from .. import learning as L
        try:
            keys = L.profiles_to_check()
        except Exception:  # noqa: BLE001
            return
        if not keys or self.settings.value("profiles_checked_version", "") == __version__:
            return
        self.settings.setValue("profiles_checked_version", __version__)
        r = ask(
            self, "Apprentissage",
            f"PartiScan a été mis à jour. {len(keys)} profil(s) d'apprentissage ont été créés avec une version "
            "précédente du moteur : ils peuvent maintenant faire lire moins bien.\n\nLes vérifier sur leurs "
            "partitions de référence (lecture avec et sans le profil, quelques minutes) ? Un profil qui fait "
            "lire moins bien est désactivé (réactivable dans Apprentissage ▸ Gérer).", yes="Vérifier les profils", no="Plus tard")
        if r != QMessageBox.Yes:
            return

        def done(report):
            from .learning_dialogs import profile_label
            lines = [f"{profile_label(x['key'])} : {L.STATUS_LABELS.get(x['status'], x['status'])}" +
                     (f" ({x['with']:.1%} avec, {x['without']:.1%} sans)" if "with" in x else "") for x in report]
            QMessageBox.information(self, "Apprentissage", "Vérification des profils :\n\n" + "\n".join(lines))
        self._run_task("Vérification des profils", L.revalidate_profiles, keys, done=done)

    def _nudge_views(self):
        """At startup, the bottom area stays without smoothing as long as it has not been resized: it
        is resized by one pixel, then back."""
        try:
            sz = self.splitter.sizes()
            if len(sz) == 2 and sz[1] > 10:
                self.splitter.setSizes([sz[0] + 1, sz[1] - 1])
                QTimer.singleShot(80, lambda: self.splitter.setSizes(sz))
        except Exception:  # noqa: BLE001
            pass
        self._rerender_later()

    def _rerender_later(self):
        try:
            self._render_score()
            self.refresh(rerender=False)
        except Exception:  # noqa: BLE001
            pass

    def changeEvent(self, ev):  # noqa: N802
        super().changeEvent(ev)
        if ev.type() == ev.Type.WindowStateChange and getattr(self, "_grips", None):
            from .titlebar import place_grips
            place_grips(self, self._grips)

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        if getattr(self, "_grips", None):
            from .titlebar import place_grips
            place_grips(self, self._grips)
        self._redraw_resized()

    def _score_resized(self):
        """Splitter, panel shown or hidden: the lines of the overview follow the width of the view."""
        old = getattr(self, "_overview_size", None)
        if old is not None and self.overview() and old[0] != self.score_view.width():
            self._redraw_resized()

    def _redraw_resized(self):
        if not hasattr(self, "_resize_timer"):
            self._resize_timer = QTimer(self)
            self._resize_timer.setSingleShot(True)
            self._resize_timer.timeout.connect(lambda: self._render_score() or self._refresh_view(rerender=False))
        self._resize_timer.start(400)

    # ============================================================ playback
    def toggle_play(self):
        if self.player.playing:
            self.player.stop()
        else:
            self.play()

    def play(self, from_selection=True, from_start=False, parts=None):
        """Plays the recognised score: from the selected element (note, rest, measure), otherwise from
        the start."""
        sc = self.project.score
        if not sc.parts:
            self.statusBar().showMessage("Rien à lire : la partition reconnue est vide.", 4000)
            return
        from ..playback import perform
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            perf = perform(sc, self.tempo, self.player.speed, fixed=self.player.fixed_tempo)
        finally:
            QApplication.restoreOverrideCursor()
        start = 0.0
        if from_selection and not from_start:
            if parts is None:
                parts = self._play_parts()
            if parts and len(parts) < len(sc.parts):
                from ..shared_staves import spans_on
                at = self._play_anchor()
                for s in spans_on(sc, at[1], at[1]) if at is not None else ():
                    if s.host in parts:   # (the staff of a group is that of all its instruments)
                        parts = set(parts) | set(s.guests)
                perf = perf.only(parts)     # selected measures or notes: only their staves are heard
            anchor = self._play_anchor()
            if anchor is not None:
                start = perf.time_of(anchor[2], anchor[1]) if anchor[2] else perf.time_of_measure(anchor[1])
        self._play_window = getattr(self, "_window", None)
        self._followed_measure = None
        self._playing_parts = {n.part for n in perf.notes} if parts else None
        self.score_view.play_start()
        self.player.play(sc, start, self.tempo, perf=perf)
        try:
            self.transport.set_tempo(perf.bpm_at(start))
        except Exception:  # noqa: BLE001 — display only
            pass

    def _replay_here(self):
        """Speed or fixed tempo changed during playback: playback goes on from the measure being played
        with the new tempo."""
        pl = self.player
        if not pl.playing or getattr(pl, "perf", None) is None:
            return
        mi = getattr(pl, "current_measure", None)
        sc = self.project.score
        from ..playback import perform
        perf = perform(sc, self.tempo, pl.speed, fixed=pl.fixed_tempo)
        parts = getattr(self, "_playing_parts", None)
        if parts:
            perf = perf.only(parts)
        start = perf.time_of_measure(mi) if mi is not None else 0.0
        pl.play(sc, start, self.tempo, perf=perf)

    def _clicked_for_sound(self, element_id):
        """Click on a note or an object: during playback, playback restarts from it; otherwise the
        clicked note is heard."""
        if not element_id:
            return
        if self.player.playing:
            # the staves already heard stay the same (whole score, or the staves of the selection)
            self.play(parts=getattr(self, "_playing_parts", None) or set(range(len(self.project.score.parts))))
        else:
            self.audition(element_id)

    def audition(self, element_id):
        """Click on a note: it is heard (the clicked note, or the whole chord when the stem or the
        chord is clicked), with the sound of its instrument; not during playback."""
        if not element_id or self.player.playing or \
                not self.settings.value("playback/click_note", True, type=bool):
            return
        from .. import playback as PB
        try:
            loc = self.project.score.find(element_id)
            if not loc or loc[2] is None:
                return
            pi, mi, e, n = loc
            note = n if n is not None and n.id == element_id else None
            keys = PB.element_keys(self.project.score, pi, mi, e, note)
            if not keys:
                return
            part = self.project.score.parts[pi]
            snd = PB.sound_of(part)
            self.player.preview(PB.program_of(part), PB.unpitched(part), [tuple(keys)], int(snd["volume"]),
                                int(snd["pan"]), dur=0.7, quiet=True)
        except Exception:  # noqa: BLE001
            pass

    def _play_anchor(self):
        """(part, measure, element id | None) where playback starts: the selected note, rest or chord,
        or the selected object (dynamic, text, hairpin, slur, tuplet, articulation, clef / key / time
        signature, barline: the measure after it, measure); None: nothing selected."""
        ed = self.editor
        sc = self.project.score
        sel = ed.selection
        try:
            ms = ed.selected_measures()
        except Exception:  # noqa: BLE001
            ms = []
        if ms:
            return min(ms, key=lambda x: (x[1], x[0])) + (None,)
        if not sel:
            return None
        try:
            if sel.startswith("part:"):
                return int(sel[5:]), 0, None
            if sel.startswith("bar:"):
                loc = sc.find(sel[4:])
                if not loc:
                    return None
                nxt = loc[1] + 1
                return (loc[0], nxt, None) if nxt < len(sc.parts[loc[0]].measures) else (loc[0], loc[1], None)
            if sel.startswith("attr:"):
                ref = sel.split(":", 2)[2]
            elif sel.startswith(("mark:", "slur:", "tie:")):
                ref = sel.split(":")[2] if sel.startswith("mark:") else sel.split(":")[1]
            elif sel.startswith("tup:"):
                ref = sel[4:].split(",")[0]
            else:
                ref = sel
            loc = sc.find(ref)
            if not loc:
                return None
            pi, mi, e, n = loc
            if e is not None:
                return pi, mi, (n.id if n is not None and n.id == ref else e.id)
            for dr in sc.parts[pi].measures[mi].directions:
                if dr.id == ref:      # dynamic, text, tempo, hairpin: from the event it is attached to
                    return pi, mi, dr.event_id
            return pi, mi, None
        except Exception:  # noqa: BLE001
            return None

    def _play_parts(self) -> set[int]:
        """Parts (staves) heard: those of the selected measures or of several selected notes; empty (all
        staves): nothing selected, or a single note or object."""
        ed = self.editor
        try:
            ms = ed.selected_measures()
        except Exception:  # noqa: BLE001
            ms = []
        if ms:
            return {pi for pi, _mi in ms}
        out = set()
        if not ed.extra:
            return out      # a single note or object: playback from it, all staves
        try:
            ids = ed.selected_ids() if ed.selection else []
        except Exception:  # noqa: BLE001
            ids = []
        for i in ids:
            loc = self.project.score.find(i)
            if loc:
                out.add(loc[0])
        return out

    def _play_speed(self, pct: int):
        self.player.speed = max(0.25, pct / 100)
        self.settings.setValue("playback/speed", int(pct))
        self._replay_soon()

    def _play_fixed(self, bpm: int):
        self.player.fixed_tempo = int(bpm or 0)
        self.settings.setValue("playback/fixed", int(bpm or 0))
        self._replay_soon()

    def _replay_soon(self):
        t = self.__dict__.get("_replay_timer")
        if t is None:
            t = self._replay_timer = QTimer(self)
            t.setSingleShot(True)
            t.timeout.connect(self._replay_here)
        t.start(250)   # (slider dragged: once it stops)

    def _on_play_position(self, ids):
        self.score_view.set_playing(ids)
        if not ids or not self.player.playing:
            return
        # the music heard is outside the engraved excerpt (large score, page by page): the score follows,
        # once per measure, without touching the selection
        mi = getattr(self.player, "current_measure", None)
        if mi is None or mi == getattr(self, "_followed_measure", None):
            return
        self._followed_measure = mi
        w = getattr(self, "_window", None)
        if self.overview():
            # (every measure is engraved: only the original has to turn its page)
            shown = self._score_parts() or [0]
            bb = self._box_of_measure(shown[0], mi)
            if bb is not None and 0 <= bb.page < len(self.project.pages) \
                    and self.project.pages[bb.page] is not self.current_page:
                import time as _t
                self._page_prog_scroll = _t.time()
                self.show_page(self.project.pages[bb.page], keep_view=True)
                self.score_view.set_playing(ids)
            return
        if not isinstance(w, range) or mi in w:
            return
        sc = self.project.score
        perf = self.player.perf
        parts = sorted({n.part for n in perf.notes}) if perf is not None and perf.notes else [0]
        pi = parts[0] if parts and parts[0] < len(sc.parts) else 0
        import time as _t
        self._play_turning = True
        try:
            bb = self._box_of_measure(pi, mi)     # (first staff not printed on this page: another one)
            pages = self.project.pages
            if bb is not None and 0 <= bb.page < len(pages) and pages[bb.page] is not self.current_page \
                    and not self.project.is_parts():
                self.show_page(pages[bb.page], keep_view=True)
            self._rb_anchor = mi
            if self._score_window() != getattr(self, "_window", None):
                self._render_score()
        except Exception:  # noqa: BLE001
            return
        finally:
            self._play_turning = False
            self._page_prog_scroll = _t.time()
        self.score_view.set_playing(ids)

    def show_mixer(self):
        from .mixer import MixerWindow
        if self._mixer is None:
            self._mixer = MixerWindow(self)
        else:
            self._mixer.rebuild()
        self._mixer.show()
        self._mixer.raise_()
        self._mixer.activateWindow()
        self.player.warm_up()

    def preview_part_sound(self, part, sound: dict | None = None):
        """Audition of the sound of a part (mixer, Instrument window): sound: settings being chosen."""
        from .. import playback as PB
        saved = getattr(part, "sound", None)
        if sound is not None:
            part.sound = sound
        try:
            snd = PB.sound_of(part)
            drum = PB.unpitched(part)
            ok = self.player.preview(PB.program_of(part), drum, PB.preview_keys(part), int(snd["volume"]),
                                     int(snd["pan"]))
        finally:
            part.sound = saved
        if not ok:
            self.statusBar().showMessage("Écoute impossible : aucune banque de sons n'est installée.", 5000)

    def show_manual(self, chapter: str = ""):
        """Opens the HTML user manual (partiscan/manual/index.html) in the default browser."""
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        path = manual_path()
        if not os.path.isfile(path):
            QMessageBox.warning(self, "Manuel d'utilisation",
                                f"Le manuel est introuvable :\n{path}")
            return
        url = QUrl.fromLocalFile(path)
        if chapter:
            url.setFragment(chapter)
        QDesktopServices.openUrl(url)

    def open_project_page(self):
        """Opens the public page of PartiScan (versions, source code, discussions, problems) in the browser."""
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        from ..third_party import SOURCE_URL
        if not QDesktopServices.openUrl(QUrl(SOURCE_URL)):
            self.statusBar().showMessage(SOURCE_URL, 10000)

    def about(self):
        from .about_dialog import show_about
        show_about(self)


def manual_path(lang: str = "") -> str:
    """Absolute path of the HTML user manual shipped with PartiScan, in the interface language
    (index.html in French, index.en.html, index.de.html, index.es.html)."""
    from pathlib import Path
    from .. import i18n
    lang = (lang or i18n.LANG[0] or "fr").split("_")[0]
    d = Path(__file__).resolve().parent.parent / "manual"
    f = d / f"index.{lang}.html"
    return str(f if lang != "fr" and f.is_file() else d / "index.html")


def _qt_code(ev) -> str:
    """Physical key, in the manner of KeyboardEvent.code: "Digit2" for the digit row (even in
    AZERTY), "Numpad5" for the numeric keypad."""
    if ev.modifiers() & Qt.KeypadModifier:
        if Qt.Key_0 <= ev.key() <= Qt.Key_9:
            return f"Numpad{ev.key() - Qt.Key_0}"
        if ev.key() in (Qt.Key_Period, Qt.Key_Comma):
            return "NumpadDecimal"
        if ev.key() == Qt.Key_Enter:
            return "NumpadEnter"
        return ""
    sc = ev.nativeScanCode()
    if 2 <= sc <= 11:  # Windows: digit row 1…9, 0
        return f"Digit{(sc - 1) % 10}"
    if Qt.Key_0 <= ev.key() <= Qt.Key_9:
        return f"Digit{ev.key() - Qt.Key_0}"
    return ""


def _qt_key_name(key):
    names = {Qt.Key_Left: "Left", Qt.Key_Right: "Right", Qt.Key_Up: "Up", Qt.Key_Down: "Down",
             Qt.Key_Escape: "Escape", Qt.Key_Delete: "Delete", Qt.Key_Backspace: "Backspace", Qt.Key_Space: " "}
    if key in names:
        return names[key]
    # Ctrl+letter: the key text is a control character, the letter is taken
    if Qt.Key_A <= key <= Qt.Key_Z:
        return chr(ord("a") + key - Qt.Key_A)
    kv = getattr(key, "value", key)
    if isinstance(kv, int) and 0x21 <= kv <= 0x7E:
        return chr(kv)   # symbol key (= - . [ …), e.g. under Option on macOS
    return ""


def _tc_acc(variant: int = 0) -> str:
    from .. import theme as T
    return (T.accent, T.accent_hover, T.accent_pressed)[variant]()


def _app_icon() -> QIcon:
    """icon.png, with its simplified drawings for the small sizes (title bar, taskbar)."""
    ic = QIcon()
    for name in ("icon_16", "icon_20", "icon_24", "icon_32", "icon_40", "icon_48", "icon"):
        path = os.path.join(os.path.dirname(__file__), name + ".png")
        if os.path.exists(path):
            ic.addFile(path)
    return ic
