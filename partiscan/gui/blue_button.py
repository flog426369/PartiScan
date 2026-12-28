"""Blue button, at the same place in every mode (with the state of the displayed page when the Score panel,
which shows it, is hidden): the button always offers the next action (page_state.next_action). A text ending
with ▸ changes mode, and does nothing else."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from .. import page_state as PS
from ..i18n import tr


class BlueButton(QWidget):
    def __init__(self, win, parent=None):
        super().__init__(parent)
        from .modes import _colors, _tool_button
        self.win = win
        self.action = ("none", None)
        self.act = None      # action of the toolbar that holds it
        self._seen = None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 0, 6, 0)
        lay.setSpacing(6)
        self.badge = QLabel()
        self.badge.setFixedSize(30, 30)
        self.label = QLabel()
        self.label.setStyleSheet(f"color:{_colors()['bar_fg']};font-size:13px;")
        self.button = _tool_button("", None, "", primary=True)
        self.button.setFocusPolicy(Qt.NoFocus)
        self.button.clicked.connect(lambda: self.trigger())
        for w in (self.badge, self.label, self.button):
            lay.addWidget(w)
        self.hide()

    # ------------------------------------------------ what is shown
    def refresh(self, states: dict | None = None):
        from .pages_panel import NO_BADGE, legend_pixmap
        win = self.win
        states = win.page_states() if states is None else states
        page = win.current_page
        cur = page.index if page is not None else -1
        busy = win.bg is not None
        sel = win._selected_pages()
        mode = getattr(win, "mode", "")
        self.action = act = PS.next_action(mode, states, cur, busy=busy, has_score=bool(win.project.score.parts),
                                           selection=len(sel))
        st = states.get(cur)
        room = win.width() >= 1700   # narrow window: the badge alone (its name in the tooltip)
        text, tip = self._texts(act, sel, busy, room)
        alone = win.pages_dock.isHidden()   # (no Score panel to say the state of the page)
        shown = st is not None and st.key not in NO_BADGE and alone and mode in ("source", "structure", "edition")
        sig = (act, st.key if st else "", st.count if st else 0, text, tip, room, mode, shown)
        if mode == "structure":
            win.reading.sync_bar(win.structure_pane.read_b)
        if sig == self._seen:
            return
        self._seen = sig
        # (in a toolbar, only the action shows or hides its widget)
        (self.act or self).setVisible(act[0] != "none" or shown)
        if st is not None:
            self.badge.setPixmap(legend_pixmap(win.page_delegate, st.key, count=st.count))
            why = [tr(st.label)] + ["• " + tr(r) for r in st.reasons]
            for k, _n, more in st.more:
                why += [tr(PS.LABELS[k])] + ["• " + tr(r) for r in more]
            if busy and st.key in PS.LOCKED:
                why.append(tr("À traiter à la fin de la lecture"))
            self.badge.setToolTip("\n".join(why))
            self.label.setToolTip("\n".join(why))
            self.label.setText(st.label)
        self.badge.setVisible(shown)
        self.label.setVisible(shown and room)
        self.button.setVisible(act[0] != "none")
        self.button.setEnabled(act[0] != "wait")
        self.button.setText(text)
        self.button.setToolTip(tip)

    def _texts(self, act, sel, busy, room) -> tuple:
        from .modes import MODE_LABELS
        win = self.win
        key, arg = act
        if key == "mode":
            return tr(MODE_LABELS[arg]) + " ▸", ("Rien à traiter ici : passer à l'export" if arg == "export" else
                                                 "Cette page se traite dans ce mode")
        if key == "selection":
            n = win._corrected_count([p for p in sel if p.read or p.source_dirty])
            return win.read_label(sel), (f"{n} mesure(s) corrigée(s) seront remplacées" if n else
                                         "Lire les pages sélectionnées dans le volet Partition")
        if key == "read":
            n = len(win._pages_to_read())
            return win.read_n_label(n), ("Les pages non lues rejoignent la file de lecture" if busy else
                                         "Lire les pages non lues")
        if key == "page":
            return ("Page suivante à traiter" if room else "Page suivante"), f"Page suivante à traiter : {arg + 1}"
        return {
            "image": ("Image correcte ✓", "Accepter l'image de cette page (ou des pages sélectionnées) telle "
                                          "qu'elle est"),
            "confirm": ("Valider et suivant", "Les portées et les instruments de ce système sont justes : valider et "
                                              "passer au système suivant à vérifier"),
            "reread": ("Relire la page", "Relire la page pour tenir compte de ce qui a changé"),
            "issue": ("Erreur suivante", "Aller à l'erreur suivante de cette page, puis des autres"),
            "wait": ("Lecture en cours…", "Rien d'autre à traiter pendant la lecture"),
        }.get(key, ("", ""))

    # ------------------------------------------------ click
    def trigger(self):
        if not self.win.leave_settings():
            return
        self.refresh()
        win, (key, arg) = self.win, self.action
        if key == "mode":
            win.set_mode(arg)
        elif key == "page":
            win.show_page(win.project.pages[arg])
        elif key == "selection":
            win.read_command()
        elif key == "image":
            win.accept_image()
        elif key == "confirm":
            win.confirm_page()
        elif key == "reread":
            win.reread_changed_page()
        elif key == "issue":
            win.next_issue_of_page()
        elif key == "read":
            if win.bg is not None:
                win.read_command(win._pages_to_read())
            else:
                win.structure_launch()
