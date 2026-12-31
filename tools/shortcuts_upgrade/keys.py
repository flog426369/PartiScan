"""Real key presses: do personal shortcuts work before and after the Preferences? python keys.py <sources>"""
import json, os, re, subprocess, sys
here = os.path.dirname(os.path.abspath(__file__))
repo = os.path.abspath(sys.argv[1]); sys.path.insert(0, repo); os.chdir(repo)
MAC = sys.platform == "darwin"
from PySide6.QtCore import QEvent, QObject, QSettings, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from partiscan.keymap import Keymap, PRESETS
st = QSettings("PartiScan", "PartiScan")
m = dict(PRESETS["MuseScore"]); m.update(accent="K", marcato="Alt+J", tenuto="Ctrl+3")
st.setValue("keymap", Keymap(m, "MuseScore").to_json())
st.setValue("user_shortcuts", json.dumps({"button:tie": "U"}))
new = any("PgUp" in l and "_win_act" in l for l in open("partiscan/gui/main_window.py", encoding="utf-8"))
zoom = "menu:Affichage/Zoom/Agrandir la partition" if new else "menu:Affichage/Agrandir la partition"
st.setValue("menu_shortcuts", json.dumps({zoom: "Ctrl+Alt+Y"})); st.setValue("tour_offer", "false"); st.sync()
QApplication.setAttribute(Qt.AA_ShareOpenGLContexts); app = QApplication([])
from partiscan import theme, i18n
theme.apply(app, "system"); i18n.install(app, "auto")
from partiscan.gui import preferences
from partiscan.gui.main_window import MainWindow
from partiscan.musicxml_import import load_musicxml
w = MainWindow(); w.show(); w.raise_(); w.activateWindow(); QTest.qWait(4000)
src = open(os.path.join(repo, "packaging/macos/smoke_test.py")).read()
ns = {"__name__": "x"}; exec(compile(src, "s", "exec"), ns)
open("/tmp/scale.musicxml", "w").write(ns["SCALE"].format(measures=ns["_measures"]()))
got = []
h0 = w.handle_key
def hk(k, *a, **kw):
    r = w.keymap.resolve((), k, *a); got.append(r[1] if r else f"?{k!r}"); return True
w.handle_key = hk
for _, a in w._menubar_actions():
    if a.shortcut().toString() == "Ctrl+Alt+Y":
        a.triggered.connect(lambda *_: got.append("menu zoom"))
KEYS = [("K", 40, "", Qt.Key_K, Qt.NoModifier), ("U", 32, "", Qt.Key_U, Qt.NoModifier),
        ("Alt+J", 38, "option down", Qt.Key_J, Qt.AltModifier), ("Ctrl+3", 20, "command down", Qt.Key_3, Qt.ControlModifier),
        ("Ctrl+Alt+Y", 16, "command down, option down", Qt.Key_Y, Qt.ControlModifier | Qt.AltModifier)]
def press(code, mods, key, qmods):
    if not MAC:
        fw = QApplication.focusWidget() or w
        QTest.keyClick(fw.focusProxy() or fw, key, qmods); QTest.qWait(300); return
    p = subprocess.Popen(["osascript", "-e", f'tell application "System Events" to key code {code}' + (f" using {{{mods}}}" if mods else "")],
                         stderr=subprocess.PIPE, text=True)
    for _ in range(40):
        QTest.qWait(100)
        if p.poll() is not None: break
    if p.returncode: print("osascript:", p.stderr.read()[:200])
    QTest.qWait(400)
def probe(t):
    out = {}
    for name, code, mods, key, qm in KEYS:
        got.clear(); press(code, mods, key, qm); out[name] = list(got)
    fw = QApplication.focusWidget()
    print(f"{t:22}| active {w.isActiveWindow()} | focus {type(fw).__name__ if fw else None} | menu bar {w.menuBar().isVisible()} |", out, flush=True)
def click():
    if MAC:
        c = w.score_view.mapToGlobal(w.score_view.rect().center())
        subprocess.run(["osascript", "-e", f'tell application "System Events" to click at {{{c.x()}, {c.y()}}}'], capture_output=True, timeout=20)
        QTest.qWait(800)
    else:
        QTest.mouseClick(w.score_view.focusProxy() or w.score_view, Qt.LeftButton)
def prefs():
    def accept():
        d = QApplication.activeModalWidget()
        if d is None: QTimer.singleShot(500, accept); return
        d.accept()
    QTimer.singleShot(2500, accept); w.edit_preferences(); QTest.qWait(1500)
w.project.score = load_musicxml("/tmp/scale.musicxml"); w.refresh(); w.set_mode("edition", force=True); QTest.qWait(3500)
probe("score opened"); click(); probe("click on the score"); prefs(); probe("after Preferences"); click(); probe("click again")
sys.stdout.flush(); os._exit(0)
