# SPDX-License-Identifier: AGPL-3.0-or-later
"""Guided tour: bubbles that point at the parts of the window, one after the other.

- General tour (offered at the first launch, on the Home tab): the steps of the work, the Home
  tab, what each mode is for.
- Tour of a mode (offered the first time the mode opens with a score, or Help ▸ Guided tour of
  this mode): its main commands, on the real window.

Nothing is changed in the project: the tour only shows. Settings: tour_offer (offer the tours),
tour_done_<chapter> (chapter already seen). Preferences ▸ General ▸ Guided tours: offer again."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..i18n import tr

CHAPTERS = ("main", "source", "structure", "edition", "export")
MODE_NAMES = {"source": "Source", "structure": "Reconnaissance", "edition": "Corrections", "export": "Export"}


# ---------------------------------------------------------------- targets
def _vis(w):
    return w if (w is not None and w.isVisible() and w.width() > 2 and w.height() > 2) else None


def _attr(path):
    """Target: attribute path from the window ("edition_pane.checks")."""
    def get(win):
        o = win
        for p in path.split("."):
            o = getattr(o, p, None)
            if o is None:
                return None
        return o
    return get


def _tab(mode):
    return lambda win: getattr(getattr(win, "mode_bar", None), "buttons", {}).get(mode)


def _children(cls_name, parent_path=""):
    def get(win):
        root = _attr(parent_path)(win) if parent_path else win
        if root is None:
            return None
        return [w for w in root.findChildren(QWidget) if type(w).__name__ == cls_name and w.isVisible()]
    return get


def _export_card(win):
    t = getattr(getattr(win, "export_pane", None), "title_lbl", None)
    p = t.parentWidget() if t is not None else None
    return p


def _export_tiles(win):
    return list(getattr(getattr(win, "export_pane", None), "tiles", {}).values())


def _export_options(win):
    rows = list(getattr(getattr(win, "export_pane", None), "_opt_rows", {}).values())
    p = rows[0].parentWidget() if rows and hasattr(rows[0], "parentWidget") else None
    return p or rows


def _structure_body(win):
    sp = getattr(win, "structure_pane", None)
    if sp is None:
        return None
    bar = getattr(sp, "bar", None)
    out = [w for w in sp.findChildren(QWidget, options=Qt.FindDirectChildrenOnly)
           if w is not bar and w.isVisible() and w.height() > 40]
    return out or sp


# (chapter, target, title, text); target None: bubble in the middle of the window
STEPS = {
    "main": [
        (None, "Bienvenue dans PartiScan",
         "PartiScan lit une partition (PDF, scan, copie d'écran) et la transforme en partition modifiable, "
         "que vous corrigez puis envoyez vers Dorico, MuseScore ou Sibelius.<br><br>Cette visite montre les bases "
         "en deux minutes. <b>→</b> ou <b>Entrée</b> : étape suivante, <b>Échap</b> : quitter. Vous la "
         "retrouverez dans <b>Aide ▸ Visite guidée</b>."),
        (_attr("mode_bar"), "Quatre étapes, quatre modes",
         "Le travail suit les onglets de gauche à droite : <b>Source</b> (préparer les pages), "
         "<b>Reconnaissance</b> (lire la partition), <b>Corrections</b> (corriger ce qui a été mal lu), "
         "<b>Export</b> (envoyer la partition). Un onglet grisé n'est pas encore utile : par exemple, Corrections "
         "s'ouvre une fois la partition lue. Ctrl+Maj+1 à 4 passent d'un mode à l'autre, Ctrl+Entrée va à "
         "l'étape suivante."),
        (_children("_TypeCard", "home_pane"), "Créer un projet",
         "Choisissez ce que vous voulez numériser : une partie, un conducteur, une copie d'écran (rapide : lue "
         "automatiquement jusqu'aux corrections), un conducteur reconstitué depuis des parties ou un conducteur "
         "amélioré avec des parties. Le schéma de chaque carte montre ce que fait le type."),
        (_attr("home_pane.engine"), "Moteur de reconnaissance",
         "Le moteur qui lira les notes de ce projet (mode debug). Il reste modifiable ensuite dans le menu "
         "Reconnaissance."),
        ([_attr("home_pane.recent"), _attr("home_pane.empty")], "Projets récents",
         "Vos projets enregistrés (fichiers .psproj) apparaissent ici : un clic les rouvre là où vous les avez "
         "laissés. Clic droit pour les retirer de la liste."),
        (_tab("source"), "1. Source",
         "Les pages du document : ajouter, pivoter, découper une feuille qui porte deux pages, réordonner ou "
         "supprimer. Les scans sont optimisés automatiquement (redressement, contraste, nettoyage) ; vous pouvez "
         "reprendre chaque réglage à la main."),
        (_tab("structure"), "2. Reconnaissance",
         "PartiScan détecte les portées et les instruments. Pour un conducteur, vérifiez ici que chaque portée "
         "est reliée au bon instrument avant de lancer la lecture : c'est la première source d'erreurs."),
        (_tab("edition"), "3. Corrections",
         "L'original en haut, la partition lue en bas. PartiScan signale les mesures douteuses ; vous les "
         "corrigez au clavier, à la souris ou avec les palettes."),
        (_tab("export"), "4. Export",
         "MusicXML, MIDI, ou envoi direct vers Dorico, MuseScore ou Sibelius, avec le choix des parties."),
        (None, "À vous de jouer",
         "Ouvrez une partition : la première fois que vous entrerez dans chaque mode, une courte visite de ses "
         "commandes vous sera proposée.<br><br><b>Aide ▸ Manuel d'utilisation</b> (F1) explique tout en détail, <b>Ctrl+F1</b> liste "
         "les raccourcis clavier. Pour revoir les visites : <b>Préférences ▸ Général ▸ Visites guidées</b>."),
    ],
    "source": [
        (_attr("source_pane.viewer"), "Mode Source : la page",
         "La page sélectionnée, telle qu'elle sera lue. Ctrl+molette pour zoomer, glisser pour se déplacer. En "
         "bas, <b>Avant / Après</b> compare avec l'image d'origine : rien n'est perdu, l'original est gardé."),
        (_attr("pages_dock"), "Le volet Partition",
         "L'avancement de la partition et toutes ses pages, en miniatures ou en liste réduite. La sélection "
         "(Ctrl+clic, Maj+clic) désigne les pages sur lesquelles agissent les outils. Glissez une page pour la "
         "déplacer ; clic droit pour les autres commandes. Un clic sur une pastille ouvre la page dans le mode où "
         "cela se traite. Le volet se place à gauche ou à droite."),
        (_attr("source_pane.strip"), "Outils de retouche",
         "Main, recadrer, redresser le long d'une ligne, gomme, trait ; puis pivoter, découper une feuille qui "
         "porte plusieurs pages, supprimer. Ils agissent sur la page ou sur les pages sélectionnées."),
        (_attr("source_pane.strip.panel_b"), "Réglages de l'image",
         "Ouvre le panneau des traitements : optimisation automatique, résolution, redressement, recadrage, "
         "contraste, nettoyage, restauration des scans abîmés. Pour la page, la sélection ou toutes les pages."),
        (_attr("source_pane.bar"), "La barre du mode",
         "<b>Ajouter</b> des pages (document ou copie d'écran), puis le bouton bleu : la prochaine chose à "
         "faire. Une page déjà lue puis retouchée passe à l'état « À relire »."),
        (_tab("structure"), "Étape suivante",
         "Quand les pages sont prêtes, passez à <b>2. Reconnaissance</b> (ou Ctrl+Entrée)."),
    ],
    "structure": [
        (_structure_body, "Mode Reconnaissance : portées et instruments",
         "La page avec ses portées détectées et, à côté, les instruments. Partie séparée : l'instrument et le "
         "nombre de portées par système. Conducteur : chaque portée reliée à son instrument, à vérifier avant "
         "de lire. Clic droit sur une portée détectée par erreur pour la retirer."),
        (_attr("blue"), "Le bouton bleu",
         "L'action suivante, selon l'état de la page affichée : confirmer les instruments, lire, relire, "
         "corriger. Un texte qui finit par ▸ change seulement de mode."),
        (_attr("structure_pane.read_b"), "Lire et relire",
         "Relire la page affichée ou les pages sélectionnées. La flèche ouvre les autres commandes de lecture et de "
         "vérification ; ce sont les mêmes que dans le menu Reconnaissance et au clic droit sur une page."),
        (_attr("pages_summary"), "L'avancement",
         "Les pages terminées, puis l'essentiel du mode : ici, les pages aux portées à vérifier, que les flèches (F8 et Maj+F8) "
         "parcourent. Pendant une lecture, <b>Arrêter</b> s'affiche ici, et vous pouvez déjà corriger les pages "
         "lues."),
        (_tab("edition"), "Étape suivante",
         "Une fois la lecture faite, passez à <b>3. Corrections</b> (ou Ctrl+Entrée)."),
    ],
    "edition": [
        (_attr("page_view"), "Mode Corrections : l'original",
         "En haut, la page d'origine. Un clic sur une note la sélectionne aussi dans la partition lue, et "
         "inversement : vous comparez d'un coup d'œil."),
        (_attr("score_view"), "La partition lue",
         "C'est elle que vous corrigez. Clic : sélectionner ; ← → : élément suivant ; Alt+↑ ↓ : monter ou "
         "descendre d'un degré ; lettres A à G : insérer une note ; Suppr : effacer ; clic droit : toutes les "
         "commandes de l'élément. Double-clic sur une note : mode insertion. Espace pour écouter. Ctrl+Z annule."),
        (_attr("note_bar"), "Outils de notes",
         "Durées, point, silence, altérations, n-olets, liaisons, voix… Chaque bouton affiche son raccourci, "
         "selon votre modèle (Dorico, MuseScore ou Sibelius, dans les Préférences). Clic droit sur un bouton "
         "pour changer son raccourci."),
        (_attr("object_bar"), "Autres objets",
         "Clés, armures, chiffrages, nuances, articulations, textes, reprises… Un clic ouvre la palette ; vous "
         "pouvez l'épingler pour la garder ouverte."),
        (_attr("pages_summary.foot"), "Les erreurs",
         "Les mesures à corriger (rythme faux, altérations, armures…). Les flèches, F8 et Maj+F8 vont à la suivante "
         "ou à la précédente, page après page ; l'onglet <b>Erreurs</b>, en haut du volet, les donne toutes. Une "
         "mesure signalée à tort s'accepte avec le bouton ✓, sous la mesure quand la souris passe dessus."),
        (_attr("edition_pane.jump_b"), "Recherche",
         "Tapez un numéro de mesure, une page, une partie ou le nom d'une commande pour y aller directement."),
        (_attr("transport"), "Lecture audio",
         "Lecture depuis l'élément sélectionné (Espace) ou depuis le début (Maj+Espace), vitesse et mixer."),
        (_attr("selection_bar"), "Barre du bas",
         "Zoom de la partition et grille rythmique utilisée pour la saisie."),
        (_tab("export"), "Étape suivante",
         "Quand la partition vous convient, passez à <b>4. Export</b>. Ctrl+F1 affiche à tout moment la liste des "
         "raccourcis clavier."),
    ],
    "export": [
        (_export_card, "Mode Export : la partition",
         "Le titre, la part de mesures sans rien à signaler et les pages qui restent à traiter, comptées comme dans le volet "
         "Partition ; <b>Voir</b> mène à la première. L'export reste toujours possible."),
        (_export_tiles, "Où envoyer la partition ?",
         "Choisissez la destination : fichier MusicXML ou MIDI, ou envoi direct vers Dorico, MuseScore ou "
         "Sibelius (le logiciel s'ouvre avec la partition)."),
        (_export_options, "Options",
         "Compléter les mesures incomplètes, regrouper les portées du piano, masquer les portées vides d'un "
         "conducteur… Les réglages sont gardés pour les exports suivants."),
        (_attr("export_pane.parts_box"), "Parties exportées",
         "Décochez les parties à laisser de côté, ou exportez un fichier par partie."),
        (_attr("export_pane.go"), "Exporter",
         "Lance l'export vers la destination choisie. Le projet reste modifiable : vous pouvez revenir aux "
         "corrections et exporter de nouveau."),
    ],
}


def chapter_steps(chapter):
    from .. import debug_mode
    steps = STEPS.get(chapter, [])
    if not debug_mode.on():   # engine chosen in debug mode only
        steps = [st for st in steps if st[1] != "Moteur de reconnaissance"]
    return steps


def _resolve(target, win):
    """Rectangle (window coordinates) of the target, or None (bubble in the middle)."""
    if target is None:
        return None
    targets = target if isinstance(target, list) else [target]
    rect = QRect()
    for t in targets:
        try:
            w = t(win) if callable(t) else t
        except Exception:  # noqa: BLE001
            w = None
        ws = w if isinstance(w, list) else [w]
        for x in ws:
            x = _vis(x) if isinstance(x, QWidget) else None
            if x is None or x.window() is not win:
                continue
            r = QRect(x.mapTo(win, QPoint(0, 0)), x.size())
            rect = r if rect.isNull() else rect.united(r)
    if rect.isNull():
        return None
    r = rect.intersected(win.rect())
    return r if r.width() > 4 and r.height() > 4 else None


# ---------------------------------------------------------------- overlay
class _Bubble(QFrame):
    def __init__(self, parent):
        super().__init__(parent)
        from ..theme import accent, colors
        c = colors()
        self.setObjectName("tourbubble")
        self.setStyleSheet(
            f"QFrame#tourbubble{{background:{c['base']};border:1px solid {c['border']};border-radius:10px;}}"
            f"QLabel{{color:{c['text']};background:transparent;}}"
            f"QPushButton{{border:1px solid {c['border']};border-radius:5px;padding:5px 12px;color:{c['text']};"
            f"background:transparent;}}QPushButton:hover{{background:rgba(128,128,128,45);}}"
            f"QPushButton#primary{{background:{accent()};color:#ffffff;border:0;font-weight:600;}}"
            f"QPushButton#link{{border:0;color:{c['dim']};padding:5px 4px;text-decoration:underline;}}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 12)
        lay.setSpacing(8)
        top = QHBoxLayout()
        self.title = QLabel("")
        self.title.setStyleSheet("font-size:15px;font-weight:700;")
        self.title.setWordWrap(True)
        top.addWidget(self.title, 1)
        self.count = QLabel("")
        self.count.setStyleSheet(f"color:{c['dim']};font-size:12px;")
        top.addWidget(self.count, 0, Qt.AlignTop)
        lay.addLayout(top)
        self.text = QLabel("")
        self.text.setWordWrap(True)
        self.text.setTextFormat(Qt.RichText)
        self.text.setStyleSheet("font-size:13px;")
        lay.addWidget(self.text)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.never = QPushButton(tr("Ne plus proposer"))
        self.never.setObjectName("link")
        self.never.setCursor(Qt.PointingHandCursor)
        row.addWidget(self.never)
        row.addStretch(1)
        self.quit = QPushButton(tr("Quitter la visite"))
        self.prev = QPushButton(tr("Précédent"))
        self.next = QPushButton(tr("Suivant"))
        self.next.setObjectName("primary")
        self.next.setDefault(True)
        for b in (self.quit, self.prev, self.next):
            b.setCursor(Qt.PointingHandCursor)
            row.addWidget(b)
        lay.addLayout(row)
        self.setFixedWidth(420)


class TourOverlay(QWidget):
    """Darkened window with a hole around the target and the bubble next to it."""

    def __init__(self, win, chapters, on_done=None, on_never=None):
        super().__init__(win)
        self.win = win
        self.steps = [(ch, st) for ch in chapters for st in chapter_steps(ch)]
        self.k = 0
        self.on_done = on_done
        self.on_never = on_never
        self.hole = None
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.bubble = _Bubble(self)
        self.bubble.next.clicked.connect(self.forward)
        self.bubble.prev.clicked.connect(self.back)
        self.bubble.quit.clicked.connect(lambda: self.finish(True))
        self.bubble.never.clicked.connect(self._never)
        win.installEventFilter(self)
        self.setGeometry(win.rect())
        self.show()
        self.raise_()
        self.setFocus()
        self._show()

    # (window resized or moved: the hole and the bubble follow)
    def eventFilter(self, obj, ev):  # noqa: N802
        if obj is self.win and ev.type() in (QEvent.Resize, QEvent.Show, QEvent.WindowStateChange):
            QTimer.singleShot(0, self._relayout)
        return False

    def _relayout(self):
        if not self.isVisible():
            return
        self.setGeometry(self.win.rect())
        self.raise_()
        self._place()

    def _show(self):
        ch, (target, title, text) = self.steps[self.k]
        b = self.bubble
        t_ = tr(title)
        b.title.setText(t_)
        b.text.setText(tr(text))
        b.count.setText(f"{self.k + 1} / {len(self.steps)}")
        b.prev.setVisible(self.k > 0)
        last = self.k == len(self.steps) - 1
        b.next.setText(tr("Terminer") if last else tr("Suivant"))
        b.never.setVisible(self.k == 0 and self.on_never is not None)
        b.adjustSize()
        self._place()
        b.next.setFocus()

    def _place(self):
        _, (target, _t, _x) = self.steps[self.k]
        self.hole = _resolve(target, self.win)
        b = self.bubble
        b.adjustSize()
        W, H = self.width(), self.height()
        bw, bh = b.width(), b.height()
        m = 14
        if self.hole is None:
            x, y = (W - bw) // 2, (H - bh) // 2
        else:
            h = self.hole.adjusted(-6, -6, 6, 6)
            cands = [(h.center().x() - bw // 2, h.bottom() + m),        # below
                     (h.center().x() - bw // 2, h.top() - m - bh),      # above
                     (h.right() + m, h.center().y() - bh // 2),         # right
                     (h.left() - m - bw, h.center().y() - bh // 2)]     # left
            x, y = None, None
            for cx, cy in cands:
                cx = max(m, min(W - bw - m, cx))
                cy = max(m, min(H - bh - m, cy))
                if not QRect(cx, cy, bw, bh).intersects(h):
                    x, y = cx, cy
                    break
            if x is None:
                # large target (the whole score): bubble in its lower right corner, inside
                x, y = max(m, min(W - bw - m, h.right() - bw - 24)), max(m, min(H - bh - m, h.bottom() - bh - 24))
        b.move(int(x), int(y))
        b.raise_()
        self.update()

    def paintEvent(self, _ev):  # noqa: N802
        from ..theme import accent
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRect(QRectF(self.rect()))
        if self.hole is not None:
            h = QRectF(self.hole.adjusted(-6, -6, 6, 6))
            hp = QPainterPath()
            hp.addRoundedRect(h, 8, 8)
            path = path.subtracted(hp)
        p.fillPath(path, QColor(0, 0, 0, 120))
        if self.hole is not None:
            p.setPen(QPen(QColor(accent()), 3))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(self.hole.adjusted(-6, -6, 6, 6)), 8, 8)
        p.end()

    # (the window under the tour is not used meanwhile: clicks and wheel are swallowed)
    def mousePressEvent(self, ev):  # noqa: N802
        ev.accept()

    def mouseReleaseEvent(self, ev):  # noqa: N802
        ev.accept()

    def mouseDoubleClickEvent(self, ev):  # noqa: N802
        ev.accept()

    def wheelEvent(self, ev):  # noqa: N802
        ev.accept()

    def keyPressEvent(self, ev):  # noqa: N802
        k = ev.key()
        if k == Qt.Key_Escape:
            self.finish(True)
        elif k in (Qt.Key_Right, Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.forward()
        elif k == Qt.Key_Left:
            self.back()
        ev.accept()

    def forward(self):
        if self.k >= len(self.steps) - 1:
            self.finish(False)
            return
        self.k += 1
        self._show()

    def back(self):
        if self.k > 0:
            self.k -= 1
            self._show()

    def _never(self):
        if self.on_never is not None:
            self.on_never()
        self.finish(True)

    def finish(self, quit_: bool):
        try:
            self.win.removeEventFilter(self)
        except RuntimeError:
            pass
        self.hide()
        cb, self.on_done = self.on_done, None
        self.deleteLater()
        if cb is not None:
            cb(quit_)


# ---------------------------------------------------------------- window side
class Tours(QObject):
    """Offers and starts the tours of a main window."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.current = None

    def _flag(self, key, default="false") -> bool:
        return str(self.win.settings.value(key, default)).lower() in ("true", "1")

    def enabled(self) -> bool:
        return self._flag("tour_offer", "true")

    def done(self, chapter) -> bool:
        return self._flag(f"tour_done_{chapter}")

    def set_done(self, chapter, on=True):
        self.win.settings.setValue(f"tour_done_{chapter}", "true" if on else "false")

    def reset(self):
        for ch in CHAPTERS:
            self.set_done(ch, False)
        self.win.settings.setValue("tour_offer", "true")

    def _never(self):
        self.win.settings.setValue("tour_offer", "false")

    def running(self) -> bool:
        return self.current is not None

    def start(self, chapters, offered=False):
        if self.current is not None or not chapters:
            return
        for ch in chapters:
            self.set_done(ch)   # (shown once: Help ▸ Guided tour to see it again)

        def done(_quit):
            self.current = None
        self.current = TourOverlay(self.win, chapters, on_done=done, on_never=self._never if offered else None)

    def start_general(self, offered=False):
        """General tour: on the Home tab (where the project is created)."""
        w = self.win
        if getattr(w, "mode", "") != "home":
            w.set_mode("home")
            if getattr(w, "mode", "") != "home":
                return
        self.start(["main"], offered=offered)

    def start_mode(self, mode=None, offered=False):
        mode = mode or getattr(self.win, "mode", "")
        if mode == "home":
            self.start_general(offered)
        elif mode in MODE_NAMES:
            self.start([mode], offered=offered)

    # offers
    def offer_at_start(self, tries=0):
        """First launch: general tour, if the window is on the Home tab."""
        if not (self.enabled() and not self.done("main") and getattr(self.win, "mode", "") == "home"
                and self.win.isVisible()):
            return
        if self._busy():
            if tries < 30:
                QTimer.singleShot(2000, lambda t=tries + 1: self.offer_at_start(t))
            return
        self.start(["main"], offered=True)

    def offer_mode(self, mode):
        """First opening of a mode with a score: tour of the mode."""
        if mode not in MODE_NAMES or not self.enabled() or self.done(mode) or self.current is not None:
            return
        QTimer.singleShot(700, lambda m=mode: self._offer_mode_now(m))

    def _offer_mode_now(self, mode, tries=0):
        w = self.win
        if getattr(w, "mode", "") != mode or self.current is not None:
            return
        if self._busy():
            # (dialog open: opening of the project, display of the score…) offered once it is closed
            if tries < 20:
                QTimer.singleShot(1500, lambda m=mode, t=tries + 1: self._offer_mode_now(m, t))
            return
        has = bool(w.project.pages) if mode in ("source", "structure") else bool(w.project.score.parts)
        if has:
            self.start([mode], offered=True)

    def _busy(self) -> bool:
        """A dialog is open (question, progress): no tour over it."""
        from PySide6.QtWidgets import QApplication
        m = QApplication.activeModalWidget()
        return m is not None and m is not self.win and m.isVisible()
