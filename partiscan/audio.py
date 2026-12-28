"""Audio synthesis of a performance (see playback.py) with a SoundFont, through TinySoundFont (library
built from partiscan/native, see tsf.py; otherwise the tinysoundfont package if it is installed).

The renderer has no Qt dependency: it receives a Performance, a start time and the mixer
settings, and produces stereo float32 blocks on demand (the audio output pulls them, see
gui/player.py). Events are applied at the exact sample. All the calls come from the audio thread;
the interface posts its commands (mixer, stop) in a queue read before each block."""
from __future__ import annotations

import os
import queue
import sys
from pathlib import Path

SOUNDFONT_NAMES = ("MuseScore_General.sf3", "MuseScore_General.sf2", "FluidR3Mono_GM.sf3", "GeneralUser.sf2")
SOUND_DIR = Path(__file__).resolve().parent / "sound"
TAIL = 1.6          # seconds rendered after the last note (release, reverberation of the samples)


def _synth_class():
    from . import tsf
    if tsf.load_library() is not None:
        return tsf.Synth
    try:
        import tinysoundfont
        return tinysoundfont.Synth
    except Exception:  # noqa: BLE001
        return None


def available() -> bool:
    return _synth_class() is not None


def find_soundfont(custom: str = "") -> str:
    """SoundFont used: the one chosen in the preferences, otherwise the one shipped with PartiScan
    (folder partiscan/sound), otherwise the first .sf2 / .sf3 found there. Empty: none."""
    if custom and os.path.isfile(custom):
        return custom
    dirs = [SOUND_DIR]
    base = getattr(sys, "_MEIPASS", "")
    if base:
        dirs.append(Path(base) / "partiscan" / "sound")
    for d in dirs:
        for n in SOUNDFONT_NAMES:
            if (d / n).is_file():
                return str(d / n)
        if d.is_dir():
            for f in sorted(d.iterdir()):
                if f.suffix.lower() in (".sf2", ".sf3"):
                    return str(f)
    return ""


