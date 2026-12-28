"""Help menu: the entry that opens the public page of the project."""
from PySide6.QtGui import QDesktopServices

from partiscan import i18n_catalog, third_party
from partiscan.gui.main_window import MainWindow


def test_project_page_opens_the_public_address(monkeypatch):
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toString()) or True)
    MainWindow.open_project_page(None)
    assert opened == [third_party.SOURCE_URL] and opened[0].startswith("https://github.com/")


def test_entry_is_in_the_help_menu_and_translated():
    import inspect
    src = inspect.getsource(MainWindow)
    assert 'self._act(h, "Page du projet sur GitHub", self.open_project_page)' in src
    line = [x for x in open(i18n_catalog.__file__, encoding="utf-8") if x.startswith("Page du projet sur GitHub|")]
    assert len(line) == 1 and line[0].count("|") == 3
