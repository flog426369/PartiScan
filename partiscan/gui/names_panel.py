""""Undetected instruments" tab of Recognition mode: names of the instruments printed in front of the staves. The doubtful ones first,
each with the margin of the page, the suggestion and the other choices; then the instruments read without a doubt. The
table fills up while the pages are analysed."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QCheckBox, QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QScrollArea,
                               QSizePolicy, QVBoxLayout, QWidget)

from .. import dictionaries as dic
from .. import score_names as SN
from ..i18n import LANG, tr
from ..plurals import plurals
from . import names
from .instrument_dialog import FlowLayout
from .instrument_picker import InstrumentCombo
from .names_zoom import StaffZoom, Thumb

IMAGE = (270, 132)   # margin of the page
NAMES_TAB = "Instruments non détectés"


def instrument_name(name: str) -> str:
    from ..i18n_instruments import translate
    nm = dic.display_name(name)
    return nm if LANG[0] == "fr" else translate(nm, LANG[0]) or tr(nm)


def choice_text(doubt, c) -> str:
    """"Basson 3", "Trombone 3 + Tuba", "Personnage (chanteur)", "Pas un nom"."""
    if c.kind == SN.NOT_A_NAME:
        return tr("Pas un nom")
    if c.kind == SN.SINGER:
        return tr("Personnage (chanteur)")
    nums = ".".join(str(n) for n in c.num or (() if c.name else doubt.numbers))
    text = f"{c.name or instrument_name(c.ins)} {nums}".strip()
    return f"{text} + {instrument_name(c.also)}" if c.also else text


def pages_text(places) -> str:
    """"p. 2 à 5, 8 et 12"."""
    ps = sorted({rk + 1 for rk, _s, _i in places})
    runs = []
    for p in ps:
        if runs and p == runs[-1][1] + 1:
            runs[-1][1] = p
        else:
            runs.append([p, p])
    out = []
    for a, b in runs:
        out += [str(a)] if a == b else [str(a), str(b)] if b == a + 1 else [f"{a}–{b}"]
    return tr("p.") + " " + ", ".join(out)


def why_text(d) -> str:
    """Reason of the doubt, in one sentence."""
    def one(x):
        return instrument_name(x) if dic.family_of(x) else x
    if d.why == "context":
        return tr("Peut désigner plusieurs instruments.") + (
            " " + tr("Ici, sous :") + f" {one(d.detail[0])}." if d.detail and d.detail[0] else "")
    if d.why == "misread":
        return tr("Sans doute mal lu : très proche du nom d'un instrument lu ailleurs.")
    if d.why == "number":
        return tr("Numéro improbable, sans doute mal lu.")
    if d.why == "two":
        return tr("Deux instruments sur la même portée.")
    if d.why == "double":
        return tr("Même famille que la portée voisine, sous un autre nom.")
    if d.why == "learned":
        return tr("Nom retenu d'une autre partition, inattendu à cette place.")
    if d.why == "singer":
        return tr("Aucun instrument connu. Au-dessus des cordes : sans doute un personnage.")
    if d.why == "place":
        a, b = (x for x in (d.detail + ("", ""))[:2])
        if a.strip("^$") and b.strip("^$"):
            return tr("Aucun instrument connu.") + " " + tr("Entre :") + f" {one(a)} / {one(b)}."
        return tr("Aucun instrument connu.") + (" " + tr("Ici, sous :") + f" {one(a)}." if a.strip("^") else "")
    if d.why == "answered":
        return ""
    return tr("Aucun instrument connu.")


class _Other(InstrumentCombo):
    """Every other answer: the instruments already in the score, then those of the dictionary, by family, with a search,
    and an instrument to create."""

    creates = True

    def __init__(self, win, doubt):
        super().__init__()
        self.win, self.doubt = win, doubt
        self._parts = None
        self.fill()
        self.setMinimumHeight(34)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(tr("Autre instrument"))

    def fill(self):
        """The list of the instruments changes while the pages come in: looked at again when the menu opens."""
        parts = names.parts_of(self.win)
        shown = [sp.full_name() for sp in parts]
        if shown == self._parts:
            return
        self._parts = shown
        self.clear()
        self.addItem(tr("Autre…"), None)
        if parts:
            self._title(tr("Déjà dans la partition"))
            for name in shown:
                self.addItem(name, name)
            self._title(tr("Nouvel instrument"))
        for e in sorted(dic.load().get("instruments", []), key=lambda e: dic.score_rank(e["name"])):
            self.addItem(instrument_name(e["name"]), SN.Choice(ins=e["name"]))
        for c in (SN.Choice(SN.SINGER), SN.Choice(SN.NOT_A_NAME)):
            if c not in self.doubt.choices:
                self.addItem(choice_text(self.doubt, c), c)

    def _title(self, text):
        self.addItem(text, None)
        it = self.model().item(self.count() - 1)
        it.setFlags(Qt.NoItemFlags)
        f = self.font()
        f.setBold(True)
        it.setFont(f)

    def is_title(self, i):
        return self.itemData(i) is None

    def instrument_name(self, i):
        got = self.itemData(i)
        return got.ins if isinstance(got, SN.Choice) else ""

    def choice(self, i):
        got = self.itemData(i)
        if not isinstance(got, str):
            return got
        parts = names.parts_of(self.win)
        part = next((sp for sp in parts if sp.full_name() == got), None)
        return SN.part_choice(self.doubt, part, parts) if part is not None else None

    def showPopup(self):
        self.fill()
        super().showPopup()

    def wheelEvent(self, ev):
        ev.ignore()   # (the table scrolls, the choice does not change)


class _Row(QFrame):
    """A doubtful name: open while it has no answer, on one line afterwards."""

    def __init__(self, panel, doubt):
        super().__init__(panel)
        self.panel = panel
        self.sig = None
        self.setObjectName("nameRow")
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 12, 0, 12)
        self.body = None
        self.open_again = False
        self.show_doubt(doubt)

    def show_doubt(self, d):
        c = names.answer_of(self.panel.win, d)
        sig = (tuple(d.shown), tuple(d.places), tuple(d.choices), d.why, c, self.open_again)
        self.doubt = d
        if sig == self.sig:
            return
        self.sig = sig
        if self.body is not None:
            self.body.hide()
            self.box.removeWidget(self.body)
            self.body.deleteLater()
        self.body = self._closed(d, c) if c is not None and not self.open_again else self._asked(d, c)
        self.box.addWidget(self.body)

    @staticmethod
    def _read(d) -> str:
        more = len(d.shown) - 3
        return ", ".join(f"« {x} »" for x in d.shown[:3]) + (" …" if more > 0 else "")

    def _where(self, d) -> str:
        n = len(d.places)
        return plurals(tr(f"{n} portée(s)"), LANG[0]) + ", " + pages_text(d.places)

    def _asked(self, d, current) -> QWidget:
        from .modes import _colors
        c_ = _colors()
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(18)
        img = Thumb(IMAGE)
        img.clicked.connect(lambda _=False, d=d: self.panel.enlarge(d))
        self.panel.later_image(img, d)
        lay.addWidget(img, 0, Qt.AlignTop)
        txt = QVBoxLayout()
        txt.setSpacing(3)
        for t, css in ((self._read(d), f"font-size:15px;font-weight:700;color:{c_['text']};"),
                       (self._where(d), f"font-size:12px;color:{c_['dim']};"),
                       (why_text(d), f"font-size:13px;color:{c_['text']};")):
            if t:
                lb = QLabel(t)
                lb.setTextFormat(Qt.PlainText)
                lb.setWordWrap(True)
                lb.setStyleSheet(css)
                txt.addWidget(lb)
        txt.addStretch(1)
        lay.addLayout(txt, 2)
        side = QWidget()
        side.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        flow = FlowLayout(side, 8)
        for k, c in enumerate(d.choices):
            b = QPushButton(choice_text(d, c))
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(self.panel.choice_css(k == 0 if current is None else c == current))
            b.setToolTip(tr("Proposition") if k == 0 else tr("Autre lecture possible"))
            b.clicked.connect(lambda _=False, c=c: self._pick(c))
            flow.addWidget(b)
        flow.addWidget(self._other(d))
        lay.addWidget(side, 3)
        return w

    def _other(self, d) -> InstrumentCombo:
        box = _Other(self.panel.win, d)
        box.picked.connect(lambda i, b=box: self._pick(b.choice(i)))
        box.create_asked.connect(lambda text: self._create(text))
        return box

    def _closed(self, d, c) -> QWidget:
        from ..theme import status
        from .modes import _colors
        c_ = _colors()
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        ok = QLabel("✓")
        ok.setStyleSheet(f"font-size:17px;font-weight:700;color:{status('ok')['solid']};")
        lay.addWidget(ok)
        name = QLabel(choice_text(d, c))
        name.setStyleSheet(f"font-size:13px;font-weight:700;color:{c_['text']};")
        lay.addWidget(name)
        rest = QLabel(f"{tr('pour')} {self._read(d)}, {self._where(d)}")
        rest.setTextFormat(Qt.PlainText)
        rest.setWordWrap(True)
        rest.setStyleSheet(f"font-size:13px;color:{c_['dim']};")
        lay.addWidget(rest, 1)
        if c.kind == SN.INSTRUMENT and c.ins and not c.also and not c.num:
            keep = QCheckBox(tr("Retenir pour mes autres partitions"))
            keep.setStyleSheet(f"QCheckBox{{color:{c_['text']};font-size:13px;}}")
            keep.setChecked(all(dic.learned().get(dic.label_key(x)) == c.ins for x in d.shown))
            keep.toggled.connect(lambda on, d=d: names.remember(self.panel.win, d, on))
            lay.addWidget(keep)
        b = QPushButton(tr("Modifier"))
        b.setCursor(Qt.PointingHandCursor)
        b.setStyleSheet(self.panel.choice_css(False))
        b.clicked.connect(self._change)
        lay.addWidget(b)
        return w

    def _change(self):
        self.open_again = True
        self.show_doubt(self.doubt)

    def _create(self, text):
        """Instrument that is in no list: described, kept in the dictionary of the user, then given to these staves."""
        from .instrument_dialog import create_instrument
        name = create_instrument(self.panel, text)
        if name:
            self._pick(SN.new_choice(name))

    def _pick(self, choice):
        if choice is None:
            return
        self.open_again = False
        d = self.doubt
        # (after the click: the buttons of the row are replaced)
        QTimer.singleShot(0, lambda: self.panel.answer([(d, choice)]))


class NamesPanel(QWidget):
    def __init__(self, win, parent=None):
        super().__init__(parent)
        from .modes import _accent, _colors
        self.win = win
        c_ = _colors()
        self._rows = {}       # first form of the doubt → its row
        self._images = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        head = QWidget()
        hl = QHBoxLayout(head)
        hl.setContentsMargins(20, 14, 20, 12)
        hl.setSpacing(20)
        left = QVBoxLayout()
        left.setSpacing(6)
        title = QLabel(tr(NAMES_TAB))
        title.setStyleSheet(f"font-size:17px;font-weight:700;color:{c_['text']};")
        left.addWidget(title)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet(f"font-size:13px;color:{c_['text']};")
        left.addWidget(self.status)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.bar.setStyleSheet(f"QProgressBar{{background:{c_['border']};border:0;border-radius:3px;}}"
                               f"QProgressBar::chunk{{background:{_accent()};border-radius:3px;}}")
        left.addWidget(self.bar)
        hl.addLayout(left, 1)
        lay.addWidget(head)
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background:{c_['border']};")
        lay.addWidget(line)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QFrame.NoFrame)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lay.addWidget(self.area, 1)
        page = QWidget()
        page.setObjectName("namesPage")
        page.setStyleSheet(f"QWidget#namesPage{{background:{c_['base']};}}")
        self.list = QVBoxLayout(page)
        self.list.setContentsMargins(20, 14, 20, 20)
        self.list.setSpacing(0)
        top = QHBoxLayout()
        self.title = QLabel("")
        self.title.setStyleSheet(f"font-size:15px;font-weight:700;color:{c_['text']};")
        top.addWidget(self.title, 1)
        self.all_b = QPushButton(tr("Accepter toutes les propositions"))
        self.all_b.setCursor(Qt.PointingHandCursor)
        self.all_b.setStyleSheet(self.choice_css(False))
        self.all_b.clicked.connect(lambda: self.accept_all())
        top.addWidget(self.all_b)
        self.list.addLayout(top)
        self.list.addSpacing(8)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(0)
        self.list.addLayout(self.rows)
        self.more = QLabel(tr("Les noms douteux des pages suivantes s'ajoutent ici. Vous pouvez déjà répondre à ceux du "
                              "dessus."))
        self.more.setWordWrap(True)
        self.more.setStyleSheet(f"font-size:13px;color:{c_['dim']};padding:12px 0;")
        self.list.addWidget(self.more)
        self.list.addSpacing(14)
        self.sure_t = QLabel("")
        self.sure_t.setStyleSheet(f"font-size:15px;font-weight:700;color:{c_['text']};")
        self.list.addWidget(self.sure_t)
        self.list.addSpacing(8)
        self.sure = QWidget()
        self.chips = FlowLayout(self.sure, 8)
        self.list.addWidget(self.sure)
        self.list.addSpacing(10)
        self.none = QLabel("")
        self.none.setWordWrap(True)
        self.none.setStyleSheet(f"font-size:12px;color:{c_['dim']};")
        self.list.addWidget(self.none)
        self.list.addStretch(1)
        self.area.setWidget(page)
        self._row_css = f"QFrame#nameRow{{border:0;border-top:1px solid {c_['border']};}}"
        self._image_t = QTimer(self)
        self._image_t.setInterval(15)
        self._image_t.timeout.connect(self._next_image)
        self._sure = None

    def choice_css(self, chosen: bool) -> str:
        from .modes import _accent, _colors
        c_ = _colors()
        if chosen:
            return (f"QPushButton{{background:{_accent()};color:#ffffff;border:1px solid {_accent()};border-radius:7px;"
                    "padding:7px 14px;font-size:13px;font-weight:700;}")
        return (f"QPushButton{{background:transparent;color:{c_['text']};border:1px solid {c_['dim']};border-radius:7px;"
                f"padding:7px 14px;font-size:13px;}}QPushButton:hover{{background:{c_['button_hover']};}}")

    # ------------------------------------------------------------ contents
    def refresh(self):
        s = names.survey(self.win)
        n, total = names.progress(self.win)
        left = names.unanswered(self.win)
        scanning, reading = n < total, self.win.bg is not None
        read = bool(self.win.project.score.parts)
        if scanning:
            text = tr(f"Relevé des noms : {n} page(s) sur {total}.")
            text += " " + (tr("Les notes se lisent en même temps, vos réponses sont appliquées à la fin.") if reading
                           else tr("Vous pouvez lancer la lecture sans attendre."))
        elif reading:
            text = tr("Lecture en cours : vos réponses sont appliquées à la fin.")
        else:
            text = tr(f"Relevé des noms terminé : {total} page(s).")
            if left and read:
                text += " " + tr("Sans réponse, la proposition est utilisée et les portées sont marquées « à vérifier ».")
        self.status.setText(plurals(text, LANG[0]))
        self.bar.setMaximum(max(1, total))
        self.bar.setValue(n)
        self.bar.setVisible(scanning)
        k = len(left)
        self.title.setText(plurals(tr(f"{k} nom(s) à vérifier"), LANG[0]) if k else tr(
            "Aucun nom à vérifier pour l'instant") if scanning else tr("Tous les noms sont validés") if s.doubts else tr(
            "Aucun nom à vérifier"))
        self.all_b.setVisible(k > 1)
        self.more.setVisible(scanning)
        self._show_rows(s.doubts)
        self._show_sure(s)

    def _show_rows(self, doubts):
        """Rows kept at their place while the pages come in: the new ones at the end."""
        seen = set()
        for d in doubts:
            key = next((k for k in d.keys if k in self._rows and k not in seen), d.keys[0])
            seen.add(key)
            row = self._rows.get(key)
            if row is None:
                row = self._rows[key] = _Row(self, d)
                row.setStyleSheet(self._row_css)
                self.rows.addWidget(row)
            else:
                row.show_doubt(d)
        for key in [k for k in self._rows if k not in seen]:
            row = self._rows.pop(key)
            row.hide()
            self.rows.removeWidget(row)
            row.deleteLater()

    def _show_sure(self, s):
        from .modes import _colors
        sig = (tuple(s.sure), s.unnamed)
        if sig == self._sure:
            return
        self._sure = sig
        c_ = _colors()
        n = s.sure_staves
        self.sure_t.setText(plurals(tr(f"{n} portée(s) reconnue(s) sans doute"), LANG[0]))
        self.none.setText(plurals(tr(f"{s.unnamed} portée(s) sans nom imprimé, attribuée(s) d'après l'ordre du "
                                     "conducteur."), LANG[0]))
        self.none.setVisible(bool(s.unnamed))
        while self.chips.count():
            w = self.chips.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        for name, k in s.sure:
            chip = QLabel(f"{instrument_name(name) if dic.family_of(name) else name}  <span style='color:{c_['dim']}'>"
                          f"{k}</span>")
            chip.setStyleSheet(f"background:{c_['alt']};color:{c_['text']};border:1px solid {c_['border']};"
                               "border-radius:7px;padding:5px 11px;font-size:13px;")
            self.chips.addWidget(chip)
            chip.show()
        self.sure.updateGeometry()

    # ------------------------------------------------------------ images (one at a time: pages read from the disk)
    def later_image(self, label, doubt):
        self._images.append((label, doubt))
        self._image_t.start()

    def _next_image(self):
        if not self.isVisible():
            return
        if not self._images:
            self._image_t.stop()
            return
        label, doubt = self._images.pop(0)
        try:
            img = names.margin(self.win, doubt)
            if img is None:
                label.setText("—")
                return
            r = label.devicePixelRatioF()
            pm = QPixmap.fromImage(img).scaled(int((IMAGE[0] - 10) * r), int((IMAGE[1] - 10) * r), Qt.KeepAspectRatio,
                                               Qt.SmoothTransformation)
            pm.setDevicePixelRatio(r)
            label.setPixmap(pm)
        except RuntimeError:
            pass   # (row replaced in the meantime)

    def enlarge(self, doubt):
        """Page of the staves of this name, large, the staff to recognise framed."""
        d = StaffZoom(self.win, doubt, _Row._read(doubt), self)
        if d.places:
            d.exec()
        d.deleteLater()

    # ------------------------------------------------------------ answers
    def answer(self, asked):
        names.answer(self.win, asked)

    def accept_all(self):
        """The suggestion of every doubt left without an answer."""
        self.answer([(d, d.choices[0]) for d in names.unanswered(self.win) if d.choices])
