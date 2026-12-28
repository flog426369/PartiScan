""""About PartiScan" window: version, AGPL licence, bundled components."""
from __future__ import annotations

import html

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QHeaderView, QLabel, QPlainTextEdit, QTableWidget,
                               QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from .. import __version__
from .. import third_party as TP

COPYRIGHT = "© 2026 Flog426369"  # author(s) of PartiScan

# trademarks of the notation programs PartiScan names (export, shortcut models)
TRADEMARKS = ("Dorico est une marque déposée de Steinberg Media Technologies GmbH. "
              "Sibelius est une marque déposée d'Avid Technology, Inc. "
              "MuseScore est une marque déposée de MuseScore BVBA (Muse Group). "
              "Les autres noms de produits cités sont des marques de leurs propriétaires respectifs. "
              "Ces noms servent uniquement à désigner les logiciels avec lesquels PartiScan échange des partitions ; "
              "PartiScan n'est ni affilié à ces sociétés, ni approuvé ou soutenu par elles.")


# where PartiScan comes from (also in the Guide and the manual)
HISTORY = ("J'ai d'abord développé mon propre moteur de reconnaissance musicale. J'ai eu la surprise d'obtenir, sur mes partitions de test, de meilleurs résultats qu'avec certains outils du marché. J'ai finalement choisi d'y intégrer HOMR, un lecteur de portées à réseau de neurones (licence AGPL), qui lit mieux les notes, en particulier sur les partitions anciennes ou de moindre qualité. PartiScan associe les deux : son moteur interne analyse la page (systèmes, portées, instruments, mesures, clés, nuances, textes) et gère les spécificités des conducteurs d'orchestre ; HOMR relit les notes de chaque portée ; PartiScan corrige ensuite le résultat avec des règles musicales. La partition reconnue est affichée grâce à Verovio (licence LGPL).")


class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("À propos de PartiScan")
        self.resize(820, 740)
        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        lay.addWidget(tabs)

        # ------------------------------------------------------------ PartiScan
        w = QWidget()
        v = QVBoxLayout(w)
        # visual of the splash screen
        from .splash import splash_pixmap
        dpr = self.devicePixelRatioF() if hasattr(self, "devicePixelRatioF") else 1.0
        img = QLabel()
        pm = splash_pixmap(__version__, max(1.0, dpr) * 0.85)
        pm.setDevicePixelRatio(max(1.0, dpr))
        img.setPixmap(pm)
        img.setAlignment(Qt.AlignHCenter)
        v.addWidget(img)
        from ..i18n import tr
        ver = QLabel(f"<b>PartiScan</b> — {html.escape(tr('Version'))} {html.escape(__version__)}")
        ver.setAlignment(Qt.AlignHCenter)
        ver.setTextInteractionFlags(Qt.TextSelectableByMouse)   # (to copy it into a bug report)
        ver.setStyleSheet("font-size:15px;padding:4px 0 2px 0;")
        v.addWidget(ver)
        src = html.escape(TP.SOURCE_URL)
        lab = QLabel(
            "<p>Reconnaissance optique de partitions (PDF, images), correction dans un éditeur "
            "et export MusicXML.</p>"
            f"<p>{html.escape(COPYRIGHT)}</p>"
            "<p><b>Licence : GNU Affero General Public License, version 3 ou ultérieure "
            "(AGPL-3.0-or-later).</b></p>"
            "<p>Ce programme est un logiciel libre : vous pouvez le redistribuer et le modifier selon "
            "les termes de l'AGPL publiée par la Free Software Foundation. Il est distribué dans "
            "l'espoir qu'il sera utile, mais <b>sans aucune garantie</b>, ni explicite ni implicite, "
            "y compris de qualité marchande ou d'adéquation à un usage particulier. Voir l'onglet "
            "« Licence » pour le texte complet.</p>"
            f"<p>Code source : <a href='{src}'>{src}</a></p>"
            "<p>PartiScan embarque des composants libres, chacun sous sa propre licence "
            "(onglet « Composants »). La lecture des notes utilise le lecteur de portées "
            "du projet <a href='https://github.com/liebharc/homr'>HOMR</a> (AGPL-3.0) ; la lecture "
            "des PDF, <a href='https://pymupdf.readthedocs.io'>PyMuPDF / MuPDF</a> (AGPL-3.0) ; l'affichage "
            "de la partition, <a href='https://www.verovio.org'>Verovio</a> (LGPL-3.0).</p>"
            f"<p style='color:gray;font-size:small'>{TRADEMARKS}</p>")
        lab.setWordWrap(True)
        lab.setOpenExternalLinks(True)
        lab.setTextInteractionFlags(Qt.TextBrowserInteraction)
        v.addWidget(lab)
        v.addStretch(1)
        tabs.addTab(w, "PartiScan")

        # ------------------------------------------------------------ composants
        comps = TP.components()
        t = QTableWidget(len(comps), 4)
        t.setHorizontalHeaderLabels(["Composant", "Version", "Licence", "Rôle et éléments inclus"])
        t.verticalHeader().setVisible(False)
        t.setEditTriggers(QTableWidget.NoEditTriggers)
        t.setWordWrap(True)
        for r, c in enumerate(comps):
            role = c.get("role", "")
            if c.get("embedded"):
                role += "\nInclus : " + " ; ".join(c["embedded"])
            items = [c["name"], c.get("version", ""), c["license"], role]
            for k, txt in enumerate(items):
                it = QTableWidgetItem(txt)
                it.setToolTip(c.get("url", ""))
                t.setItem(r, k, it)
        h = t.horizontalHeader()
        for k, wd in enumerate((210, 120, 170)):
            h.setSectionResizeMode(k, QHeaderView.Interactive)
            t.setColumnWidth(k, wd)
        h.setSectionResizeMode(3, QHeaderView.Stretch)
        h.sectionResized.connect(lambda *_: t.resizeRowsToContents())
        self._table = t
        cw = QWidget()
        cv = QVBoxLayout(cw)
        note = QLabel("Composants tiers embarqués dans cette version (adresse de chaque projet en info-bulle). "
                      "Les textes de licence sont dans le dossier « licences » de l'installation.")
        note.setWordWrap(True)
        cv.addWidget(note)
        cv.addWidget(t)
        tabs.addTab(cw, f"Composants ({len(comps)})")

        # ------------------------------------------------------------ licence
        txt = QPlainTextEdit(TP.license_text())
        txt.setReadOnly(True)
        tabs.addTab(txt, "Licence (AGPL-3.0)")

        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        bb.accepted.connect(self.accept)
        lay.addWidget(bb)


    def showEvent(self, ev):  # noqa: N802
        super().showEvent(ev)
        self._table.resizeRowsToContents()

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self._table.resizeRowsToContents()


def show_about(parent=None) -> None:
    AboutDialog(parent).exec()
