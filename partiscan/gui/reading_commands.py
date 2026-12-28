"""Commands of Recognition mode, shared by the button of the mode bar, the Recognition menu and the right-click
on the thumbnails: the same actions, hence the same words and the same greyed state everywhere.

They are greyed only while a menu that shows them is open: closed, their shortcuts always answer (with a message
when there is nothing to do)."""
from __future__ import annotations

from PySide6.QtCore import QObject, Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QRadioButton, QToolButton, QVBoxLayout

READING = ("page", "from", "unread", "whole")
CHECKING = ("verified", "all_verified")
# text a shortcut chosen by the user is attached to: that of the entry before it followed the selection
SHORTCUT_NAMES = {"page": "Lire ou relire les pages sélectionnées", "from": "Lire à partir de la page sélectionnée",
                  "unread": "Lire les pages non lues", "whole": "Relire toutes les pages",
                  "verified": "Page vérifiée", "all_verified": "Toutes les pages vérifiées"}
NARROW, NARROW_OTHER = 1320, 1480   # window too narrow for "Lire à partir de la page 12" in the bar (French, other
# languages: longer mode names)


def keep_name(action, name: str):
    """Name of an entry for the shortcuts chosen by the user, whatever its text becomes."""
    action.setProperty("shortcut_name", name)
    return action


def shortcut_name(action) -> str:
    from ..i18n import action_text
    return str(action.property("shortcut_name") or action_text(action).replace("&", "").split("\t")[0])


class ReadingCommands(QObject):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.acts = {}
        for key, slot in (("page", lambda: win.read_command(win._target_pages())), ("from", win.read_from_selected),
                          ("unread", win.read_unread), ("whole", self.read_whole),
                          ("verified", lambda: win.page_verified(pages=win._target_pages())),
                          ("all_verified", lambda: win.page_verified(all_pages=True))):
            a = keep_name(QAction(SHORTCUT_NAMES[key], win), SHORTCUT_NAMES[key])
            a.triggered.connect(lambda _=False, s=slot: s())
            self.acts[key] = a
        self.acts["unread"].setShortcut(QKeySequence("Ctrl+R"))
        self.acts["unread"].setShortcutContext(Qt.WindowShortcut)
        self.bar_key = "page"

    # ------------------------------------------------ texts and states
    def _later(self) -> list:
        pages = self.win._target_pages()
        first = min((p.index for p in pages), default=0)
        return [p for p in self.win.project.pages if pages and p.index >= first]

    def _to_check(self, pages) -> list:
        locked = self.win._bg_locked()
        return [p for p in pages if p.index not in locked
                and (getattr(p, "uncertain_systems", None) or getattr(p, "confirm", None))]

    def states(self) -> dict:
        """{command: (text, possible now)} for the pages selected or displayed."""
        win = self.win
        busy, locked = win.bg is not None, win._bg_locked()

        def can_read(pages):
            # (during a reading, the unread pages join the queue)
            return bool(pages) and (not busy or any(not p.read and p.index not in locked for p in pages))
        pages, later, unread = win._target_pages(), self._later(), win._pages_to_read()
        out = {"page": (win.read_label(pages) if pages else "Lire la page", can_read(pages))}
        verb = win.read_label(later).split(" ")[0]
        out["from"] = (f"{verb} à partir de la page {later[0].index + 1}" if later else "Lire à partir de la page",
                       can_read(later) and len(later) > 1)
        n = len(unread)
        out["unread"] = (f"Lire les {n} pages non lues" if n > 1 else "Lire la page non lue" if n else
                         "Lire les pages non lues", can_read(unread))
        out["whole"] = ("Relire toute la partition…", bool(win.project.score.parts) and not busy)
        n = len(pages)
        out["verified"] = (f"{n} pages vérifiées" if n > 1 else f"Page {pages[0].index + 1} vérifiée" if n else
                           "Page vérifiée", bool(self._to_check(pages)))
        n = len(self._to_check(win.project.pages))
        out["all_verified"] = ("Toutes les pages vérifiées" + (f" ({n})" if n else ""), n > 0)
        return out

    def sync(self):
        for key, (text, on) in self.states().items():
            self.acts[key].setText(text)
            self.acts[key].setEnabled(on)

    def release(self):
        """Menu closed: the shortcuts answer again."""
        if self.win.mode == "structure":
            for a in self.acts.values():
                a.setEnabled(True)

    # ------------------------------------------------ menus
    def fill(self, menu):
        """Groups "Reading" and "Checking" added to a menu."""
        from . import menus as M
        for title, keys in (("Lecture", READING), ("Vérification", CHECKING)):
            M.header(menu, title)
            for k in keys:
                menu.addAction(self.acts[k])
        menu.aboutToShow.connect(self.sync)
        menu.aboutToHide.connect(self.release)

    # ------------------------------------------------ button of the bar
    def bar_text(self) -> str:
        """Command of the button: read the page again, or read from this page when the blue button already reads
        the page."""
        states = self.states()
        blue = getattr(self.win, "blue", None)
        self.bar_key = "page"
        if blue is not None and blue.action[0] in ("read", "selection", "reread") and states["from"][1]:
            self.bar_key = "from"
        text, on = states[self.bar_key]
        self.bar_on = on
        return text

    def sync_bar(self, button):
        from ..i18n import LANG
        text = self.bar_text()
        full = text
        if self.win.width() < (NARROW if LANG[0] == "fr" else NARROW_OTHER):
            text = text.split(" ")[0]   # ("Relire", the whole text in the tooltip)
        if button.text() != text:
            button.setText(text)
        button.setToolTip(full)
        button.setEnabled(bool(self.win.project.pages))

    def bar_clicked(self, button: QToolButton):
        text = self.bar_text()
        if self.bar_on and text:
            self.acts[self.bar_key].trigger()
        else:
            button.showMenu()   # nothing to read now: the other commands

    # ------------------------------------------------ the whole score
    def read_whole(self):
        """"Read the whole score again…": keep the staves and the instruments, or start again from scratch."""
        win = self.win
        pages = list(win.project.pages)
        if not pages or not win.project.score.parts:
            return
        if win.bg is not None:
            win.statusBar().showMessage("Une reconnaissance est en cours : attendez qu'elle se termine.", 5000)
            return
        dlg = WholeScoreDialog(win, win._corrected_count([p for p in pages if p.read or p.source_dirty]),
                               win._verified_count(pages))
        if dlg.exec() != QDialog.Accepted:
            return
        if dlg.from_scratch.isChecked():
            win.restart_recognition(confirmed=True)
        else:
            win.read_command(pages, confirmed=True)


