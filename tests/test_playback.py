"""Audio playback: performance of the score (repeats, concert pitch, tempos, dynamics,
articulations, ornaments, techniques), SoundFont synthesis, MIDI export, sound settings saved in
the project, playback controls of the main window, mixer and Sound card of the Instrument window."""
import os
import struct
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")

from partiscan import playback as PB  # noqa: E402
from partiscan.model import Clef, Direction, Event, Measure, Note, Part, Pitch, Score  # noqa: E402


def ev(step="C", octave=5, dtype="quarter", **kw):
    notes = kw.pop("notes", None)
    if notes is None:
        notes = [Note(pitch=Pitch(step, octave))]
    return Event(kind="note", duration_type=dtype, notes=notes, **kw)


def rest(dtype="quarter"):
    return Event(kind="rest", duration_type=dtype)


def score_of(measures, name="Flute", instrument="Flute", **pkw):
    s = Score(title="T")
    p = Part(name=name, instrument=instrument, **pkw)
    p.measures = measures
    if p.measures and p.measures[0].time is None:
        p.measures[0].time = (4, 4)
        p.measures[0].clef = p.measures[0].clef or Clef()
    s.parts = [p]
    return s


def bar(*events, **kw):
    return Measure(events=list(events), **kw)


def four():
    return [ev() for _ in range(4)]


def tempo(bpm=60, value="", typ=""):
    return Direction(kind="tempo", value=value, bpm=bpm, tempo_type=typ)


# ----------------------------------------------------------------------------------------- performance
def test_repeats_and_voltas():
    ms = [bar(*four()) for _ in range(5)]
    ms[1].repeat_start = True
    ms[2].repeat_end, ms[2].ending, ms[2].ending_end = True, "1", "stop"
    ms[3].ending, ms[3].ending_end = "2", "stop"
    assert PB.play_order(score_of(ms)) == [0, 1, 2, 1, 3, 4]
    # simple repeat without voltas, from the start
    ms = [bar(*four()) for _ in range(3)]
    ms[1].repeat_end = True
    assert PB.play_order(score_of(ms)) == [0, 1, 0, 1, 2]


def test_concert_pitch_of_transposing_instruments():
    # clarinet in B flat: written D5 sounds C5
    s = score_of([bar(ev("D", 5, "whole"))], name="Clarinette en si b", instrument="Clarinet",
                 transpose_chromatic=-2, transpose_diatonic=-1)
    perf = PB.perform(s)
    assert [n.key for n in perf.notes] == [72]
    assert perf.programs == [71]


def test_tempo_marking_fermata_and_speed():
    m = bar(*four())
    m.directions.append(tempo(60))
    s = score_of([m, bar(*four())])
    perf = PB.perform(s)
    assert perf.notes[1].t == pytest.approx(1.0)        # quarter = 60: one second
    assert perf.measure_t[1] == pytest.approx(4.0)
    s.parts[0].measures[0].events[3].fermata = True
    perf = PB.perform(s)
    assert perf.measure_t[1] > 4.5                       # the fermata holds the note
    perf = PB.perform(s, speed=2.0)
    assert perf.notes[1].t == pytest.approx(0.5)
    # words: Allegro = 132 without a metronome mark; "Allegretto" is not Allegro
    assert PB.tempo_words_bpm("Allegro ma non troppo") == 132 or PB.tempo_words_bpm("Allegro") > 100
    assert PB.tempo_words_bpm("Allegretto") != PB.tempo_words_bpm("Allegro")
    assert PB.tempo_words_bpm("♩ = 72") == 72


def test_ritardando_slows_down():
    m1, m2, m3 = bar(*four()), bar(*four()), bar(*four())
    m1.directions.append(tempo(60))
    m2.directions.append(Direction(kind="tempo", value="rit.", tempo_type="gradual"))
    perf = PB.perform(score_of([m1, m2, m3]))
    d1 = perf.measure_t[1] - perf.measure_t[0]
    d3 = perf.measure_t[2] - perf.measure_t[1]
    assert d1 == pytest.approx(4.0) and d3 > 4.3


