"""Learning windows: score profile, reference score, management of the learned profiles
(export, import, reset)."""
from __future__ import annotations

import os
import traceback

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
                               QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMessageBox, QPlainTextEdit, QPushButton, QSpinBox, QVBoxLayout)

from .. import learning as L
from ..quality import (KIND_LABELS, KINDS, QUALITIES, QUALITY_LABELS, STYLE_LABELS, STYLES, profile_key,
                       profile_label)
from .ask import ask


class Worker(QThread):
    """Runs a long function (reading, learning, tuning) in the background."""
    progress = Signal(int, int, str)
    done = Signal(object, str)

    def __init__(self, fn, *args, **kw):
        super().__init__()
        self.fn, self.args, self.kw = fn, args, kw
        self.cancel = False

    def run(self):
        try:
            res = self.fn(*self.args, progress=lambda a, b, m="": self.progress.emit(a, b, m),
                          cancelled=lambda: self.cancel, **self.kw)
            self.done.emit(res, "")
        except L.Cancelled:
            self.done.emit(None, "")
        except Exception:  # noqa: BLE001
            self.done.emit(None, traceback.format_exc())


def _combo(items, labels=None, current=None):
    cb = QComboBox()
    for it in items:
        cb.addItem(labels.get(it, it) if labels else it, it)
    if current is not None:
        i = cb.findData(current)
        cb.setCurrentIndex(max(0, i))
    return cb


class ProfileDialog(QDialog):
    """Score profile: type, engraving style, scan quality."""

    def __init__(self, parent, kind, style, quality, detected_quality=""):
        super().__init__(parent)
        self.setWindowTitle("Profil de la partition")
        lay = QVBoxLayout(self)
        info = QLabel("Le profil détermine l'apprentissage utilisé et enrichi : exemples de symboles et "
                      "réglage des règles de structure propres à chaque type de partition, style de gravure "
                      "et qualité de scan.")
        info.setWordWrap(True)
        lay.addWidget(info)
        form = QFormLayout()
        self.kind = _combo(KINDS, KIND_LABELS, kind or "part")
        self.style = _combo(STYLES, STYLE_LABELS, style or "modern")
        self.quality = _combo(QUALITIES, QUALITY_LABELS, quality or "good")
        form.addRow("Type de partition :", self.kind)
        form.addRow("Style de gravure :", self.style)
        form.addRow("Qualité :", self.quality)
        lay.addLayout(form)
        if detected_quality:
            lay.addWidget(QLabel(f"<i>Qualité mesurée sur les pages : {QUALITY_LABELS.get(detected_quality, detected_quality)}</i>"))
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        lay.addWidget(self.summary)
        for cb in (self.kind, self.style, self.quality):
            cb.currentIndexChanged.connect(self._update)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._update()

    def values(self):
        return self.kind.currentData(), self.style.currentData(), self.quality.currentData()

    def _update(self):
        key = profile_key(*self.values())
        pd = L.get_profile(key, create=False)
        self.summary.setText("<b>Apprentissage de ce profil :</b> " + (pd.summary() if pd else "aucun pour l'instant."))


