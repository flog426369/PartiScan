"""Analysis of a PartiScan Windows minidump (crash-*.dmp).

Shows the exception code, the faulting address and its module (+ offset), then an
approximate stack of the faulting thread: the return addresses found in its stack that
fall inside a loaded module (Qt6Widgets.dll+0x1234…). Without symbols, this is enough to
know which library is at fault (original view, web engine…).

    python tools/analyze_dump.py logs/crash-20261109-214042.dmp [depth]
Requires the "minidump" package (pip install minidump)."""
import logging
import sys

logging.disable(logging.CRITICAL)  # the reader complains about memory areas missing from the minidump

from minidump.minidumpfile import MinidumpFile


def main(path, depth=40):
    md = MinidumpFile.parse(path)
    mods = sorted(((m.baseaddress, m.baseaddress + m.size, m.name.split("\\")[-1]) for m in md.modules.modules))

    def where(a):
        for b, e, n in mods:
            if b <= a < e:
                return f"{n}+0x{a - b:x}"
        return None

    exc = md.exception.exception_records[0] if md.exception else None
    if exc is None:
        print("pas d'exception enregistrée")
        return
    er = exc.ExceptionRecord
    code = er.ExceptionCode_raw if hasattr(er, "ExceptionCode_raw") else er.ExceptionCode
    print(f"exception {code}  adresse 0x{er.ExceptionAddress:x}  → {where(er.ExceptionAddress)}")
    if getattr(er, "ExceptionInformation", None):
        info = er.ExceptionInformation
        if len(info) >= 2:
            print(f"  accès {'écriture' if info[0] == 1 else 'lecture' if info[0] == 0 else info[0]} "
                  f"à l'adresse 0x{info[1]:x}")
    tid = exc.ThreadId
    print(f"thread {tid}")
    reader = md.get_reader()
    th = next((t for t in md.threads.threads if t.ThreadId == tid), None)
    if th is None:
        return
    sp = th.Stack.StartOfMemoryRange
    size = th.Stack.MemoryLocation.DataSize
    # the stack pointer at the time of the stop (x64 context: Rsp)
    start = sp
    try:
        # CPU context AT THE TIME OF THE EXCEPTION (not the one when the minidump was written): x64 CONTEXT,
        # Rsp at 0x98, Rip at 0xF8
        loc = exc.ThreadContext
        with open(path, "rb") as f:
            f.seek(loc.Rva)
            raw = f.read(loc.DataSize)
        rsp = int.from_bytes(raw[0x98:0xA0], "little")
        rip = int.from_bytes(raw[0xF8:0x100], "little")
        print(f"  rip → {where(rip)}")
        if sp <= rsp < sp + size:
            start = rsp
    except Exception as ex:  # noqa: BLE001
        print("  (contexte de l'exception illisible :", ex, ")")
    data = reader.read(start, sp + size - start)
    seen = 0
    for k in range(0, len(data) - 7, 8):
        a = int.from_bytes(data[k:k + 8], "little")
        w = where(a)
        if w and not w.lower().startswith(("python3", "ntdll", "kernel")) or (w and seen < 3):
            print("  ", w)
            seen += 1
            if seen >= depth:
                break


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 40)
