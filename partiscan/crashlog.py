"""Operation log and crash reports.

Everything is written to PartiScan's "logs" folder (next to the "partiscan" folder):
- partiscan.log: session messages (Python errors, Qt warnings);
- actions.log: the user's last actions (clicks, keys, commands), written as they happen to
  survive an abrupt crash;
- crash-YYYYMMDD-HHMMSS.txt: one report per crash (Python error, or abrupt stop detected at
  the next launch), with the call stack, the versions and the last actions.

An abrupt crash (QtWebEngine, graphics driver…) does not let Python write anything:
faulthandler then writes the stack of all threads to faulthandler.log, and the session
marker, left in place, reports the abnormal stop at the next launch."""
from __future__ import annotations

import collections
import datetime as _dt
import faulthandler
import os
import platform
import re
import sys
import threading
import traceback

_state = {"dir": None, "log": None, "actions": None, "fault": None, "installed": False, "on_error": None}
_crumbs: collections.deque = collections.deque(maxlen=300)
_lock = threading.Lock()
MAX_LOG = 2_000_000


def log_dir() -> str:
    if _state["dir"]:
        return _state["dir"]
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cands = [os.path.join(root, "logs")]
    if sys.platform == "darwin":
        # never write inside PartiScan.app (it would break its signature): ~/Library/Logs/PartiScan
        if getattr(sys, "frozen", False):
            cands = []
        cands.append(os.path.join(os.path.expanduser("~"), "Library", "Logs", "PartiScan"))
    else:
        base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
        cands.append(os.path.join(base, "PartiScan", "logs"))
    for d in cands:
        try:
            os.makedirs(d, exist_ok=True)
            test = os.path.join(d, ".w")
            with open(test, "w") as f:
                f.write("x")
            os.remove(test)
            _state["dir"] = d
            return d
        except OSError:
            continue
    _state["dir"] = cands[-1]
    return _state["dir"]


def _now() -> str:
    return _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _open_rotating(name: str):
    path = os.path.join(log_dir(), name)
    try:
        if os.path.exists(path) and os.path.getsize(path) > MAX_LOG:
            old = path + ".1"
            if os.path.exists(old):
                os.remove(old)
            os.replace(path, old)
    except OSError:
        pass
    return open(path, "a", encoding="utf-8", buffering=1)