class ReferenceDialog(QDialog):
    """Learn from a PDF score together with its exact MusicXML."""

    def __init__(self, parent, last_dir=""):
        super().__init__(parent)
        self.setWindowTitle("Apprendre d'une partition de référence")
        self.resize(640, 300)
        self.last_dir = last_dir
        lay = QVBoxLayout(self)
        info = QLabel("Fournissez une partition PDF (ou un scan en PDF) et le fichier MusicXML exact "
                      "correspondant (export de Dorico, Sibelius, Finale, MuseScore…). PartiScan lit le PDF, "
                      "compare sa lecture au MusicXML et apprend : symboles et nuances, puis, si vous le "
                      "demandez, réglage des seuils des règles de structure pour ce profil.")
        info.setWordWrap(True)
        lay.addWidget(info)
        form = QFormLayout()
        self.pdf = QLineEdit()
        self.xml = QLineEdit()
        for le, filt, label in ((self.pdf, "PDF (*.pdf)", "Partition PDF :"),
                                (self.xml, "MusicXML (*.musicxml *.xml *.mxl)", "MusicXML exact :")):
            h = QHBoxLayout()
            h.addWidget(le, 1)
            b = QPushButton("Parcourir…")
            b.clicked.connect(lambda _=False, le=le, filt=filt: self._browse(le, filt))
            h.addWidget(b)
            form.addRow(label, h)
        self.kind = _combo(["auto"] + KINDS, {"auto": "Automatique (d'après le MusicXML)", **KIND_LABELS})
        self.style = _combo(STYLES, STYLE_LABELS)
        self.quality = _combo(["auto"] + QUALITIES, {"auto": "Automatique (mesurée)", **QUALITY_LABELS})
        form.addRow("Type :", self.kind)
        form.addRow("Style de gravure :", self.style)
        form.addRow("Qualité :", self.quality)
        lay.addLayout(form)
        self.tune = QCheckBox("Régler aussi les seuils des règles (plusieurs minutes)")
        self.tune.setChecked(True)
        lay.addWidget(self.tune)
        h = QHBoxLayout()
        h.addWidget(QLabel("Durée maximale du réglage (minutes) :"))
        self.minutes = QSpinBox()
        self.minutes.setRange(1, 120)
        self.minutes.setValue(15)
        h.addWidget(self.minutes)
        h.addStretch(1)
        lay.addLayout(h)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Apprendre")
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _browse(self, le, filt):
        path, _ = QFileDialog.getOpenFileName(self, "Choisir un fichier", self.last_dir, filt)
        if path:
            le.setText(path)
            self.last_dir = os.path.dirname(path)
            if le is self.pdf and not self.xml.text():
                base = os.path.splitext(path)[0]
                for ext in (".musicxml", ".xml", ".mxl"):
                    if os.path.exists(base + ext):
                        self.xml.setText(base + ext)

    def _ok(self):
        if not (os.path.exists(self.pdf.text()) and os.path.exists(self.xml.text())):
            QMessageBox.warning(self, "Référence", "Choisissez un PDF et un MusicXML existants.")
            return
        self.accept()

    def values(self):
        return (self.pdf.text(), self.xml.text(), self.kind.currentData(), self.style.currentData(),
                self.quality.currentData(), self.tune.isChecked(), self.minutes.value() * 60)


def learn_reference_task(pdf, xml, kind, style, quality, tune, budget_s, progress=None, cancelled=None):
    """Complete task: rendering, profile detection, learning, tuning."""
    from ..quality import classify, measure, pdf_page_is_digital
    progress(0, 0, "Préparation de la partition de référence…")
    doc = L.ReferenceDoc(pdf, xml)
    if kind == "auto":
        kind = doc.kind
    if quality == "auto":
        if pdf_page_is_digital(pdf, 0):
            quality = "digital"
        else:
            from ..omr.image import prepare
            from ..omr.staves import detect_staves
            # 1st page with staves (the 1st page is often a cover)
            k0 = 0
            for k0 in range(min(4, len(doc.pages))):
                g, b, _ = prepare(doc.pages[k0][0], True)
                ps = detect_staves(b)
                if ps.staves:
                    break
            from ..quality import pdf_native_dpi
            mt = measure(g, b, ps.staves, ps.space) if ps.staves else {}
            mt["native_dpi"] = pdf_native_dpi(pdf, k0)
            quality = classify(mt) if ps.staves else "average"
    key = profile_key(kind, style, quality)
    res = {"key": key}
    res["learn"] = L.learn_from_reference(pdf, xml, key, progress=progress, doc=doc, cancelled=cancelled)
    if tune and not (cancelled and cancelled()):
        res["tune"] = L.optimize_params(key, None, progress=progress, cancelled=cancelled, budget_s=budget_s)
    return res


