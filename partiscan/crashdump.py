"""Diagnosis of abrupt stops (invalid memory access in Qt, Windows).

1. Windows minidump: on a crash, a crash-YYYYMMDD-HHMMSS.dmp file is written to the log
   folder (dbghelp.dll, shipped with Windows). It gives the error address, the module at
   fault (Qt6Widgets, Qt6WebEngineCore…) and the native stack of each thread. The last
   three are kept.
2. Last Qt events: a ring of 256 entries (event type, target object, time to the
   millisecond) in a memory-mapped file (events.ring), which survives the stop; it is
   attached to the next crash report.

Neither has any effect outside Windows (the event ring works everywhere).
Variables: PS_NODUMP (no minidump), PS_NOEVRING (no event ring)."""
from __future__ import annotations

import datetime as _dt
import glob
import mmap
import os
import struct
import sys
import time

KEEP_DUMPS = 3
RING_SLOTS = 256
SLOT = 128
HEADER = 16

_state: dict = {"filter": None, "ring": None, "mm": None, "seq": 0, "ef": None}


# ------------------------------------------------------------------ minidump
def install_minidump(log_dir: str) -> bool:
    if sys.platform != "win32" or os.environ.get("PS_NODUMP"):
        return False
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        dbg = ctypes.WinDLL("dbghelp", use_last_error=True)

        class MINIDUMP_EXCEPTION_INFORMATION(ctypes.Structure):
            _pack_ = 4
            _fields_ = [("ThreadId", wintypes.DWORD), ("ExceptionPointers", ctypes.c_void_p),
                        ("ClientPointers", wintypes.BOOL)]

        FILTER = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)
        k32.CreateFileW.restype = wintypes.HANDLE
        k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        dbg.MiniDumpWriteDump.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.HANDLE, ctypes.c_int,
                                          ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        dbg.MiniDumpWriteDump.restype = wintypes.BOOL
        k32.SetUnhandledExceptionFilter.argtypes = [ctypes.c_void_p]
        k32.SetUnhandledExceptionFilter.restype = ctypes.c_void_p
        # stack and memory referenced by the stacks: a few MB, enough to walk the native stack and see the
        # objects near the error
        DUMP_TYPE = 0x0001 | 0x0040 | 0x1000 | 0x0004  # DataSegs, IndirectMem, ThreadInfo, HandleData
        pid = os.getpid()

        def _filter(exc_ptrs):
            try:
                stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
                path = os.path.join(log_dir, f"crash-{stamp}.dmp")
                h = k32.CreateFileW(path, 0x40000000, 0, None, 2, 0x80, None)  # GENERIC_WRITE, CREATE_ALWAYS
                if h and h != wintypes.HANDLE(-1).value:
                    info = MINIDUMP_EXCEPTION_INFORMATION(k32.GetCurrentThreadId(), exc_ptrs, False)
                    dbg.MiniDumpWriteDump(k32.GetCurrentProcess(), pid, h, DUMP_TYPE,
                                          ctypes.byref(info), None, None)
                    k32.CloseHandle(h)
                ring_mark("ARRÊT (minidump écrit)")
            except Exception:  # noqa: BLE001
                pass
            return 0  # EXCEPTION_CONTINUE_SEARCH: Windows terminates the program as before

        cb = FILTER(_filter)
        _state["filter"] = cb  # kept alive
        k32.SetUnhandledExceptionFilter(ctypes.cast(cb, ctypes.c_void_p))
        # cleanup: only the last three
        dumps = sorted(glob.glob(os.path.join(log_dir, "crash-*.dmp")), key=os.path.getmtime)
        for old in dumps[:-KEEP_DUMPS]:
            try:
                os.remove(old)
            except OSError:
                pass
        return True
    except Exception:  # noqa: BLE001
        return False


# ------------------------------------------------------- event ring
def _ring_path(log_dir: str) -> str:
    return os.path.join(log_dir, "events.ring")


def read_ring(log_dir: str) -> list[str]:
    """Ring entries (previous session), from the oldest to the most recent."""
    p = _ring_path(log_dir)
    try:
        with open(p, "rb") as f:
            data = f.read()
    except OSError:
        return []
    if len(data) < HEADER + SLOT:
        return []
    out = []
    for k in range(RING_SLOTS):
        b = data[HEADER + k * SLOT: HEADER + (k + 1) * SLOT]
        if len(b) < 8:
            break
        seq = struct.unpack("<Q", b[:8])[0]
        if seq:
            out.append((seq, b[8:].split(b"\0", 1)[0].decode("utf-8", "replace")))
    out.sort()
    return [t for _, t in out]


def _open_ring(log_dir: str):
    p = _ring_path(log_dir)
    size = HEADER + RING_SLOTS * SLOT
    with open(p, "wb") as f:
        f.write(b"\0" * size)
    f = open(p, "r+b")
    mm = mmap.mmap(f.fileno(), size)
    _state["ring"], _state["mm"] = f, mm
    return mm


def ring_mark(text: str) -> None:
    mm = _state.get("mm")
    if mm is None:
        return
    try:
        _state["seq"] += 1
        seq = _state["seq"]
        now = time.time()
        stamp = time.strftime("%H:%M:%S", time.localtime(now)) + f".{int(now * 1000) % 1000:03d}"
        line = f"{stamp} {text}".encode("utf-8", "replace")[:SLOT - 9]
        off = HEADER + (seq % RING_SLOTS) * SLOT
        mm[off:off + SLOT] = struct.pack("<Q", seq) + line + b"\0" * (SLOT - 8 - len(line))
    except Exception:  # noqa: BLE001
        pass


