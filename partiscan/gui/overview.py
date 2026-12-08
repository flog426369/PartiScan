"""Recognition mode, overview: one row per instrument, one column per system (grouped by
page). A filled cell: the instrument has a staff on this system (number: several staves);
empty: absent. Orange border: to check (uncertain assignment, instrument absent from a
single system, unusual number of staves). A click opens the system in the Page view.
"""
from __future__ import annotations

from PySide6.QtCore import QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QScrollArea, QToolButton, QVBoxLayout, QWidget

ORANGE = "#e0901f"


def overview_data(win) -> dict:
    """{rows: [(name, colour)], systems: [(page, no. on the page)], cells: {(row, system): n},
    doubt: {(row, system)}, sys_doubt: {system}} — read full score."""
    from .system_instruments import family_color
    pr = win.project
    sc = pr.score
    ed = win.editor
    systems = [r for r in ed.system_ranges() if ed.system_staves(*r)]
    base_rows = [pi for pi, q in enumerate(sc.parts) if ed.divisi_root(q.name)[1] == 1]
    row_of = {pi: k for k, pi in enumerate(base_rows)}
    name_row = {sc.parts[pi].full_name(): k for k, pi in enumerate(base_rows)}

    def base_of(pi):
        root, n = ed.divisi_root(sc.parts[pi].name)
        if n == 1:
            return row_of.get(pi)
        return name_row.get(root)
    cells, sys_info = {}, []
    per_page = {}
    for k, r in enumerate(systems):
        vis = ed.system_staves(*r)
        pg = win._system_page(r)
        no = per_page.get(pg, 0)
        per_page[pg] = no + 1
        sys_info.append((pg, no))
        for pi in vis:
            row = base_of(pi)
            if row is not None:
                cells[(row, k)] = cells.get((row, k), 0) + 1
    pages = {p.index: p for p in pr.pages}
    sys_doubt = {k for k, (pg, no) in enumerate(sys_info)
                 if no in set(getattr(pages.get(pg), "uncertain_systems", []) or [])}
    doubt = set()
    n_sys = len(systems)
    for row in range(len(base_rows)):
        usual = [cells.get((row, k), 0) for k in range(n_sys) if cells.get((row, k), 0)]
        common = max(set(usual), key=usual.count) if usual else 0
        for k in range(n_sys):
            n = cells.get((row, k), 0)
            prev_ = cells.get((row, k - 1), 0) if k > 0 else 0
            next_ = cells.get((row, k + 1), 0) if k + 1 < n_sys else 0
            if not n and prev_ and next_:
                doubt.add((row, k))   # absent from a single system
            elif n and common and n != common:
                doubt.add((row, k))   # unusual number of staves
    rows = []
    for pi in base_rows:
        q = sc.parts[pi]
        try:
            col = family_color(getattr(q, "instrument", "") or q.name)
        except Exception:  # noqa: BLE001
            col = "#3b82f6"
        rows.append((q.full_name(), col))
    return {"rows": rows, "systems": sys_info, "cells": cells, "doubt": doubt, "sys_doubt": sys_doubt,
            "objs": [sc.parts[pi] for pi in base_rows], "ranges": systems,
            "n_staves": [len(ed.system_staves(*r)) for r in systems]}