def describe_reference_result(res) -> str:
    lr = res["learn"]
    if lr.get("rejected"):
        return (f"Profil : {profile_label(res['key'])}\n\nApprentissage annulé : avec ces exemples, la "
                f"lecture de la partition de référence était moins bonne ({lr['before']['events']:.1%} sans, "
                f"{lr['after']['events']:.1%} avec). Le profil n'a pas été modifié.")
    lines = [f"Profil : {profile_label(res['key'])}",
             f"Exemples ajoutés : {lr['added']['symbols']} symbole(s), {lr['added']['expressions']} "
             f"élément(s) de nuance",
             f"Exactitude de lecture : {lr['before']['events']:.1%} avant, {lr['after']['events']:.1%} après "
             f"les exemples"]
    t = res.get("tune")
    if t:
        if t.get("error"):
            lines.append(t["error"])
        else:
            lines.append(f"Réglage des seuils sur {t['docs']} partition(s) de référence : "
                         f"{t['before']:.1%} → {t['after']:.1%} ({t['evaluations']} essais, {t['seconds']} s)")
            if t["changed"]:
                lines.append("Seuils modifiés : " + ", ".join(t["changed"]))
            else:
                lines.append("Aucun seuil n'a amélioré le résultat : réglage par défaut conservé.")
    return "\n".join(lines)