def test_dynamics_hairpins_and_accents():
    evs = four()
    m1 = bar(*evs)
    m1.directions.append(Direction(kind="dynamic", value="p", event_id=evs[0].id))
    m1.directions.append(Direction(kind="wedge", value="crescendo", event_id=evs[1].id))
    m1.directions.append(Direction(kind="wedge", value="stop", event_id=evs[3].id))
    evs2 = four()
    m2 = bar(*evs2)
    m2.directions.append(Direction(kind="dynamic", value="f", event_id=evs2[0].id))
    m2.directions.append(Direction(kind="dynamic", value="sfz", event_id=evs2[2].id))
    perf = PB.perform(score_of([m1, m2]))
    cc = [(c.q, c.value) for c in perf.ctrls if c.kind == "cc" and c.num == 11]
    vals = [v for _, v in cc]
    assert PB.expression_of(PB.DYNAMIC_LEVELS["p"]) in vals and PB.expression_of(PB.DYNAMIC_LEVELS["f"]) in vals
    ramp = [v for q, v in cc if 1.0 <= q <= 4.0]
    assert ramp == sorted(ramp) and len(set(ramp)) > 3     # crescendo: rising expression
    vel = {round(n.q): n.vel for n in perf.notes}
    assert vel[6] > vel[5] + 12                            # sfz: accented attack


def test_cresc_in_words_up_to_the_next_dynamic():
    evs = four()
    m1 = bar(*evs)
    m1.directions.append(Direction(kind="dynamic", value="pp", event_id=evs[0].id))
    m1.directions.append(Direction(kind="dyntext", value="cresc.", event_id=evs[1].id))
    evs2 = four()
    m2 = bar(*evs2)
    m2.directions.append(Direction(kind="dynamic", value="ff", event_id=evs2[0].id))
    perf = PB.perform(score_of([m1, m2]))
    cc = [(c.q, c.value) for c in perf.ctrls if c.kind == "cc" and c.num == 11]
    mid = [v for q, v in cc if 2.0 <= q <= 3.5]
    assert mid and PB.expression_of(PB.DYNAMIC_LEVELS["pp"]) < min(mid) and max(mid) < PB.expression_of(PB.DYNAMIC_LEVELS["ff"])


def test_articulations():
    evs = [ev(staccato=True), ev(accent=True), ev(tenuto=True), ev()]
    perf = PB.perform(score_of([bar(*evs)]))
    st, ac, te, no = sorted(perf.notes, key=lambda n: n.q)
    assert st.d < no.d * 0.6 and te.d > no.d
    assert ac.vel >= no.vel + 10
    # slur: legato (whole value), the last note of the slur detached
    evs = [ev(slur_start=1), ev(), ev(slur_stop=1), ev()]
    perf = PB.perform(score_of([bar(*evs)]))
    a, b, c, d = sorted(perf.notes, key=lambda n: n.q)
    assert a.d >= 1.0 * 0.6 and a.d > c.d


def test_ornaments_and_grace_notes():
    tr_ = ev("C", 5, "half", trill=True)
    perf = PB.perform(score_of([bar(tr_, ev(), ev())]))
    keys = [n.key for n in perf.notes if n.eid == tr_.id]
    assert len(keys) >= 8 and set(keys) == {72, 74}          # C – D alternation
    trem = ev("G", 4, "half", tremolo=2)
    perf = PB.perform(score_of([bar(trem, ev(), ev())]))
    assert len([n for n in perf.notes if n.eid == trem.id]) == 8   # 16ths over a half note
    g = Event(kind="note", duration_type="eighth", grace=True, grace_slash=True, notes=[Note(pitch=Pitch("D", 5))])
    main = ev("C", 5)
    perf = PB.perform(score_of([bar(g, main, ev(), ev(), ev())]))
    gn = next(n for n in perf.notes if n.eid == g.id)
    mn = next(n for n in perf.notes if n.eid == main.id)
    assert gn.q == 0 and mn.q > 0 and mn.q < 0.25


