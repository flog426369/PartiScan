"""Recognition mode, overview: one row per instrument, one column per system (grouped by
page). A filled cell: the instrument has a staff on this system (number: several staves);
empty: absent. Orange border: to check (uncertain assignment, instrument absent from a
single system, unusual number of staves). A click opens the system in the Page view.
"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QScrollArea, QToolButton, QVBoxLayout, QWidget

from ..i18n import tr

ORANGE = "#e0901f"


def _ic(name: str, color: str | None = None):
    from .system_instruments import _ic as icon
    return icon(name, color)


def row_tones(ed, part, ranges) -> tuple[str, dict]:
    """("in E / F", {system: (key shown in its cell, is it a change?)}) of an instrument: its key on its first
    system, then at each change. Instruments that never change key: nothing in the cells."""
    from .. import tones as T
    from ..i18n_instruments import ui_key
    names = [ui_key(x) for x in T.keys_shown(part)]
    if not names:
        return "", {}
    text = tr("en #").replace("#", " / ".join(dict.fromkeys(names)))
    if not T.has_changes(part):
        return text, {}
    out, last = {}, None
    for k, (a, b) in enumerate(ranges):
        if all(m.bbox is None for m in part.measures[a:b + 1]):
            continue
        seq = [T.tone_label(T.tone_at(part, a))]
        seq += [T.tone_label(T.tone_at(part, i)) for i in range(a + 1, min(b + 1, len(part.measures)))
                if part.measures[i].tone]
        seq = [x for i, x in enumerate(seq) if not i or x != seq[i - 1]]
        if last is None or seq != [last]:
            out[k] = ("▸".join(ui_key(x) for x in (seq if last is None or seq[0] != last else seq[1:])), last is not None)
        last = seq[-1]
    return text, out


def role_label(role: str, name: str) -> str:
    """Name shown for an instrument that has a role label (opera character, soloist): "Role (Tenor)", as on the
    cards of the Page view."""
    role = (role or "").strip()
    return f"{role} ({tr(name)})" if role and role != name else name


def mark_cell_checked(win, data: dict, row: int, k: int) -> bool:
    """Orange cell clicked in the overview (read full score): considered checked, kept on its page; the
    system leaves the uncertain ones of the page once all its present cells are checked."""
    try:
        pg, no = data["systems"][k]
        name = data["rows"][row][0]
    except (IndexError, KeyError):
        return False
    page = next((p for p in win.project.pages if p.index == pg), None)
    if page is None:
        return False
    cc = list(getattr(page, "checked_cells", None) or [])
    if [no, name] not in cc:
        cc.append([no, name])
    page.checked_cells = cc
    done = {tuple(e) for e in cc if len(e) == 2}
    present = [r for r in range(len(data["rows"])) if data["cells"].get((r, k), 0)]
    if no in (getattr(page, "uncertain_systems", None) or []) and \
            all((no, data["rows"][r][0]) in done for r in present):
        page.uncertain_systems = [s for s in page.uncertain_systems if s != no]
    data.setdefault("checked", set()).add((row, k))
    win.project.modified = True
    if hasattr(win, "page_states_later"):
        win.page_states_later()
    return True


def overview_data(win) -> dict:
    """{rows: [(name, colour)], systems: [(page, no. on the page)], cells: {(row, system): n},
    doubt: {(row, system)}, sys_doubt: {system}} — read full score."""
    from ..shared_staves import spans_on
    from .reading_guard import free_systems
    from .system_instruments import family_color
    pr = win.project
    sc = pr.score
    ed = win.editor
    systems = free_systems(win)   # (the same as those of the instruments panel)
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
    # cells checked by hand (click on an orange cell, page left in the overview): no longer to check
    checked = set()
    names = [sc.parts[pi].full_name() for pi in base_rows]
    for k, (pg, no) in enumerate(sys_info):
        cc = [tuple(e) for e in (getattr(pages.get(pg), "checked_cells", None) or []) if len(e) == 2]
        if not cc:
            continue
        whole = (-1, "*") in cc
        for row, nm in enumerate(names):
            if whole or (no, nm) in cc:
                checked.add((row, k))
    groups, shared = {}, set()   # instruments on the staff of another one
    for k, r in enumerate(systems):
        for s in spans_on(sc, *r):
            guests = [row_of[g] for g in s.guests if g in row_of]
            if s.host in row_of and guests:
                groups.setdefault(k, []).append((row_of[s.host], guests, s.share.split))
                shared.update((g, k) for g in guests)
    doubt = set()
    n_sys = len(systems)
    for row in range(len(base_rows)):
        usual = [cells.get((row, k), 0) for k in range(n_sys) if cells.get((row, k), 0)]
        common = max(set(usual), key=usual.count) if usual else 0
        for k in range(n_sys):
            n = cells.get((row, k), 0)
            prev_ = cells.get((row, k - 1), 0) or (row, k - 1) in shared if k > 0 else 0
            next_ = cells.get((row, k + 1), 0) or (row, k + 1) in shared if k + 1 < n_sys else 0
            if (row, k) in shared:
                continue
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
    ton, tones = {}, {}
    for row, pi in enumerate(base_rows):
        ton[row], on = row_tones(ed, sc.parts[pi], systems)
        tones.update({(row, k): v for k, v in on.items()})
    objs = [sc.parts[pi] for pi in base_rows]
    return {"rows": rows, "roles": [(q.display_label or "").strip() for q in objs],
            "labels": [role_label(q.display_label, q.full_name()) for q in objs], "ton": ton, "tones": tones, "systems": sys_info, "cells": cells, "doubt": doubt, "sys_doubt": sys_doubt,
            "checked": checked, "groups": groups,
            "objs": objs, "ranges": systems,
            "n_staves": [len(ed.system_staves(*r)) for r in systems]}


class _Grid(QWidget):
    clicked = Signal(int, int)   # (row, system)
    context = Signal(int, int, object)   # (row or -1 for the header, system, global position)
    header_clicked = Signal(int)         # click on the page / the system number (header)
    mark_key = Signal(int, int)          # V on a cell (hovered, otherwise selected): mark it checked
    row_edit = Signal(int)               # pencil of an instrument, or double-click on its name
    row_menu = Signal(int, object)       # … button or right-click on its name (row, global position)
    row_moved = Signal(int, int)         # instrument dragged: (row, rank of the row above which it goes)
    add_row = Signal()                   # button under the list

    CELL, GAP, PAGE_GAP, NAME_W, HEAD_H, ROW_H = 30, 3, 14, 270, 56, 30
    TOOL_W = 26   # pencil, …

    def __init__(self, parent=None):
        super().__init__(parent)
        self.data = {"rows": [], "systems": [], "cells": {}, "doubt": set(), "sys_doubt": set()}
        self.sel = None
        self.sel_col = None   # system shown in the instruments panel (highlighted column)
        self.phase = 0.0      # animation of the columns being analysed
        self.edits = {}   # system → {row: staves} (changes not yet applied)
        self.hover = None   # cell under the mouse (key V)
        self.multi = (-1, ())   # (system, rows) selected with Ctrl+click or by dragging, to be grouped
        self._press = None      # cell pressed; the click is that of the release
        self._row_hover = -1    # instrument under the mouse (its buttons are lit)
        self._row_drag = None   # instrument dragged: [row, y of the press, rank where it would go or None]
        self.add_b = QToolButton(self)
        self.add_b.setText("Ajouter un instrument")
        self.add_b.setIcon(_ic("plus", self.palette().windowText().color().name()))
        self.add_b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.add_b.setCursor(Qt.PointingHandCursor)
        self.add_b.setStyleSheet("QToolButton{border:1px dashed #808080;border-radius:6px;padding:4px 12px;"
                                 "font-weight:600;}QToolButton:hover{border-style:solid;}")
        self.add_b.clicked.connect(self.add_row)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.ClickFocus)

    def group_at(self, row, k):
        """(host row, guest rows, upper / lower voices) of the group of this cell, or None."""
        return next((g for g in (self.data.get("groups") or {}).get(k, ()) if row == g[0] or row in g[1]), None)

    def picked(self, row, k) -> list:
        """Rows selected together with this cell (two at least), one of which has a staff."""
        kk, rows = self.multi
        rows = sorted(rows)
        return rows if kk == k and row in rows and len(rows) > 1 and any(self.count(r, k) for r in rows) else []

    def is_doubt(self, row, k) -> bool:
        """Orange cell: to check (and not yet checked by hand)."""
        d = self.data
        if (row, k) in (d.get("checked") or ()):
            return False
        return (row, k) in d["doubt"] or bool(k in d["sys_doubt"] and self.count(row, k))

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
        self.NAME_W = self._names_width()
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
        y = self.HEAD_H + self.ROW_H * len(d["rows"])
        self.setFixedSize(QSize(max(self._w, self.NAME_W), y + 56))
        self._row_drag = None
        self.add_b.adjustSize()
        self.add_b.move(self._scrolled().x() + 14, y + 10)
        self.update()

    def follow_scroll(self, area):
        """The header and the names stay in view when the grid scrolls."""
        def moved(_v=0):
            self.add_b.move(self._scrolled().x() + 14, self.add_b.y())
            self.update()
        area.horizontalScrollBar().valueChanged.connect(moved)
        area.verticalScrollBar().valueChanged.connect(moved)

    def _scrolled(self) -> QPoint:
        """Top left corner of the visible part of the grid."""
        return QPoint(max(0, -self.x()), max(0, -self.y()))

    def label(self, row) -> str:
        """Name shown for the instrument (data["rows"] keeps the one of the score)."""
        labels = self.data.get("labels")
        return labels[row] if labels else self.data["rows"][row][0]

    def _name_texts(self, row) -> tuple[str, str]:
        """(in bold, after it in grey): the role label if there is one, then the instrument and its key."""
        shown, ton = self.label(row), (self.data.get("ton") or {}).get(row) or ""
        roles = self.data.get("roles")
        role = roles[row] if roles else ""
        if role and shown.startswith(role):
            return role, " ".join(x for x in (shown[len(role):].strip(), ton) if x)
        return tr(shown), ton   # (translated here: the width is that of the shown text)

    def _names_width(self) -> int:
        """Width of the names column: a little wider when a role label and its instrument need it."""
        f = QFont(self.font())
        f.setPixelSize(12)
        light = QFontMetrics(f)
        f.setBold(True)
        bold = QFontMetrics(f)
        need = 0
        for row, role in enumerate(self.data.get("roles") or []):
            if role:
                a, b = self._name_texts(row)
                need = max(need, bold.horizontalAdvance(a) + 7 + light.horizontalAdvance(b) + 4)
        base = type(self).NAME_W
        return min(base + 110, max(base, need + 36 + 2 * self.TOOL_W + 12))

    def _row_at(self, pos):
        """(row, "grip", "edit", "menu" or "name") of the names column, or None."""
        off = self._scrolled()
        x = pos.x() - off.x()
        if x >= self.NAME_W or pos.y() - off.y() < self.HEAD_H:
            return None
        row = (pos.y() - self.HEAD_H) // self.ROW_H
        if not 0 <= row < len(self.data["rows"]):
            return None
        x -= self.NAME_W - 8 - 2 * self.TOOL_W
        return row, "name" if x < 0 else ("edit" if x < self.TOOL_W else "menu")

    def anomalies(self) -> list:
        d = self.data
        out = set(d["doubt"])
        for k in d["sys_doubt"]:
            out.update((row, k) for row in range(len(d["rows"])) if (row, k) in d["cells"])
        out -= set(d.get("checked") or ())
        return sorted(out, key=lambda t: (t[1], t[0]))

    def cell_rect(self, row, k) -> QRect:
        return QRect(self._xs[k], self.HEAD_H + row * self.ROW_H + 2, self.CELL, self.ROW_H - 6)

    def _hit(self, pos, header: bool = False):
        off = self._scrolled()
        if pos.x() - off.x() < self.NAME_W:
            return None
        if pos.y() - off.y() < self.HEAD_H:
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
        pos = ev.position().toPoint()
        if self._row_drag is not None and ev.buttons() & Qt.LeftButton:
            row, y0, rank = self._row_drag
            if rank is not None or abs(pos.y() - y0) > 6:
                n = len(self.data["rows"])
                self._row_drag[2] = min(n, max(0, round((pos.y() - self.HEAD_H) / self.ROW_H)))
                self.setCursor(Qt.ClosedHandCursor)
                self.update()
            return
        at = self._row_at(pos)
        if (at[0] if at else -1) != self._row_hover:
            self._row_hover = at[0] if at else -1
            self.update()
        if at is not None:
            self.hover = None
            self.setCursor(Qt.PointingHandCursor if at[1] in ("edit", "menu") else Qt.OpenHandCursor)
            self.setToolTip({"edit": "Modifier l'instrument", "menu": "Modifier, fusionner, supprimer"}.get(
                at[1], f"{self.label(at[0])}\nGlisser pour changer l'ordre · double-clic : modifier · clic droit : plus"))
            return
        if self._press is not None and ev.buttons() & Qt.LeftButton:
            row = (ev.position().toPoint().y() - self.HEAD_H) // self.ROW_H
            r0, k0 = self._press
            if row != r0 or self.multi[0] == k0:
                a, b = sorted((r0, min(max(0, row), len(self.data["rows"]) - 1)))
                self.multi = (k0, tuple(range(a, b + 1)))
                self.update()
            return
        hh = self._hit(ev.position().toPoint(), header=True)
        if hh is not None and hh[0] < 0:
            pg, no = self.data["systems"][hh[1]]
            self.setCursor(Qt.PointingHandCursor)
            self.setToolTip(f"Page {pg + 1}, système {no + 1} : clic pour l'afficher (onglet Page)")
            return
        h = self._hit(ev.position().toPoint())
        self.hover = h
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
        txt = f"{self.label(row)} — page {pg + 1}, système {no + 1} : " + (
            "absent" if not n else ("1 portée" if n == 1 else f"{n} portées"))
        grp = self.group_at(row, k)
        if grp is not None:
            names = " / ".join(self.label(r) for r in sorted([grp[0], *grp[1]]))
            self.setToolTip(f"{names} — page {pg + 1}, système {no + 1} : même portée\n"
                            "Clic droit : dégrouper, voix du haut / voix du bas")
            return
        if self.is_doubt(row, k):
            txt += getattr(self, "doubt_tip", "\nÀ vérifier : clic droit ▸ Marquer comme vérifié (ou touche V)")
        self.setToolTip(txt + getattr(self, "tip_suffix", "\nClic : présent / absent · clic droit : nombre de portées, "
                                                       "copier ce système"))

    def leaveEvent(self, ev):  # noqa: N802
        self.hover = None
        self._row_hover = -1
        self.update()
        super().leaveEvent(ev)

    def _key_cell(self):
        """Cell the key V acts on: the hovered one, otherwise the selected one."""
        c = self.hover or self.sel
        return c if c is not None and c[0] >= 0 else None

    def event(self, ev):  # noqa: N802
        # V: taken by the grid (not by a shortcut of the window) when a cell is aimed at
        from PySide6.QtCore import QEvent
        if ev.type() == QEvent.ShortcutOverride and ev.key() == Qt.Key_V and not ev.modifiers() \
                and self._key_cell() is not None:
            ev.accept()
            return True
        return super().event(ev)

    def keyPressEvent(self, ev):  # noqa: N802
        c = self._key_cell()
        if ev.key() == Qt.Key_V and not ev.modifiers() and c is not None:
            self.mark_key.emit(*c)
            return
        super().keyPressEvent(ev)

    def mouseDoubleClickEvent(self, ev):  # noqa: N802
        at = self._row_at(ev.position().toPoint())
        if at is not None and at[1] == "name" and ev.button() == Qt.LeftButton:
            self._row_drag = None
            self.row_edit.emit(at[0])
            return
        self.mousePressEvent(ev)

    def mousePressEvent(self, ev):  # noqa: N802
        at = self._row_at(ev.position().toPoint())
        if at is not None:
            gpos = ev.globalPosition().toPoint()
            if ev.button() == Qt.RightButton or (ev.button() == Qt.LeftButton and at[1] == "menu"):
                self.row_menu.emit(at[0], gpos)
            elif ev.button() == Qt.LeftButton and at[1] == "edit":
                self.row_edit.emit(at[0])
            elif ev.button() == Qt.LeftButton:
                self._row_drag = [at[0], ev.position().toPoint().y(), None]
            return
        h = self._hit(ev.position().toPoint(), header=True)
        if h is None:
            return
        if ev.button() == Qt.RightButton:
            self.context.emit(h[0], h[1], ev.globalPosition().toPoint())
            return
        if h[0] < 0:
            self.header_clicked.emit(h[1])
            return
        if ev.modifiers() & Qt.ControlModifier:
            k, rows = self.multi
            rows = set(rows) if k == h[1] else set()
            self.multi = (h[1], tuple(sorted(rows ^ {h[0]})))
            self.update()
            return
        self.multi = (-1, ())
        self._press = h
        self.update()

    def mouseReleaseEvent(self, ev):  # noqa: N802
        if self._row_drag is not None:
            row, _y, rank = self._row_drag
            self._row_drag = None
            self.setCursor(Qt.OpenHandCursor)
            self.update()
            if rank is not None and rank not in (row, row + 1):
                self.row_moved.emit(row, rank)
            return
        h, self._press = self._press, None
        if h is None or ev.button() != Qt.LeftButton or self.multi[0] == h[1]:
            return   # (several cells selected by dragging)
        if self._hit(ev.position().toPoint()) != h:
            return
        self.sel = h
        self.update()
        self.clicked.emit(*h)

    def _paint_groups(self, p):
        """Instruments that share a staff: one block over their rows; the rows in between, if any, are crossed by
        a line."""
        d = self.data
        for k, groups in (d.get("groups") or {}).items():
            if k >= len(d["systems"]) or k in (d.get("unknown") or ()) or k in (d.get("busy") or ()):
                continue
            for host, guests, _split in groups:
                col = QColor(d["rows"][host][1])
                rows = sorted([host, *guests])
                x = self.cell_rect(host, k).center().x()
                p.setPen(QPen(col, 4))
                p.drawLine(x, self.cell_rect(rows[0], k).center().y(), x, self.cell_rect(rows[-1], k).center().y())
                run = [rows[0]]
                for r in [*rows[1:], None]:
                    if r is not None and r == run[-1] + 1:
                        run.append(r)
                        continue
                    box = self.cell_rect(run[0], k).united(self.cell_rect(run[-1], k))
                    p.setPen(Qt.NoPen)
                    p.setBrush(col)
                    p.drawRoundedRect(box, 4, 4)
                    run = [r]
                # double arrow on the block (or on each end of the line)
                top, bottom = self.cell_rect(rows[0], k).center().y() - 3, self.cell_rect(rows[-1], k).center().y() + 3
                p.setPen(QPen(QColor("#ffffff"), 2, Qt.SolidLine, Qt.RoundCap))
                if rows[-1] - rows[0] == len(rows) - 1:
                    p.drawLine(x, top, x, bottom)
                for y, s in ((top, 1), (bottom, -1)):
                    p.drawLine(x, y, x - 4, y + 4 * s)
                    p.drawLine(x, y, x + 4, y + 4 * s)

    def _paint_header(self, p, f, fg, dim, systems):
        """Pages and systems, staves found and assigned: always at the top of the visible part."""
        from .. import theme
        d = self.data
        p.save()
        p.translate(0, self._scrolled().y())
        p.fillRect(QRect(0, 0, self.width(), self.HEAD_H), self.palette().window())
        if self.sel_col is not None and 0 <= self.sel_col < len(d["systems"]):
            hc = QColor(ORANGE)
            hc.setAlpha(40)
            p.fillRect(QRect(self._xs[self.sel_col] - 4, 28, self.CELL + 8, self.HEAD_H - 28), hc)
        prev, shown = None, set(systems)
        pages = {d["systems"][k][0] for k in systems}   # (a title starts on the first system of its page)
        for k, (pg, no) in enumerate(d["systems"]):
            if pg not in pages:
                continue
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
            if k not in shown:
                continue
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
        ns = d.get("n_staves") or []
        if ns:
            # detected staves (header) and assigned staves (total, at the bottom): to adjust
            f.setBold(True)
            p.setFont(f)
            y = type(self).HEAD_H - 2
            p.setPen(QPen(QColor(128, 128, 128, 120), 1))
            p.drawLine(6, self.HEAD_H - 2, self.width(), self.HEAD_H - 2)
            unknown = d.get("unknown") or ()
            for k in systems:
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
        p.restore()

    def _paint_names(self, p, f, fg, dim, rows):
        """Instruments (dragged, edited, merged from here): always at the left of the visible part."""
        d = self.data
        off = self._scrolled()
        p.save()
        p.translate(off.x(), 0)
        w = self.NAME_W - 6
        p.fillRect(QRect(0, off.y(), w, self.height()), self.palette().window())
        p.setClipRect(QRect(0, off.y() + self.HEAD_H, w, self.height()))
        drag = self._row_drag if self._row_drag is not None and self._row_drag[2] is not None else None
        for row in rows:
            col = d["rows"][row][1]
            y = self.HEAD_H + row * self.ROW_H
            hot = row == self._row_hover or (drag is not None and drag[0] == row)
            if hot:
                p.fillRect(QRect(0, y, w, self.ROW_H - 2), QColor(128, 128, 128, 45))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(128, 128, 128, 200 if hot else 100))
            for i in range(6):
                p.drawEllipse(QRect(5 + 5 * (i % 2), y + self.ROW_H // 2 - 8 + 5 * (i // 2), 3, 3))
            p.setBrush(QColor(col))
            p.drawEllipse(QRect(20, y + self.ROW_H // 2 - 6, 10, 10))
            room = w - 36 - 2 * self.TOOL_W - 6
            f.setBold(True)
            p.setFont(f)
            p.setPen(fg)
            main, more = self._name_texts(row)
            text = p.fontMetrics().elidedText(main, Qt.ElideRight, room)
            p.drawText(QRect(36, y, room, self.ROW_H - 2), Qt.AlignLeft | Qt.AlignVCenter, text)
            x = 36 + p.fontMetrics().horizontalAdvance(text) + 7
            if more:
                f.setBold(False)
                p.setFont(f)
                p.setPen(dim)
                room -= x - 36
                if room > 24:
                    p.drawText(QRect(x, y, room, self.ROW_H - 2), Qt.AlignLeft | Qt.AlignVCenter,
                               p.fontMetrics().elidedText(more, Qt.ElideRight, room))
            p.setOpacity(1.0 if hot else 0.45)
            x = self.NAME_W - 8 - 2 * self.TOOL_W
            _ic("edit", fg.name()).paint(p, QRect(x + 4, y + 6, 16, 16))
            p.setPen(Qt.NoPen)
            p.setBrush(fg)
            for i in range(3):
                p.drawEllipse(QRect(x + self.TOOL_W + 5 + 6 * i, y + self.ROW_H // 2 - 3, 3, 3))
            p.setOpacity(1.0)
        if drag is not None:
            from .. import theme
            y = self.HEAD_H + drag[2] * self.ROW_H - 1
            p.setPen(QPen(QColor(theme.accent()), 3))
            p.drawLine(4, y, w - 4, y)
        # corner, above the names
        p.setClipping(False)
        p.translate(0, off.y())
        p.setPen(fg)
        f.setBold(True)
        p.setFont(f)
        if d.get("head"):
            p.setPen(dim)
            p.drawText(QRect(20, 30, w - 26, 20), Qt.AlignLeft | Qt.AlignVCenter, tr("Portées détectées"))
        if d.get("n_staves"):
            p.setPen(fg)
            p.drawText(QRect(20, type(self).HEAD_H - 2, w - 26, self.ROW_H - 2), Qt.AlignLeft | Qt.AlignVCenter,
                       tr("Portées attribuées"))
            p.setPen(QPen(QColor(128, 128, 128, 120), 1))
            p.drawLine(6, self.HEAD_H - 2, w, self.HEAD_H - 2)
        p.restore()

    def _paint_cell_text(self, p, f, r, n, tone, grouped):
        """Number of staves, or key of the instrument (first system, then each change: white bar)."""
        white = QColor("#ffffff")
        if tone and not grouped:
            text, change = tone
            f.setPixelSize(12)
            p.setFont(f)
            if p.fontMetrics().horizontalAdvance(text) > r.width() - (5 if change else 2):
                f.setPixelSize(10)
                p.setFont(f)
            p.setPen(white)
            p.drawText(r.adjusted(4 if change else 0, 0, 0, 0), Qt.AlignCenter, text)
            f.setPixelSize(12)
            p.setFont(f)
            if change:
                p.setPen(Qt.NoPen)
                p.setBrush(white)
                p.drawRect(QRect(r.x(), r.y(), 4, r.height()))
        if n > 1:
            if tone and not grouped:   # small tab at the corner
                box = QRect(r.right() - 9, r.y() - 3, 13, 13)
                p.setPen(Qt.NoPen)
                p.setBrush(white)
                p.drawRoundedRect(box, 6, 6)
                f.setPixelSize(10)
                p.setFont(f)
                p.setPen(QColor("#111111"))
                p.drawText(box, Qt.AlignCenter, str(n))
                f.setPixelSize(12)
                p.setFont(f)
            else:
                p.setPen(white)
                p.drawText(r, Qt.AlignCenter, str(n))

    def _shown(self, rect) -> tuple:
        """(rows, systems) whose cells touch rect: only these are drawn. The grid of a large score has thousands of
        cells, a few hundred of them on the screen."""
        d = self.data
        n = len(d["rows"])
        a = max(0, (rect.top() - 4 - self.HEAD_H) // self.ROW_H)
        b = min(n, (rect.bottom() + 4 - self.HEAD_H) // self.ROW_H + 1)
        ks = [k for k, x in enumerate(self._xs) if x - 4 <= rect.right() and x + self.CELL + 4 >= rect.left()]
        return range(a, max(a, b)), ks

    def paintEvent(self, ev):  # noqa: N802
        from .. import theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        d = self.data
        rows, systems = self._shown(ev.rect())
        fg = self.palette().windowText().color()
        dim = QColor(fg)
        dim.setAlpha(150)
        tones = d.get("tones") or {}
        f = QFont(self.font())
        f.setPixelSize(12)
        if self.sel_col is not None and 0 <= self.sel_col < len(d["systems"]):
            x = self._xs[self.sel_col]
            hc = QColor(ORANGE)
            hc.setAlpha(40)
            p.setPen(Qt.NoPen)
            p.setBrush(hc)
            p.drawRoundedRect(QRect(x - 4, 28, self.CELL + 8, self.HEAD_H - 28 + self.ROW_H * len(d["rows"])), 6, 6)
        for row in rows:
            col = d["rows"][row][1]
            f.setBold(True)
            p.setFont(f)
            unknown = d.get("unknown") or ()
            busy = d.get("busy") or ()
            for k in systems:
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
                doubt = self.is_doubt(row, k)
                changed = k in self.edits and row in self.edits[k] and \
                    self.edits[k][row] != d["cells"].get((row, k), 0)
                if n:
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(col))
                    p.drawRoundedRect(r, 4, 4)
                else:
                    pen = QPen(QColor(128, 128, 128, 110), 1, Qt.DashLine)
                    p.setPen(pen)
                    p.setBrush(Qt.NoBrush)
                    p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 4, 4)
                if doubt:
                    p.setPen(QPen(QColor(ORANGE), 3))
                    p.setBrush(Qt.NoBrush)
                    p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 4, 4)
                if n:
                    self._paint_cell_text(p, f, r, n, tones.get((row, k)), self.group_at(row, k) is not None)
                if changed:
                    p.setPen(QPen(fg, 2, Qt.DotLine))
                    p.setBrush(Qt.NoBrush)
                    p.drawRoundedRect(r.adjusted(-2, -2, 2, 2), 5, 5)
                if self.sel == (row, k):
                    p.setPen(QPen(fg, 2))
                    p.setBrush(Qt.NoBrush)
                    p.drawRoundedRect(r.adjusted(-3, -3, 3, 3), 6, 6)
        self._paint_groups(p)
        for k, groups in (d.get("groups") or {}).items():   # (key and number of staves: over the block)
            for host, _g, _s in groups if k < len(d["systems"]) else ():
                if (host, k) in tones:
                    self._paint_cell_text(p, f, self.cell_rect(host, k), 1, tones[(host, k)], False)
        kk, picked = self.multi
        for row in picked if 0 <= kk < len(d["systems"]) else ():
            p.setPen(QPen(fg, 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(self.cell_rect(row, kk).adjusted(-3, -3, 3, 3), 6, 6)
        self._paint_header(p, f, fg, dim, systems)
        self._paint_names(p, f, fg, dim, rows)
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
        self.title.setStyleSheet("font-size:15px;font-weight:600;")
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
        self.grid.mark_key.connect(self._mark)
        self.area = QScrollArea()
        self.area.setWidget(self.grid)
        self.area.setWidgetResizable(False)
        self.grid.follow_scroll(self.area)
        lay.addWidget(self.area, 1)
        from ..i18n import tr as _t
        leg = QLabel(f"<span style='color:#3b82f6'>■</span> {_t('présent')} &nbsp; <span style='color:gray'>▢</span> "
                     f"{_t('absent')} &nbsp; <span style='color:{ORANGE}'>▣</span> {_t('à vérifier')} &nbsp;·&nbsp; "
                     f"{_t('clic : présent / absent')} &nbsp;·&nbsp; {_t('clic droit : plus')}")
        leg.setToolTip("■2 : deux portées · clic droit : nombre de portées, copier le système, l'ouvrir · numéro "
                       "rouge : le nombre de portées attribuées ne tombe pas juste")
        self.leg = leg
        leg.setContentsMargins(16, 4, 16, 4)
        leg.setStyleSheet("font-size:12px;color:gray;")
        leg.setWordWrap(True)   # (never widens the window)
        lay.addWidget(leg)
        self.bottom = QHBoxLayout()
        self.bottom.setContentsMargins(8, 2, 8, 2)
        lay.addLayout(self.bottom)
        self.k = -1
        self._an = []
        self._edits_changed()

    # ------------------------------------------------ corrections from the overview
    def _toggle(self, row, k):
        # one click = one action: the left click always changes the presence (orange cell included); "checked"
        # is given by right-click ▸ Mark as checked (or the key V)
        g = self.grid
        n = g.count(row, k)
        orig = g.data["cells"].get((row, k), 0)
        g.edits.setdefault(k, {})[row] = 0 if n else (orig or 1)
        self._edits_changed()

    def _set(self, row, k, n):
        self.grid.edits.setdefault(k, {})[row] = n
        self._edits_changed()

    def _mark(self, row, k):
        """Orange cell marked checked (right-click ▸ Mark as checked, or V)."""
        g = self.grid
        if not g.is_doubt(row, k) or k in g.edits or not mark_cell_checked(self.win, g.data, row, k):
            return
        self.win.refresh_pages()
        self.refresh()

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
            if g.is_doubt(row, k):
                a = m.addAction("Marquer comme vérifié\tV", lambda: self._mark(row, k))
                a.setEnabled(k not in g.edits)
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
        self.title.setStyleSheet("font-size:15px;font-weight:600;")
        top.addWidget(self.title, 1)
        self.pend = QLabel("")
        self.pend.setStyleSheet(f"color:{ORANGE};font-weight:600;padding-right:8px;")
        top.addWidget(self.pend)
        lay.addLayout(top)
        self.edits = {}   # (page rank, system) → [staves of each instrument of the panel] while it does not match
        self._groups = {}   # (page rank, system) → its groups, kept with the staves (shared_staves.page_groups)
        self._read_groups = {}   # the same, read in front of the staves ("Fl. I. II."), system not settled by hand
        self.grid = _Grid()
        self.grid.tip_suffix = "\nClic : présent / absent · clic sur l'en-tête : afficher le système"
        self.grid.doubt_tip = ("\nAttribution incertaine : le nom lu ne désigne pas clairement cet instrument. "
                               "Vérifiez-le, puis clic droit ▸ Marquer comme vérifié (ou touche V).")
        self.grid.clicked.connect(self._click)
        self.grid.mark_key.connect(lambda _r, k: self.mark_checked(k))
        self.grid.header_clicked.connect(self._open)
        self.grid.row_edit.connect(self.edit_row)
        self.grid.row_menu.connect(self._row_context)
        self.grid.row_moved.connect(self.move_row)
        self.grid.add_row.connect(self.add_instrument)
        self.grid.context.connect(self._context)
        self.area = QScrollArea()
        self.area.setWidget(self.grid)
        self.area.setWidgetResizable(False)
        self.grid.follow_scroll(self.area)
        lay.addWidget(self.area, 1)
        from ..i18n import tr as _t
        leg = QLabel(f"<span style='color:#3b82f6'>■</span> {_t('attribuée')} &nbsp; <span style='color:gray'>▢</span> "
                     f"{_t('absente')} &nbsp; <span style='color:{ORANGE}'>▣</span> {_t('incertaine')} &nbsp;·&nbsp; "
                     f"{_t('clic : présente / absente')} &nbsp;·&nbsp; {_t('clic droit : plus')} &nbsp;·&nbsp; "
                     f"{_t('Ctrl+clic sur deux cases, puis clic droit : grouper')}")
        leg.setToolTip("Proposition d'après les noms lus et les clés.\n"
                       "Cadre orange : attribution incertaine, à vérifier (clic droit ▸ Marquer comme vérifié).\n"
                       "En-tête : nombre de portées détectées (rouge : plus que d'instruments ; « … » analyse en "
                       "cours ; « — » aucune portée) ; clic sur l'en-tête : afficher le système.\n"
                       "Les changements sont gardés aussitôt et repris par la lecture (Ctrl+Z pour annuler).")
        leg.setContentsMargins(16, 4, 16, 6)
        leg.setStyleSheet("font-size:12px;color:gray;")
        leg.setWordWrap(True)   # (never widens the window)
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
        """Present / absent, orange cell included (one click = one action; "checked": right-click ▸ Mark as
        checked, or V). Column of the template page: panel setting."""
        if self.grid.group_at(row, k) is not None:
            return   # instruments grouped on one staff: ungrouped by right-click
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
        self.apply_edits()   # (kept as soon as the number of staves matches)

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
        self.apply_edits()   # (kept as soon as the number of staves matches)

    def group_rows(self, k, rows, split: bool = False, on: bool = True):
        """Instruments (rows) of system k on one staff, that of the first one that has a staff; on=False: no
        longer. Kept on the page, for the reading."""
        self.grid.multi = (-1, ())
        cards = [c for _o, c in self.dlg.rows]
        host = next((r for r in rows if self.grid.count(r, k)), None)
        if host is None:
            return
        others = [r for r in rows if r != host]
        if k == self._model_k:
            if on:
                for r in others:
                    self.dlg.group_cards(cards[r], cards[host], split)
                self.dlg.set_split(cards[host], split)
            else:
                self.dlg.ungroup(cards[host])
            return
        rk, j = self._cols[k]
        name = [c.specs()[0].full_name() for c in cards]
        mine = {name[r] for r in rows}
        groups = [g for g in self._page_groups(rk, j) if not mine & {g[0], *g[1]}]
        if on:
            groups.append([name[host], [name[r] for r in others], bool(split), 0.0])
        counts = [0 if on and r in others else self.grid.count(r, k) for r in range(len(cards))]
        self.edits[(rk, j)] = counts
        self._groups[(rk, j)] = groups
        self.refresh()
        self.apply_edits()

    # instruments of the list (the cards of the instruments panel, hidden here)
    def _remap(self, ranks: list):
        """Ticks not yet applied, for the new list: ranks = former rank of each instrument (None: new)."""
        self.edits = {key: [0 if r is None else e[r] for r in ranks] for key, e in self.edits.items()}

    def _own_step(self):
        """Each change of the list is an undo step of its own."""
        self.dlg.flush()
        if self.dlg.dirty and not self.dlg.counts_ok() and getattr(self.dlg, "_model_saved", None) is None:
            self.dlg._store_list()   # (the ticks of the first page no longer match: the list is kept all the same)
        self.win._pre_group = None

    def _list_changed(self):
        d = self.dlg
        d.map.set_cards([c for _o, c in d.rows], d.n_staves)
        d._changed()
        self._own_step()
        self.refresh()

    def edit_row(self, row: int):
        self._own_step()
        self.dlg._edit(self.dlg.rows[row][1])
        self._own_step()
        self.refresh()

    def add_instrument(self):
        self._own_step()
        n = len(self.dlg.rows)
        self.dlg._new_instrument(n)
        if len(self.dlg.rows) > n:
            self._remap([*range(n), None])
            self._own_step()
            self.refresh()

    def remove_row(self, row: int):
        self._own_step()
        self._remap([r for r in range(len(self.dlg.rows)) if r != row])
        self.dlg._remove(self.dlg.rows[row][1])
        self._own_step()
        self.refresh()

    def move_row(self, row: int, to: int):
        self._own_step()
        order = list(range(len(self.dlg.rows)))
        order.remove(row)
        order.insert(to - 1 if to > row else to, row)
        self._remap(order)
        self.dlg.rows = [self.dlg.rows[r] for r in order]
        self._list_changed()

    def pages_of(self, row: int) -> list:
        """Pages (rank) where the instrument has a staff, or shares that of another one."""
        g = self.grid
        return sorted({self._cols[k][0] for k in range(len(self._cols))
                       if g.count(row, k) or g.group_at(row, k) is not None})

    def _row_context(self, row: int, gpos):
        from .merge_dialog import row_menu
        cards = [c for _o, c in self.dlg.rows]
        row_menu(self, gpos, row, [(c.instrument, c.name, self.grid.label(r)) for r, c in enumerate(cards)],
                 self.pages_of, self.edit_row, self.merge_rows, self.remove_row)

    def merge_rows(self, row: int, other: int):
        """One and the same instrument: the one that stays takes the staves of the other one."""
        from .merge_dialog import MergeDialog
        dlg = self.dlg
        a, b = sorted((row, other))
        box = MergeDialog(self, [(self.grid.label(r), self.grid.data["rows"][r][1], self.pages_of(r)) for r in (a, b)],
                          len(self.win.project.pages))
        if not box.exec():
            return
        self._own_step()
        keep, gone = (a, b) if box.kept() == 0 else (b, a)
        k_, g_ = dlg.rows[keep][1], dlg.rows[gone][1]
        new, old = k_.specs()[0].full_name(), g_.specs()[0].full_name()
        k_.spec.labels = list(k_.spec.labels) + [x for x in g_.spec.labels if x not in k_.spec.labels]
        k_.tones = k_.tones or [dict(t) for t in g_.tones]
        if g_.count():
            k_.set_count(g_.count())   # (page of the panel: only one of them is there)
        self.edits = {key: [n + (e[gone] if r == keep else 0) for r, n in enumerate(e)] for key, e in self.edits.items()}
        self._remap([r for r in range(len(dlg.rows)) if r != gone])
        ren = dlg.__dict__.setdefault("_renamed", {})
        if new != old:
            ren.update({f: new for f, t in ren.items() if t == old})
            ren.setdefault(old, new)
        dlg.rows = [r for r in dlg.rows if r[1] is not g_]
        self._list_changed()   # (the names kept on the pages follow)

    def _group_actions(self, m, row, k):
        grp = self.grid.group_at(row, k)
        if grp is not None:
            rows = [grp[0], *grp[1]]
            for txt, v in (("Toutes les notes à tous les instruments du groupe", False),
                           ("Voix du haut / voix du bas", True)):
                a = m.addAction(txt, lambda v_=v: self.group_rows(k, rows, v_))
                a.setCheckable(True)
                a.setChecked(grp[2] == v)
            m.addAction("Dégrouper", lambda: self.group_rows(k, rows, on=False))
            m.addSeparator()
            return
        picked = self.grid.picked(row, k)
        if picked:
            m.addAction("Grouper sur une seule portée", lambda: self.group_rows(k, picked))
            m.addSeparator()

    def _context(self, row, k, gpos):
        from PySide6.QtWidgets import QMenu
        if not (0 <= k < len(self._cols)):
            return
        rk, j = self._cols[k]
        m = QMenu(self)
        if row >= 0 and k not in (self.grid.data.get("unknown") or ()):
            m.addSection(f"{self.grid.data['rows'][row][0]} — page {rk + 1}, système {j + 1}")
            self._group_actions(m, row, k)
            cur = self.grid.count(row, k)
            for n, lab in ((0, "Absent"), (1, "1 portée"), (2, "2 portées"), (3, "3 portées"), (4, "4 portées")):
                a = m.addAction(lab, lambda n=n: self.set_cell(row, k, n))
                a.setCheckable(True)
                a.setChecked(n == cur)
            m.addSeparator()
        unk = k in (self.grid.data.get("unknown") or ())
        if k != self._model_k and not unk:
            a = m.addAction("Marquer comme vérifié\tV", lambda: self.mark_checked(k))
            ok = self.grid.column_ok(k)
            a.setEnabled(ok)
            a.setToolTip("" if ok else "Le nombre de portées attribuées doit d'abord tomber juste.")
            if any(kk == k for _r, kk in self.grid.data.get("doubt") or ()):
                m.setDefaultAction(a)
        m.addAction("Afficher ce système (onglet Page)", lambda: self._open(k))
        key = self._cols[k]
        if key in self.edits:
            m.addAction("Annuler les modifications de ce système", lambda: (self.edits.pop(key, None),
                                                                             self.refresh()))
        pg = self.win.project.pages[rk] if 0 <= rk < len(self.win.project.pages) else None
        if pg is not None and any(e and e[0] == j for e in (getattr(pg, "forced_systems", None) or [])):
            m.addAction("Revenir à l'attribution proposée", lambda: self._unforce(pg, j))
        m.exec(gpos)

    def mark_checked(self, k):
        """Attribution of system k checked: kept as it is shown (set by hand, no longer uncertain, taken
        as is by the reading)."""
        if not (0 <= k < len(self._cols)) or k == self._model_k or not self.grid.column_ok(k):
            return
        nrows = len(self.dlg.rows)
        self.edits[self._cols[k]] = [self.grid.count(r, k) for r in range(nrows)]
        others = {kk: v for kk, v in self.edits.items() if kk != self._cols[k]}
        self.edits = {self._cols[k]: self.edits[self._cols[k]]}
        self.apply_edits()
        self.edits.update(others)
        self.refresh()

    def _page_groups(self, rk: int, j: int) -> list:
        """Groups of a system: those kept on the page, otherwise those read in front of its staves."""
        from ..shared_staves import page_groups
        return page_groups(self.win.project.pages[rk], j) or self._read_groups.get((rk, j), [])

    def _unforce(self, pg, j):
        from ..shared_staves import set_page_groups
        pg.forced_systems = [e for e in (getattr(pg, "forced_systems", None) or []) if e and e[0] != j]
        set_page_groups(pg, j, [])
        self.win.project.modified = True
        self.refresh()

    def take_kept(self):
        """Overview shown: ticks of the systems left with a number of staves that does not match."""
        self.edits = {}
        for key, e in self.win.__dict__.get("_kept_counts", {}).items():
            if e["project"] is self.win.project and key[0] == "pre" and len(e["rows"]) == len(self.dlg.rows):
                self.edits[key[1:]] = list(e["rows"])

    def leave(self):
        """Overview left: the ticks of the systems whose number of staves does not match are kept."""
        for (rk, j), counts in self.edits.items():
            k = next((kk for kk, c in enumerate(self._cols) if c == (rk, j)), None)
            if k is not None:
                self.win.keep_counts(("pre", rk, j), list(counts), int(self.grid.data["n_staves"][k]), rk, j)
        self.edits = {}

    def apply_edits(self):
        """Changed assignments: kept on the pages, taken as is by the reading (no more uncertainty
        on these systems)."""
        from .pre_assign import specs_of
        specs, card_of = specs_of(self.dlg)
        names_of = {}
        for jj, r in enumerate(card_of):
            names_of.setdefault(r, []).append(specs[jj].full_name())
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
            self.edits.pop((rk, j), None)
            groups = self._groups.pop((rk, j), None)
            if groups is None:   # (a grouped instrument that has received a staff of its own leaves the group)
                own = {x.lstrip("+") for x in staff}
                groups = [[g[0], [x for x in g[1] if x not in own], *g[2:]]
                          for g in self._page_groups(rk, j) if g[0] in own]
                groups = [g for g in groups if g[1]]
            self.win.store_forced(rk, {j: staff}, {j: groups})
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
        read_groups = {}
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
                    counts, uns, vis, _per, shared = got
                    if shared:
                        nm = [c.specs()[0].full_name() for c in cards]
                        read_groups[(rk, j)] = [[nm[card_of[h]], [nm[card_of[g]] for g in gs if card_of[g] != card_of[h]],
                                                 sp, 0.0] for h, gs, sp in shared]
                for jj, cnt in counts.items():
                    r = card_of[jj]
                    cells[(r, k)] = cells.get((r, k), 0) + cnt
                for jj in uns:
                    doubt.add((card_of[jj], k))
                if vis:
                    prev_vis = vis
        self._cols = cols
        self._read_groups = read_groups
        row_named, groups = {}, {}
        for jj, sp in enumerate(specs):
            row_named.setdefault(sp.full_name(), card_of[jj])
        for k, (rk, j) in enumerate(cols):
            if k == self._model_k:
                rank = {id(c): r for r, c in enumerate(cards)}
                groups[k] = [(rank[id(h)], [rank[id(x)] for x in gs], sp) for h, gs, sp in dlg.groups_now()]
                continue
            for h, gs, sp, *_y in self._groups[(rk, j)] if (rk, j) in self._groups else self._page_groups(rk, j):
                h, gs = row_named.get(h), [row_named[x] for x in gs if x in row_named]
                if h is not None and gs and cells.get((h, k)) and not any(cells.get((x, k)) for x in gs):
                    groups.setdefault(k, []).append((h, gs, sp))
        n_staves = [int(head[k]) if head[k].isdigit() else 0 for k in range(len(systems))]
        for k in forced_k:
            head_col.setdefault(k, "#2e9d55")
            tips.setdefault(k, f"Page {cols[k][0] + 1}, système {cols[k][1] + 1} : attribution réglée à la main "
                               "(reprise par la lecture)")
        d = {"rows": rows, "labels": [dlg._card_label(c) for c in cards],
             "roles": [(c.display_label or "").strip() for c in cards], "systems": systems, "cells": cells, "doubt": doubt, "sys_doubt": set(),
             "unknown": unknown, "head": head, "head_col": head_col, "tips": tips, "busy": busy,
             "groups": groups,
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
        self.pend.setVisible(bool(ne))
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
            txt += f" · {len(doubt)} attribution(s) incertaine(s) (cadre orange)"
        self.title.setText(txt)
        if pending(self.win):
            QTimer.singleShot(700, self._later)   # analyses in progress: follow the progress
        if busy and self.isVisible():
            self._anim.start()
        else:
            self._anim.stop()
