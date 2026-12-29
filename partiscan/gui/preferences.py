"""Preferences window: keyboard shortcuts (Dorico, MuseScore, Sibelius models), display
(fonts, spacing) and MuseScore version."""
from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase, QKeySequence
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFontComboBox, QFormLayout, QHBoxLayout,
                               QFileDialog, QHeaderView, QKeySequenceEdit, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QTableWidget,
                               QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from ..keymap import ACTIONS, PRESETS, Keymap, normalize
from .shortcut_dialog import ShortcutEdit
from .score_view import DEFAULT_STAFF_SPACING, DEFAULT_SYSTEM_SPACING, MUSIC_FONTS
from .ask import ask
from ..i18n import tr

DEFAULT_TEXT_FONT = "Academico"
DEFAULT_MUSIC_FONT = "Bravura"


ASK_PAGES_FROM = 10   # a shorter PDF is opened whole, without asking for its pages


def ask_pages_from(settings) -> int:
    """Number of pages from which the pages of a PDF to open are asked for (setting "ask_pages_from")."""
    try:
        return max(2, int(settings.value("ask_pages_from", ASK_PAGES_FROM)))
    except (AttributeError, TypeError, ValueError):
        return ASK_PAGES_FROM


def _seq_text(edit: QKeySequenceEdit) -> str:
    seq = edit.keySequence()
    if seq.isEmpty():
        return ""
    # full shortcut: one or two steps ("Shift+R, 3"); a lone comma stays a key
    return seq.toString(QKeySequence.PortableText).strip()