def test_pizz_arco_and_mute():
    evs = four()
    m = bar(*evs)
    m.directions.append(Direction(kind="technique", value="pizz.", event_id=evs[1].id))
    m.directions.append(Direction(kind="technique", value="arco", event_id=evs[3].id))
    perf = PB.perform(score_of([m], name="Violon I", instrument="Violin"))
    progs = [(c.q, c.value) for c in perf.ctrls if c.kind == "program"]
    assert progs[0] == (0.0, 40) and (1.0, 45) in progs and (3.0, 40) in progs
    evs = four()
    m = bar(*evs)
    m.directions.append(Direction(kind="technique", value="con sord.", event_id=evs[0].id))
    perf = PB.perform(score_of([m], name="Trompette", instrument="Trumpet"))
    assert 59 in [c.value for c in perf.ctrls if c.kind == "program"]


def test_unpitched_percussion_and_programs():
    s = score_of([bar(*four())], name="Caisse claire", instrument="Snare Drum")
    perf = PB.perform(s)
    assert perf.drums == [True] and {n.key for n in perf.notes} == {38}
    # a pitched dictionary instrument stays pitched even on a one-line staff (misreading)
    s = score_of([bar(*four())], name="Violoncelle", instrument="Cello", staff_lines=1)
    assert not PB.unpitched(s.parts[0])
    assert PB.auto_program(Part(name="Contrebasse")) == 43
    assert PB.auto_program(Part(name="Cor anglais")) == 69
    assert PB.auto_program(Part(name="Violoncelle")) == 42
    assert PB.auto_program(Part(name="Timbales")) == 47


def test_sound_settings_and_start_from_an_element():
    s = score_of([bar(*four()), bar(*four())])
    p = s.parts[0]
    p.sound = {"program": 19, "volume": 80}
    assert PB.program_of(p) == 19 and PB.sound_of(p)["volume"] == 80 and PB.sound_of(p)["pan"] == 0
    d = Score.from_dict(s.to_dict())
    assert d.parts[0].sound == {"program": 19, "volume": 80}
    perf = PB.perform(s, tempo=60)
    e = p.measures[1].events[2]
    assert perf.time_of(e.id) == pytest.approx(6.0)
    assert perf.time_of(e.notes[0].id) == pytest.approx(6.0)
    assert perf.time_of(None, 1) == pytest.approx(4.0)
    assert [n.eid for n in perf.sounding(6.2)] == [e.id]
    p.sound = {"mute": True}
    s.parts.append(Part(name="B", measures=[bar(*four())], sound={"solo": True}))
    assert PB.audible_parts(s) == [False, True]


# ------------------------------------------------------------------------------------------- synthesis
@pytest.fixture(scope="module")
def sf2():
    from partiscan import audio
    if not audio.available():
        pytest.skip("TinySoundFont not built for this system (python tools/build_tsf.py)")
    from tiny_sf2 import make_sf2
    return make_sf2(os.path.join(tempfile.mkdtemp(), "tiny.sf2"))


def test_renderer_plays_and_mixer_mutes(sf2):
    import numpy as np
    from partiscan import audio
    s = score_of([bar(*four()), bar(*four())])
    perf = PB.perform(s, tempo=120)
    r = audio.Renderer(sf2, 22050)
    out = r.render_all(perf)
    assert out.shape[1] == 2 and float(np.abs(out).max()) > 0.01
    r.post("mixer", 0, 100, 0, False)       # muted in the mixer (sent by the interface)
    r.start(perf, 0.0)
    r._drain()
    assert float(np.abs(r.render(22050)).max()) < 1e-4
    r.post("mixer", 0, 100, 0, True)
    r.start(perf, 1.0)                      # from the 3rd beat
    assert float(np.abs(r.render(22050)).max()) > 0.01
    assert audio.find_soundfont(sf2) == sf2