class _Grid(QWidget):
    clicked = Signal(int, int)   # (row, system)
    context = Signal(int, int, object)   # (row or -1 for the header, system, global position)
    header_clicked = Signal(int)         # click on the page / the system number (header)

    CELL, GAP, PAGE_GAP, NAME_W, HEAD_H, ROW_H = 26, 3, 14, 170, 56, 30

    def __init__(self, parent=None):
        super().__init__(parent)
        self.data = {"rows": [], "systems": [], "cells": {}, "doubt": set(), "sys_doubt": set()}
        self.sel = None
        self.sel_col = None   # system shown in the instruments panel (highlighted column)
        self.phase = 0.0      # animation of the columns being analysed
        self.edits = {}   # system → {row: staves} (changes not yet applied)
        self.setMouseTracking(True)

    def count(self, row, k) -> int:
        e = self.edits.get(k)
        if e is not None and row in e:
            return e[row]
        return self.data["cells"].get((row, k), 0)

    def column_ok(self, k) -> bool:
        ns = self.data.get("n_staves") or []
        return k >= len(ns) or sum(self.count(r, k) for r in range(len(self.data["rows"]))) == ns[k]

    def set_data(self, d):
        self.data = d
        self._xs = []
        x = self.NAME_W
        prev = None
        for k, (pg, _no) in enumerate(d["systems"]):
            if prev is not None and pg != prev:
                x += self.PAGE_GAP
            self._xs.append(x)
            x += self.CELL + self.GAP
            prev = pg
        self._w = x + 20
        # "Assigned staves" row under the header (to compare with the detected staves)
        self.HEAD_H = type(self).HEAD_H + (self.ROW_H if d.get("n_staves") else 0)
        self.setFixedSize(QSize(self._w, self.HEAD_H + self.ROW_H * len(d["rows"]) + 20))
        self.update()

    def anomalies(self) -> list:
        d = self.data
        out = set(d["doubt"])
        for k in d["sys_doubt"]:
            out.update((row, k) for row in range(len(d["rows"])) if (row, k) in d["cells"])
        return sorted(out, key=lambda t: (t[1], t[0]))

    def cell_rect(self, row, k) -> QRect:
        return QRect(self._xs[k], self.HEAD_H + row * self.ROW_H + 2, self.CELL, self.ROW_H - 6)

    def _hit(self, pos, header: bool = False):
        if pos.y() < self.HEAD_H:
            if header:
                for k, x in enumerate(getattr(self, "_xs", [])):
                    if x <= pos.x() < x + self.CELL:
                        return -1, k
            return None
        row = (pos.y() - self.HEAD_H) // self.ROW_H
        if not (0 <= row < len(self.data["rows"])):
            return None
        for k, x in enumerate(getattr(self, "_xs", [])):
            if x <= pos.x() < x + self.CELL:
                return row, k
        return None

    def mouseMoveEvent(self, ev):  # noqa: N802
        hh = self._hit(ev.position().toPoint(), header=True)
        if hh is not None and hh[0] < 0:
            pg, no = self.data["systems"][hh[1]]
            self.setCursor(Qt.PointingHandCursor)
            self.setToolTip(f"Page {pg + 1}, système {no + 1} : clic pour l'afficher (onglet Page)")
            return
        h = self._hit(ev.position().toPoint())
        if h is None:
            self.setCursor(Qt.ArrowCursor)
            self.setToolTip("")
            return
        self.setCursor(Qt.PointingHandCursor)
        row, k = h
        d = self.data
        pg, no = d["systems"][k]
        n = self.count(row, k)
        tip = (d.get("tips") or {}).get(k)
        if tip:
            self.setToolTip(tip)
            return
        txt = f"{d['rows'][row][0]} — page {pg + 1}, système {no + 1} : " + (
            "absent" if not n else ("1 portée" if n == 1 else f"{n} portées"))
        if (row, k) in d["doubt"] or (k in d["sys_doubt"] and n):
            txt += "\nÀ vérifier"
        self.setToolTip(txt + getattr(self, "tip_suffix", "\nClic : présent / absent · clic droit : nombre de portées, "
                                                       "copier ce système"))

    def mousePressEvent(self, ev):  # noqa: N802
        h = self._hit(ev.position().toPoint(), header=True)
        if h is None:
            return
        if ev.button() == Qt.RightButton:
            self.context.emit(h[0], h[1], ev.globalPosition().toPoint())
            return
        if h[0] < 0:
            self.header_clicked.emit(h[1])
            return
        self.sel = h
        self.update()
        self.clicked.emit(*h)

    def paintEvent(self, _ev):  # noqa: N802
        from .. import theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        d = self.data
        fg = self.palette().windowText().color()
        dim = QColor(fg)
        dim.setAlpha(150)
        f = QFont(self.font())
        f.setPixelSize(12)
        # header: pages and system numbers
        prev = None
        for k, (pg, no) in enumerate(d["systems"]):
            x = self._xs[k]
            if pg != prev:
                f.setBold(True)
                p.setFont(f)
                p.setPen(fg)
                nx = next((self._xs[j] for j in range(k + 1, len(d["systems"])) if d["systems"][j][0] != pg),
                          x + 200)
                wd = max(20, nx - x - 4)
                lab = f"Page {pg + 1}" if p.fontMetrics().horizontalAdvance(f"Page {pg + 1}") <= wd else f"p.{pg + 1}"
                p.drawText(QRect(x, 4, wd, 22), Qt.AlignLeft | Qt.AlignVCenter,
                           p.fontMetrics().elidedText(lab, Qt.ElideRight, wd))
                prev = pg
            f.setBold(False)
            p.setFont(f)
            bad = k in self.edits and not self.column_ok(k)
            hc = (d.get("head_col") or {}).get(k)
            if hc:
                f.setBold(True)
                p.setFont(f)
            p.setPen(QColor("#e5484d") if bad else (QColor(ORANGE) if k in self.edits else
                                                     (QColor(hc) if hc else dim)))
            if k in (d.get("busy") or ()):
                # spinning wheel: analysis of the page in progress
                p.save()
                p.setPen(QPen(QColor(theme.accent()), 2.2, Qt.SolidLine, Qt.RoundCap))
                p.setBrush(Qt.NoBrush)
                p.drawArc(QRect(x + self.CELL // 2 - 6, 34, 12, 12), int(-self.phase * 57.3 * 16) % 5760, 270 * 16)
                p.restore()
            else:
                p.drawText(QRect(x - 2, 30, self.CELL + 4, 20), Qt.AlignCenter,
                           (d.get("head") or {}).get(k, str(no + 1)))
        if self.sel_col is not None and 0 <= self.sel_col < len(d["systems"]):
            x = self._xs[self.sel_col]
            hc = QColor(ORANGE)
            hc.setAlpha(40)
            p.setPen(Qt.NoPen)
            p.setBrush(hc)
            p.drawRoundedRect(QRect(x - 4, 28, self.CELL + 8, self.HEAD_H - 28 + self.ROW_H * len(d["rows"])), 6, 6)
        for row, (name, col) in enumerate(d["rows"]):
            y = self.HEAD_H + row * self.ROW_H
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(col))
            p.drawEllipse(QRect(6, y + self.ROW_H // 2 - 6, 10, 10))
            f.setBold(True)
            p.setFont(f)
            p.setPen(fg)
            p.drawText(QRect(22, y, self.NAME_W - 26, self.ROW_H - 2), Qt.AlignLeft | Qt.AlignVCenter,
                       p.fontMetrics().elidedText(name, Qt.ElideRight, self.NAME_W - 30))
            f.setBold(True)
            p.setFont(f)
            unknown = d.get("unknown") or ()
            busy = d.get("busy") or ()
            for k in range(len(d["systems"])):
                r = self.cell_rect(row, k)
                if k in busy:
                    # analysis in progress: wave going down the column
                    import math
                    a_ = 0.5 + 0.5 * math.sin(self.phase - row * 0.45)
                    ac = QColor(theme.accent())
                    ac.setAlpha(int(20 + 110 * a_))
                    p.setPen(Qt.NoPen)
                    p.setBrush(ac)
                    p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 4, 4)
                    continue
                if k in unknown:
                    # before reading: staff assignment not known yet
                    p.setPen(QPen(QColor(128, 128, 128, 90), 1, Qt.DotLine))
                    p.setBrush(QColor(128, 128, 128, 25))
                    p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 4, 4)
                    if self.sel_col == k:
                        p.setPen(QPen(fg, 1))
                    continue
                n = self.count(row, k)
                doubt = (row, k) in d["doubt"] or (k in d["sys_doubt"] and n)
                changed = k in self.edits and row in self.edits[k] and \
                    self.edits[k][row] != d["cells"].get((row, k), 0)
                if n:
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(col))
                    p.drawRoundedRect(r, 4, 4)
                    if n > 1:
                        p.setPen(QColor("#ffffff"))
                        p.drawText(r, Qt.AlignCenter, str(n))
                else:
                    pen = QPen(QColor(128, 128, 128, 110), 1, Qt.DashLine)
                    p.setPen(pen)
                    p.setBrush(Qt.NoBrush)
                    p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 4, 4)
                if doubt:
                    p.setPen(QPen(QColor(ORANGE), 3))
                    p.setBrush(Qt.NoBrush)
                    p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 4, 4)
                if changed:
                    p.setPen(QPen(fg, 2, Qt.DotLine))
                    p.setBrush(Qt.NoBrush)
                    p.drawRoundedRect(r.adjusted(-2, -2, 2, 2), 5, 5)
                if self.sel == (row, k):
                    p.setPen(QPen(fg, 2))
                    p.setBrush(Qt.NoBrush)
                    p.drawRoundedRect(r.adjusted(-3, -3, 3, 3), 6, 6)
        ns = d.get("n_staves") or []
        if ns:
            # detected staves (header) and assigned staves (total, at the bottom): to adjust
            f.setBold(True)
            p.setFont(f)
            p.setPen(dim)
            if d.get("head"):
                p.drawText(QRect(22, 30, self.NAME_W - 26, 20), Qt.AlignLeft | Qt.AlignVCenter,
                           "Portées détectées")
            y = type(self).HEAD_H - 2
            p.setPen(QPen(QColor(128, 128, 128, 120), 1))
            p.drawLine(6, self.HEAD_H - 2, self._w - 10, self.HEAD_H - 2)
            p.setPen(fg)
            p.drawText(QRect(22, y, self.NAME_W - 26, self.ROW_H - 2), Qt.AlignLeft | Qt.AlignVCenter,
                       "Portées attribuées")
            unknown = d.get("unknown") or ()
            for k in range(len(d["systems"])):
                if k >= len(ns) or not ns[k] or k in unknown:
                    continue
                tot = sum(self.count(row, k) for row in range(len(d["rows"])))
                ok = tot == ns[k]
                r = QRect(self._xs[k] - 2, y + 2, self.CELL + 4, self.ROW_H - 8)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#2e9d55") if ok else QColor("#e5484d"))
                p.drawRoundedRect(r, 4, 4)
                p.setPen(QColor("#ffffff"))
                p.drawText(r, Qt.AlignCenter, str(tot))
        p.end()