def versions() -> str:
    lines = []
    try:
        from . import __version__
        lines.append(f"PartiScan {__version__}")
    except Exception:  # noqa: BLE001
        pass
    lines.append(f"Python {sys.version.split()[0]} — {platform.platform()}")
    try:
        import PySide6
        from PySide6 import QtCore
        lines.append(f"PySide6 {PySide6.__version__} — Qt {QtCore.qVersion()}")
    except Exception:  # noqa: BLE001
        pass
    try:
        import verovio
        lines.append(f"Verovio {verovio.toolkit().getVersion()}")
    except Exception:  # noqa: BLE001
        pass
    lines.append("Rendu de la partition : " + (os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS") or "carte graphique"))
    return "\n".join(lines)


def log(msg: str) -> None:
    f = _state["log"]
    if f is None:
        return
    with _lock:
        try:
            f.write(f"{_now()} {msg}\n")
        except Exception:  # noqa: BLE001
            pass


def breadcrumb(msg: str) -> None:
    """User action (kept in memory and written to actions.log; also in the ring of the last
    events, to place them in time)."""
    try:
        from . import crashdump as _CD
        _CD.ring_mark("· " + msg)
    except Exception:  # noqa: BLE001
        pass
    line = f"{_now()} {msg}"
    _crumbs.append(line)
    f = _state["actions"]
    if f is not None:
        with _lock:
            try:
                f.write(line + "\n")
            except Exception:  # noqa: BLE001
                pass


def write_report(title: str, body: str) -> str:
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    path = os.path.join(log_dir(), f"crash-{stamp}.txt")
    k = 1
    while os.path.exists(path):
        path = os.path.join(log_dir(), f"crash-{stamp}-{k}.txt")
        k += 1
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"{title}\n{'=' * len(title)}\n{_now()}\n\n{versions()}\n\n{body}\n\n")
        f.write("Dernières actions\n-----------------\n" + "\n".join(_crumbs) + "\n")
    log(f"rapport écrit : {path}")
    return path


def _excepthook(etype, value, tb):
    text = "".join(traceback.format_exception(etype, value, tb))
    log("ERREUR\n" + text)
    try:
        sys.__stderr__ and sys.__stderr__.write(text)
    except Exception:  # noqa: BLE001
        pass
    if issubclass(etype, KeyboardInterrupt):
        return
    path = write_report("Erreur Python", text)
    cb = _state["on_error"]
    if cb is not None:
        try:
            cb(str(value) or etype.__name__, path)
        except Exception:  # noqa: BLE001
            pass


def _thread_hook(args):
    _excepthook(args.exc_type, args.exc_value, args.exc_traceback)


class _Tee:
    """stdout / stderr to the log (pythonw has no console)."""

    def __init__(self, stream, prefix):
        self.stream, self.prefix = stream, prefix

    def write(self, s):
        if s and s.strip():
            log(self.prefix + s.rstrip())
        if self.stream is not None:
            try:
                self.stream.write(s)
            except Exception:  # noqa: BLE001
                pass

    def flush(self):
        if self.stream is not None:
            try:
                self.stream.flush()
            except Exception:  # noqa: BLE001
                pass


def _last_activity(*paths: str) -> float:
    """Time of the last write to the session logs (0: unknown)."""
    t = 0.0
    for p in paths:
        try:
            t = max(t, os.path.getmtime(p))
        except OSError:
            pass
    return t


def _boot_time() -> float:
    """Time of the last Windows boot (0: unknown)."""
    if sys.platform != "win32":
        return 0.0
    try:
        import ctypes
        import time
        f = ctypes.windll.kernel32.GetTickCount64
        f.restype = ctypes.c_ulonglong
        return time.time() - f() / 1000.0
    except Exception:  # noqa: BLE001
        return 0.0


def _external_stop_hint(last_activity: float) -> str:
    out = []
    if last_activity:
        out.append("Dernière activité enregistrée : "
                   + _dt.datetime.fromtimestamp(last_activity).strftime("%Y-%m-%d %H:%M:%S"))
    boot = _boot_time()
    if boot and last_activity and boot > last_activity:
        out.append("Windows a démarré depuis ("
                   + _dt.datetime.fromtimestamp(boot).strftime("%Y-%m-%d %H:%M")
                   + ") : PartiScan était encore ouvert à l'arrêt de l'ordinateur.")
    return "\n".join(out)


def _pid_alive(pid: int, since: float) -> bool:
    """Is process pid still running (and did it start before since + 2 min, so as not to
    confuse it with another program that would have taken that number)?"""
    if pid <= 0 or pid == os.getpid():
        return False
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            k32 = ctypes.windll.kernel32
            h = k32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                return False
            try:
                code = wintypes.DWORD()
                if not k32.GetExitCodeProcess(h, ctypes.byref(code)) or code.value != 259:  # STILL_ACTIVE
                    return False
                c, e, kt, ut = (wintypes.FILETIME() for _ in range(4))
                if k32.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(kt), ctypes.byref(ut)):
                    t = ((c.dwHighDateTime << 32) | c.dwLowDateTime) / 1e7 - 11644473600.0
                    return t <= since + 120
                return True
            finally:
                k32.CloseHandle(h)
        except Exception:  # noqa: BLE001
            return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _lock_pid(path: str) -> int:
    try:
        with open(path, encoding="utf-8") as f:
            m = re.search(r"pid (\d+)", f.read())
        return int(m.group(1)) if m else 0
    except (OSError, ValueError):
        return 0


def stale_sessions(d: str) -> list:
    """Markers of sessions that ended abnormally: [(path, pid)]. The markers of a PartiScan
    still open (another instance) are left aside."""
    out = []
    try:
        names = sorted(n for n in os.listdir(d) if n.startswith("session-") and n.endswith(".lock"))
    except OSError:
        return out
    for n in names:
        path = os.path.join(d, n)
        pid = _lock_pid(path)
        try:
            since = os.path.getmtime(path)
        except OSError:
            continue
        if _pid_alive(pid, since):
            continue
        out.append((path, pid))
    return out


def _report_stale(d: str, marker: str, opid: int):
    """Report on a session that ended abnormally (marker left in place). Returns its path if
    there was a real crash (to be reported to the user), otherwise None."""
    fault_path = os.path.join(d, f"faulthandler-{opid}.log")
    actions_path = os.path.join(d, f"actions-{opid}.log")
    try:
        return _report_stale_body(d, marker, fault_path, actions_path)
    finally:
        for pth in (marker, fault_path):
            try:
                os.remove(pth)
            except OSError:
                pass
        try:
            os.replace(actions_path, os.path.join(d, "actions.log.prev"))
        except OSError:
            pass


