"""Entry point: graphical interface, or command-line conversion.

    python -m partiscan                      → graphical interface
    python -m partiscan file.pdf             → opens the file in the interface
    python -m partiscan file.pdf -o x.musicxml   → conversion without the interface
"""
from __future__ import annotations

import argparse
import os
import traceback
import sys


_OWN_ENV = set()   # variables of the environment set here: not handed down to a restart


def convert(inputs, output, verbose=True):
    from .musicxml_export import save_musicxml
    from .project import Project
    from .timing import bad_timing
    pr = Project()
    try:
        for path in inputs:
            pr.import_file(path)
        warns = pr.read_pages(pr.pages, progress=(lambda a, b, m: print(m, file=sys.stderr)) if verbose else None)
        for w in warns:
            print("Remarque :", w, file=sys.stderr)
        save_musicxml(pr.score, output)
        issues = bad_timing(pr.score)
        print(f"{output} : {len(pr.score.parts)} portée(s), "
              f"{len(pr.score.parts[0].measures) if pr.score.parts else 0} mesure(s), "
              f"{len(issues)} mesure(s) au rythme incorrect.", file=sys.stderr)
    finally:
        pr.close()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="partiscan", description="Reconnaissance de partitions → MusicXML")
    ap.add_argument("fichiers", nargs="*", help="PDF, images ou projet .psproj")
    ap.add_argument("-o", "--output", help="fichier MusicXML à produire (mode sans interface)")
    args = ap.parse_args(argv)
    if args.output:
        if not args.fichiers:
            ap.error("indiquez au moins un fichier d'entrée")
        convert(args.fichiers, args.output)
        return 0
    from PySide6.QtCore import QSettings, Qt
    from PySide6.QtWidgets import QApplication
    # Score rendering (Chromium web engine): "mixte" by default (compositing on the graphics card, shapes
    # drawn by the CPU), "gpu" (everything on the graphics card, as before 0.12.4) or "logiciel" (no graphics
    # card: the safest against driver crashes, but slow).
    mode = str(QSettings("PartiScan", "PartiScan").value("score_render", "mixte"))
    # previous abrupt stop in the web engine (graphics driver): automatic switch to software rendering,
    # without the graphics card
    try:
        from . import crashdump as _CD
        from .crashlog import log_dir as _ld
        if mode != "logiciel" and _CD.previous_gpu_crash(_ld()):
            mode = "logiciel"
            QSettings("PartiScan", "PartiScan").setValue("score_render", "logiciel")
            os.environ["PS_AUTOSOFT"] = "1"
    except Exception:  # noqa: BLE001
        pass
    flags = {"gpu": "", "mixte": "--disable-gpu-rasterization",
             "logiciel": "--disable-gpu --disable-gpu-compositing"}.get(mode, "--disable-gpu-rasterization")
    if flags and "QTWEBENGINE_CHROMIUM_FLAGS" not in os.environ:
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = flags
        _OWN_ENV.add("QTWEBENGINE_CHROMIUM_FLAGS")
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication(sys.argv)
    from . import debug_mode
    debug_mode.detect()   # Ctrl held down at start-up: debug mode
    app.setApplicationName("PartiScan")
    app.setOrganizationName("PartiScan")
    app.setStyle("Fusion")
    _st = QSettings("PartiScan", "PartiScan")
    # theme and language are applied separately: a failure of the theme (other system) must not leave the
    # interface in French; any failure is written to logs/demarrage.txt
    startup_errors = []
    try:
        from . import theme as _theme
        _theme.apply(app, str(_st.value("theme", "system") or "system"), str(_st.value("accent", "") or "") or None)
    except Exception:  # noqa: BLE001 — the theme is optional
        startup_errors.append(("thème", traceback.format_exc()))
    lang_setting = str(_st.value("language", "auto") or "auto")
    try:
        from . import i18n
        i18n.install(app, lang_setting)
    except Exception:  # noqa: BLE001
        startup_errors.append(("langue", traceback.format_exc()))
    _note_startup(lang_setting, startup_errors)
    splash = None
    try:
        from . import __version__
        from .gui.splash import Splash
        scr = app.primaryScreen()
        splash = Splash(__version__, scr.devicePixelRatio() if scr else 1.0)
        splash.show()
        splash.status("Chargement…")
        app.processEvents()
    except Exception:  # noqa: BLE001 — the splash screen is optional
        splash = None
    from . import crashlog
    previous_crash = crashlog.install()
    try:
        from . import crashdump
        crashdump.install_event_ring(app, crashlog.log_dir())
    except Exception:  # noqa: BLE001
        pass
    from .gui.main_window import MainWindow
    debug_mode.detect()
    if splash:
        splash.status("Ouverture de la fenêtre…")
        app.processEvents()
    w = MainWindow()
    crashlog.set_error_callback(w.report_error)
    w.show()
    if splash:
        from PySide6.QtCore import QTimer
        QTimer.singleShot(900, lambda: splash.finish(w))
    if previous_crash:
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.information(w, "PartiScan", "PartiScan s'est fermé anormalement la dernière fois.\n\n"
                                f"Un rapport a été enregistré :\n{previous_crash}\n\n"
                                "Aide ▸ Journaux et rapports de plantage pour retrouver les rapports."
                                + ("\n\nL'arrêt venait de l'affichage de la partition par la carte graphique "
                                   "(pilote). Le rendu logiciel est maintenant activé ; il peut être changé dans "
                                   "Préférences ▸ Apparence ▸ Rendu de la partition." if os.environ.get("PS_AUTOSOFT") else ""))
    if args.fichiers:
        first = args.fichiers[0]
        if first.lower().endswith(".psproj"):
            w._open_project_path(first)
        else:
            w.import_paths([os.path.abspath(p) for p in args.fichiers])
    code = app.exec()
    _finish(code, w, crashlog)
    return code


