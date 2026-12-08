"""Synthetic score generator to test the OMR engine.

Produces a random score (internal model), engraves it with Verovio (several music fonts)
and saves it as a vector PDF.
Usage: python tools/synth.py output_folder [count] [seed] [--ornements]
(--ornements: random trills and tremolos; --extras: grace notes, lyrics, cross / diamond
noteheads, glissandos)
"""
from __future__ import annotations

import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan.model import (Clef, Event, Measure, Note, Part, Pitch, Score, new_id, respell_measure)  # noqa: E402
from partiscan.musicxml_export import to_musicxml  # noqa: E402

FONTS = ["Leland", "Bravura", "Leipzig", "Gootville"]

# patterns per beat (quarter note): list of (type, dots, rest?)
BEAT_PATTERNS = [
    ([("quarter", 0, False)], 6),
    ([("eighth", 0, False), ("eighth", 0, False)], 6),
    ([("16th", 0, False)] * 4, 2),
    ([("eighth", 0, False), ("16th", 0, False), ("16th", 0, False)], 2),
    ([("16th", 0, False), ("16th", 0, False), ("eighth", 0, False)], 1),
    ([("eighth", 1, False), ("16th", 0, False)], 2),
    ([("quarter", 0, True)], 2),
    ([("eighth", 0, True), ("eighth", 0, False)], 1),
    ([("eighth", 0, False), ("eighth", 0, True)], 1),
]
TWO_BEAT = [
    ([("half", 0, False)], 4),
    ([("quarter", 1, False), ("eighth", 0, False)], 2),
    ([("half", 0, True)], 1),
]
COMPOUND_BEAT = [  # dotted beat in 6/8
    ([("eighth", 0, False)] * 3, 5),
    ([("quarter", 0, False), ("eighth", 0, False)], 3),
    ([("quarter", 1, False)], 2),
    ([("eighth", 1, False), ("16th", 0, False), ("eighth", 0, False)], 1),
    ([("quarter", 1, True)], 1),
]

CLEF_RANGES = {("G", 2): (Pitch("A", 3).diatonic(), Pitch("C", 6).diatonic()),
               ("F", 4): (Pitch("C", 2).diatonic(), Pitch("E", 4).diatonic()),
               ("C", 3): (Pitch("B", 2).diatonic(), Pitch("D", 5).diatonic())}


def _weighted(rng, items):
    tot = sum(w for _, w in items)
    r = rng.uniform(0, tot)
    for it, w in items:
        r -= w
        if r <= 0:
            return it
    return items[-1][0]


SYLLABLES = ["la", "lu", "mi", "do", "ré", "sol", "ver", "ti", "pa", "ce", "Glo", "ri", "a", "san", "ctus",
             "be", "ne", "di", "ctus", "a", "men", "Ky", "ri", "e", "le", "i", "son", "chan", "tons"]


def add_extras(rng: random.Random, s: Score, lyrics=True, graces=True, heads=True, gliss=True) -> None:
    """Adds grace notes, lyrics, cross / diamond noteheads and glissandos to a random score
    (recognition tests)."""
    from partiscan.model import Lyric
    for pi, part in enumerate(s.parts):
        sing = lyrics and pi == 0
        word_open = False
        for m in part.measures:
            new_events = []
            for e in m.events:
                if graces and not e.is_rest and not e.grace and rng.random() < 0.07:
                    k = rng.choice([1, 1, 2])
                    slash = k == 1 and rng.random() < 0.6
                    grp = new_id("g") if k > 1 else None
                    base = e.notes[0].pitch.diatonic()
                    for j in range(k):
                        g = Event(kind="note", duration_type="eighth" if (slash or k == 1) else "16th", grace=True,
                                  grace_slash=slash, beam_group=grp)
                        g.notes = [Note(pitch=Pitch.from_diatonic(base + rng.choice([1, 2, -1]) + j))]
                        new_events.append(g)
                new_events.append(e)
                if e.is_rest:
                    continue
                if heads and e.duration_type not in ("whole", "half") and rng.random() < 0.05:
                    e.notehead = rng.choice(["x", "diamond"])
                if sing:
                    if word_open:
                        end = rng.random() < 0.5
                        e.lyrics = [Lyric(rng.choice(SYLLABLES), 1, "end" if end else "middle")]
                        word_open = not end
                    elif rng.random() < 0.35:
                        e.lyrics = [Lyric(rng.choice(SYLLABLES), 1, "begin")]
                        word_open = True
                    else:
                        e.lyrics = [Lyric(rng.choice(SYLLABLES), 1, "single")]
            m.events = new_events
        if gliss:
            seq = [e for m in part.measures for e in m.events if not e.is_rest and not e.grace]
            for a, b in zip(seq, seq[1:]):
                if rng.random() < (0.25 if "--gliss" in sys.argv else 0.03) and abs(a.notes[0].pitch.diatonic() - b.notes[0].pitch.diatonic()) >= 3 \
                        and (not a.beam_group or "--gliss" in sys.argv) and len(a.notes) == 1 and len(b.notes) == 1:
                    a.gliss_start, b.gliss_stop = 1, 1