def test_midi_export_unfolds_and_keeps_settings():
    from partiscan.midi_export import export_midi
    ms = [bar(*four()), bar(*four())]
    ms[1].repeat_end = True
    s = score_of(ms)
    s.parts[0].sound = {"program": 19, "volume": 90}
    path = os.path.join(tempfile.mkdtemp(), "a.mid")
    export_midi(s, path)
    data = open(path, "rb").read()
    assert data[:4] == b"MThd" and struct.unpack(">H", data[10:12])[0] == 2
    assert bytes([0xC0, 19]) in data and bytes([0xB0, 7, 90]) in data
    assert data.count(bytes([0x90, 72])) == 16             # 2 measures × 4, played twice


def test_native_library_is_used(sf2):
    from partiscan import audio, tsf
    assert tsf.load_library() is not None
    r = audio.Renderer(sf2, 22050)
    assert isinstance(r.synth, tsf.Synth)
    assert r.preset_names()[40] == "P0_40"


def test_keymap_has_playback_shortcuts():
    from partiscan.keymap import PRESETS, Keymap
    for name in PRESETS:
        k = Keymap(None, name)
        assert k.shortcut("play") == "Space" and k.shortcut("play_start") == "Shift+Space"
        assert k.shortcut("mixer") and not k.conflicts()
        assert k.action_for(" ", "Space", False, False, False) == "play"


# ---------------------------------------------------------------------------------------------- windows
@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_instrument_window_sound_card(app):
    from partiscan.gui.instrument_dialog import InstrumentDialog
    part = Part(name="Violon I", instrument="Violin")
    heard = []
    d = InstrumentDialog(None, "Violon I", 0, 0, "", None, False, sound={}, part=part,
                         preview=lambda snd: heard.append(snd))
    assert d.prog_box.itemText(0).endswith("Violin") and d.prog_box.currentData() == -1
    d.prog_box.setCurrentIndex(d.prog_box.findData(48))
    d.vol_sl.setValue(70)
    d._listen()
    assert heard == [{"program": 48, "volume": 70}]
    assert d._tabs is not None and d._tabs.count() == 2   # sound settings in their own tab
    assert d.sound_result() == {"program": 48, "volume": 70}
    # without a Sound card (window opened before reading)
    d2 = InstrumentDialog(None, "Violon I", 0, 0, "", None, False)
    assert d2.sound_result() is None and not hasattr(d2, "prog_box")


@pytest.fixture(scope="module")
def window(app, sf2):
    pytest.importorskip("PySide6.QtWebEngineWidgets")
    from PySide6.QtCore import QSettings
    from partiscan.gui.main_window import MainWindow
    st = QSettings("PartiScan", "PartiScan")
    saved = st.value("playback/soundfont")
    st.setValue("playback/soundfont", sf2)
    w = MainWindow()
    yield w
    if saved is None:
        st.remove("playback/soundfont")
    else:
        st.setValue("playback/soundfont", saved)
    w.player.close()
    w.project.modified = False
    w.close()
    app.processEvents()


def test_play_from_selection_and_mixer(window):
    w = window
    s = score_of([bar(*four()), bar(*four())])
    s.parts.append(Part(name="Violon", instrument="Violin", measures=[bar(*four()), bar(*four())]))
    w.project.score.parts = s.parts
    w.editor.score = w.project.score
    calls, perfs = [], []
    w.player.play = lambda sc, start=0.0, tempo=None, perf=None: (calls.append(start), perfs.append(perf))
    target = s.parts[0].measures[1].events[1]
    w.editor.select(target.notes[0].id)
    w.tempo = 60
    w.play()
    assert calls[-1] == pytest.approx(5.0)
    assert {n.part for n in perfs[-1].notes} == {0, 1}       # a single note: all the staves
    w.editor.extra = [s.parts[0].measures[1].events[2].notes[0].id]
    w.play()
    assert calls[-1] == pytest.approx(5.0) and {n.part for n in perfs[-1].notes} == {0}   # several notes
    w.editor.select_measures([(1, 0), (1, 1)])
    w.play()
    assert calls[-1] == 0.0 and {n.part for n in perfs[-1].notes} == {1}
    w.play(from_start=True)
    assert calls[-1] == 0.0 and {n.part for n in perfs[-1].notes} == {0, 1}
    w.editor.select(None)
    w.play()
    assert {n.part for n in perfs[-1].notes} == {0, 1}       # nothing selected: the whole score
    del w.player.play
    w.show_mixer()
    mx = w._mixer
    assert len(mx.strips) == 2
    mx.strips[1].vol.setValue(64)
    mx.strips[0].solo.setChecked(True)
    assert w.project.score.parts[1].sound == {"volume": 64}
    assert w.project.score.parts[0].sound == {"solo": True}
    assert PB.audible_parts(w.project.score) == [True, False]
    mx._reset()
    assert all(not p.sound for p in w.project.score.parts)
    mx.close()


