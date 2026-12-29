"""Temporary: opens the real window on a Mac, clicks a menu with a real mouse event, reports what happens."""
import os, subprocess, sys, time
sys.path.insert(0, os.getcwd())
tag = sys.argv[1]
sys.argv = ["partiscan"]
from PySide6.QtCore import QSettings, QTimer, QPoint
s = QSettings("PartiScan", "PartiScan")
s.setValue("native_titlebar", "true" if "native" in tag else "false"); s.sync()
import partiscan.gui.main_window as MW
from PySide6.QtWidgets import QApplication, QMenu, QMenuBar
def shot(n): subprocess.run(["screencapture", "-x", f"diag/{tag}-{n}.png"])
def state(w, what):
    app = QApplication.instance(); mb = w.menuBar()
    print(f"[{tag}] {what}: active={w.isActiveWindow()} popup={app.activePopupWidget()} modal={app.activeModalWidget()}",
          "native", mb.isNativeMenuBar(), "mb", mb.isVisible(), mb.geometry(), "win", w.geometry(), w.windowState(),
          "visible menus", [(m.title(), m.geometry().getRect(), m.windowOpacity(), len(m.actions())) for m in app.topLevelWidgets() if isinstance(m, QMenu) and m.isVisible()],
          "tops", [(type(t).__name__, t.geometry().getRect()) for t in app.topLevelWidgets() if t.isVisible()], flush=True)
def go(w):
    mb = w.menuBar(); acts = mb.actions()
    print([(a.text(), a.isVisible(), mb.actionGeometry(a).getRect()) for a in acts], flush=True)
    for a in acts[:2]:
        a.menu().aboutToShow.connect(lambda t=a.text(): print("aboutToShow", t, time.time(), flush=True))
        a.menu().aboutToHide.connect(lambda t=a.text(): print("aboutToHide", t, time.time(), flush=True))
    state(w, "start"); shot("0")
    p = mb.mapToGlobal(mb.actionGeometry(acts[0]).center())
    steps = [lambda: subprocess.Popen(["cliclick", f"c:{p.x()},{p.y()}"]),
             lambda: (state(w, "after click"), shot("1")),
             lambda: subprocess.Popen(["cliclick", f"c:{p.x()},{p.y()}"]),
             lambda: (state(w, "after click 2"), shot("2")),
             lambda: mb.setActiveAction(acts[1]),
             lambda: (state(w, "setActiveAction"), shot("3")),
             lambda: os._exit(0)]
    for i, f in enumerate(steps): QTimer.singleShot(2500 * (i + 1), f)
orig = MW.MainWindow.show
def show(self):
    orig(self); QTimer.singleShot(12000, lambda: go(self))
MW.MainWindow.show = show
from partiscan.__main__ import main
main([])