def install_event_ring(app, log_dir: str) -> bool:
    """Application event filter: records the useful events (mouse, keyboard, painting, timers,
    deferred deletions…) and the target object.

    Disabled by default (PS_EVRING=1 to enable it): a Python event filter on the whole
    application forces PySide to create a Python object for every Qt object that receives an
    event, including an object being destroyed, and itself caused abrupt stops (access
    violation in Qt6Core)."""
    if not os.environ.get("PS_EVRING") or os.environ.get("PS_NOEVRING"):
        return False
    try:
        from PySide6.QtCore import QEvent, QObject
        _open_ring(log_dir)
        T = QEvent.Type
        names = {}
        for nm in ("MouseButtonPress", "MouseButtonRelease", "MouseButtonDblClick", "Wheel", "KeyPress",
                   "Paint", "Timer", "DeferredDelete", "Resize", "Show", "Hide", "Close", "FocusIn",
                   "ContextMenu", "ToolTip", "Enter", "Leave", "DragEnter", "Drop", "MetaCall",
                   "GraphicsSceneMousePress", "GraphicsSceneMouseRelease", "GraphicsSceneWheel",
                   "GraphicsSceneHoverEnter", "GraphicsSceneHoverLeave", "UpdateRequest", "LayoutRequest",
                   "Polish", "ChildRemoved", "ParentChange"):
            try:
                names[int(getattr(T, nm).value)] = nm
            except Exception:  # noqa: BLE001
                pass
        # many paint events and timers: only some are recorded, the rest are counted (the last paint before
        # the stop stays visible)
        state = {"last": None, "rep": 0}

        class _Filter(QObject):
            def eventFilter(self, obj, ev):  # noqa: N802
                try:
                    t = int(ev.type().value)
                    nm = names.get(t)
                    if nm is not None:
                        try:
                            cls = type(obj).__name__
                            on = obj.objectName() if hasattr(obj, "objectName") else ""
                            if not on and cls in ("QWidget", "QWidgetWindow", "QWindow", "QOpenGLWidget"):
                                par = obj.parent() if hasattr(obj, "parent") else None
                                if par is not None:
                                    on = "dans " + type(par).__name__
                        except Exception:  # noqa: BLE001
                            cls, on = "?", ""
                        key = (nm, cls, on)
                        if key == state["last"]:
                            state["rep"] += 1
                            if state["rep"] % 20:
                                return False
                        else:
                            state["last"], state["rep"] = key, 0
                        ring_mark(f"{nm} → {cls}{('#' + on) if on else ''}"
                                  f"{(' ×' + str(state['rep'])) if state['rep'] else ''}")
                except Exception:  # noqa: BLE001
                    pass
                return False

        ef = _Filter()
        app.installEventFilter(ef)
        _state["ef"] = ef
        ring_mark("démarrage")
        return True
    except Exception:  # noqa: BLE001
        return False


def latest_dump(log_dir: str, since: float = 0.0):
    dumps = sorted(glob.glob(os.path.join(log_dir, "crash-*.dmp")), key=os.path.getmtime)
    if dumps and os.path.getmtime(dumps[-1]) >= since:
        return dumps[-1]
    return None


def dump_fault_module(path: str):
    """(module, offset, code) of the exception of a minidump, without an external library:
    header, stream directory, exception stream (6) and module list (4)."""
    try:
        with open(path, "rb") as f:
            data = f.read()
        if data[:4] != b"MDMP":
            return None
        nstreams, dir_rva = struct.unpack_from("<II", data, 8)
        streams = {}
        for k in range(nstreams):
            st, size, rva = struct.unpack_from("<III", data, dir_rva + 12 * k)
            streams[st] = (rva, size)
        if 6 not in streams or 4 not in streams:
            return None
        erva = streams[6][0]
        # MINIDUMP_EXCEPTION_STREAM: ThreadId, alignment, then MINIDUMP_EXCEPTION
        code = struct.unpack_from("<I", data, erva + 8)[0]
        addr = struct.unpack_from("<Q", data, erva + 8 + 16)[0]
        mrva = streams[4][0]
        n = struct.unpack_from("<I", data, mrva)[0]
        for k in range(n):
            o = mrva + 4 + 108 * k  # MINIDUMP_MODULE: 108 bytes
            base, size = struct.unpack_from("<QI", data, o)
            name_rva = struct.unpack_from("<I", data, o + 20)[0]
            if base <= addr < base + size:
                ln = struct.unpack_from("<I", data, name_rva)[0]
                name = data[name_rva + 4: name_rva + 4 + ln].decode("utf-16-le", "replace")
                return name.split("\\")[-1], addr - base, code
        return "?", addr, code
    except Exception:  # noqa: BLE001
        return None


def previous_gpu_crash(log_dir: str) -> bool:
    """Did the previous session stop in the web engine (Qt6WebEngineCore: compositing on the
    graphics card)? According to the minidump written since it started."""
    from .crashlog import stale_sessions   # (markers of sessions that ended abnormally)
    for marker, _pid in stale_sessions(log_dir):
        try:
            dmp = latest_dump(log_dir, os.path.getmtime(marker))
        except OSError:
            continue
        r = dump_fault_module(dmp) if dmp else None
        if r and r[0].lower().startswith("qt6webengine"):
            return True
    return False