def test_clicked_note_is_heard(window):
    w = window
    s = score_of([bar(*four())])
    w.project.score.parts = s.parts
    w.editor.score = w.project.score
    heard = []
    w.player.preview = lambda prog, drum, keys, volume=100, pan=0, dur=0.45, quiet=False: heard.append(keys)
    e = s.parts[0].measures[0].events[0]
    n = e.notes[0]
    w._on_score_command("select", n.id)
    assert heard[-1] == [(n.pitch.midi(),)]
    assert PB.element_keys(w.project.score, 0, 0, e) == [x.pitch.midi() for x in e.notes]
    restarted = []
    w.player.play = lambda sc, start=0.0, tempo=None, perf=None: restarted.append(start)
    w.player.playing = True          # during playback: no audition, playback restarts from the note
    w._on_score_command("select", n.id)
    assert len(heard) == 1 and restarted == [0.0]
    w.player.playing = False
    del w.player.preview
    del w.player.play


def test_play_starts_from_clicked_object(window):
    from partiscan.model import Direction
    w = window
    s = score_of([bar(*four()), bar(*four()), bar(*four())])
    s.parts.append(Part(name="Violon", instrument="Violin", measures=[bar(*four()), bar(*four()), bar(*four())]))
    m1 = s.parts[0].measures[1]
    dr = Direction(kind="dynamic", value="f", event_id=m1.events[2].id)
    m1.directions.append(dr)
    w.project.score.parts = s.parts
    w.editor.score = w.project.score
    w.tempo = 60
    calls = []
    w.player.play = lambda sc, start=0.0, tempo=None, perf=None: calls.append((start, {n.part for n in perf.notes}))
    for sel, t in [(dr.id, 6.0), ("bar:" + s.parts[0].measures[0].id, 4.0), (m1.id, 4.0),
                   (f"mark:accent:{m1.events[1].id}", 5.0), (f"attr:clef:{s.parts[0].measures[2].id}", 8.0),
                   (f"tup:{m1.events[3].id},x", 7.0)]:
        w.editor.select(sel) if not sel.startswith(("mark:", "attr:", "tup:")) else setattr(w.editor, "selection", sel)
        w.play()
        assert calls[-1] == (pytest.approx(t), {0, 1}), sel
    # click during playback: restarts from the clicked note with the staves already heard
    w.editor.select_measures([(0, 0)])
    w.play()
    assert calls[-1] == (0.0, {0})
    w.player.playing = True
    w._on_score_command("select", s.parts[0].measures[2].events[1].notes[0].id)
    assert calls[-1] == (pytest.approx(9.0), {0})
    w.player.playing = False
    w.editor.select(None)
    w.play()
    w.player.playing = True
    w._on_score_command("select", s.parts[1].measures[2].events[1].notes[0].id)
    assert calls[-1] == (pytest.approx(9.0), {0, 1})
    w.player.playing = False
    del w.player.play


def test_dynamic_range_is_moderate_and_adjustable():
    import math
    db = lambda lv: 40 * math.log10(PB.expression_of(PB.DYNAMIC_LEVELS[lv]) / 127)
    spread = db("ff") - db("pp")
    assert 6 < spread < 11
    assert PB.velocity_of(PB.DYNAMIC_LEVELS["ff"]) - PB.velocity_of(PB.DYNAMIC_LEVELS["pp"]) < 20
    try:
        PB.set_dynamic_range(0)
        assert PB.expression_of(PB.DYNAMIC_LEVELS["pp"]) == PB.expression_of(PB.DYNAMIC_LEVELS["ff"]) == 127
    finally:
        PB.set_dynamic_range(1.0)