class LearningManager(QDialog):
    """List of the learned profiles, export / import / reset."""

    def __init__(self, parent=None, last_dir=""):
        super().__init__(parent)
        self.setWindowTitle("Apprentissage")
        self.resize(820, 520)
        self.last_dir = last_dir
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"Dossier d'apprentissage : <code>{L.store_dir()}</code>"))
        h = QHBoxLayout()
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.currentItemChanged.connect(self._show)
        h.addWidget(self.list, 1)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        h.addWidget(self.detail, 2)
        lay.addLayout(h, 1)
        hb = QHBoxLayout()
        for txt, fn in (("Exporter tout…", lambda: self._export(False)),
                        ("Exporter la sélection…", lambda: self._export(True)),
                        ("Importer…", self._import), ("Activer / désactiver", self._toggle),
                        ("Réinitialiser…", self._reset), ("Supprimer…", self._delete)):
            b = QPushButton(txt)
            b.clicked.connect(fn)
            hb.addWidget(b)
        hb.addStretch(1)
        close = QPushButton("Fermer")
        close.clicked.connect(self.accept)
        hb.addWidget(close)
        lay.addLayout(hb)
        self._fill()

    def _fill(self):
        self.list.clear()
        for k in L.list_profiles():
            pd = L.get_profile(k, create=False)
            off = pd is not None and pd.disabled
            it = QListWidgetItem(profile_label(k) + ("  (désactivé)" if off else ""))
            it.setData(Qt.UserRole, k)
            if off:
                it.setForeground(self.palette().color(self.palette().ColorRole.PlaceholderText))
            self.list.addItem(it)
        if self.list.count():
            self.list.setCurrentRow(0)
        else:
            self.detail.setPlainText("Aucun apprentissage pour l'instant.\n\nIl se constitue :\n"
                                     "• avec Apprentissage ▸ Intégrer les corrections, après avoir corrigé une "
                                     "partition ;\n• avec Apprentissage ▸ Apprendre d'une partition de référence "
                                     "(PDF + MusicXML exact) ;\n• en important un fichier .pslearn.")

    def _selected(self):
        return [it.data(Qt.UserRole) for it in self.list.selectedItems()]

    def _show(self, it, _prev=None):
        if it is None:
            return
        from ..params import PARAMS
        pd = L.get_profile(it.data(Qt.UserRole), create=False)
        if pd is None:
            return
        lines = [profile_label(pd.key), "", pd.summary(), ""]
        if pd.disabled:
            lines[1:1] = ["", "DÉSACTIVÉ — " + pd.disabled + " (bouton « Activer / désactiver » pour le réactiver)"]
        for cat, title in (("symbols", "Symboles"), ("expressions", "Nuances / points d'orgue")):
            c = pd.examples[cat].counts()
            if c:
                lines.append(f"{title} : " + ", ".join(f"{k} {v}" for k, v in sorted(c.items())))
        if pd.params:
            lines += ["", "Seuils réglés :"] + [f"  {PARAMS[k].label} : {v:g} (défaut {PARAMS[k].default:g})"
                                                for k, v in pd.params.items() if k in PARAMS]
        if pd.stats:
            lines += ["", "Corrections intégrées : " + ", ".join(f"{k} {v}" for k, v in pd.stats.items())]
        if pd.references:
            lines += ["", "Partitions de référence :"] + [
                f"  {r.get('name')} ({r.get('date')}) : {r.get('score_before', 0):.1%} → "
                f"{r.get('score_after', r.get('score_before', 0)):.1%}" for r in pd.references]
        if pd.history:
            lines += ["", "Journal :"] + [f"  {h['date']} {L.ACTION_LABELS.get(h['action'], h['action'])} — {h['detail']}" for h in pd.history[-15:]]
        self.detail.setPlainText("\n".join(lines))

    def _toggle(self):
        keys = self._selected()
        if not keys:
            return
        for k in keys:
            pd = L.get_profile(k, create=False)
            if pd is not None:
                L.set_profile_enabled(k, bool(pd.disabled))
        cur = self.list.currentRow()
        self._fill()
        self.list.setCurrentRow(max(0, cur))

    def _export(self, selection):
        keys = self._selected() if selection else None
        if selection and not keys:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Exporter l'apprentissage",
                                              os.path.join(self.last_dir, "learning" + L.EXPORT_EXT),
                                              f"Apprentissage PartiScan (*{L.EXPORT_EXT})")
        if path:
            if not path.endswith(L.EXPORT_EXT):
                path += L.EXPORT_EXT
            n = L.export_learning(path, keys)
            QMessageBox.information(self, "Export", f"{n} profil(s) exporté(s) dans\n{path}")

    def _import(self):
        path, _ = QFileDialog.getOpenFileName(self, "Importer un apprentissage", self.last_dir,
                                              f"Apprentissage PartiScan (*{L.EXPORT_EXT} *{L.PROFILE_EXT})")
        if not path:
            return
        rep = ask(self, "Import", "Remplacer les seuils réglés localement par ceux du fichier "
                                   "(s'ils existent) ?\n\nGarder les seuils locaux : ils sont conservés ; les exemples "
                                   "sont ajoutés dans tous les cas.", yes="Remplacer les seuils", no="Garder les seuils locaux")
        try:
            report = L.import_learning(path, replace_params=rep == QMessageBox.Yes)
        except Exception as ex:  # noqa: BLE001
            QMessageBox.warning(self, "Import", f"Fichier illisible : {ex}")
            return
        QMessageBox.information(self, "Import", "\n".join(report) or "Rien à importer.")
        self._fill()

    def _reset(self):
        keys = self._selected()
        if not keys:
            return
        if ask(self, "Réinitialiser", f"Effacer les exemples et les seuils de {len(keys)} "
                                "profil(s) ? (les partitions de référence restent enregistrées)", yes="Effacer", no="Annuler", danger=True) != QMessageBox.Yes:
            return
        for k in keys:
            L.reset_profile(k)
        self._fill()

    def _delete(self):
        keys = self._selected()
        if not keys:
            return
        if ask(self, "Supprimer", f"Supprimer définitivement {len(keys)} profil(s) ?", yes="Supprimer", no="Annuler", danger=True) \
                != QMessageBox.Yes:
            return
        for k in keys:
            L.delete_profile(k)
        self._fill()