def _report_stale_body(d, marker, fault_path, actions_path):
    # the previous session did not end normally
    body = ""
    evidence = False   # Python stack or minidump: real crash (otherwise a stop coming from outside)
    last_activity = _last_activity(actions_path, marker) or _last_activity(os.path.join(d, "partiscan.log"))
    try:
        with open(marker, encoding="utf-8") as f:
            body += "Session commencée : " + f.read().strip() + "\n\n"
    except OSError:
        pass
    try:
        with open(fault_path, encoding="utf-8", errors="replace") as f:
            ft = f.read().strip()
        evidence = evidence or bool(ft)
        body += "Pile au moment de l'arrêt (faulthandler)\n" + (ft or "(vide : arrêt sans erreur détectable)")
    except OSError:
        body += "(pas de pile enregistrée)"
    try:
        from . import crashdump as _CD
        try:
            since = os.path.getmtime(marker)
        except OSError:
            since = 0.0
        dmp = _CD.latest_dump(d, since)
        evidence = evidence or bool(dmp)
        body += ("\n\nMinidump Windows : " + os.path.basename(dmp)) if dmp else \
            "\n\n(pas de minidump pour cet arrêt)"
        if dmp:
            fm = _CD.dump_fault_module(dmp)
            if fm:
                body += f"\nErreur dans {fm[0]} + 0x{fm[1]:x} (code 0x{fm[2]:08X})"
        if os.environ.get("PS_AUTOSOFT"):
            body += ("\nL'arrêt vient du moteur d'affichage de la partition (carte graphique) : le rendu "
                     "logiciel est activé (Préférences ▸ Apparence ▸ Rendu de la partition).")
        ring = _CD.read_ring(d)
        if ring:
            body += "\n\nDerniers événements Qt (du plus ancien au plus récent)\n" + "\n".join(ring[-80:])
    except Exception:  # noqa: BLE001
        pass
    try:
        with open(actions_path, encoding="utf-8", errors="replace") as f:
            last = f.read().splitlines()[-200:]
        _crumbs.extend(last)
    except OSError:
        pass
    if evidence:
        return write_report("Arrêt brutal de la session précédente", body)
    else:
        # neither stack nor minidump: PartiScan did not crash, it was stopped from outside (Windows shutdown
        # or restart, remote PC switched off, logoff, Task Manager…). Report written for the record, without a
        # warning.
        why = _external_stop_hint(last_activity)
        write_report("Fin inattendue de la session précédente (sans plantage)",
                     "PartiScan n'a signalé aucune erreur : il a été arrêté de l'extérieur "
                     "(arrêt, redémarrage ou mise en veille prolongée de Windows, PC à distance "
                     "éteint, fermeture de session, Gestionnaire des tâches…).\n" + why + "\n\n" + body)
    _crumbs.clear()
    return None


def install() -> str | None:
    """To be called when the interface starts. Returns the path of a report if the previous
    session stopped abruptly."""
    if _state["installed"]:
        return None
    _state["installed"] = True
    d = log_dir()
    previous = None
    pid = os.getpid()
    # one marker, one stack and one action log per instance: several PartiScan windows open at the same time
    # no longer take each other for a crashed session
    marker = os.path.join(d, f"session-{pid}.lock")
    fault_path = os.path.join(d, f"faulthandler-{pid}.log")
    actions_path = os.path.join(d, f"actions-{pid}.log")
    for lock, opid in stale_sessions(d):
        rep = _report_stale(d, lock, opid)
        previous = previous or rep
        _crumbs.clear()
    _state["log"] = _open_rotating("partiscan.log")
    _state["actions"] = open(actions_path, "w", encoding="utf-8", buffering=1)
    _state["fault"] = open(fault_path, "w", encoding="utf-8")
    faulthandler.enable(file=_state["fault"], all_threads=True)
    try:
        from . import crashdump as _CD
        _CD.install_minidump(d)
    except Exception:  # noqa: BLE001
        pass
    with open(marker, "w", encoding="utf-8") as f:
        f.write(f"{_now()} pid {os.getpid()}")
    log("—— démarrage ——\n" + versions())
    sys.excepthook = _excepthook
    threading.excepthook = _thread_hook
    sys.stdout = _Tee(sys.stdout, "[sortie] ")
    sys.stderr = _Tee(sys.stderr, "[erreur] ")
    try:
        from PySide6.QtCore import QtMsgType, qInstallMessageHandler

        def qt_handler(mode, ctx, message):
            if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
                tag = {QtMsgType.QtWarningMsg: "Qt avertissement", QtMsgType.QtCriticalMsg: "Qt critique",
                       QtMsgType.QtFatalMsg: "Qt FATAL"}[mode]
                log(f"[{tag}] {message}")
                if mode == QtMsgType.QtFatalMsg:
                    write_report("Erreur fatale Qt", message)
        qInstallMessageHandler(qt_handler)
    except Exception:  # noqa: BLE001
        pass
    return previous


def shutdown() -> None:
    """Normal end: the session marker is removed."""
    log("—— fin normale ——")
    d, pid = log_dir(), os.getpid()
    try:
        faulthandler.disable()
    except Exception:  # noqa: BLE001
        pass
    for k in ("fault", "actions"):
        try:
            _state[k] and _state[k].close()
        except Exception:  # noqa: BLE001
            pass
        _state[k] = None
    for name in (f"session-{pid}.lock", f"faulthandler-{pid}.log"):
        try:
            os.remove(os.path.join(d, name))
        except OSError:
            pass
    try:   # action log of the last finished session, for the help
        os.replace(os.path.join(d, f"actions-{pid}.log"), os.path.join(d, "actions.log.prev"))
    except OSError:
        pass


def set_error_callback(cb) -> None:
    """cb(message, report path): warn the user in the interface."""
    _state["on_error"] = cb