def test_score_follows_playback_once_per_measure_without_changing_selection(window):
    w = window
    s = score_of([bar(*four()), bar(*four()), bar(*four())])
    w.project.score.parts = s.parts
    w.editor.score = w.project.score
    sel = s.parts[0].measures[0].events[0].notes[0].id
    w.editor.select(sel)
    renders = []
    w._render_score = lambda: renders.append(1)
    w._window = range(0, 1)
    w.player.perf = PB.perform(w.project.score)
    w.player.playing = True
    w._followed_measure = None
    try:
        w.player.current_measure = 2
        ids = list(s.parts[0].measures[2].events[0].notes[0].id for _ in range(1))
        w._on_play_position(ids)
        w._on_play_position(ids + ["x"])     # same measure: nothing more
        assert len(renders) == 1 and w.editor.selection == sel
    finally:
        w.player.playing = False
        del w._render_score


def test_recognition_mode_stays_on_a_page_without_measures(window):
    """Page read but without any measure (reading lost): Recognition mode no longer jumps to page 1, it
    stays on the page and offers to read it."""
    from partiscan.model import PageImage, BBox
    w = window
    s = score_of([bar(*four()), bar(*four())])
    s.kind = "score"
    for m in s.parts[0].measures:
        m.bbox = BBox(0, 10, 10, 100, 40)
    s.pages = [PageImage(index=0, source="a.pdf", read=True), PageImage(index=1, source="a.pdf", read=True)]
    w.project.score = s
    w.current_page = w.project.pages[1]
    w._enter_structure()
    assert "La page 2" in w.structure_pane.empty.text()
    assert w.current_page is w.project.pages[1]


def test_staves_read_without_instrument_offered_for_assignment(window):
    """A staff of a read system with no measure (its instrument not found at the reading) is offered in
    the instruments window; the assignment chosen is kept by the re-read (forced_systems)."""
    from partiscan.model import BBox, PageImage, StaffInfo
    w = window
    s = score_of([bar(*four())])
    s.parts.append(Part(name="Tenor", instrument="Tenor", measures=[bar(*four())]))
    s.parts[0].measures[0].bbox = BBox(0, 100, 90, 800, 60)
    s.parts[1].measures[0].bbox = BBox(0, 100, 390, 800, 60)
    s.parts[0].measures[0].staff_index, s.parts[1].measures[0].staff_index = 0, 2
    pg = PageImage(index=0, source="a.pdf", read=True)
    pg.staves = [StaffInfo(lines=[y + 10 * k for k in range(5)], x0=100, x1=900, system=0)
                 for y in (100, 250, 400)]
    s.pages = [pg]
    w.project.score = s
    un = w._unread_staves((0, 0), [0, 1], pg)
    assert len(un) == 1 and un[0][1] < 250 < un[0][1] + un[0][3]
    assert w._forced_names([(s.parts[0], 1), (s.parts[1], 2)]) == ["Flute", "Tenor", "+Tenor"]


def test_a_tempo_goes_back_to_the_tempo_before_the_last_change():
    """Allegro (120), Andante (80), "A tempo": back to 120, the tempo in effect before the last change
    (not the Andante); after a rit., back to the tempo before the rit."""
    ms = [bar(*four()) for _ in range(4)]
    ms[0].directions.append(tempo(120, "Allegro"))
    ms[1].directions.append(tempo(80, "Andante", "relative"))
    ms[2].directions.append(tempo(0, "A tempo", "relative"))
    perf = PB.perform(score_of(ms))
    d = [perf.measure_t[k + 1] - perf.measure_t[k] for k in range(3)]
    assert abs(d[0] - 2.0) < 0.01 and abs(d[1] - 3.0) < 0.01 and abs(d[2] - 2.0) < 0.01
    ms = [bar(*four()) for _ in range(4)]
    ms[0].directions.append(tempo(80, "Andante"))
    ms[1].directions.append(tempo(0, "rit.", "gradual"))
    ms[2].directions.append(tempo(0, "a tempo", "relative"))
    perf = PB.perform(score_of(ms))
    assert abs(perf.measure_t[3] - perf.measure_t[2] - 3.0) < 0.01