def add_measure_repeats(rng: random.Random, s: Score) -> None:
    """Measure repeats (⁒): the previous measure copied, sign engraved in its place."""
    from partiscan.model import fill_measure_repeats
    for part in s.parts:
        mi = 1
        while mi < len(part.measures):
            prev, m = part.measures[mi - 1], part.measures[mi]
            if (rng.random() < 0.15 and not prev.repeat_bars and any(not e.is_rest for e in prev.events)
                    and not m.time and not m.key and not m.clef and not prev.multi_rest and not m.multi_rest):
                run = rng.choice([1, 1, 2, 3])
                for k in range(run):
                    if mi + k >= len(part.measures):
                        break
                    mk = part.measures[mi + k]
                    if mk.time or mk.key or mk.clef or mk.multi_rest:
                        break
                    mk.repeat_bars = 1
                    mk.events = []
                mi += run + 1
                continue
            mi += 1
    fill_measure_repeats(s)


def random_score(rng: random.Random, n_parts=None, n_measures=None, chords=True,
                 accidentals=True, rests=True, multirests=True, ornaments=False) -> Score:
    s = Score(title=rng.choice(["Étude", "Marche", "Choral", "Allegro", "Andante"]) + f" n°{rng.randint(1, 40)}",
              composer=rng.choice(["A. Dupont", "J. Martin", "M. Bernard"]))
    n_parts = n_parts or rng.choice([1, 1, 1, 2, 2, 3])
    n_measures = n_measures or rng.randint(12, 40)
    time = rng.choice([(4, 4), (4, 4), (3, 4), (2, 4), (6, 8)])
    key = rng.randint(-4, 4)
    for pi in range(n_parts):
        clef_t = rng.choice([("G", 2), ("G", 2), ("F", 4)] + ([("C", 3)] if rng.random() < 0.15 else []))
        lo, hi = CLEF_RANGES[clef_t]
        part = Part(id=f"P{pi + 1}", name=rng.choice(["Flûte", "Hautbois", "Clarinette", "Basson", "Violon", "Cor"]))
        cur = (lo + hi) // 2
        for mi in range(n_measures):
            m = Measure(number=str(mi + 1))
            if mi == 0:
                m.clef = Clef(*clef_t)
                m.key = key
                m.time = time
            # split into beats
            if time == (6, 8):
                beats = [_weighted(rng, COMPOUND_BEAT) for _ in range(2)]
            else:
                beats = []
                remaining = time[0]
                while remaining > 0:
                    if remaining >= 2 and rng.random() < 0.3:
                        beats.append(_weighted(rng, TWO_BEAT))
                        remaining -= 2
                    else:
                        beats.append(_weighted(rng, BEAT_PATTERNS))
                        remaining -= 1
            if time == (4, 4) and rng.random() < 0.05:
                beats = [[("whole", 0, False)]]
            if rests and rng.random() < 0.04:
                m.events.append(Event(kind="rest", measure_rest=True, duration_type="whole"))
                part.measures.append(m)
                continue
            for pat in beats:
                group = new_id("b")
                for (t, dots, is_rest) in pat:
                    if is_rest and not rests:
                        is_rest = False
                    if is_rest:
                        m.events.append(Event(kind="rest", duration_type=t, dots=dots))
                        continue
                    cur = max(lo, min(hi, cur + rng.choice([-3, -2, -1, -1, 0, 1, 1, 2, 3])))
                    ev = Event(kind="note", duration_type=t, dots=dots,
                               beam_group=group if t in ("eighth", "16th") else None)
                    n_heads = 1
                    if chords and t in ("quarter", "half", "whole") and rng.random() < 0.2:
                        n_heads = rng.choice([2, 2, 3])
                    used = set()
                    for h in range(n_heads):
                        d = cur - h * rng.choice([2, 2, 3]) if h else cur
                        d = max(lo - 2, d)
                        if d in used:
                            continue
                        used.add(d)
                        n = Note(pitch=Pitch.from_diatonic(d))
                        if accidentals and rng.random() < 0.08:
                            n.accidental = rng.choice(["sharp", "flat", "natural"])
                        ev.notes.append(n)
                    ev.notes.sort(key=lambda n: n.pitch.diatonic())
                    if ornaments:
                        if rng.random() < 0.05:
                            ev.trill = True
                        elif rng.random() < 0.04:
                            ev.short_trill = True
                        elif t in ("quarter", "half", "eighth") and rng.random() < 0.08:
                            ev.tremolo = rng.choice([1, 2, 3]) if t != "eighth" else rng.choice([1, 2])
                    m.events.append(ev)
            part.measures.append(m)
        s.parts.append(part)
    # multi-measure rests (all parts at the same time)
    if multirests and n_measures > 6:
        mi = 2
        while mi < n_measures - 2:
            if rng.random() < 0.1:
                n = rng.choice([2, 3, 4, 5, 8, 11, 16])
                n = min(n, n_measures - 1 - mi)
                if n >= 2:
                    for part in s.parts:
                        for k in range(mi, mi + n):
                            m = part.measures[k]
                            m.events = [Event(kind="rest", duration_type="whole", measure_rest=True)]
                            m.multi_rest = n if k == mi else 0
                    mi += n + 1
                    continue
            mi += 1
    # occasional ties (same pitch on the next note)
    for p in s.parts:
        for mi in range(len(p.measures)):
            respell_measure(s, p, mi)
    # barre finale
    for p in s.parts:
        p.measures[-1].barline_right = "light-heavy"
    return s