class OverviewPanel(QWidget):
    """Instruments overview (read full score). open_system(k): Page view on system k."""

    def __init__(self, win, open_system, parent=None):
        super().__init__(parent)
        self.win = win
        self.open_system = open_system
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        top = QHBoxLayout()
        top.setContentsMargins(16, 10, 16, 6)
        self.title = QLabel("")
        self.title.setStyleSheet("font-size:14px;font-weight:600;")
        top.addWidget(self.title, 1)
        self.prev_b = QToolButton()
        self.prev_b.setText("‹")
        self.prev_b.setToolTip("Anomalie précédente")
        self.prev_b.clicked.connect(lambda: self.step(-1))
        self.count = QToolButton()
        self.count.setToolTip("Ouvrir l'anomalie sélectionnée")
        self.count.clicked.connect(self._open_sel)
        self.next_b = QToolButton()
        self.next_b.setText("›")
        self.next_b.setToolTip("Anomalie suivante")
        self.next_b.clicked.connect(lambda: self.step(1))
        for b in (self.prev_b, self.count, self.next_b):
            b.setStyleSheet(f"QToolButton{{color:{ORANGE};font-weight:600;border:1px solid {ORANGE};"
                            "border-radius:5px;padding:3px 8px;}")
            top.addWidget(b)
        # pending changes: apply / cancel
        self.pend = QLabel("")
        self.pend.setStyleSheet(f"color:{ORANGE};font-weight:600;padding-left:12px;")
        self.apply_b = QToolButton()
        self.apply_b.setText("Appliquer")
        self.apply_b.setStyleSheet("QToolButton{background:#d9730d;color:#ffffff;border:0;border-radius:5px;"
                                   "padding:4px 14px;font-weight:600;}QToolButton:disabled{background:#c9b8a6;}")
        self.apply_b.clicked.connect(self.apply_edits)
        self.apply_b.setMinimumWidth(120)
        self.cancel_b = QToolButton()
        self.cancel_b.setText("Annuler les modifications")
        self.cancel_b.clicked.connect(self.cancel_edits)
        top.insertWidget(1, self.pend)
        top.insertWidget(2, self.apply_b)
        top.insertWidget(3, self.cancel_b)
        top.insertStretch(4, 1)
        lay.addLayout(top)
        self.grid = _Grid()
        self.grid.clicked.connect(self._toggle)
        self.grid.context.connect(self._context)
        self.area = QScrollArea()
        self.area.setWidget(self.grid)
        self.area.setWidgetResizable(False)
        lay.addWidget(self.area, 1)
        leg = QLabel(f"<span style='color:#3b82f6'>■</span> portée sur ce système &nbsp; "
                     f"<span style='color:gray'>▢</span> absent &nbsp; ■2 deux portées &nbsp; "
                     f"<span style='color:{ORANGE}'>▣</span> à vérifier &nbsp;·&nbsp; clic : présent / absent "
                     "&nbsp;·&nbsp; clic droit : portées, copier le système, ouvrir &nbsp;·&nbsp; numéro rouge : "
                     "le compte ne tombe pas juste")
        self.leg = leg
        leg.setContentsMargins(16, 4, 16, 4)
        leg.setStyleSheet("font-size:12px;color:gray;")
        lay.addWidget(leg)
        self.bottom = QHBoxLayout()
        self.bottom.setContentsMargins(8, 2, 8, 2)
        lay.addLayout(self.bottom)
        self.k = -1
        self._an = []
        self._edits_changed()

    # ------------------------------------------------ corrections from the overview
    def _toggle(self, row, k):
        g = self.grid
        n = g.count(row, k)
        orig = g.data["cells"].get((row, k), 0)
        g.edits.setdefault(k, {})[row] = 0 if n else (orig or 1)
        self._edits_changed()

    def _set(self, row, k, n):
        self.grid.edits.setdefault(k, {})[row] = n
        self._edits_changed()

    def _copy(self, k, scope):
        """Composition of system k copied to the similar systems (same number of staves)."""
        g = self.grid
        d = g.data
        ns = d.get("n_staves") or []
        col = {r: g.count(r, k) for r in range(len(d["rows"]))}
        pg = d["systems"][k][0]
        n = 0
        for j in range(len(d["systems"])):
            if j == k or j >= len(ns) or ns[j] != ns[k]:
                continue
            if scope == "page" and d["systems"][j][0] != pg:
                continue
            if scope == "after" and j < k:
                continue
            g.edits[j] = dict(col)
            n += 1
        self._edits_changed()
        self.win.statusBar().showMessage(f"Système copié sur {n} système(s) semblable(s) — à appliquer.", 5000)

    def _context(self, row, k, gpos):
        from PySide6.QtWidgets import QMenu
        g = self.grid
        d = g.data
        m = QMenu(self)
        pg, no = d["systems"][k]
        if row >= 0:
            m.addSection(f"{d['rows'][row][0]} — page {pg + 1}, système {no + 1}")
            cur = g.count(row, k)
            for n, lab in ((0, "Absent"), (1, "1 portée"), (2, "2 portées"), (3, "3 portées"), (4, "4 portées")):
                a = m.addAction(lab, lambda n=n: self._set(row, k, n))
                a.setCheckable(True)
                a.setChecked(n == cur)
            m.addSeparator()
        else:
            m.addSection(f"Page {pg + 1}, système {no + 1}")
        ns = d.get("n_staves") or []
        same = [j for j in range(len(ns)) if j != k and ns[j] == ns[k]]
        same_page = [j for j in same if d["systems"][j][0] == pg]
        after = [j for j in same if j > k]
        for scope, lab, lst in (("page", "Copier ce système sur les systèmes semblables de la page", same_page),
                                ("after", "Copier ce système sur les systèmes semblables suivants", after),
                                ("all", "Copier ce système sur toute la partition (systèmes semblables)", same)):
            a = m.addAction(f"{lab} ({len(lst)})", lambda s_=scope: self._copy(k, s_))
            a.setEnabled(bool(lst))
        m.addSeparator()
        m.addAction("Ouvrir ce système (vue Page)", lambda: self.open_system(k))
        if k in g.edits:
            m.addAction("Annuler les modifications de ce système", lambda: (g.edits.pop(k, None),
                                                                             self._edits_changed()))
        m.exec(gpos)

    def _edits_changed(self):
        g = self.grid
        # columns back to the read state: no longer pending
        for k in list(g.edits):
            if all(g.count(r, k) == g.data["cells"].get((r, k), 0) for r in range(len(g.data["rows"]))):
                g.edits.pop(k)
        n = len(g.edits)
        bad = [k for k in g.edits if not g.column_ok(k)]
        self.pend.setText("" if not n else (f"{n} système(s) modifié(s)" +
                                            (f" · {len(bad)} dont le compte ne tombe pas juste" if bad else "")))
        for w_ in (self.pend, self.apply_b, self.cancel_b):
            w_.setVisible(bool(n))
        self.apply_b.setEnabled(bool(n) and not bad)
        self.apply_b.setText(f"Appliquer ({n})" if n else "Appliquer")
        self.apply_b.setToolTip("" if not bad else "Chaque système doit avoir autant de portées attribuées que de "
                                "portées lues (numéro rouge : à corriger)")
        g.update()

    def cancel_edits(self):
        self.grid.edits = {}
        self._edits_changed()

    def apply_edits(self):
        g = self.grid
        d = g.data
        win = self.win
        todo = sorted(k for k in g.edits if g.column_ok(k))
        if not todo:
            return
        errs = []
        for k in todo:
            rows, prev = [], None
            for r, obj in enumerate(d["objs"]):
                rows.append((obj, obj.full_name(), g.count(r, k), prev))
                prev = obj
            try:
                err = win._apply_system(d["ranges"][k], rows, False)
            except Exception as ex:  # noqa: BLE001
                err = str(ex)
            if err:
                errs.append(f"système {k + 1} : {err}")
        g.edits = {}
        win.project.modified = True
        win._update_title()
        win._update_undo_state()
        win.refresh()
        self.refresh()
        dlg = getattr(getattr(win, "structure_pane", None), "dialog", None)
        if dlg is not None and hasattr(dlg, "_load"):
            try:
                dlg.dirty = False
                dlg._load()
            except Exception:  # noqa: BLE001
                pass
        win.statusBar().showMessage(f"{len(todo) - len(errs)} système(s) modifié(s)."
                                    + (" Erreurs : " + " ; ".join(errs[:3]) if errs else ""), 6000)

    def refresh(self):
        try:
            d = overview_data(self.win)
        except Exception:  # noqa: BLE001
            d = {"rows": [], "systems": [], "cells": {}, "doubt": set(), "sys_doubt": set()}
        self.grid.edits = {}
        self.grid.set_data(d)
        pages = len({pg for pg, _ in d["systems"]})
        self.title.setText(f"{len(d['rows'])} instrument(s) · {len(d['systems'])} système(s) · {pages} page(s)")
        self._an = self.grid.anomalies()
        n = len(self._an)
        self.count.setText("Aucune anomalie" if not n else (f"{n} anomalie" + ("s" if n > 1 else "")))
        for b in (self.prev_b, self.next_b):
            b.setEnabled(n > 0)
        self.k = -1
        self._edits_changed()

    def step(self, d: int):
        if not self._an:
            return
        self.k = (self.k + d) % len(self._an) if self.k >= 0 else (0 if d > 0 else len(self._an) - 1)
        row, k = self._an[self.k]
        self.grid.sel = (row, k)
        self.grid.update()
        r = self.grid.cell_rect(row, k)
        self.area.ensureVisible(r.center().x(), r.center().y(), 80, 60)
        self.count.setText(f"Anomalie {self.k + 1} / {len(self._an)} · ouvrir")

    def _open_sel(self):
        if self.grid.sel is not None:
            self.open_system(self.grid.sel[1])
        elif self._an:
            self.step(1)


