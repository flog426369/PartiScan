"""Audio playback of the score through the system MIDI synthesiser.

On Windows, winmm (Microsoft GS Wavetable Synth) is used directly: no extra
dependency. Elsewhere, python-rtmidi is used if it is installed."""
from __future__ import annotations

import sys
import time

from PySide6.QtCore import QObject, QTimer, Signal

from ..midi_export import performance_events, program_for


class _WinMM:
    def __init__(self):
        import ctypes
        from ctypes import POINTER, c_uint, c_void_p
        self.winmm = ctypes.WinDLL("winmm")
        self.winmm.midiOutOpen.argtypes = [POINTER(c_void_p), c_uint, c_void_p, c_void_p, c_uint]
        self.winmm.midiOutShortMsg.argtypes = [c_void_p, c_uint]
        self.winmm.midiOutReset.argtypes = [c_void_p]
        self.winmm.midiOutClose.argtypes = [c_void_p]
        self.handle = c_void_p()
        res = self.winmm.midiOutOpen(ctypes.byref(self.handle), 0xFFFFFFFF, None, None, 0)
        if res != 0:
            raise OSError(f"midiOutOpen a échoué ({res})")

    def send(self, b0, b1=0, b2=0):
        self.winmm.midiOutShortMsg(self.handle, b0 | (b1 << 8) | (b2 << 16))

    def close(self):
        self.winmm.midiOutReset(self.handle)
        self.winmm.midiOutClose(self.handle)


class _RtMidi:
    def __init__(self):
        import rtmidi
        self.out = rtmidi.MidiOut()
        if not self.out.get_ports():
            raise OSError("Aucune sortie MIDI disponible")
        self.out.open_port(0)

    def send(self, b0, b1=0, b2=0):
        self.out.send_message([b0, b1, b2] if b0 < 0xC0 or b0 >= 0xE0 else [b0, b1])

    def close(self):
        self.out.close_port()


def open_output():
    if sys.platform == "win32":
        return _WinMM()
    return _RtMidi()


class Player(QObject):
    position = Signal(list)   # ids of the notes currently playing
    finished = Signal()
    error = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.out = None
        self.timer = QTimer(self)
        self.timer.setInterval(8)
        self.timer.timeout.connect(self._tick)
        self.events = []
        self.offs = []
        self.playing = False
        self.tempo = 100.0

    def play(self, score, start_quarter: float = 0.0, tempo: float = 100.0):
        self.stop()
        try:
            if self.out is None:
                self.out = open_output()
        except Exception as e:  # noqa: BLE001
            self.error.emit(f"Lecture audio indisponible : {e}")
            return
        self.tempo = tempo
        evs, _ = performance_events(score)
        self.events = [e for e in evs if e[0] >= start_quarter - 1e-6]
        self.t0q = start_quarter
        for pi, part in enumerate(score.parts):
            ch = self._ch(pi)
            self.out.send(0xC0 | ch, program_for(part.name))
        self.start = time.perf_counter()
        self.idx = 0
        self.offs = []
        self.current = {}
        self.playing = True
        self.timer.start()

    @staticmethod
    def _ch(pi):
        ch = pi % 15
        return ch + 1 if ch >= 9 else ch

    def _tick(self):
        now_q = self.t0q + (time.perf_counter() - self.start) * self.tempo / 60.0
        changed = False
        still = []
        for (t_off, ch, pitch, nid) in self.offs:
            if t_off <= now_q:
                self.out.send(0x80 | ch, pitch, 0)
                self.current.pop(nid, None)
                changed = True
            else:
                still.append((t_off, ch, pitch, nid))
        self.offs = still
        while self.idx < len(self.events) and self.events[self.idx][0] <= now_q:
            t, pi, pitch, d, vel, nid = self.events[self.idx]
            ch = self._ch(pi)
            self.out.send(0x90 | ch, pitch & 0x7F, vel)
            self.offs.append((t + d * 0.95, ch, pitch & 0x7F, nid))
            self.current[nid] = True
            self.idx += 1
            changed = True
        if changed:
            self.position.emit(list(self.current.keys()))
        if self.idx >= len(self.events) and not self.offs:
            self.stop()
            self.finished.emit()

    def stop(self):
        self.timer.stop()
        if self.out is not None and self.playing:
            for (_, ch, pitch, _) in self.offs:
                self.out.send(0x80 | ch, pitch, 0)
            for ch in range(16):
                self.out.send(0xB0 | ch, 123, 0)
        self.offs = []
        if self.playing:
            self.playing = False
            self.position.emit([])

    def close(self):
        self.stop()
        if self.out is not None:
            try:
                self.out.close()
            except Exception:  # noqa: BLE001
                pass
            self.out = None