class Renderer:
    """TinySoundFont synthesiser driven by a performance."""

    def __init__(self, soundfont: str, samplerate: int = 44100):
        synth_class = _synth_class()
        if synth_class is None:
            raise OSError("synthétiseur TinySoundFont absent")
        self.rate = int(samplerate)
        self.synth = synth_class(gain=-3.0, samplerate=self.rate)
        self.sfid = self.synth.sfload(soundfont, max_voices=384)
        self.soundfont = soundfont
        self.commands: queue.SimpleQueue = queue.SimpleQueue()
        self.events: list = []          # (frame, order, kind, channel, a, b)
        self.idx = 0
        self.frame = 0                  # frames rendered since the start
        self.end_frame = 0
        self.playing = False
        self.master = 1.0
        self.channels: dict = {}        # part → channel state {"prog", "drum"}
        self.mixer: dict = {}           # part → (volume, pan, audible)

    # ------------------------------------------------------------------ programs
    def _select(self, ch: int, prog: int, drum: bool) -> None:
        bank = 128 if drum else 0
        try:
            self.synth.program_select(ch, self.sfid, bank, 0 if drum else prog, drum)
        except Exception:  # noqa: BLE001
            # program missing from the SoundFont: the piano (or the standard drum kit)
            try:
                self.synth.program_select(ch, self.sfid, bank, 0, drum)
            except Exception:  # noqa: BLE001
                pass
        self.channels[ch] = {"prog": prog, "drum": drum}

    def preset_names(self) -> dict:
        """{program: name} of the General MIDI bank of the SoundFont."""
        out = {}
        for p in range(128):
            try:
                n = self.synth.sfpreset_name(self.sfid, 0, p)
            except Exception:  # noqa: BLE001
                n = None
            if n:
                out[p] = n.strip()
        return out

    # -------------------------------------------------------------------- mixer
    def set_mixer(self, part: int, volume: int, pan: int, audible: bool) -> None:
        """Called by the audio thread (see post)."""
        self.mixer[part] = (int(volume), int(pan), bool(audible))
        if part in self.channels:
            self._apply_mixer(part)

    def _apply_mixer(self, part: int) -> None:
        vol, pan, aud = self.mixer.get(part, (100, 0, True))
        self.synth.control_change(part, 7, max(0, min(127, vol)) if aud else 0)
        self.synth.control_change(part, 10, max(0, min(127, 64 + pan)))

    def post(self, *cmd) -> None:
        """Command from another thread: ("mixer", part, volume, pan, audible), ("master", gain),
        ("stop",)."""
        self.commands.put(cmd)

    def _drain(self) -> None:
        while True:
            try:
                cmd = self.commands.get_nowait()
            except queue.Empty:
                return
            if cmd[0] == "mixer":
                self.set_mixer(*cmd[1:])
            elif cmd[0] == "master":
                self.master = max(0.0, float(cmd[1]))
            elif cmd[0] == "stop":
                self.stop()

    # ------------------------------------------------------------------ playback
    def start(self, perf, start: float = 0.0, mixer: dict | None = None, master: float = 1.0) -> None:
        """Prepares the playback of a performance from `start` (seconds)."""
        self.stop()
        if mixer:
            self.mixer.update(mixer)
        self.master = master
        rate = self.rate
        # state at the start: last program and expression of each part before it
        state = {}
        for c in perf.ctrls:
            if c.t > start + 1e-6:
                break
            st = state.setdefault(c.part, {})
            if c.kind == "program":
                st["prog"] = c.value
            elif c.num == 11:
                st["expr"] = c.value
        for pi in range(len(perf.programs)):
            drum = bool(perf.drums[pi]) if pi < len(perf.drums) else False
            st = state.get(pi, {})
            self._select(pi, st.get("prog", perf.programs[pi]), drum)
            self.synth.control_change(pi, 11, int(st.get("expr", 100)))
            self.synth.control_change(pi, 64, 0)
            self._apply_mixer(pi)
        evs = []
        for c in perf.ctrls:
            if c.t <= start + 1e-6:
                continue
            f = int(round((c.t - start) * rate))
            if c.kind == "program":
                evs.append((f, 0, "prog", c.part, c.value, 0))
            elif c.num == 11:
                evs.append((f, 1, "cc", c.part, 11, c.value))
        for n in perf.notes:
            if n.t < start - 1e-6:
                continue
            f0 = int(round((n.t - start) * rate))
            f1 = max(f0 + 1, int(round((n.t + n.d - start) * rate)))
            evs.append((f1, 2, "off", n.part, n.key, 0))
            evs.append((f0, 3, "on", n.part, n.key, n.vel))
        evs.sort(key=lambda e: (e[0], e[1]))
        self.events = evs
        self.idx = 0
        self.frame = 0
        last = max((e[0] for e in evs), default=0)
        self.end_frame = last + int(TAIL * rate)
        self.playing = True

    def stop(self) -> None:
        if self.playing or self.events:
            try:
                self.synth.notes_off()
                self.synth.sounds_off()
            except Exception:  # noqa: BLE001
                pass
        self.playing = False
        self.events = []
        self.idx = 0

    @property
    def finished(self) -> bool:
        return not self.playing

    def position(self) -> float:
        """Seconds rendered since the start (ahead of what is heard by the output buffer)."""
        return self.frame / self.rate

    def _apply(self, e) -> None:
        _, _, kind, ch, a, b = e
        s = self.synth
        try:
            if kind == "on":
                s.noteon(ch, a, b)
            elif kind == "off":
                s.noteoff(ch, a)
            elif kind == "cc":
                s.control_change(ch, a, b)
            elif kind == "prog":
                info = self.channels.get(ch, {})
                if not info.get("drum"):
                    self._select(ch, a, False)
                    self._apply_mixer(ch)
        except Exception:  # noqa: BLE001
            pass   # (channel without preset…)

    def render(self, frames: int):
        """Next block: numpy array float32 (frames, 2)."""
        import numpy as np
        self._drain()
        out = np.zeros((frames, 2), dtype=np.float32)
        done = 0
        evs = self.events
        while done < frames:
            # events due now
            while self.playing and self.idx < len(evs) and evs[self.idx][0] <= self.frame:
                self._apply(evs[self.idx])
                self.idx += 1
            n = frames - done
            if self.playing and self.idx < len(evs):
                n = max(1, min(n, evs[self.idx][0] - self.frame))
            buf = self.synth.generate_simple(n)
            out[done:done + n] = np.frombuffer(buf, dtype=np.float32).reshape(n, 2)
            done += n
            self.frame += n
        if self.playing and self.idx >= len(evs) and self.frame >= self.end_frame:
            self.playing = False
        if self.master != 1.0:
            out *= self.master
        np.clip(out, -1.0, 1.0, out=out)
        return out

    def render_all(self, perf, start: float = 0.0, seconds: float | None = None, block: int = 2048):
        """Whole render (tests, audio export): numpy array (frames, 2)."""
        import numpy as np
        self.start(perf, start)
        total = int(((perf.duration - start + TAIL) if seconds is None else seconds) * self.rate)
        parts = []
        got = 0
        while got < total:
            n = min(block, total - got)
            parts.append(self.render(n))
            got += n
        return np.concatenate(parts) if parts else np.zeros((0, 2), dtype=np.float32)

    # ------------------------------------------------------------------ audition
    def preview(self, part: int, prog: int, drum: bool, keys, vel: int = 90, dur: float = 0.45,
                volume: int = 100, pan: int = 0) -> None:
        """Plays a few notes with a program (Instrument window, mixer): a short performance, heard
        even when the part is muted in the mixer."""
        from .playback import Performance, PNote, PCtrl
        perf = Performance()
        perf.programs = [0] * (part + 1)
        perf.drums = [False] * (part + 1)
        perf.programs[part] = prog
        perf.drums[part] = drum
        perf.ctrls = [PCtrl(0.0, part, "cc", 11, 100)]
        t = 0.0
        for k in keys:      # a tuple: a chord (notes together)
            for kk in (k if isinstance(k, (tuple, list)) else (k,)):
                perf.notes.append(PNote(t, dur, part, int(kk), vel, (), ""))
            t += dur
        perf.duration = t
        saved = self.mixer.get(part)
        self.mixer[part] = (volume, pan, True)
        self.start(perf, 0.0)
        if saved is not None:
            self.mixer[part] = saved
