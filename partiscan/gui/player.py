"""Audio playback of the score.

Main path: the score is performed (playback.perform: repeats, concert pitch, tempos, dynamics,
articulations…), synthesised with a SoundFont by TinySoundFont (audio.Renderer) and sent to the
default audio output by Qt Multimedia (QAudioSink, in its own thread so that an engraving or a
reading does not interrupt the sound). The position heard (QAudioSink.processedUSecs) drives the
highlighting of the notes played.

Without TinySoundFont or without a SoundFont, the system MIDI synthesiser is used as before
(Windows: winmm, Microsoft GS Wavetable Synth; elsewhere python-rtmidi if installed)."""
from __future__ import annotations

import bisect
import sys
import time

from PySide6.QtCore import QObject, QThread, QTimer, Signal, Slot

from .. import audio
from ..i18n import tr
from ..midi_export import _channel as _midi_channel
from ..playback import audible_parts, perform, sound_of
from .stop_click import StopClick


# ------------------------------------------------------------------------- system MIDI (fallback)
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


# ------------------------------------------------------------------------------ audio thread
class _AudioWorker(QObject):
    """Lives in the audio thread: SoundFont synthesiser and Qt audio output (push mode)."""
    failed = Signal(str)
    done = Signal(int)
    ready = Signal(object)   # presets of the SoundFont {program: name}

    def __init__(self, soundfont: str, stop_click: StopClick | None = None):
        super().__init__()
        self.stop_click = stop_click or StopClick()
        self.soundfont = soundfont
        self.renderer = None
        self.sink = None
        self.io = None
        self.timer = None
        self.rate = 44100
        self.fmt_float = True
        self.channels = 2
        self.bpf = 8
        self.rendered = 0          # frames written since the start
        self.heard = 0.0           # seconds heard (processedUSecs) at heard_stamp
        self.heard_stamp = 0.0
        self.active = False
        self.gen = 0
        self._ending = None

    def _ensure(self) -> bool:
        if self.renderer is not None:
            return True
        try:
            from PySide6.QtMultimedia import QAudioFormat, QMediaDevices
            dev = QMediaDevices.defaultAudioOutput()
            if dev.isNull():
                raise OSError("aucune sortie audio")
            pref = dev.preferredFormat()
            fmt = QAudioFormat()
            self.rate = int(pref.sampleRate() or 44100)
            if not 8000 <= self.rate <= 192000:
                self.rate = 44100
            fmt.setSampleRate(self.rate)
            fmt.setChannelCount(2)
            fmt.setSampleFormat(QAudioFormat.SampleFormat.Float)
            if not dev.isFormatSupported(fmt):
                fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
                if not dev.isFormatSupported(fmt):
                    fmt = pref
            self.fmt = fmt
            self.device = dev
            self.fmt_float = fmt.sampleFormat() == QAudioFormat.SampleFormat.Float
            self.channels = max(1, fmt.channelCount())
            self.rate = int(fmt.sampleRate())
            self.bpf = self.channels * (4 if self.fmt_float else 2)
            self.renderer = audio.Renderer(self.soundfont, self.rate)
            self.ready.emit(self.renderer.preset_names())
            return True
        except Exception as e:  # noqa: BLE001
            self.renderer = None
            self.failed.emit(str(e))
            return False

    @Slot()
    def load(self):
        self._ensure()

    def _open_sink(self):
        from PySide6.QtMultimedia import QAudioSink
        if self.sink is None:
            self.sink = QAudioSink(self.device, self.fmt)
            # 0.4 s ahead: the interface (engraving of the next page…) may hold Python for a moment without
            # a gap in the sound
            self.sink.setBufferSize(int(self.rate * 0.4) * self.bpf)
        self.io = self.sink.start()
        if self.io is None:
            raise OSError("la sortie audio ne s'ouvre pas")
        if self.timer is None:
            self.timer = QTimer(self)
            self.timer.setInterval(10)
            self.timer.timeout.connect(self._feed)

    @Slot(object)
    def play(self, job):
        """job: (generation, "perf", performance, start, mixer, master) or (generation, "preview",
        args, kwargs)."""
        if not self._ensure():
            return
        self._halt_sink()
        self.gen = job[0]
        job = job[1:]
        r = self.renderer
        try:
            if job[0] == "perf":
                _, perf, start, mixer, master = job
                r.start(perf, start, mixer, master)
            else:
                _, args, kw = job
                r.preview(*args, **kw)
            self.rendered = 0
            self.heard = 0.0
            self.heard_stamp = time.perf_counter()
            self._ending = None
            self._open_sink()
            self.stop_click.arm()
            self.active = True
            self._feed()
            self.timer.start()
        except Exception as e:  # noqa: BLE001
            self.active = False
            self.failed.emit(str(e))

    def _halt_sink(self):
        if self.timer is not None:
            self.timer.stop()
        if self.sink is not None:
            try:
                self.sink.reset()
                self.sink.stop()
            except Exception:  # noqa: BLE001
                pass
        self.io = None

    @Slot()
    def stop(self):
        if self.renderer is not None:
            self.renderer.stop()
        self._halt_sink()
        was = self.active
        self.active = False
        if was:
            self.done.emit(self.gen)

    @Slot(object)
    def command(self, cmd):
        if self.renderer is not None:
            self.renderer.post(*cmd)

    def _feed(self):
        import numpy as np
        sink, r = self.sink, self.renderer
        if sink is None or r is None or self.io is None:
            return
        if self.stop_click.clicked():      # (the window may be busy: the sound does not wait for it)
            self.stop()
            return
        self.heard = sink.processedUSecs() / 1e6
        self.heard_stamp = time.perf_counter()
        if not r.playing:
            # end: the buffer empties, then the output closes
            if self._ending is None:
                self._ending = time.perf_counter()
            if self.heard >= self.rendered / self.rate - 0.02 or time.perf_counter() - self._ending > 1.0:
                self.stop()
            return
        free = sink.bytesFree() // self.bpf
        if free < 128:
            return
        block = r.render(int(free))
        if self.channels == 1:
            block = block.mean(axis=1, keepdims=True)
        elif self.channels > 2:
            block = np.concatenate([block, np.zeros((len(block), self.channels - 2), np.float32)], axis=1)
        if self.fmt_float:
            data = block.astype(np.float32).tobytes()
        else:
            data = (block * 32767).astype(np.int16).tobytes()
        self.io.write(data)
        self.rendered += len(block)

    @Slot()
    def shutdown(self):
        self.stop()
        if self.sink is not None:
            self.sink.deleteLater()
            self.sink = None