class WholeScoreDialog(QDialog):
    def __init__(self, parent, n_corrected: int, n_verified: int):
        super().__init__(parent)
        self.setWindowTitle("Relire toute la partition")
        lay = QVBoxLayout(self)
        lay.setSpacing(8)

        def choice(text, help_):
            b = QRadioButton(text)
            f = b.font()
            f.setBold(True)
            b.setFont(f)
            lay.addWidget(b)
            t = QLabel(help_)
            t.setWordWrap(True)
            t.setIndent(24)
            lay.addWidget(t)
            lay.addSpacing(6)
            return b
        self.keep = choice("Garder les portées et les instruments",
                           "Les notes de toutes les pages sont lues de nouveau.")
        self.from_scratch = choice("Tout recommencer", "Les portées et les instruments sont aussi détectés de nouveau, "
                                                       "puis à vérifier.")
        self.keep.setChecked(True)
        lost = []
        if n_corrected:
            lost.append(f"{n_corrected} mesure(s) corrigée(s) seront remplacées par la nouvelle lecture.")
        if n_verified:
            lost.append(f"{n_verified} page(s) vérifiée(s) seront de nouveau à vérifier.")
        self.lost = []
        for text in lost + ["Édition ▸ Annuler permet de revenir en arrière."]:
            t = QLabel(text)
            t.setWordWrap(True)
            lay.addWidget(t)
            self.lost.append(t)
        box = QDialogButtonBox()
        ok = box.addButton("Relire", QDialogButtonBox.AcceptRole)
        ok.setDefault(True)
        box.addButton("Annuler", QDialogButtonBox.RejectRole)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay.addWidget(box)
        self.setMinimumWidth(460)