def render_pdf(score: Score, path: str, font: str = "Leland", unit: float = 9.0, page_width=2100,
               page_height=2970) -> list[str]:
    """Engraves the score with Verovio and writes it as PDF. Returns the SVGs."""
    import cairosvg
    import pymupdf
    import verovio
    tk = verovio.toolkit()
    tk.setOptions({"pageWidth": page_width, "pageHeight": page_height, "unit": unit, "font": font,
                   "scale": 100, "adjustPageHeight": False, "header": "auto", "footer": "none",
                   "breaks": "auto", "pageMarginLeft": 100, "pageMarginRight": 100})
    tk.loadData(to_musicxml(score, with_ids=True, layout=False))
    svgs = [tk.renderToSVG(i + 1) for i in range(tk.getPageCount())]
    out = pymupdf.open()
    for svg in svgs:
        pdf_bytes = cairosvg.svg2pdf(bytestring=svg.encode("utf-8"), scale=595.0 / (page_width * 0.75))
        out.insert_pdf(pymupdf.open("pdf", pdf_bytes))
    out.save(path)
    return svgs


def main():
    out_dir = sys.argv[1]
    args = [a for a in sys.argv if not a.startswith("--")]
    n = int(args[2]) if len(args) > 2 else 5
    seed = int(args[3]) if len(args) > 3 else 1
    os.makedirs(out_dir, exist_ok=True)
    rng = random.Random(seed)
    import json
    for i in range(n):
        s = random_score(rng, ornaments="--ornements" in sys.argv)
        if "--repetitions" in sys.argv:
            add_measure_repeats(rng, s)
        if "--extras" in sys.argv:
            add_extras(rng, s)
            for p in s.parts:
                for mi in range(len(p.measures)):
                    respell_measure(s, p, mi)
        font = FONTS[i % len(FONTS)]
        unit = rng.choice([7.5, 8, 9, 10])
        base = os.path.join(out_dir, f"synth_{seed}_{i:03d}")
        render_pdf(s, base + ".pdf", font=font, unit=unit)
        with open(base + ".json", "w", encoding="utf-8") as f:
            json.dump(s.to_dict(), f)
        with open(base + ".musicxml", "w", encoding="utf-8") as f:
            f.write(to_musicxml(s, with_ids=False, layout=False))
        print(base, font, unit, len(s.parts), "parties", len(s.parts[0].measures), "mesures")


if __name__ == "__main__":
    main()