# ------------------------------------------------------------------------------------- player
class Player(QObject):
    position = Signal(list)   # ids of the notes currently playing
    finished = Signal()
    error = Signal(str)
    state = Signal(bool)      # playback started / stopped
    clock = Signal(float)     # time heard (seconds of the performance)
    activity = Signal(object)  # {part: level 0…1} of the notes heard (mixer meters)
    presets = Signal(object)  # names of the programs of the SoundFont {program: name}

    _req_play = Signal(object)
    _req_stop = Signal()
    _req_cmd = Signal(object)
    _req_load = Signal()
    _req_shutdown = Signal()

    def __init__(self, parent=None, soundfont: str = ""):
        super().__init__(parent)
        self.soundfont_choice = soundfont
        self.stop_click = StopClick()
        self.playing = False
        self.tempo = 100.0
        self.speed = 1.0
        self.fixed_tempo = 0   # quarter = …, score tempos ignored (0: as written)
        self.master = 1.0
        self.perf = None
        self.start_t = 0.0
        self.preset_names: dict = {}
        self.backend = ""            # "soundfont" / "midi"
        self._worker = None
        self._thread = None
        self._midi = None
        self._ids: list = []
        self.current_measure = None
        self._requested = False     # a playback or an audition was asked (errors shown)
        self._gen = 0
        self._t0 = time.perf_counter()
        self._ui = QTimer(self)
        self._ui.setInterval(33)
        self._ui.timeout.connect(self._tick)
        self._midi_timer = QTimer(self)
        self._midi_timer.setInterval(5)
        self._midi_timer.timeout.connect(self._midi_tick)

    # ---------------------------------------------------------------- backend
    def soundfont(self) -> str:
        return audio.find_soundfont(self.soundfont_choice) if audio.available() else ""

    def set_soundfont(self, path: str) -> None:
        """Other SoundFont (preferences): the synthesiser is reloaded at the next playback."""
        if path == self.soundfont_choice:
            return
        self.stop()
        self.soundfont_choice = path
        self._drop_worker()

    def _drop_worker(self):
        if self._thread is not None:
            self._req_shutdown.emit()
            self._thread.quit()
            self._thread.wait(2000)
            for sig in (self._req_play, self._req_stop, self._req_cmd, self._req_load, self._req_shutdown):
                try:
                    sig.disconnect()
                except (RuntimeError, TypeError):
                    pass
            self._thread = None
            self._worker = None
            self.preset_names = {}

    def _ensure_worker(self) -> bool:
        if self._worker is not None:
            return True
        sf = self.soundfont()
        if not sf:
            return False
        self._thread = QThread(self)
        self._thread.setObjectName("PartiScan audio")
        self._worker = _AudioWorker(sf, self.stop_click)
        self._worker.moveToThread(self._thread)
        self._req_play.connect(self._worker.play)
        self._req_stop.connect(self._worker.stop)
        self._req_cmd.connect(self._worker.command)
        self._req_load.connect(self._worker.load)
        self._req_shutdown.connect(self._worker.shutdown)
        self._worker.failed.connect(self._on_failed)
        self._worker.done.connect(self._on_done)
        self._worker.ready.connect(self._on_ready)
        self._thread.start()
        self.backend = "soundfont"
        return True

    def warm_up(self):
        """Loads the SoundFont in the background (first playback without waiting)."""
        if self._ensure_worker():
            self._req_load.emit()

    def _on_ready(self, names):
        self.preset_names = dict(names)
        self.presets.emit(self.preset_names)

    def _on_failed(self, msg):
        self._set_playing(False)
        if not self._requested:
            return      # (background loading: said at the first playback)
        self._requested = False
        job = getattr(self, "_last_job", None)
        if job is not None:
            # no audio output for the SoundFont: the system MIDI synthesiser, if there is one
            try:
                if self._midi is None:
                    self._midi = open_output()
                self.backend = "midi"
                self._midi_start(*job)
                return
            except Exception:  # noqa: BLE001
                pass
        self.error.emit(tr("Lecture audio indisponible : #").replace("#", tr(msg)))

    def _on_done(self, gen):
        if gen == self._gen:
            self._requested = False
        if self.playing and gen == self._gen:
            self._set_playing(False)
            self.finished.emit()

    def _set_playing(self, on: bool):
        if on == self.playing:
            return
        self.playing = on
        if on:
            self.stop_click.refresh()
            self._ui.start()
        else:
            self._ui.stop()
            self._midi_timer.stop()
            self._ids = []
            self.position.emit([])
            self.activity.emit({})
        self.state.emit(on)

    # ---------------------------------------------------------------- playback
    @staticmethod
    def mixer_state(score) -> dict:
        aud = audible_parts(score)
        out = {}
        for pi, p in enumerate(score.parts):
            s = sound_of(p)
            out[pi] = (int(s["volume"]), int(s["pan"]), aud[pi])
        return out

    def play(self, score, start: float = 0.0, tempo: float | None = None, perf=None):
        """Plays the score from `start` (seconds of the performance)."""
        self._halt()
        if not score.parts:
            return
        if tempo is not None:
            self.tempo = float(tempo)
        if perf is None:
            perf = perform(score, self.tempo, self.speed, fixed=self.fixed_tempo)
        self.perf = perf
        self.start_t = max(0.0, min(start, perf.duration))
        self._t0 = time.perf_counter()
        self._last_job = (score, perf)
        if self._ensure_worker():
            self.backend = "soundfont"
            self._gen += 1
            self._requested = True
            self._req_play.emit((self._gen, "perf", perf, self.start_t, self.mixer_state(score), self.master))
            self._set_playing(True)
            return
        # system MIDI synthesiser
        try:
            if self._midi is None:
                self._midi = open_output()
        except Exception as e:  # noqa: BLE001
            self.error.emit(tr("Lecture audio indisponible : #").replace("#", tr(str(e))))
            return
        self.backend = "midi"
        self._midi_start(score, perf)

    def preview(self, prog: int, drum: bool, keys, volume: int = 100, pan: int = 0, dur: float = 0.45,
                quiet: bool = False) -> bool:
        """Audition of a program (Instrument window, mixer) or of the clicked note (quiet: no error
        message if the audio output fails)."""
        self._halt()
        if self._ensure_worker():
            self.backend = "soundfont"
            self._gen += 1
            self._requested = not quiet
            self._last_job = None
            self._req_play.emit((self._gen, "preview", (0, prog, drum, keys),
                                 {"volume": volume, "pan": pan, "dur": dur}))
            return True
        return False

    def stop(self):
        if self._worker is not None:
            self._req_stop.emit()
        self._halt()

    def _halt(self):
        """Stops what is playing (the audio thread is told by the next request, or by stop)."""
        if self.backend == "midi" and self._midi is not None and self.playing:
            for ch in range(16):
                self._midi.send(0xB0 | ch, 123, 0)
                self._midi.send(0xB0 | ch, 120, 0)
        self._set_playing(False)

    def heard_time(self) -> float:
        """Time of the performance heard now (seconds)."""
        if self.backend == "midi":
            return self.start_t + (time.perf_counter() - self._t0)
        w = self._worker
        if w is None or not w.active:
            return self.start_t
        t = w.heard + (time.perf_counter() - w.heard_stamp)
        if w.rate:
            t = min(t, w.rendered / w.rate)
        return self.start_t + max(0.0, t)

    def _tick(self):
        if not self.playing or self.perf is None:
            return
        self.stop_click.refresh()
        t = self.heard_time()
        self.clock.emit(t)
        perf = self.perf
        k = bisect.bisect_right(perf.measure_t, t + 1e-6) - 1
        self.current_measure = perf.order[k] if 0 <= k < len(perf.order) else None
        ids = []
        act = {}
        # top staff first, then high notes: a stable anchor for the score that follows playback
        for n in sorted(self.perf.sounding(t), key=lambda n: (n.part, -n.key)):
            ids.extend(n.ids)
            act[n.part] = max(act.get(n.part, 0.0), n.vel / 127)
        if ids != self._ids:
            self._ids = ids
            self.position.emit(list(ids))
        self.activity.emit(act)

    # ----------------------------------------------------------------- mixer
    def set_part_mix(self, pi: int, volume: int, pan: int, audible: bool):
        if self._worker is not None:
            self._req_cmd.emit(("mixer", pi, volume, pan, audible))
        if self.backend == "midi" and self._midi is not None and self.perf is not None:
            drum = self.perf.drums[pi] if pi < len(self.perf.drums) else False
            ch = _midi_channel(pi, drum)
            self._midi.send(0xB0 | ch, 7, volume if audible else 0)
            self._midi.send(0xB0 | ch, 10, max(0, min(127, 64 + pan)))

    def apply_mixer(self, score):
        for pi, (v, p, a) in self.mixer_state(score).items():
            self.set_part_mix(pi, v, p, a)

    def set_master(self, gain: float):
        self.master = gain
        if self._worker is not None:
            self._req_cmd.emit(("master", gain))

    # -------------------------------------------------- system MIDI scheduler
    def _midi_start(self, score, perf):
        out = self._midi
        mix = self.mixer_state(score)
        self._mevents = []
        state = {}
        for c in perf.ctrls:
            if c.t <= self.start_t + 1e-6:
                st = state.setdefault(c.part, {})
                if c.kind == "program":
                    st["prog"] = c.value
                elif c.num == 11:
                    st["expr"] = c.value
                continue
            drum = perf.drums[c.part]
            ch = _midi_channel(c.part, drum)
            if c.kind == "program" and not drum:
                self._mevents.append((c.t, 0, (0xC0 | ch, c.value & 0x7F, 0)))
            elif c.kind == "cc" and c.num == 11:
                self._mevents.append((c.t, 1, (0xB0 | ch, 11, c.value)))
        for pi in range(len(perf.programs)):
            drum = perf.drums[pi]
            ch = _midi_channel(pi, drum)
            st = state.get(pi, {})
            if not drum:
                out.send(0xC0 | ch, st.get("prog", perf.programs[pi]) & 0x7F)
            v, p, a = mix.get(pi, (100, 0, True))
            out.send(0xB0 | ch, 7, v if a else 0)
            out.send(0xB0 | ch, 10, max(0, min(127, 64 + p)))
            out.send(0xB0 | ch, 11, int(st.get("expr", 100)))
        for n in perf.notes:
            if n.t < self.start_t - 1e-6:
                continue
            ch = _midi_channel(n.part, n.drum)
            self._mevents.append((n.t + n.d, 2, (0x80 | ch, n.key, 0)))
            self._mevents.append((n.t, 3, (0x90 | ch, n.key, n.vel)))
        self._mevents.sort(key=lambda e: (e[0], e[1]))
        self._midx = 0
        self._t0 = time.perf_counter()
        self._set_playing(True)
        self._midi_timer.start()

    def _midi_tick(self):
        t = self.heard_time()
        ev = self._mevents
        while self._midx < len(ev) and ev[self._midx][0] <= t:
            self._midi.send(*ev[self._midx][2])
            self._midx += 1
        if self._midx >= len(ev):
            self._set_playing(False)
            self.finished.emit()

    def close(self):
        self.stop()
        self._drop_worker()
        if self._midi is not None:
            try:
                self._midi.close()
            except Exception:  # noqa: BLE001
                pass
            self._midi = None
