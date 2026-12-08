"""Command-line learning (batch processing).

  python tools/learn.py reference score.pdf score.musicxml [--style moderne|ancienne]
                                  [--quality auto|numérique|bon|moyen|faible] [--kind auto|part|score]
                                  [--tune MINUTES]
  python tools/learn.py tune "part|moderne|bon" [--minutes 15]
  python tools/learn.py list
  python tools/learn.py export file.pslearn
  python tools/learn.py import file.pslearn [--replace-params]

The learning folder is the application's one (or PARTISCAN_LEARNING_DIR)."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan import learning as L  # noqa: E402
from partiscan.quality import profile_label  # noqa: E402


def opt(name, default):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def progress(a, b, m=""):
    if m:
        print("  ", m, flush=True)


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    cmd = sys.argv[1]
    if cmd == "reference":
        from partiscan.gui.learning_dialogs import describe_reference_result, learn_reference_task
        pdf, xml = sys.argv[2], sys.argv[3]
        tune = "--tune" in sys.argv
        res = learn_reference_task(pdf, xml, opt("--kind", "auto"), opt("--style", "moderne"),
                                   opt("--quality", "auto"), tune, float(opt("--tune", 15)) * 60,
                                   progress=progress, cancelled=lambda: False)
        print(describe_reference_result(res))
    elif cmd == "tune":
        t = L.optimize_params(sys.argv[2], None, progress=progress, budget_s=float(opt("--minutes", 15)) * 60)
        print(t)
    elif cmd == "list":
        print("Dossier :", L.store_dir())
        for k in L.list_profiles():
            print(f"- {profile_label(k)} [{k}] : {L.get_profile(k).summary()}")
    elif cmd == "export":
        print(L.export_learning(sys.argv[2]), "profil(s) exporté(s)")
    elif cmd == "import":
        print("\n".join(L.import_learning(sys.argv[2], "--replace-params" in sys.argv)))
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