class PreferencesDialog(QDialog):
    def __init__(self, parent, keymap: Keymap, text_font: str, music_font: str, ms_version: str = "4.70",
                 system_spacing: int = DEFAULT_SYSTEM_SPACING, staff_spacing: int = DEFAULT_STAFF_SPACING,
                 app_paths: dict | None = None, auto_recognize: bool = True,
                 exclude: set | None = None, rules_callback=None,
                 parallel_pages: int = 0, rules_off: set | None = None, theme: str = "system",
                 language: str = "auto", accent: str = "", net_file: str = "", lowres_file: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Préférences")
        self.resize(640, 620)
        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        lay.addWidget(tabs)

        # ---------------------------------------------------------- raccourcis
        w = QWidget()
        v = QVBoxLayout(w)
        top = QHBoxLayout()
        top.addWidget(QLabel("Modèle :"))
        self.preset = QComboBox()
        self.preset.addItems(list(PRESETS))
        self.preset.setCurrentText(keymap.preset)
        top.addWidget(self.preset)
        b = QPushButton("Rétablir les raccourcis du modèle")
        b.setToolTip("Remet tous les raccourcis de la liste à ceux du modèle choisi (vos modifications sont "
                     "effacées). Cliquez sur OK pour enregistrer.")
        b.clicked.connect(self._apply_preset)
        top.addWidget(b)
        top.addStretch(1)
        v.addLayout(top)
        note = QLabel("Les lettres A à G (notes), les flèches, Échap et Maj+flèche restent fixes. Cliquez dans une "
                      "case puis appuyez sur la touche voulue (deux temps possibles : Maj+R puis 3) ; Retour "
                      "arrière dans la case pour l'effacer. Raccourci d'un bouton ou d'un menu : clic droit "
                      "dessus.")
        note.setWordWrap(True)
        note.setStyleSheet("color:palette(placeholder-text);")
        v.addWidget(note)
        self.table = QTableWidget(len(ACTIONS), 2)
        self.table.setHorizontalHeaderLabels(["Action", "Raccourci"])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Fixed)
        self.table.setColumnWidth(1, 200)
        self.edits = {}
        for r, (act, label) in enumerate(ACTIONS):
            it = QTableWidgetItem(label)
            it.setFlags(it.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(r, 0, it)
            ed = ShortcutEdit()
            if hasattr(ed, "setMaximumSequenceLength"):
                ed.setMaximumSequenceLength(2)  # two steps possible (Shift+R then 3)
            if hasattr(ed, "setClearButtonEnabled"):
                ed.setClearButtonEnabled(True)
            self.table.setCellWidget(r, 1, ed)
            self.edits[act] = ed
        v.addWidget(self.table, 1)
        self._load_mapping(keymap.mapping)
        tabs.addTab(w, "Raccourcis clavier")

        # ---------------------------------------------------------- affichage
        w2 = QWidget()
        f = QFormLayout(w2)
        self.text_font = QFontComboBox()
        self.text_font.setEditable(True)
        families = set(QFontDatabase.families())
        if text_font and text_font not in families:
            self.text_font.addItem(text_font)
        self.text_font.setCurrentText(text_font or DEFAULT_TEXT_FONT)
        f.addRow("Police du texte (titres, tempos, textes) :", self.text_font)
        self.music_font = QComboBox()
        self.music_font.addItems(MUSIC_FONTS)
        self.music_font.setCurrentText(music_font if music_font in MUSIC_FONTS else DEFAULT_MUSIC_FONT)
        f.addRow("Police musicale :", self.music_font)
        self.font_note = QLabel()
        self.font_note.setWordWrap(True)
        self.font_note.setStyleSheet("color:palette(placeholder-text);")
        f.addRow(self.font_note)
        self.text_font.currentTextChanged.connect(self._font_note)
        self._font_note()
        self.system_spacing = QSpinBox()
        self.system_spacing.setRange(0, 48)
        self.system_spacing.setValue(int(system_spacing))
        self.system_spacing.setSuffix(" " + tr("demi-interlignes"))
        self.system_spacing.setToolTip("Espace minimal entre deux systèmes de la partition reconnue")
        f.addRow("Espace entre deux systèmes :", self.system_spacing)
        self.staff_spacing = QSpinBox()
        self.staff_spacing.setRange(0, 48)
        self.staff_spacing.setValue(int(staff_spacing))
        self.staff_spacing.setSuffix(" " + tr("demi-interlignes"))
        self.staff_spacing.setToolTip("Espace minimal entre deux portées d'un même système (conducteur, piano)")
        f.addRow("Espace entre deux portées :", self.staff_spacing)
        self.theme = QComboBox()
        for key, label in (("system", "Système"), ("light", "Clair"), ("dark", "Foncé")):
            self.theme.addItem(label, key)
        self.theme.setCurrentIndex(max(0, self.theme.findData(theme or "system")))
        f.addRow("Thème :", self.theme)
        self.render = QComboBox()
        for key, label in (("gpu", "Carte graphique (rapide, plantages possibles selon le pilote)"),
                           ("mixte", "Mixte (par défaut)"), ("logiciel", "Logiciel (le plus sûr, lent)")):
            self.render.addItem(label, key)
        cur_render = "mixte"
        if hasattr(parent, "settings"):
            cur_render = str(parent.settings.value("score_render", "mixte") or "mixte")
        self.render.setCurrentIndex(max(0, self.render.findData(cur_render)))
        self.render.setToolTip("Pris en compte au prochain démarrage de PartiScan")
        f.addRow("Rendu de la partition (au redémarrage) :", self.render)
        from PySide6.QtGui import QColor, QIcon, QPixmap
        from ..theme import ACCENTS
        self.accent = QComboBox()

        def swatch(col):
            pm = QPixmap(14, 14)
            pm.fill(QColor(col))
            return QIcon(pm)
        for name, col in ACCENTS:
            self.accent.addItem(swatch(col), name, col)
        cur = (accent or ACCENTS[0][1]).lower()
        k = self.accent.findData(cur)
        if k < 0:
            self.accent.addItem(swatch(cur), "Personnalisée", cur)
            k = self.accent.count() - 1
        self.accent.addItem("Autre couleur…", "__other__")
        self.accent.setCurrentIndex(k)
        self._accent_prev = k

        def pick(i):
            if self.accent.itemData(i) != "__other__":
                self._accent_prev = i
                return
            from PySide6.QtWidgets import QColorDialog
            c = QColorDialog.getColor(QColor(self.accent.itemData(self._accent_prev)), self, "Couleur principale")
            if c.isValid():
                self.accent.insertItem(i, swatch(c.name()), "Personnalisée", c.name())
                self.accent.setCurrentIndex(i)
                self._accent_prev = i
            else:
                self.accent.setCurrentIndex(self._accent_prev)
        self.accent.activated.connect(pick)
        f.addRow("Couleur principale :", self.accent)
        from ..i18n import LANGS, system_language
        self.language = QComboBox()
        sys_name = dict(LANGS).get(system_language(), "English")
        self.language.addItem(f"{tr('Selon le système')} ({sys_name})", "auto")
        for code, name in LANGS:
            self.language.addItem(name, code)
        self.language.setCurrentIndex(max(0, self.language.findData(language or "auto")))
        self.language.setToolTip("Le changement de langue s'applique au prochain lancement de PartiScan.")
        f.addRow("Langue de l'interface :", self.language)
        from PySide6.QtCore import QSettings as _QS
        self.native_title = QCheckBox("Barre de titre de Windows (sinon : menus dans la barre de titre, comme "
                                      "MuseScore) — au prochain lancement")
        self.native_title.setChecked(str(_QS("PartiScan", "PartiScan").value("native_titlebar", "false")).lower()
                                     in ("true", "1"))
        f.addRow(self.native_title)
        # guided tours: offered at the first launch and at the first opening of each mode
        self.tour_offer = QCheckBox("Proposer les visites guidées (premier lancement, première ouverture de "
                                    "chaque mode)")
        self.tour_offer.setChecked(str(_QS("PartiScan", "PartiScan").value("tour_offer", "true")).lower()
                                   in ("true", "1"))
        self.tour_again = QPushButton("Revoir les visites guidées")
        self.tour_again.setToolTip("Les visites seront de nouveau proposées ; la visite générale commence à la "
                                   "fermeture des Préférences.")
        self.tour_restart = False

        def _again():
            self.tour_restart = True
            self.tour_offer.setChecked(True)
            self.accept()
        self.tour_again.clicked.connect(_again)
        f.addRow(self.tour_offer)
        f.addRow(self.tour_again)
        rb = QPushButton("Valeurs par défaut")
        rb.clicked.connect(lambda: (self.text_font.setCurrentText(DEFAULT_TEXT_FONT),
                                    self.music_font.setCurrentText(DEFAULT_MUSIC_FONT),
                                    self.system_spacing.setValue(DEFAULT_SYSTEM_SPACING),
                                    self.staff_spacing.setValue(DEFAULT_STAFF_SPACING)))
        f.addRow(rb)
        tabs.addTab(w2, "Affichage")

        # ---------------------------------------------------------- general
        from ..musescore_clip import VERSIONS
        w3 = QWidget()
        f3 = QFormLayout(w3)
        self.ms_version = QComboBox()
        for label, ver in VERSIONS:
            self.ms_version.addItem(label, ver)
        idx = next((i for i, (_, v) in enumerate(VERSIONS) if v == ms_version), 0)
        self.ms_version.setCurrentIndex(idx)
        f3.addRow("Version de MuseScore installée :", self.ms_version)
        n3 = QLabel(
            "<b>Copier vers MuseScore</b> (bouton « Copier pour MuseScore », ou Ctrl+Maj+C)<ol style='margin-top:2px'>"
            "<li>Dans PartiScan, cliquez sur « Copier pour MuseScore ».</li>"
            "<li>Dans MuseScore, ouvrez (ou créez) une partition avec les <b>mêmes instruments</b>, la même "
            "armure et le même chiffrage.</li>"
            "<li>Cliquez sur la <b>première mesure</b> pour la sélectionner, puis faites <b>Ctrl+V</b>.</li></ol>"
            "MuseScore refuse le collage si la version choisie ici n'est pas exactement la sienne : vérifiez-la "
            "dans MuseScore, menu <i>Aide ▸ À propos de MuseScore</i>.<br><br>"
            "<b>Exporter vers Dorico, MuseScore ou Sibelius</b> (Ctrl+Alt+D, Ctrl+Maj+M, Ctrl+Maj+L) : la partition est enregistrée "
            "en MusicXML (Documents/PartiScan) et ouverte directement dans le logiciel, comme nouvelle partition. "
            "Les programmes sont trouvés automatiquement ; indiquez-les ci-dessous s'ils ne le sont pas.")
        n3.setWordWrap(True)
        n3.setTextFormat(Qt.RichText)
        f3.addRow(n3)
        app_paths = dict(app_paths or {})
        self.app_edits = {}
        from .. import app_locator
        for app, label in (("dorico", "Dorico"), ("musescore", "MuseScore"), ("sibelius", "Sibelius")):
            row = QHBoxLayout()
            ed = QLineEdit(app_paths.get(app, ""))
            ed.setPlaceholderText(app_locator.placeholder(app))
            br = QPushButton("Parcourir…")
            br.clicked.connect(lambda _=False, e=ed, l=label: self._browse_app(e, l))
            row.addWidget(ed, 1)
            row.addWidget(br)
            f3.addRow(f"Programme {label} :", row)
            self.app_edits[app] = ed
        self.dorico = self.app_edits["dorico"]
        self.auto = QCheckBox("Lire automatiquement les pages après l'ouverture d'un PDF ou d'une image")
        self.auto.setToolTip("Une partie ou une copie d'écran : lue aussitôt, puis mode Corrections.\nUn conducteur : "
                             "lu seulement si rien n'est à vérifier.\nUn nouveau projet « Une partie » est toujours "
                             "lu aussitôt, même sans cette option.")
        self.auto.setChecked(bool(auto_recognize))
        tabs.insertTab(0, w3, "Chemins et applis")
        # ---------------------------------------------------------- reconnaissance
        from ..project import RECOGNITION_OBJECTS
        w4 = QWidget()
        f4 = QFormLayout(w4)
        f4.addRow(self.auto)
        self.advanced = QCheckBox("Mode avancé : menu Apprentissage (profils de partition, partitions de "
                                  "référence, export pour l'entraînement)")
        try:
            self.advanced.setChecked(str(parent.settings.value("advanced_mode", "false")).lower() in ("true", "1"))
        except Exception:  # noqa: BLE001
            self.advanced.setChecked(False)
        f4.addRow(self.advanced)
        self.split_pages = QCheckBox("Découper les feuilles qui portent plusieurs pages (2 côte à côte, ou 4) à l'import")
        try:
            self.split_pages.setChecked(str(parent.settings.value("split_pages", "true")).lower() in ("true", "1"))
        except Exception:  # noqa: BLE001
            self.split_pages.setChecked(True)
        f4.addRow(self.split_pages)
        self.no_music = QCheckBox("Retirer les pages sans musique à l'ouverture")
        self.no_music.setToolTip("Couverture, préface, table des matières… : seulement les pages nettes où aucune portée "
                                 "n'est trouvée. Elles restent dans le projet et se rétablissent depuis le volet Partition ; "
                                 "le fichier d'origine n'est jamais modifié.")
        st_ = getattr(parent, "settings", None)
        self.no_music.setChecked(st_ is None or str(st_.value("drop_no_music", "true")).lower() in ("true", "1"))
        f4.addRow(self.no_music)
        self.ask_pages = QSpinBox()
        self.ask_pages.setRange(2, 1000)
        self.ask_pages.setValue(ask_pages_from(st_))
        self.ask_pages.setToolTip("Un PDF plus court est ouvert en entier, sans question.")
        from ..parallel_read import default_workers
        self.parallel = QSpinBox()
        self.parallel.setRange(1, 6)
        self.parallel.setValue(int(parallel_pages) if parallel_pages else default_workers())
        self.parallel.setToolTip("Nombre de pages reconnues en même temps (1 : une à une). Plus de pages en "
                                 "parallèle va plus vite mais occupe davantage le processeur et la mémoire "
                                 f"(conseillé ici : {default_workers()}).")
        f4.addRow("Pages lues en parallèle :", self.parallel)
        # networks on the graphics card (DirectML, Windows): see accel.py
        from .. import accel as _AC
        self.gpu = QCheckBox("Calculer les réseaux sur la carte graphique (DirectML) quand c'est possible")
        try:
            self.gpu.setChecked(str(parent.settings.value("use_gpu", "true")).lower() in ("true", "1"))
        except Exception:  # noqa: BLE001
            self.gpu.setChecked(True)
        self.gpu.setToolTip("Réseau de symboles, restauration des scans et encodeur de HOMR sur la carte "
                            "graphique (Intel, AMD ou NVIDIA). En cas de refus de la carte, retour "
                            "automatique au processeur.\nActuellement : " + _AC.describe() + ".")
        self._gpu_saved = self.gpu.isChecked()
        if not _AC.dml_present():
            # nothing to compute on the graphics card: box greyed and unchecked (the saved choice is kept for
            # the day DirectML is installed)
            self.gpu.setText(self.gpu.text() + " — DirectML non installé")
            self.gpu.setChecked(False)
            self.gpu.setEnabled(False)
        f4.addRow(self.gpu)
        # HOMR (note reading) on the graphics card: experimental, disabled by default
        self.homr_gpu = QCheckBox("Lecture des notes par HOMR sur la carte graphique (expérimental : peut "
                                  "être instable)")
        try:
            self.homr_gpu.setChecked(str(parent.settings.value("homr_gpu", "false")).lower() in ("true", "1"))
        except Exception:  # noqa: BLE001
            self.homr_gpu.setChecked(False)
        self.homr_gpu.setToolTip("Encodeur et décodeur de HOMR calculés par DirectML. Sur certaines cartes "
                                 "(AMD intégrées), un calcul peut ne jamais se terminer et bloquer la "
                                 "reconnaissance : il faut alors fermer PartiScan. Sans effet si la case "
                                 "précédente est décochée.")
        self.homr_gpu.setEnabled(_AC.dml_present())
        f4.addRow(self.homr_gpu)
        # symbol network: built-in or .onnx file (network trained separately)
        rowr = QHBoxLayout()
        self.net_combo = QComboBox()
        self.net_combo.addItem("Intégré (fourni avec PartiScan)", "")
        if net_file:
            import os as _os
            self.net_combo.addItem(_os.path.basename(net_file), net_file)
            self.net_combo.setCurrentIndex(1)
        self.net_combo.setToolTip("Réseau de neurones qui aide à reconnaître les symboles. Un autre réseau "
                                  "(fichier .onnx, par exemple issu d'un entraînement) peut être essayé ; il sert "
                                  "aux lectures suivantes.")
        rowr.addWidget(self.net_combo, 1)
        bnet = QPushButton("Choisir un fichier…")
        bnet.clicked.connect(self._browse_net)
        rowr.addWidget(bnet)
        f4.addRow("Réseau de symboles :", rowr)
        # restoration network for low-resolution scans (experimental)
        import os as _os
        rowl = QHBoxLayout()
        self.lowres_combo = QComboBox()
        self.lowres_combo.addItem("Désactivé", "off")
        from ..omr import restore as _R
        if _os.path.exists(_R.LOWRES_PATH):
            self.lowres_combo.addItem("Intégré (fourni avec PartiScan)", "")
        test_dir = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))),
                                 "reseaux_test")
        cands = []
        if _os.path.isdir(test_dir):
            cands = [_os.path.join(test_dir, f) for f in sorted(_os.listdir(test_dir)) if f.lower().endswith(".onnx")]
        if lowres_file and lowres_file not in ("off", "") and lowres_file not in cands:
            cands.append(lowres_file)
        for c in cands:
            self.lowres_combo.addItem(_os.path.basename(c) + " (essai)", c)
        i = self.lowres_combo.findData(lowres_file if lowres_file else ("" if _os.path.exists(_R.LOWRES_PATH) else "off"))
        self.lowres_combo.setCurrentIndex(max(0, i))
        self.lowres_combo.setToolTip("Réseau expérimental qui reconstruit les pages scannées en basse résolution "
                                     "(PDF à moins de 170 ppp) avant la lecture. Sans effet sur les scans de bonne "
                                     "résolution et les PDF numériques. Il sert aux lectures suivantes : relire les "
                                     "pages pour l'essayer.")
        rowl.addWidget(self.lowres_combo, 1)
        bl = QPushButton("Choisir un fichier…")
        bl.clicked.connect(self._browse_lowres)
        rowl.addWidget(bl)
        f4.addRow("Réseau basse résolution (essai) :", rowl)
        from ..conductor_rules import RULES
        labr = QLabel("<b>Conducteur : règles de cohérence entre instruments</b>")
        labr.setTextFormat(Qt.RichText)
        f4.addRow(labr)
        self.rule_boxes = {}
        off = set(rules_off or ())
        for key, label, _ in RULES:
            cb = QCheckBox(label)
            cb.setChecked(key not in off)
            f4.addRow(cb)
            self.rule_boxes[key] = cb
        lab = QLabel("<b>Objets à reconnaître</b> — décochez ceux que vous ne voulez pas dans la partition "
                     "reconnue (ils seront ajoutés à la main ou ne sont pas utiles). S'applique aux prochaines "
                     "lectures de pages.")
        lab.setWordWrap(True)
        lab.setTextFormat(Qt.RichText)
        f4.addRow(lab)
        self.obj_boxes = {}
        excl = set(exclude or ())
        for key, label in RECOGNITION_OBJECTS:
            cb = QCheckBox(label)
            cb.setChecked(key not in excl)
            f4.addRow(cb)
            self.obj_boxes[key] = cb
        allb = QPushButton("Tout inclure")
        allb.clicked.connect(lambda: [cb.setChecked(True) for cb in self.obj_boxes.values()])
        f4.addRow(allb)
        lab2 = QLabel("<b>Selon l'instrument</b> — paroles pour les voix, têtes en croix ou en losange pour les "
                      "percussions, glissandos pour la harpe et les percussions…")
        lab2.setWordWrap(True)
        lab2.setTextFormat(Qt.RichText)
        f4.addRow(lab2)
        if rules_callback is not None:
            rb = QPushButton("Objets reconnus par instrument…")
            rb.clicked.connect(rules_callback)
            f4.addRow(rb)
        from PySide6.QtWidgets import QFrame, QScrollArea
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.NoFrame)
        sa.setWidget(w4)  # tab taller than the window: scrolling (avoids overlapping texts)
        tabs.insertTab(0, sa, "Reconnaissance")
        # MusicXML export: measures regularised for import into Dorico, Sibelius, MuseScore…
        w5 = QWidget()
        f5 = QFormLayout(w5)
        def _flag(key):
            try:
                return str(parent.settings.value(key, "true")).lower() in ("true", "1")
            except Exception:  # noqa: BLE001
                return True
        self.export_pad = QCheckBox("Compléter les mesures incomplètes par des silences")
        self.export_pad.setChecked(_flag("export_pad"))
        self.export_pad.setToolTip("Une voix plus courte que la mesure est complétée par des silences à la fin, "
                                   "pour que les logiciels de gravure n'en décalent pas les mesures suivantes.")
        f5.addRow(self.export_pad)
        self.export_trim = QCheckBox("Couper ce qui dépasse la fin de la mesure")
        self.export_trim.setChecked(_flag("export_trim"))
        self.export_trim.setToolTip("Les notes au-delà de la fin de la mesure sont retirées, la note à cheval est "
                                    "raccourcie. La partition elle-même n'est pas modifiée, seul le fichier exporté.")
        f5.addRow(self.export_trim)
        self.export_staves = QCheckBox("Piano, harpe, orgue… : un seul instrument à plusieurs portées")
        self.export_staves.setChecked(_flag("export_staves"))
        self.export_staves.setToolTip("Les portées d'un même instrument (réunies par une accolade, ou partie séparée "
                                      "à plusieurs portées) sont écrites comme une seule partie à 2 portées ou plus, "
                                      "au lieu de parties distinctes.")
        f5.addRow(self.export_staves)
        self.export_hide = QCheckBox("Conducteur : masquer les portées absentes d'un système de l'original")
        self.export_hide.setChecked(_flag("export_hide"))
        self.export_hide.setToolTip("Un instrument (ou un pupitre divisé) qui n'a pas de portée sur un système de "
                                    "la partition lue est masqué sur ce système dans le fichier exporté, comme "
                                    "sur l'original (staff-details print-object). Dans MuseScore, activer aussi "
                                    "Format ▸ Style ▸ Partition ▸ « Masquer les portées vides ».")
        f5.addRow(self.export_hide)
        tabs.addTab(w5, "Export XML")
        tabs.setCurrentIndex(0)
        self._air()
        self._rules_callback = rules_callback
        self._relayout(tabs)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        for b_ in (bb.button(QDialogButtonBox.Ok), bb.button(QDialogButtonBox.Cancel)):
            b_.setMinimumWidth(110)
        bb.setContentsMargins(0, 0, 20, 0)   # not glued to the right edge of the window
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._no_wheel()

    def _font_note(self):
        fam = self.text_font.currentText()
        ok = fam in set(QFontDatabase.families())
        self.font_note.setText(
            "La partition reconnue est gravée avec ces polices." +
            ("" if ok else f" La police « {fam} » n'est pas installée sur cet ordinateur : le texte s'affichera "
                           "en Times New Roman (Academico est installée avec Dorico ; elle est libre, licence OFL)."))

    def _load_mapping(self, mapping: dict):
        for act, ed in self.edits.items():
            ed.setKeySequence(QKeySequence(mapping.get(act, "")))

    def _apply_preset(self):
        self._load_mapping(PRESETS[self.preset.currentText()])

    def mapping(self) -> dict:
        return {act: _seq_text(ed) for act, ed in self.edits.items()}

    def _accept(self):
        km = Keymap(self.mapping(), self.preset.currentText())
        km.mapping = self.mapping()
        km._index()
        conf = km.conflicts()
        if conf:
            lines = "\n".join(f"« {seq} » : {a} et {b}" for seq, a, b in conf[:6])
            if ask(self, "Raccourcis", f"Certains raccourcis sont utilisés deux fois :\n{lines}\n\n"
                                    "Enregistrer quand même ?", yes="Enregistrer quand même", no="Annuler") != QMessageBox.Yes:
                return
        self.accept()

    def result_keymap(self) -> Keymap:
        km = Keymap(None, self.preset.currentText())
        km.mapping = self.mapping()
        km._index()
        return km

    def musescore_version(self) -> str:
        return self.ms_version.currentData()

    def _browse_app(self, edit, label):
        from .. import app_locator
        path, _ = QFileDialog.getOpenFileName(self, f"Programme {label}", edit.text() or app_locator.start_dir(),
                                              app_locator.file_filter())
        if path:
            edit.setText(path)

    def _browse_net(self):
        import os as _os
        cur = self.net_combo.currentData() or ""
        path, _ = QFileDialog.getOpenFileName(self, "Réseau de symboles", _os.path.dirname(cur) if cur else "",
                                              "Réseaux ONNX (*.onnx)")
        if not path:
            return
        i = self.net_combo.findData(path)
        if i < 0:
            self.net_combo.addItem(_os.path.basename(path), path)
            i = self.net_combo.count() - 1
        self.net_combo.setCurrentIndex(i)

    def _browse_lowres(self):
        import os as _os
        cur = self.lowres_combo.currentData() or ""
        path, _ = QFileDialog.getOpenFileName(self, "Réseau basse résolution",
                                              _os.path.dirname(cur) if cur not in ("", "off") else "",
                                              "Réseaux ONNX (*.onnx)")
        if not path:
            return
        i = self.lowres_combo.findData(path)
        if i < 0:
            self.lowres_combo.addItem(_os.path.basename(path) + " (essai)", path)
            i = self.lowres_combo.count() - 1
        self.lowres_combo.setCurrentIndex(i)

    def restore_mode(self) -> str:
        return self.restore_combo.currentData() or "auto"

    def lowres_file(self) -> str:
        return self.lowres_combo.currentData() or ""

    def net_file(self) -> str:
        return self.net_combo.currentData() or ""

    def app_paths(self) -> dict:
        return {app: ed.text().strip() for app, ed in self.app_edits.items()}

    def render_choice(self) -> str:
        return self.render.currentData() or "mixte"

    def theme_choice(self) -> str:
        return self.theme.currentData() or "system"

    def accent_choice(self) -> str:
        v = self.accent.currentData()
        return v if v and v != "__other__" else ""

    def language_choice(self) -> str:
        return self.language.currentData() or "auto"

    def parallel_pages(self) -> int:
        return int(self.parallel.value())

    def gpu_on(self) -> bool:
        # box greyed (DirectML absent): the saved choice stays as it was
        return self.gpu.isChecked() if self.gpu.isEnabled() else self._gpu_saved

    def homr_gpu_on(self) -> bool:
        return self.homr_gpu.isChecked()

    def rules_off(self) -> set:
        return {k for k, cb in self.rule_boxes.items() if not cb.isChecked()}

    def auto_recognize(self) -> bool:
        return self.auto.isChecked()

    def no_music_on(self) -> bool:
        return self.no_music.isChecked()

    def ask_pages_value(self) -> int:
        return int(self.ask_pages.value())

    def split_pages_on(self) -> bool:
        return self.split_pages.isChecked()

    def _air(self):
        """Airy layout: larger margins and spacing in all tabs."""
        from PySide6.QtWidgets import QBoxLayout, QGridLayout
        for fl in self.findChildren(QFormLayout):
            fl.setVerticalSpacing(11)
            fl.setHorizontalSpacing(18)
            m = fl.contentsMargins()
            fl.setContentsMargins(max(m.left(), 18), max(m.top(), 14), max(m.right(), 18), max(m.bottom(), 14))
        for bl in self.findChildren(QBoxLayout):
            if bl.spacing() < 8:
                bl.setSpacing(8)
        for gl in self.findChildren(QGridLayout):
            gl.setVerticalSpacing(max(gl.verticalSpacing(), 8))
            gl.setHorizontalSpacing(max(gl.horizontalSpacing(), 12))
        lay = self.layout()
        if lay is not None:
            lay.setContentsMargins(14, 14, 14, 12)
            lay.setSpacing(12)
        self.resize(max(self.width(), 820), max(self.height(), 640))

    def export_options(self) -> tuple[bool, bool, bool, bool]:
        return (self.export_pad.isChecked(), self.export_trim.isChecked(), self.export_staves.isChecked(),
                self.export_hide.isChecked())


    def exclusions(self) -> set:
        return {k for k, cb in self.obj_boxes.items() if not cb.isChecked()}


    def spacing(self) -> tuple[int, int]:
        return self.system_spacing.value(), self.staff_spacing.value()

    def fonts(self) -> tuple[str, str]:
        return self.text_font.currentText().strip() or DEFAULT_TEXT_FONT, self.music_font.currentText()


    # ============================================================ layout by category
    # (like Dorico: categories on the left, one page per category, settings in sections)
    CATEGORIES = [("general", "Général", "G", "#2d7ff0"), ("reading", "Lecture partitions", "♫", "#1a7f37"),
                  ("keys", "Saisie et raccourcis", "♪", "#7b5bd6"), ("display", "Apparence", "A", "#5b6575"),
                  ("apps", "Applications", "⚙", "#e0453b")]
    # pages of the former versions (setting "prefs_page")
    OLD_PAGES = {"recog": "reading", "objects": "reading", "rules": "reading"}
    OBJECT_SHORT = {"dynamics": "Nuances, soufflets", "texts": "Textes", "heads": "Têtes spéciales",
                    "breaths": "Respirations", "slurs": "Liaisons"}
    OBJECT_ICONS = {"slurs": "slur", "dynamics": "dyn_mf", "texts": "technique", "tempos": "tb_tempo",
                    "trills": "trill", "tremolos": "trem3", "graces": "grace", "lyrics": "lyrics",
                    "heads": "notehead", "gliss": "gliss", "breaths": "breath"}

    FIELD_W = 300   # width of the lists and number fields (they no longer stretch over the whole card)
    LABEL_W = 230   # label column: the fields of a card are aligned

    def _card(self, title: str, rows: list, note: str = "") -> QWidget:
        """Section: title in small grey capitals, then the settings; rows: widgets, layouts or
        (label, widget)."""
        from PySide6.QtWidgets import QAbstractSpinBox, QFrame
        from ..theme import colors
        c = colors()
        box = QFrame()
        box.setObjectName("prefcard")
        box.setStyleSheet(f"QFrame#prefcard{{background:{c['base']};border:1px solid {c['border']};"
                          "border-radius:12px;}")
        f = QFormLayout(box)
        f.setContentsMargins(20, 14, 20, 16)
        f.setVerticalSpacing(10)
        f.setHorizontalSpacing(16)
        f.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        t = QLabel(__import__("partiscan.i18n", fromlist=["tr"]).tr(title).upper())
        t.setStyleSheet(f"color:{c['dim']};font-weight:700;font-size:11px;letter-spacing:1px;border:0;"
                        "background:transparent;")
        f.addRow(t)
        for r in rows:
            if isinstance(r, tuple):
                lab = r[0] if isinstance(r[0], QWidget) else QLabel(r[0])
                lab.setStyleSheet("border:0;background:transparent;")
                lab.setWordWrap(True)
                lab.setFixedWidth(self.LABEL_W)
                fld = r[1]
                if isinstance(fld, (QComboBox, QAbstractSpinBox)):
                    fld.setFixedWidth(self.FIELD_W if isinstance(fld, QComboBox)
                                      else max(150, fld.sizeHint().width() + 10))
                    h = QHBoxLayout()
                    h.setContentsMargins(0, 0, 0, 0)
                    h.addWidget(fld)
                    h.addStretch(1)
                    fld = h
                f.addRow(lab, fld)
            elif isinstance(r, QCheckBox):
                f.addRow(self._wrapped_check(r))
            elif isinstance(r, QPushButton):
                r.setMinimumWidth(180)   # a lone button keeps its size, on the left
                h = QHBoxLayout()
                h.setContentsMargins(0, 0, 0, 0)
                h.addWidget(r)
                h.addStretch(1)
                f.addRow(h)
            else:
                if isinstance(r, QLabel):
                    r.setStyleSheet(r.styleSheet() + "background:transparent;")
                f.addRow(r)
        if note:
            n = QLabel(note)
            n.setWordWrap(True)
            n.setStyleSheet(f"color:{c['dim']};font-size:12px;border:0;background:transparent;")
            f.addRow(n)
        return box

    @staticmethod
    def _wrapped_check(cb: "QCheckBox") -> QWidget:
        """Check box whose long text wraps on several lines (a QCheckBox never wraps: its text
        widened the page, cut on the right). A click on the text ticks the box."""
        w = QWidget()
        w.setStyleSheet("background:transparent;")
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        text = cb.text()
        cb.setText("")
        cb.setStyleSheet(cb.styleSheet() + "border:0;")
        h.addWidget(cb, 0, Qt.AlignTop)
        lb = QLabel(text)
        lb.setWordWrap(True)
        lb.setStyleSheet("border:0;" + ("font-weight:600;" if "font-weight:600" in cb.styleSheet() else ""))
        lb.setToolTip(cb.toolTip())
        lb.setEnabled(cb.isEnabled())
        lb.mousePressEvent = lambda ev: cb.toggle() if cb.isEnabled() else None
        cb.setText = lb.setText   # texts updated later (DirectML state…) go to the label
        enable = cb.setEnabled
        cb.setEnabled = lambda on: (enable(on), lb.setEnabled(on))[0]
        h.addWidget(lb, 1)
        return w

    def _page(self, title: str, sub: str, cards: list, grid: bool = False) -> QWidget:
        from PySide6.QtWidgets import QFrame, QGridLayout, QScrollArea
        from ..theme import colors
        inner = QWidget()
        v = QVBoxLayout(inner)
        inner.setObjectName("prefpage")
        inner.setStyleSheet(f"QWidget#prefpage{{background:{colors()['window']};}}")
        v.setContentsMargins(28, 22, 28, 22)
        v.setSpacing(14)
        h = QLabel(title)
        h.setStyleSheet("font-size:20px;font-weight:700;")
        v.addWidget(h)
        if sub:
            sl = QLabel(sub)
            sl.setWordWrap(True)
            sl.setStyleSheet(f"color:{colors()['dim']};")
            v.addWidget(sl)
        if grid:
            g = QGridLayout()
            g.setSpacing(14)
            for k, cd in enumerate(cards):
                g.addWidget(cd, k // 2, k % 2)
            v.addLayout(g)
        else:
            for cd in cards:
                v.addWidget(cd)
        v.addStretch(1)
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.NoFrame)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sa.setWidget(inner)
        sa.setStyleSheet(f"QScrollArea{{background:{colors()['window']};border:0;}}")
        return sa

    def _tile(self, label: str, icon_name: str, checked: bool, full: str = ""):
        """Tile of an object to recognise: music symbol, name; checked = recognised."""
        from PySide6.QtCore import QSize
        from PySide6.QtWidgets import QToolButton
        from ..theme import accent, colors
        from .icons import icon
        c = colors()
        b = QToolButton()
        b.setCheckable(True)
        b.setChecked(checked)
        b.setText(label)
        b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        ic = icon(icon_name, c["text"])
        if ic is not None:
            b.setIcon(ic)
        b.setIconSize(QSize(54, 40))
        b.setFixedSize(150, 108)
        b.setToolTip(f"{full or label} : cliquez pour le reconnaître ou l'ignorer")
        b.setStyleSheet(
            f"QToolButton{{border:1px dashed {c['border']};border-radius:12px;background:{c['alt']};"
            f"color:{c['dim']};padding:8px;font-weight:600;}}"
            f"QToolButton:checked{{border:2px solid {accent()};background:{c['base']};color:{c['text']};}}"
            f"QToolButton:hover{{border-color:{accent()};}}")
        return b

    def _relayout(self, tabs) -> None:
        """Reorganised window: categories on the left (with search), one page per category."""
        from PySide6.QtCore import QSettings as _QS
        from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
        from PySide6.QtWidgets import (QButtonGroup, QGridLayout, QListWidget, QListWidgetItem, QStackedWidget,
                                       QToolButton)
        from ..theme import accent, colors
        c = colors()
        pages_old = {tabs.tabText(i): tabs.widget(i) for i in range(tabs.count())}
        keys_w = pages_old.get("Raccourcis clavier")
        while tabs.count():
            tabs.removeTab(0)
        lay = self.layout()
        lay.removeWidget(tabs)
        tabs.hide()
        settings = getattr(self.parent(), "settings", None) or _QS("PartiScan", "PartiScan")

        def row(*ws):
            h = QHBoxLayout()
            h.setSpacing(8)
            for w_ in ws:
                if w_ == "stretch":
                    h.addStretch(1)
                else:
                    h.addWidget(w_)
            return h
        pages = {}
        # ---------- General
        from ..parallel_read import default_workers
        try:
            ncpu = __import__("os").cpu_count() or 0
        except Exception:  # noqa: BLE001
            ncpu = 0
        cpu_note = QLabel(f"{ncpu} cœurs sur ce poste, conseillé : {default_workers()}")
        cpu_note.setStyleSheet(f"color:{c['dim']};font-size:12px;border:0;")
        # DirectML only exists on Windows: elsewhere, no greyed boxes that could never be ticked
        gpu_boxes = [self.gpu, self.homr_gpu] if sys.platform == "win32" else []
        self.parallel.setToolTip(self.parallel.toolTip())
        rtiles = QWidget()
        rl = QHBoxLayout(rtiles)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(8)
        self._render_group = QButtonGroup(self)
        for key, t1, t2 in (("gpu", "Carte graphique", "Rapide, selon le pilote"), ("mixte", "Mixte", "Recommandé"),
                            ("logiciel", "Logiciel", "Le plus sûr, lent")):
            b = QToolButton()
            b.setCheckable(True)
            b.setText(f"{t1}\n{t2}")
            b.setMinimumSize(150, 56)
            b.setStyleSheet(f"QToolButton{{border:1px solid {c['border']};border-radius:10px;padding:6px 10px;"
                            f"text-align:left;}}QToolButton:checked{{border:2px solid {accent()};font-weight:600;}}")
            b.setChecked(self.render.currentData() == key)
            b.clicked.connect(lambda _=False, k=key: self.render.setCurrentIndex(max(0, self.render.findData(k))))
            self._render_group.addButton(b)
            rl.addWidget(b)
        rl.addStretch(1)
        self.parallel.setMaximumWidth(90)
        self.parallel_label = QLabel("Pages lues en même temps")
        self.parallel_label.setStyleSheet("border:0;")
        self.ask_pages.setMaximumWidth(90)
        pages["general"] = self._page("Général", "Démarrage, lecture, performances, langue.", [
            self._card("Ouverture d'un PDF", [
                self.auto, self.split_pages, self.no_music,
                ("Demander les pages à ouvrir à partir de (nombre de pages)", self.ask_pages)]),
            self._card("Performances", [(self.parallel_label, self.parallel), cpu_note, *gpu_boxes]),
            self._card("Langue", [("Langue de l'interface :", self.language)]),
            self._card("Visites guidées", [self.tour_offer, self.tour_again],
                       "Bulles qui montrent les commandes principales de chaque mode. Aussi dans Aide ▸ Visite "
                       "guidée."),
            self._card("Mode avancé", [self.advanced]),
        ])
        # ---------- Input and shortcuts
        if keys_w is not None:
            # (page hidden by the old tab: show it again; no scroll area, the table scrolls by itself)
            keys_w.show()
            kp = QWidget()
            kv = QVBoxLayout(kp)
            kv.setContentsMargins(24, 18, 24, 18)
            kv.setSpacing(10)
            h_ = QLabel("Saisie et raccourcis")
            h_.setStyleSheet("font-size:20px;font-weight:700;")
            kv.addWidget(h_)
            s_ = QLabel("Choisissez le modèle de base (Dorico, MuseScore ou Sibelius) puis « Rétablir les raccourcis "
                        "du modèle » (aussi pour revenir aux raccourcis d'origine) ; chaque raccourci reste "
                        "modifiable dans la liste.")
            s_.setWordWrap(True)
            s_.setStyleSheet(f"color:{c['dim']};")
            kv.addWidget(s_)
            kv.addWidget(keys_w, 1)
            pages["keys"] = kp
        # ---------- Reconnaissance
        bnet = QPushButton("Choisir un fichier…")
        bnet.clicked.connect(self._browse_net)
        blow = QPushButton("Choisir un fichier…")
        blow.clicked.connect(self._browse_lowres)
        nets = self._card("Réseaux", [("Réseau de symboles :", row(self.net_combo, bnet)),
                                      ("Réseau basse résolution (essai) :", row(self.lowres_combo, blow))],
                          "Un réseau choisi ici sert aux lectures suivantes : relire les pages pour l'essayer.")
        # ---------- Objects to recognise (tiles)
        from ..project import RECOGNITION_OBJECTS
        tiles = QWidget()
        tg = QGridLayout(tiles)
        tg.setContentsMargins(0, 0, 0, 0)
        tg.setSpacing(10)
        new_boxes = {}
        for k, (key, label) in enumerate(RECOGNITION_OBJECTS):
            old = self.obj_boxes.get(key)
            t = self._tile(self.OBJECT_SHORT.get(key, label), self.OBJECT_ICONS.get(key, "tb_text"),
                           old.isChecked() if old is not None else True, label)
            tg.addWidget(t, k // 5, k % 5, Qt.AlignLeft)
            new_boxes[key] = t
        self.obj_boxes = new_boxes
        all_b = QPushButton("Tout cocher")
        all_b.clicked.connect(lambda: [b.setChecked(True) for b in self.obj_boxes.values()])
        none_b = QPushButton("Tout décocher")
        none_b.clicked.connect(lambda: [b.setChecked(False) for b in self.obj_boxes.values()])
        objects = [row(all_b, none_b, "stretch"), tiles]
        if getattr(self, "_rules_callback", None) is not None:
            pb = QPushButton("Objets reconnus par instrument…")
            pb.clicked.connect(self._rules_callback)
            objects.append(row(pb, "stretch"))
        # ---------- Full-score rules
        from ..conductor_rules import GENERAL as _GEN, RULE_HELP as _HELP

        def rule_w(key):
            cb = self.rule_boxes[key]
            cb.setStyleSheet("font-weight:600;border:0;")
            w_ = QWidget()
            w_.setObjectName("rulew")
            w_.setStyleSheet("QWidget#rulew{border:0;}")
            vl = QVBoxLayout(w_)
            vl.setContentsMargins(0, 4, 0, 6)
            vl.setSpacing(2)
            vl.addWidget(cb)
            if _HELP.get(key):
                d_ = QLabel(_HELP[key])
                d_.setWordWrap(True)
                d_.setStyleSheet(f"color:{c['dim']};font-size:12px;border:0;padding-left:26px;")
                vl.addWidget(d_)
                cb.setToolTip(_HELP[key])
            return w_
        cond = [k for k in self.rule_boxes if k not in _GEN]
        gen = [k for k in self.rule_boxes if k in _GEN]
        r_all = QPushButton("Tout cocher")
        r_all.clicked.connect(lambda: [b.setChecked(True) for b in self.rule_boxes.values()])
        self.rules_box = self._fold(
            "Choisir les règles…", [
                self._card("Cohérence entre les instruments du conducteur",
                           [row(r_all, "stretch")] + [rule_w(k) for k in cond]),
                self._card("Toutes les partitions (conducteurs et parties séparées)", [rule_w(k) for k in gen])])
        self.rules_state = QLabel()
        for cb in self.rule_boxes.values():
            cb.toggled.connect(self._say_rules)
        self._say_rules()
        # ---------- Restoration of the scans (general setting; page by page: Source mode)
        from ..omr import restore as _RS
        self.restore_combo = QComboBox()
        for key in _RS.MODES:
            self.restore_combo.addItem(_RS.MODE_LABELS[key], key)
        self.restore_combo.setCurrentIndex(max(0, self.restore_combo.findData(_RS.mode())))
        if not _RS.available():
            self.restore_combo.setEnabled(False)
            self.restore_combo.setToolTip("Modèle ou ONNX Runtime absent")
        restore = self._card("Restauration des scans", [("Pages à restaurer :", self.restore_combo)],
                             "Un réseau recolle les traits pâles ou interrompus avant la lecture. Le choix fait pour une "
                             "page en mode Source passe avant ce réglage.")
        dict_b = QPushButton("Dictionnaires de reconnaissance…")
        dict_b.clicked.connect(lambda: self.parent().edit_dictionaries())
        words = self._card("Dictionnaires", [row(dict_b, "stretch")],
                           "Noms d'instruments, tempos, nuances et autres textes que la lecture sait reconnaître.")
        self.advanced_box = self._fold("Avancé", [nets])
        pages["reading"] = self._page("Lecture partitions", "Tout ce qui change la prochaine lecture des pages. Les pages déjà "
                                      "lues ne changent pas.", [
            self._card("Objets à reconnaître", objects,
                       "Cliquez sur un objet pour le garder ou l'ignorer. Notes, silences, clés, armures et chiffrages "
                       "sont toujours lus."),
            self._card("Corrections automatiques", [self.rules_state],
                       "Appliquées juste après la lecture : elles s'appuient sur la musique (instrument, tessiture, "
                       "autres parties du conducteur) pour rattraper les erreurs les plus fréquentes."),
            self.rules_box, words, restore, self.advanced_box])
        # ---------- Score display
        rb = QPushButton("Valeurs par défaut")
        rb.clicked.connect(lambda: (self.text_font.setCurrentText(DEFAULT_TEXT_FONT),
                                    self.music_font.setCurrentText(DEFAULT_MUSIC_FONT),
                                    self.system_spacing.setValue(DEFAULT_SYSTEM_SPACING),
                                    self.staff_spacing.setValue(DEFAULT_STAFF_SPACING)))
        pages["display"] = self._page("Apparence", "Thème, couleur, rendu, polices et espacements de la partition "
                                      "reconnue.", [
            self._card("Interface", [("Thème :", self.theme), ("Couleur principale :", self.accent),
                                     self.native_title]),
            self._card("Rendu de la partition", [rtiles], "PartiScan propose de redémarrer pour l'appliquer."),
            self._card("Polices", [("Police du texte :", self.text_font), ("Police musicale :", self.music_font),
                                   self.font_note]),
            self._card("Espacements", [("Entre deux systèmes :", self.system_spacing),
                                       ("Entre deux portées :", self.staff_spacing), row(rb, "stretch")])])
        # ---------- Export
        # (MusicXML options: in Export mode only, with the other export options; the boxes stay here, hidden,
        # so that the values are saved unchanged)
        for cb_ in (self.export_pad, self.export_trim, self.export_staves, self.export_hide):
            cb_.setParent(self)
            cb_.hide()
        # ---------- Applications
        app_rows = []
        for app, label in (("dorico", "Dorico"), ("musescore", "MuseScore"), ("sibelius", "Sibelius")):
            ed = self.app_edits[app]
            br = QPushButton("Parcourir…")
            br.clicked.connect(lambda _=False, e=ed, l=label: self._browse_app(e, l))
            app_rows.append((f"{label} :", row(ed, br)))
        pages["apps"] = self._page("Applications", "Logiciels de gravure vers lesquels la partition est envoyée. "
                                   "Les options du fichier MusicXML sont dans le mode 4. Export.", [
            self._card("Programmes", app_rows, "Trouvés automatiquement ; indiquez-les s'ils ne le sont pas."),
            self._card("Copier pour MuseScore", [("Version de MuseScore installée :", self.ms_version)],
                       "MuseScore refuse le collage si la version n'est pas exactement la sienne (MuseScore ▸ Aide ▸ "
                       "À propos).")])
        # ---------- sidebar
        body = QHBoxLayout()
        body.setSpacing(0)
        side = QWidget()
        side.setObjectName("prefside")
        side.setStyleSheet(f"QWidget#prefside{{background:{c['alt']};border-right:1px solid {c['border']};}}")
        sv = QVBoxLayout(side)
        sv.setContentsMargins(10, 12, 10, 12)
        self.pref_search = QLineEdit()
        self.pref_search.setPlaceholderText("Rechercher un réglage")
        self.pref_search.setClearButtonEnabled(True)
        sv.addWidget(self.pref_search)
        self.pref_nav = QListWidget()
        self.pref_nav.setFrameShape(QListWidget.NoFrame)
        self.pref_nav.setStyleSheet(f"QListWidget{{background:transparent;outline:0;}}"
                                    f"QListWidget::item{{padding:8px 6px;margin:1px 0;border-radius:8px;"
                                    f"border-left:3px solid transparent;}}"
                                    f"QListWidget::item:hover{{background:{c['base']};}}"
                                    f"QListWidget::item:selected{{background:{c['base']};color:{c['text']};"
                                    f"font-weight:600;border-left:3px solid {accent()};}}")
        self.pref_nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.pref_nav.setWordWrap(True)
        self.pref_nav.setTextElideMode(Qt.ElideNone)
        self.pref_nav.setIconSize(__import__("PySide6.QtCore", fromlist=["QSize"]).QSize(24, 24))
        sv.addWidget(self.pref_nav, 1)
        side.setFixedWidth(250)
        self.pref_stack = QStackedWidget()
        self._pref_keys = []
        for key, label, mark, col in self.CATEGORIES:
            if key not in pages:
                continue
            pm = QPixmap(48, 48)
            pm.fill(Qt.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing)
            p.setBrush(QColor(col))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(0, 0, 48, 48, 12, 12)
            p.setPen(QColor("#ffffff"))
            f_ = QFont()
            f_.setBold(True)
            f_.setPixelSize(26)
            p.setFont(f_)
            p.drawText(pm.rect(), Qt.AlignCenter, mark)
            p.end()
            it = QListWidgetItem(QIcon(pm), label)
            self.pref_nav.addItem(it)
            self.pref_stack.addWidget(pages[key])
            self._pref_keys.append(key)
        self.pref_nav.currentRowChanged.connect(self.pref_stack.setCurrentIndex)
        self.pref_search.textChanged.connect(self._pref_filter)
        body.addWidget(side)
        body.addWidget(self.pref_stack, 1)
        lay.insertLayout(0, body, 1)
        lay.setContentsMargins(0, 0, 0, 14)
        lay.setSpacing(12)
        last = str(settings.value("prefs_page", "general") or "general")
        last = self.OLD_PAGES.get(last, last)
        self.pref_nav.setCurrentRow(self._pref_keys.index(last) if last in self._pref_keys else 0)
        self.pref_nav.currentRowChanged.connect(
            lambda r: settings.setValue("prefs_page", self._pref_keys[r]) if 0 <= r < len(self._pref_keys) else None)
        self.resize(1120, 760)

    def _fold(self, title: str, cards: list) -> QWidget:
        """Cards under a button that opens and closes them (closed at first)."""
        from PySide6.QtWidgets import QToolButton
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        w.button = b = QToolButton()
        b.setText(title)
        b.setCheckable(True)
        b.setAutoRaise(True)
        b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        b.setArrowType(Qt.RightArrow)
        b.setStyleSheet("QToolButton{font-weight:600;padding:6px 10px;}")
        v.addWidget(b, 0, Qt.AlignLeft)
        w.body = body = QWidget()
        bv = QVBoxLayout(body)
        bv.setContentsMargins(0, 0, 0, 0)
        bv.setSpacing(14)
        for cd in cards:
            bv.addWidget(cd)
        body.hide()
        v.addWidget(body)
        b.toggled.connect(lambda on: (b.setArrowType(Qt.DownArrow if on else Qt.RightArrow), body.setVisible(on)))
        return w

    def _say_rules(self, *_):
        """Lecture page: number of automatic corrections in use, without opening the list."""
        from ..i18n import tr
        off = len(self.rules_off())
        n = len(self.rule_boxes)
        self.rules_state.setText(tr("Toutes les règles sont actives (#).").replace("#", str(n)) if not off else
                                 tr("# règles actives sur @.").replace("#", str(n - off)).replace("@", str(n)))

    def _no_wheel(self):
        """Lists and number fields: the mouse wheel scrolls the page instead of changing their value,
        unless the field was clicked first."""
        from PySide6.QtCore import QEvent, QObject
        from PySide6.QtWidgets import QAbstractScrollArea, QAbstractSpinBox, QApplication

        class _Filter(QObject):
            def eventFilter(self, obj, ev):  # noqa: N802
                if ev.type() == QEvent.Wheel and not obj.hasFocus():
                    p = obj.parentWidget()
                    while p is not None and not isinstance(p, QAbstractScrollArea):
                        p = p.parentWidget()
                    if p is not None:
                        QApplication.sendEvent(p.verticalScrollBar(), ev)
                    return True
                return False
        self._wheel_filter = _Filter(self)
        for w in self.findChildren(QWidget):
            if isinstance(w, (QComboBox, QAbstractSpinBox)):
                w.setFocusPolicy(Qt.StrongFocus)
                w.installEventFilter(self._wheel_filter)

    def _pref_filter(self, text: str):
        """Search: only the categories containing the text remain; the first one is shown."""
        from PySide6.QtWidgets import QAbstractButton
        q = (text or "").strip().lower()
        first = -1
        for r in range(self.pref_nav.count()):
            page = self.pref_stack.widget(r)
            words = [w.text() for w in page.findChildren(QLabel)] + \
                    [w.text() for w in page.findChildren(QAbstractButton)] + [self.pref_nav.item(r).text()]
            if page.findChild(QTableWidget) is not None:
                t = page.findChild(QTableWidget)
                words += [t.item(i, 0).text() for i in range(t.rowCount()) if t.item(i, 0)]
            ok = not q or any(q in (w or "").lower() for w in words)
            self.pref_nav.item(r).setHidden(not ok)
            if ok and first < 0:
                first = r
        for box in (self.rules_box, self.advanced_box):   # a setting found under a closed title: opened
            if q and any(q in (w.text() or "").lower() for k in (QLabel, QAbstractButton)
                         for w in box.body.findChildren(k)):
                box.button.setChecked(True)
        if q and first >= 0 and self.pref_nav.item(self.pref_nav.currentRow()) is not None \
                and self.pref_nav.item(self.pref_nav.currentRow()).isHidden():
            self.pref_nav.setCurrentRow(first)


__all__ = ["PreferencesDialog", "normalize"]