def test_tempo_chosen_by_double_click_added_once(app):
    """Double click on a term: several signals come; the tempo is added once."""
    from partiscan.gui.text_picker import TextPicker
    calls = []
    pk = TextPicker(None, "Tempos", [("Tempo", "Andante", lambda: calls.append(1))])
    pk.pinned = True
    it = next(pk._leaves())
    pk._choose(it)
    pk._choose(it)
    assert calls == [1]
    pk.close()


def test_fixed_tempo_and_displayed_tempo():
    """Fixed tempo: every measure at that tempo, tempo marks ignored; the tempo shown is the score's,
    without the playback speed."""
    ms = [bar(*four()) for _ in range(3)]
    ms[0].directions.append(tempo(120, "Allegro"))
    ms[1].directions.append(tempo(60, "Adagio"))
    perf = PB.perform(score_of(ms), 100, 2.0)
    assert round(perf.bpm_at(0.1)) == 120 and round(perf.bpm_at(perf.measure_t[1] + 0.1)) == 60
    perf = PB.perform(score_of(ms), 100, 1.0, fixed=90)
    d = [perf.measure_t[k + 1] - perf.measure_t[k] for k in range(2)]
    assert all(abs(x - 4 * 60 / 90) < 0.01 for x in d)


def test_transport_tempo_panel_and_p_shortcut(window):
    """The tempo button opens a panel: speed (box and slider in step) and fixed tempo; P plays."""
    from partiscan import keymap
    assert all(p.get("play_p") == "P" for p in keymap.PRESETS.values())
    tr = window.transport
    tr._open_panel()
    tr.speed.setValue(150)
    assert tr.panel.slider.value() == 150 and "150 %" in tr.tempo_b.text()
    got = []
    tr.fixed_changed.connect(got.append)
    tr.fixed.setValue(72)
    tr.fixed_box.setChecked(True)
    assert got and got[-1] == 72 and window.player.fixed_tempo == 72 and "72" in tr.tempo_b.text()
    tr.fixed_box.setChecked(False)
    assert got[-1] == 0 and window.player.fixed_tempo == 0
    tr.speed.setValue(100)
    tr.panel.hide()


def test_page_turned_by_playback_when_the_first_staff_is_not_printed(window):
    from types import SimpleNamespace as NS
    w = window
    s = score_of([bar(*four()), bar(*four())])
    turned, synced = [], []
    old, real = w.current_page, w.project
    w.project = NS(score=real.score, pages=[NS(index=0), NS(index=1)], is_parts=lambda: False)
    w.project.score.parts, parts = s.parts, w.project.score.parts
    w._box_of_measure = lambda pi, mi: NS(page=1)          # box found on another staff
    w._score_window = lambda: w._window
    w.current_page = w.project.pages[0]

    def show_page(page, keep_view=False):
        turned.append((page.index, keep_view))
        w._scroll_timer = NS(start=lambda _ms: synced.append(1))
        w._sync_score_scroll()                             # (scroll bars of the original)
    w.show_page = show_page
    w._window, w._followed_measure = range(0, 1), None
    w.player.perf = PB.perform(w.project.score)
    w.player.playing, w.player.current_measure = True, 1
    try:
        w._on_play_position([s.parts[0].measures[1].events[0].notes[0].id])
        assert turned == [(1, True)] and not synced and not w._play_turning
    finally:
        w.player.playing = False
        for n in ("_box_of_measure", "_score_window", "show_page", "_scroll_timer"):
            w.__dict__.pop(n, None)
        w.project, w.current_page = real, old
        w.project.score.parts = parts


# ------------------------------------------------------------------ Stop button
class _Mouse:
    """Mouse of the tests: the button is down or not, at a place of the screen."""
    window = 7

    def __init__(self):
        self.down, self.at = False, (0, 0)

    def pressed(self):
        return self.down

    def cursor(self):
        return self.at

    def active(self):
        return self.window


