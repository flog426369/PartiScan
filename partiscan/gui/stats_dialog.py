""""Recognition statistics" window: open score and totals of the previous recognitions (by
score type, engraving and quality)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView,
                               QLabel, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QTabWidget,
                               QVBoxLayout, QWidget)

from .. import stats as S
from ..i18n import decimal
from .charts import HBars, RateRing, TrendLine, VBars
from ..quality import KIND_LABELS, QUALITY_LABELS, STYLE_LABELS
from .ask import ask

GROUPINGS = [("Type, gravure et qualité", ("kind", "style", "quality")), ("Type de partition", ("kind",)),
             ("Gravure", ("style",)), ("Qualité du scan", ("quality",)), ("Réseau de symboles", ("net",))]


def _label(field: str, v: str) -> str:
    if field == "kind":
        return KIND_LABELS.get(v, v)
    if field == "style":
        return STYLE_LABELS.get(v, v)
    if field == "quality":
        return QUALITY_LABELS.get(v, v)
    if field == "net":
        return "intégré" if v in ("", "builtin") else v
    return v


def _cell(v, fmt="{}") -> QTableWidgetItem:
    """Numbers are stored as numbers (Qt numeric sort), texts as texts."""
    it = QTableWidgetItem()
    if isinstance(v, (int, float)):
        it.setData(Qt.DisplayRole, v)
        it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
    else:
        it.setText(fmt.format(v))
    return it


def _table(headers) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.verticalHeader().setVisible(False)
    t.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
    for i in range(1, len(headers)):
        t.horizontalHeader().setSectionResizeMode(i, QHeaderView.ResizeToContents)
    t.setAlternatingRowColors(True)
    return t


def _fill(t: QTableWidget, rows) -> None:
    t.setSortingEnabled(False)
    t.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, (v, fmt) in enumerate(row):
            t.setItem(r, c, _cell(v, fmt))
    t.horizontalHeader().setSortIndicator(-1, Qt.AscendingOrder)  # original order; sort on click
    t.setSortingEnabled(True)


def _pct(bad, n):
    return (round(S.rate(bad, n), 1), "{:.1f} %")


class StatsDialog(QDialog):
    def __init__(self, parent, score, issues):
        super().__init__(parent)
        self.setWindowTitle("Statistiques de reconnaissance")
        self.resize(980, 720)
        self.score = score
        st = S.score_stats(score, issues)
        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        lay.addWidget(tabs)
        # ---------------------------------------------------- dashboard (Grafana style)
        try:
            from .stats_dashboard import build_html
            from .main_window import ENGINE_CHOICES, ENGINE_SHORT
            eng = str(getattr(score, "engine", "") or "")
            if not eng and hasattr(parent, "_engine_setting"):
                eng = parent._engine_setting()
            dash = build_html(score, getattr(parent, "all_issues", None) or issues, eng, dict(ENGINE_CHOICES),
                              ENGINE_SHORT)
            try:
                from PySide6.QtWebEngineWidgets import QWebEngineView
                view = QWebEngineView()
                view.setHtml(dash)
            except Exception:  # noqa: BLE001 — without QtWebEngine: rich text (no grid)
                from PySide6.QtWidgets import QTextBrowser
                view = QTextBrowser()
                view.setHtml(dash)
            tabs.addTab(view, "Tableau de bord")
            self.resize(1280, 860)
        except Exception:  # noqa: BLE001
            import traceback
            traceback.print_exc()

        # ---------------------------------------------------- partition ouverte
        w = QWidget()
        v = QVBoxLayout(w)
        kind = KIND_LABELS.get(score.kind or "part", score.kind)
        head = QLabel()
        head.setWordWrap(True)
        if st["measures"]:
            txt = (f"<b>{S.source_of(score)}</b><br>{kind} · gravure {_label('style', score.style) or '?'} · qualité "
                   f"{_label('quality', score.quality) or '?'}<br>{st['n_pages']} page(s) · {st['n_parts']} partie(s) · "
                   f"{st['measures']} mesure(s) · {st['notes']} note(s) · {st['chords']} accord(s)<br>"
                   f"<b>Mesures fausses : {st['bad']} / {st['counted']} — "
                   f"{decimal(format(S.rate(st['bad'], st['counted']), '.1f'))} % de mesures sans rien à signaler</b><br>"
                   "Les mesures de silence ne sont pas comptées.")
            same = [r for r in S.load_history() if r.get("source") != S.source_of(score)
                    and r.get("kind") == (score.kind or "part") and r.get("style") == (score.style or "modern")
                    and r.get("quality") == (score.quality or "good")]
            if same:
                m = sum(S.counted_of(r) for r in same)
                b = sum(r["bad"] for r in same)
                txt += (f"<br>Moyenne des autres partitions du même type ({len(same)}) : "
                        + decimal(f"{S.rate(b, m):.1f} %"))
        else:
            txt = "Aucune page lue."
        head.setText(txt)
        top = QHBoxLayout()
        ring = RateRing(S.rate(st["bad"], st["counted"]) if st["counted"] else 0.0, "sans rien à signaler")
        top.addWidget(ring)
        top.addWidget(head, 1)
        v.addLayout(top)
        charts = QHBoxLayout()
        hp = HBars("Mesures sans rien à signaler par partie")
        hp.set_rows([(p["name"], S.rate(p["bad"], p["counted"]),
                      f"{p['name']} : {p['counted'] - p['bad']} / {p['counted']} mesures sans rien à signaler, "
                      f"{p['notes']} notes") for p in st["parts"] if p["counted"]])
        from PySide6.QtWidgets import QScrollArea
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setWidget(hp)
        sa.setFrameShape(QScrollArea.NoFrame)
        charts.addWidget(sa, 3)
        vp = VBars("Mesures sans rien à signaler par page")
        vp.set_rows([(f"{pg + 1}", S.rate(b, n), f"Page {pg + 1} : {n - b} / {n} mesures sans rien à signaler")
                     for pg, (n, b) in st["pages"].items() if n])
        charts.addWidget(vp, 2)
        v.addLayout(charts, 1)
        tabs.addTab(w, "Cette partition")
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(QLabel("Par partie"))
        tp = _table(["Partie", "Mesures", "Fausses", "% sans rien à signaler", "Notes", "Accords", "Silences"])
        _fill(tp, [[(p["name"], "{}"), (p["counted"], "{}"), (p["bad"], "{}"), _pct(p["bad"], p["counted"]),
                    (p["notes"], "{}"), (p["chords"], "{}"), (p["rests"] + p["mrests"], "{}")]
                   for p in st["parts"]])
        v.addWidget(tp, 3)
        v.addWidget(QLabel("Par page"))
        tg = _table(["Page", "Mesures", "Fausses", "% sans rien à signaler"])
        _fill(tg, [[(f"Page {pg + 1}", "{}"), (n, "{}"), (b, "{}"), _pct(b, n)]
                   for pg, (n, b) in st["pages"].items()])
        v.addWidget(tg, 2)
        tabs.addTab(w, "Détail (tableaux)")

        # ---------------------------------------------------- historique
        w2 = QWidget()
        v2 = QVBoxLayout(w2)
        row = QHBoxLayout()
        row.addWidget(QLabel("Regrouper par"))
        self.group = QComboBox()
        for lab, keys in GROUPINGS:
            self.group.addItem(lab, keys)
        self.group.currentIndexChanged.connect(self._refresh_history)
        row.addWidget(self.group)
        row.addStretch(1)
        clear = QPushButton("Effacer l'historique")
        clear.clicked.connect(self._clear)
        row.addWidget(clear)
        v2.addLayout(row)
        crow = QHBoxLayout()
        self.trend = TrendLine("Évolution : mesures sans rien à signaler à chaque reconnaissance (tirets : moyenne des 5 dernières)")
        crow.addWidget(self.trend, 3)
        self.gbars = HBars("Par groupe")
        crow.addWidget(self.gbars, 2)
        v2.addLayout(crow, 2)
        self.tsum = _table(["Groupe", "Partitions", "Pages", "Mesures", "Fausses", "% sans rien à signaler", "s / page"])
        v2.addWidget(self.tsum, 2)
        self.total = QLabel()
        v2.addWidget(self.total)
        v2.addWidget(QLabel("Reconnaissances précédentes (une ligne par fichier, la dernière lecture)"))
        self.trec = _table(["Fichier", "Date", "Type", "Gravure", "Qualité", "Réseau", "Pages", "Mesures",
                            "Fausses", "% sans rien à signaler"])
        v2.addWidget(self.trec, 3)
        self.empty = QLabel("Aucune reconnaissance enregistrée : l'historique se remplit à chaque lecture.")
        v2.addWidget(self.empty)
        tabs.addTab(w2, "Historique")
        self._refresh_history()

        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _refresh_history(self):
        recs = S.load_history()
        keys = self.group.currentData() or ("kind", "style", "quality")
        rows = []
        for k, a in S.aggregate(recs, keys):
            name = " · ".join(_label(f, x) for f, x in zip(keys, k))
            sp = a["seconds"] / a["pages"] if a["pages"] else 0
            rows.append([(name, "{}"), (a["scores"], "{}"), (a["pages"], "{}"), (a["counted"], "{}"),
                         (a["bad"], "{}"), _pct(a["bad"], a["counted"]), (round(sp, 1), "{:.1f}")])
        if recs:
            m = sum(S.counted_of(r) for r in recs)
            b = sum(r["bad"] for r in recs)
            p = sum(r.get("pages", 0) for r in recs)
            self.total.setText(f"<b>Ensemble : {len(recs)} partition(s), {p} page(s), {m} mesure(s), "
                               f"{b} fausse(s) — {decimal(format(S.rate(b, m), '.1f'))} % de mesures sans rien à signaler</b>")
        else:
            self.total.setText("")
        _fill(self.tsum, rows)
        self.gbars.set_rows([(" · ".join(_label(f, x) for f, x in zip(keys, k)), S.rate(a["bad"], a["counted"]),
                              f"{a['scores']} partition(s), {a['counted']} mesures, {a['bad']} fausses")
                             for k, a in S.aggregate(recs, keys) if a["counted"]][:12])
        pts = sorted((r for r in recs if S.counted_of(r)), key=lambda r: r.get("date", ""))
        self.trend.set_points([(r.get("date", "")[:10], S.rate(r.get("bad", 0), S.counted_of(r)),
                                f"{r.get('date', '')} — {r.get('source', '')} : {S.rate(r.get('bad', 0), S.counted_of(r)):.1f} % "
                                f"({S.counted_of(r)} mesures)") for r in pts])
        _fill(self.trec, [[(r.get("source", ""), "{}"), (r.get("date", ""), "{}"),
                           (_label("kind", r.get("kind", "")), "{}"), (_label("style", r.get("style", "")), "{}"),
                           (_label("quality", r.get("quality", "")), "{}"), (_label("net", r.get("net", "")), "{}"),
                           (r.get("pages", 0), "{}"), (S.counted_of(r), "{}"),
                           (r.get("bad", 0), "{}"), _pct(r.get("bad", 0), S.counted_of(r))]
                          for r in reversed(recs)])
        self.empty.setVisible(not recs)

    def _clear(self):
        if ask(self, "Statistiques de reconnaissance",
                                "Effacer l'historique de toutes les reconnaissances ?", yes="Effacer l'historique", no="Annuler", danger=True) != QMessageBox.Yes:
            return
        S.clear_history()
        self._refresh_history()
