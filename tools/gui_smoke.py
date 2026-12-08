"""Interface smoke test (offscreen): import, reading, editing, screenshots."""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
app = QApplication(sys.argv)
# no modal boxes during the test
QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.Ok)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)

from partiscan.gui import layout_dialogs  # noqa: E402
from partiscan.gui.main_window import MainWindow  # noqa: E402
from PySide6.QtWidgets import QDialog  # noqa: E402

# instruments window: accepted as is; context menus: built without being shown
_shown = []
layout_dialogs.InstrumentsDialog.exec = lambda self: (_shown.append(self.result_layout()), QDialog.Accepted)[1]
from partiscan.gui import dialogs as _dlg  # noqa: E402
_dlg.ask_start = lambda *a, **k: (_shown.append(("début", a[1], a[2], a[3])), None)[1]
_dlg.ask_page_range = lambda parent, n, *a, **k: (1, n)
from partiscan.gui import rules_dialogs as _rd  # noqa: E402
_real_ask_objects = _rd.ask_objects


def _ask_objects(parent, name, rules):
    from partiscan import dictionaries as dic
    entry, _, _ = dic.match_instrument(name or "")
    _shown.append(("objets", name, sorted(rules.allowed(entry))))
    return rules.allowed(entry), entry, False, False, False


_rd.ask_objects = _ask_objects

out = sys.argv[2] if len(sys.argv) > 2 else "/tmp"


def pump(sec):
    t = time.time()
    while time.time() - t < sec:
        app.processEvents()
        time.sleep(0.02)


w = MainWindow()
w._popup = lambda menu: _shown.append(("menu", len(menu.actions())))
w.resize(1600, 1000)
w.show()
pump(2)
w.import_paths([sys.argv[1]])
t = time.time()
while w.worker is not None and time.time() - t < 120:
    pump(0.2)
pump(3)
sc = w.project.score
print("type", sc.kind, "parties", len(sc.parts), "mesures", len(sc.parts[0].measures), "mesures fausses",
      len(w.issues))
print("objets :", [x for x in _shown if x[0] == "objets"])
if _shown and _shown[0][0] in ("score", "part"):
    print("instruments validés :", [sp.full_name() for sp in _shown[0][1]][:8])
w.grab().save(os.path.join(out, "gui_1.png"))
# selection and keyboard editing
first = sc.parts[0].measures[1].events[0]
w.select(first.element_ids()[0])
pump(1)
w.handle_key("ArrowUp", "", False, False, False)
w.handle_key("4", "Digit4", False, False, False)
w.handle_key("+", "", False, False, False)
pump(2)
loc = w.editor.current()
print("après édition :", loc[2].label())
w.goto_issue(1)
pump(2)
w.grab().save(os.path.join(out, "gui_2.png"))
w.undo()
pump(1)
print("après annulation :", w.editor.current()[2].label() if w.editor.current() else None)
# palette: dynamic, hairpin, text; context menu; Alt+click
ev = next(e for m in sc.parts[0].measures for e in m.events if not e.is_rest)
w.select(ev.element_ids()[0])
w._keypad_action("dyn_mf")
w.wedge("crescendo")
nxt = w.editor.neighbour(1)
w.select(nxt)
w.wedge("crescendo")
w.run(w.editor.add_text, "tempo", "Allegro", "relatif", 132)
w.context_menu()
print("indications :", [d.label() for _, d in w.editor.attached_directions(ev)], "menu", _shown[-1])
w.select(ev.element_ids()[0])
w.duplicate_to(0, 2, 6, None)
print("copie :", w.editor.current()[2].label())
pump(2)
w.grab().save(os.path.join(out, "gui_3.png"))
# learning: correction of a rest then integration into the profile (temporary store)
import tempfile  # noqa: E402
os.environ["PARTISCAN_LEARNING_DIR"] = tempfile.mkdtemp()
rest = next(e for m in sc.parts[0].measures for e in m.events if e.is_rest and e.bbox and not e.measure_rest)
w.select(rest.id)
w.run(w.editor.set_duration, "16th" if rest.duration_type != "16th" else "eighth")
w._update_learning_menu()
print("menu :", w.learn_corr_act.text())
QMessageBox.information = staticmethod(lambda *a, **k: _shown.append(("info", a[2] if len(a) > 2 else "")))
w.learn_corrections()
print("apprentissage :", str(_shown[-1][1])[:90].replace("\n", " "))
w.project.save(os.path.join(out, "test.psproj"))
w.project.modified = False
w.close()
print("OK")