def test_press_on_stop_seen_from_the_audio_thread():
    from partiscan.gui.stop_click import StopClick
    m = _Mouse()
    s = StopClick(m)
    s._areas = ((7, 100, 100, 128, 128), (9, 0, 0, 28, 28))      # (the bar, the mixer)
    s.arm()
    m.at = (110, 110)
    assert not s.clicked()
    m.down = True
    assert s.clicked()
    assert not s.clicked()                  # (once per press)
    s.arm()
    assert not s.clicked()                  # already down when the playback started
    for at, win in (((90, 110), 7), ((128, 110), 7), ((110, 110), 8)):
        m.down = False
        s.clicked()
        m.down, m.at, s._areas = True, at, ((win, 100, 100, 128, 128),)
        assert not s.clicked()              # elsewhere, or under another window
    m.down = False
    s.clicked()
    m.down, m.at, m.window, s._areas = True, (5, 5), 9, ((7, 100, 100, 128, 128), (9, 0, 0, 28, 28))
    assert s.clicked()                      # the button of the mixer, in its own window


def test_stop_does_not_wait_for_a_busy_window(app, sf2, monkeypatch):
    """The interface thread is held: the sound stops without waiting for it."""
    import threading
    import time
    from partiscan.gui import player as P

    class Sink:
        def processedUSecs(self):  # noqa: N802
            return 0

        def bytesFree(self):  # noqa: N802
            return 0

        def reset(self):
            stopped.append(time.perf_counter())

        stop = deleteLater = lambda self: None

    stopped, mouse = [], _Mouse()

    def open_sink(self):
        self.sink, self.io = Sink(), object()
        self.timer = P.QTimer(self)
        self.timer.setInterval(10)
        self.timer.timeout.connect(self._feed)

    def ensure(self):
        self.renderer = self.renderer or P.audio.Renderer(sf2, 22050)
        return True
    monkeypatch.setattr(P._AudioWorker, "_open_sink", open_sink)
    monkeypatch.setattr(P._AudioWorker, "_ensure", ensure)
    pl = P.Player(None, sf2)
    pl.stop_click.system = mouse
    pl.stop_click.refresh = lambda: setattr(pl.stop_click, "_areas", ((7, 0, 0, 28, 28),))
    try:
        pl.play(score_of([bar(*four()) for _ in range(20)]))
        end = time.perf_counter() + 5
        while not pl._worker.active and time.perf_counter() < end:
            app.processEvents()
        time.sleep(0.05)
        t0 = time.perf_counter()
        threading.Timer(0.1, lambda: setattr(mouse, "down", True)).start()
        while time.perf_counter() < t0 + 5 and (not stopped or pl._worker.active):
            pass                                # busy: no event is handled
        assert stopped and not pl._worker.active
        assert pl.playing                       # (the window does not know yet)
        end = time.perf_counter() + 5
        while pl.playing and time.perf_counter() < end:
            app.processEvents()
        assert not pl.playing
    finally:
        pl._drop_worker()


@pytest.mark.parametrize("where", ["bar", "mixer"])
def test_play_and_stop_buttons(window, monkeypatch, where):
    w, calls = window, []
    if where == "bar":
        play_b, stop_b = w.transport.play_b, w.transport.stop_b
    else:
        monkeypatch.setattr(w.player, "warm_up", lambda: None)
        w.show_mixer()
        w._mixer.hide()
        play_b, stop_b = w._mixer.pill.button, w._mixer.pill.stop_b
    assert stop_b in w.player.stop_click.buttons
    monkeypatch.setattr(w, "play", lambda *a, **k: calls.append("play"))
    monkeypatch.setattr(w.player, "_halt", lambda: calls.append("stop"))
    w.player.playing = False
    play_b.click()
    stop_b.click()
    assert calls == ["play", "stop"]
    w.player.playing = True
    try:
        play_b.click()                          # impatient second click: nothing
        assert calls == ["play", "stop"]
        stop_b.click()
        assert calls == ["play", "stop", "stop"]
    finally:
        w.player.playing = False