def _stop_executors() -> None:
    """Computation threads and processes still open (parallel reading, page preparation,
    chunked engraving, background detection): stopped without waiting."""
    from concurrent.futures import Executor, ProcessPoolExecutor

    from .collection import all_objects
    try:
        from . import parallel_read
        parallel_read.shutdown_pool()
    except Exception:  # noqa: BLE001
        pass
    for ex in [o for o in all_objects() if isinstance(o, Executor)]:
        try:
            # (processes recorded before shutdown, which forgets the list)
            procs = list((getattr(ex, "_processes", None) or {}).values()) \
                if isinstance(ex, ProcessPoolExecutor) else []
            ex.shutdown(wait=False, cancel_futures=True)
            for pr in procs:
                pr.terminate()
        except Exception:  # noqa: BLE001
            pass


def _note_startup(lang_setting: str, errors: list) -> None:
    """logs/demarrage.txt: language chosen at start-up (setting, system languages) and errors of the theme
    or of the language, for a report from another system (macOS, Linux)."""
    try:
        import datetime
        import platform
        from PySide6.QtCore import QLocale
        from . import crashlog, i18n, mac_language
        d = crashlog.log_dir()
        os.makedirs(d, exist_ok=True)
        loc = QLocale.system()
        lines = [f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} — {platform.platform()} — Python {platform.python_version()}",
                 f"langue : réglage={lang_setting!r} PS_LANG={os.environ.get('PS_LANG', '')!r} "
                 f"système={loc.name()} {list(loc.uiLanguages())} macOS={mac_language.preferred_languages()} → {i18n.LANG[0]}{' (GB)' if i18n.GB[0] else ''}"]
        for what, tb in errors:
            lines.append(f"ERREUR ({what}) :\n{tb}")
        with open(os.path.join(d, "demarrage.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    except Exception:  # noqa: BLE001
        pass


def restart_command(path=None) -> list:
    """Command that starts PartiScan again as it was started, with the project instead of the files given then."""
    start = sys.argv[0] if sys.argv else ""
    if getattr(sys, "frozen", False):
        cmd = [sys.executable]
    elif os.path.basename(start) == "run_partiscan.py" and os.path.exists(start):
        cmd = [sys.executable, os.path.abspath(start)]
    else:
        cmd = [sys.executable, "-m", "partiscan"]
    return cmd + ([path] if path else [])


def relaunch(path=None) -> None:
    """New process, independent of this one (settings already written)."""
    import subprocess
    env = {k: v for k, v in os.environ.items() if k not in _OWN_ENV and k != "PS_AUTOSOFT"}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"   # packaged application: a new instance, not a child of this one
    kw = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if not getattr(sys, "frozen", False):   # the package is found from any folder
        env["PYTHONPATH"] = os.pathsep.join([root] + [p for p in env.get("PYTHONPATH", "").split(os.pathsep) if p])
    subprocess.Popen(restart_command(path), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, close_fds=True, **kw)


def _leave(code: int) -> None:
    """Immediate end of the process. On Windows, os._exit still runs the end code of every loaded library:
    PySide6 crashed there at each closing (minidump written), and sometimes the process stayed for good, without a
    window, keeping its memory. TerminateProcess runs none of it; everything is already saved."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            k32 = ctypes.WinDLL("kernel32")
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            k32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
            k32.TerminateProcess(k32.GetCurrentProcess(), code & 0xFFFFFFFF)
        except Exception:  # noqa: BLE001
            pass
    os._exit(code)


def _finish(code: int, w, crashlog) -> None:
    """End of the interface. Letting Python destroy the Qt objects itself (windows, web engine,
    computation threads) in an arbitrary order sometimes made PartiScan crash when quitting
    (access violation in Qt6Core, minidumps of December 2026). The settings are saved, the
    tasks stopped, then the process exits directly (_leave), without this destruction
    phase. PS_NORMALEXIT=1 restores Python's usual exit."""
    try:
        crashlog.log("fermeture : enregistrement des réglages et arrêt des tâches")
        pr = getattr(w, "project", None)
        if pr is not None:
            pr.close()   # temporary working folder (already removed if the window was closed)
        from PySide6.QtCore import QSettings
        for st in (getattr(w, "settings", None), QSettings("PartiScan", "PartiScan")):
            if st is not None:
                st.sync()
        _stop_executors()
    except Exception:  # noqa: BLE001
        pass
    crashlog.shutdown()
    if getattr(w, "restart_wanted", False):
        try:
            relaunch(getattr(w, "restart_path", None))
        except Exception:  # noqa: BLE001 — closed anyway: PartiScan is started again by hand
            traceback.print_exc()
    if os.environ.get("PS_NORMALEXIT"):
        return
    try:
        import logging
        logging.shutdown()
        for f in (sys.stdout, sys.stderr):
            if f is not None:
                f.flush()
    except Exception:  # noqa: BLE001
        pass
    _leave(int(code or 0))


if __name__ == "__main__":
    sys.exit(main())