class PreReadOverview(QWidget):
    """Full score before reading: matrix of the instruments (rows) and of the systems of each
    page (columns). Each page is analysed (staves, names read, clefs) and its staves assigned
    as in the reading; the template page follows the instruments panel.
    open_page(rank, system): Page tab."""

    def __init__(self, win, dlg, open_page, parent=None):
        super().__init__(parent)
        from PySide6.QtCore import QTimer
        self.win = win
        self.dlg = dlg
        self.open_page = open_page
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        top = QHBoxLayout()
        top.setContentsMargins(16, 10, 16, 6)
        self.title = QLabel("")
        self.title.setStyleSheet("font-size:14px;font-weight:600;")
        top.addWidget(self.title, 1)
        self.pend = QLabel("")
        self.pend.setStyleSheet(f"color:{ORANGE};font-weight:600;padding-right:8px;")
        top.addWidget(self.pend)
        self.apply_b = QToolButton()
        self.apply_b.setText("Appliquer")
        self.apply_b.setStyleSheet("QToolButton{background:#d9730d;color:#ffffff;border:0;border-radius:5px;"
                                   "padding:5px 16px;font-weight:600;}QToolButton:disabled{background:#c9b8a6;}")
        self.apply_b.clicked.connect(self.apply_edits)
        self.cancel_b = QToolButton()
        self.cancel_b.setText("Annuler les modifications")
        self.cancel_b.clicked.connect(self.cancel_edits)
        top.addWidget(self.apply_b)
        top.addWidget(self.cancel_b)
        lay.addLayout(top)
        self.edits = {}   # (page rank, system) → [staves of each instrument of the panel]
        self.grid = _Grid()
        self.grid.tip_suffix = "\nClic : présent / absent · clic sur l'en-tête : afficher le système"
        self.grid.clicked.connect(self._click)
        self.grid.header_clicked.connect(self._open)
        self.grid.context.connect(self._context)
        self.area = QScrollArea()
        self.area.setWidget(self.grid)
        self.area.setWidgetResizable(False)
        lay.addWidget(self.area, 1)
        leg = QLabel(f"<span style='color:#3b82f6'>■</span> portée attribuée (proposition, d'après les noms lus et "
                     f"les clés) &nbsp; <span style='color:gray'>▢</span> absent &nbsp; "
                     f"<span style='color:{ORANGE}'>▣</span> incertain &nbsp;·&nbsp; en-tête : portées détectées "
                     "(<span style='color:#e5484d'><b>rouge</b></span> : plus que d'instruments), « … » analyse "
                     "en cours, « — » aucune portée &nbsp;·&nbsp; clic : présent / absent, clic droit : portées, puis « "
                     "Appliquer » (la lecture reprend ces attributions) &nbsp;·&nbsp; clic sur l'en-tête : afficher "
                     "le système")
        leg.setContentsMargins(16, 4, 16, 6)
        leg.setStyleSheet("font-size:12px;color:gray;")
        leg.setWordWrap(True)
        lay.addWidget(leg)
        self._cols = []   # (page rank, system) of each column
        self._model_k = None
        self._acache = {}
        self._anim = QTimer(self)
        self._anim.setInterval(70)
        self._anim.timeout.connect(self._tick)
        self._t = QTimer(self)
        self._t.setSingleShot(True)
        self._t.setInterval(250)
        self._t.timeout.connect(self.refresh)

    def _open(self, k):
        if 0 <= k < len(self._cols):
            self.open_page(*self._cols[k])

    def _click(self, row, k):
        """Column of the template page: present / absent (panel setting); other column: the system
        in the Page tab."""
        if k == self._model_k and 0 <= row < len(self.dlg.rows):
            c = self.dlg.rows[row][1]
            c.set_count(0 if c.count() else 1)
            self.dlg._changed()
            return
        if not (0 <= k < len(self._cols)) or k in (self.grid.data.get("unknown") or ()):
            return
        key = self._cols[k]
        nrows = len(self.dlg.rows)
        cur = self.edits.get(key) or [self.grid.data["cells"].get((r, k), 0) for r in range(nrows)]
        cur = list(cur)
        if 0 <= row < nrows:
            cur[row] = 0 if cur[row] else 1
        orig = [self.grid.data["cells"].get((r, k), 0) for r in range(nrows)]
        if cur == orig:
            self.edits.pop(key, None)
        else:
            self.edits[key] = cur
        self.refresh()

    def set_cell(self, row, k, n):
        """Number of staves of instrument row on system k (pending change)."""
        if k == self._model_k:
            c = self.dlg.rows[row][1]
            c.set_count(n)
            self.dlg._changed()
            return
        if not (0 <= k < len(self._cols)):
            return
        key = self._cols[k]
        nrows = len(self.dlg.rows)
        orig = [self.grid.data["cells"].get((r, k), 0) for r in range(nrows)]
        cur = list(self.edits.get(key) or orig)
        cur[row] = n
        if cur == orig:
            self.edits.pop(key, None)
        else:
            self.edits[key] = cur
        self.refresh()

    def _context(self, row, k, gpos):
        from PySide6.QtWidgets import QMenu
        if not (0 <= k < len(self._cols)):
            return
        rk, j = self._cols[k]
        m = QMenu(self)
        if row >= 0 and k not in (self.grid.data.get("unknown") or ()):
            m.addSection(f"{self.grid.data['rows'][row][0]} — page {rk + 1}, système {j + 1}")
            cur = self.grid.count(row, k)
            for n, lab in ((0, "Absent"), (1, "1 portée"), (2, "2 portées"), (3, "3 portées"), (4, "4 portées")):
                a = m.addAction(lab, lambda n=n: self.set_cell(row, k, n))
                a.setCheckable(True)
                a.setChecked(n == cur)
            m.addSeparator()
        m.addAction("Afficher ce système (onglet Page)", lambda: self._open(k))
        key = self._cols[k]
        if key in self.edits:
            m.addAction("Annuler les modifications de ce système", lambda: (self.edits.pop(key, None),
                                                                             self.refresh()))
        pg = self.win.project.pages[rk] if 0 <= rk < len(self.win.project.pages) else None
        if pg is not None and any(e and e[0] == j for e in (getattr(pg, "forced_systems", None) or [])):
            m.addAction("Revenir à l'attribution proposée", lambda: self._unforce(pg, j))
        m.exec(gpos)

    def _unforce(self, pg, j):
        pg.forced_systems = [e for e in (getattr(pg, "forced_systems", None) or []) if e and e[0] != j]
        self.win.project.modified = True
        self.refresh()

    def cancel_edits(self):
        self.edits = {}
        self.refresh()

    def apply_edits(self):
        """Changed assignments: kept on the pages, taken as is by the reading (no more uncertainty
        on these systems)."""
        from .pre_assign import specs_of
        pr = self.win.project
        pages = list(pr.pages)
        specs, card_of = specs_of(self.dlg)
        names_of = {}
        for jj, r in enumerate(card_of):
            names_of.setdefault(r, []).append(specs[jj].full_name())
        done = 0
        for (rk, j), counts in list(self.edits.items()):
            k = next((kk for kk, c in enumerate(self._cols) if c == (rk, j)), None)
            if k is None or not self.grid.column_ok(k):
                continue
            staff = []
            for r, n in enumerate(counts):
                sps = names_of.get(r) or []
                for t in range(n):
                    if not sps:
                        break
                    staff.append(sps[t] if t < len(sps) else "+" + sps[0])
            pg = pages[rk]
            fs = [e for e in (getattr(pg, "forced_systems", None) or []) if e and e[0] != j]
            fs.append([j, staff])
            pg.forced_systems = fs
            self.edits.pop((rk, j), None)
            done += 1
        if done:
            pr.modified = True
            try:
                self.win._update_title()
            except Exception:  # noqa: BLE001
                pass
            self.win.statusBar().showMessage(f"{done} système(s) : attribution enregistrée, reprise par la lecture.",
                                             5000)
        self.refresh()

    def _tick(self):
        self.grid.phase += 0.35
        self.grid.update()

    def hideEvent(self, ev):  # noqa: N802
        self._anim.stop()
        super().hideEvent(ev)

    def _later(self):
        try:
            self._t.start()
        except RuntimeError:   # window destroyed in the meantime
            pass

    def detect_all(self):
        from .pre_assign import page_info
        pr = self.win.project
        for pg in pr.pages:
            if not pr.is_part_page(pg):
                page_info(self.win, pg, on_ready=self._later)
        self.refresh()

    def refresh(self):
        from PySide6.QtCore import QTimer
        from .pre_assign import assign_system, page_info, pending, specs_of
        pr = self.win.project
        dlg = self.dlg
        cards = [c for _o, c in dlg.rows]
        rows = [(c.name, c.color) for c in cards]
        specs, card_of = specs_of(dlg)
        sig = tuple(sp.full_name() + "/" + (sp.instrument or "") for sp in specs)
        exp = len(getattr(dlg, "_boxes", []) or []) or int(getattr(dlg, "n_staves", 0) or 0)
        n_specs = len(specs)
        systems, cols, cells, doubt, unknown, head, head_col, tips = [], [], {}, set(), set(), {}, {}, {}
        busy = set()
        forced_k = set()
        n_staves = []
        self._model_k = None
        n_det = n_pages = over = empty = 0
        prev_vis = None
        for rk, pg in enumerate(pr.pages):
            if pr.is_part_page(pg):
                continue
            n_pages += 1
            # (starts the analysis if needed: a page prepared in the meantime has a new image, its previous
            # analysis is no longer valid — without this it stayed "in progress" forever)
            info = page_info(self.win, pg, on_ready=self._later if self.isVisible() else None)
            if info is None and rk == getattr(dlg, "_page", -1) and exp:
                # template page: already analysed (instruments window) — column right away
                k = len(systems)
                systems.append((rk, 0))
                cols.append((rk, 0))
                head[k] = str(exp)
                self._model_k = k
                for r, c in enumerate(cards):
                    if c.count():
                        cells[(r, k)] = c.count()
                prev_vis = [jj for jj in range(n_specs) if cards[card_of[jj]].count()]
                continue
            if info is None:
                k = len(systems)
                systems.append((rk, 0))
                cols.append((rk, 0))
                unknown.add(k)
                head[k], head_col[k] = "…", "#808080"
                busy.add(k)
                tips[k] = f"Page {rk + 1} : analyse en cours (portées, noms des instruments)"
                continue
            n_det += 1
            if not info["systems"]:
                empty += 1
                k = len(systems)
                systems.append((rk, 0))
                cols.append((rk, 0))
                unknown.add(k)
                head[k], head_col[k] = "—", ORANGE
                tips[k] = f"Page {rk + 1} : aucune portée détectée (page de garde, page vide ou illisible ?)"
                continue
            model_sys = None
            if rk == getattr(dlg, "_page", -1):
                model_sys = next((j for j, sy in enumerate(info["systems"]) if len(sy) == exp), None)
            for j, sy in enumerate(info["systems"]):
                k = len(systems)
                systems.append((rk, j))
                cols.append((rk, j))
                n = len(sy)
                head[k] = str(n)
                if exp and n > exp:
                    head_col[k] = "#e5484d"
                    over += 1
                if j == model_sys:
                    self._model_k = k
                    # template page: the panel settings
                    for r, c in enumerate(cards):
                        if c.count():
                            cells[(r, k)] = c.count()
                    prev_vis = [jj for jj in range(n_specs) if cards[card_of[jj]].count()]
                    continue
                forced = next((e[1] for e in (getattr(pg, "forced_systems", None) or [])
                               if e and e[0] == j and len(e[1]) == n), None)
                if forced is not None:
                    # assignment set by hand: certain
                    idx_of = {}
                    for jj, sp in enumerate(specs):
                        idx_of.setdefault(sp.full_name(), jj)
                    counts, uns, vis = {}, [], []
                    for nm in forced:
                        jj = idx_of.get(nm[1:] if nm.startswith("+") else nm)
                        if jj is not None:
                            counts[jj] = counts.get(jj, 0) + 1
                    vis = sorted(counts)
                    forced_k.add(k)
                else:
                    ak = (id(info), j, sig, tuple(prev_vis or ()))
                    got = self._acache.get(ak)
                    if got is None:
                        got = self._acache[ak] = assign_system(info, j, specs, prev_vis)
                    counts, uns, vis, _per = got
                for jj, cnt in counts.items():
                    r = card_of[jj]
                    cells[(r, k)] = cells.get((r, k), 0) + cnt
                for jj in uns:
                    doubt.add((card_of[jj], k))
                if vis:
                    prev_vis = vis
        self._cols = cols
        n_staves = [int(head[k]) if head[k].isdigit() else 0 for k in range(len(systems))]
        for k in forced_k:
            head_col.setdefault(k, "#2e9d55")
            tips.setdefault(k, f"Page {cols[k][0] + 1}, système {cols[k][1] + 1} : attribution réglée à la main "
                               "(reprise par la lecture)")
        d = {"rows": rows, "systems": systems, "cells": cells, "doubt": doubt, "sys_doubt": set(),
             "unknown": unknown, "head": head, "head_col": head_col, "tips": tips, "busy": busy,
             "n_staves": n_staves}
        g = self.grid
        g.edits = {}
        for k, key in enumerate(cols):
            e = self.edits.get(key)
            if e is not None and len(e) == len(rows):
                g.edits[k] = {r: n for r, n in enumerate(e)}
        g.set_data(d)
        ne = len(self.edits)
        bad = [k for k in g.edits if not g.column_ok(k)]
        self.pend.setText("" if not ne else f"{ne} système(s) modifié(s)" +
                          (f" · {len(bad)} dont le compte ne tombe pas juste" if bad else ""))
        for w_ in (self.pend, self.apply_b, self.cancel_b):
            w_.setVisible(bool(ne))
        self.apply_b.setEnabled(bool(ne) and not bad)
        self.apply_b.setText(f"Appliquer ({ne})" if ne else "Appliquer")
        self.apply_b.setToolTip("Chaque système doit avoir autant d'instruments (portées) que de portées "
                                "détectées (numéro rouge : à corriger)" if bad else
                                "Garder ces attributions : la lecture les reprend telles quelles")
        cur = self.win.current_page
        rk_cur = list(pr.pages).index(cur) if cur in pr.pages else -1
        g.sel_col = next((k for k, c in enumerate(cols) if c[0] == rk_cur), None)
        g.update()
        n_sys = sum(1 for k in range(len(systems)) if head[k].isdigit())
        txt = f"{len(rows)} instrument(s) · {n_det} / {n_pages} page(s) analysée(s) · {n_sys} système(s)"
        if over:
            txt += f" · {over} système(s) avec trop de portées"
        if empty:
            txt += f" · {empty} page(s) sans portée"
        if doubt:
            txt += f" · {len(doubt)} attribution(s) incertaine(s)"
        self.title.setText(txt)
        if pending(self.win):
            QTimer.singleShot(700, self._later)   # analyses in progress: follow the progress
        if busy and self.isVisible():
            self._anim.start()
        else:
            self._anim.stop()
