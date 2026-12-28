"""Lyrics: reading from the text layer of digital PDFs.

Under each staff, the words aligned on the same baseline, placed under the noteheads, form
a lyrics line (a verse). Each syllable is attached to the closest note; hyphens (text "-"
or a short line drawn between two syllables) give the word splitting, a long line after a
syllable the extender (melisma). Scans have no text layer: their syllables are read by OCR
under each staff (text.ocr_lyric_spans), then attached the same way."""
from __future__ import annotations

import re

import numpy as np

from .. import dictionaries as dic
from ..model import Lyric

_DASHES = {"-", "–", "—", "‐", "‑"}
_NOT_LYRIC = re.compile(r"^(\d+[.)]?|[pmfsrzn]{1,5}|cresc\.?|dim\.?|rit\.?|rall\.?|a tempo|tr|solo|tutti|"
                        r"div\.?|unis\.?|pizz\.?|arco|simile|sim\.)$", re.I)


def _is_marking(text: str) -> bool:
    """Written indication, judged on the whole text and not word by word ("a tempo", "poco rit.")."""
    text = text.strip()
    return bool(_NOT_LYRIC.match(text)) or " " in text and dic.match_term(text, "tempos", whole=True) is not None


def _words(spans):
    out = []
    for sp in spans or []:
        ws = sp.words or [(sp.text, sp.x0, sp.y0, sp.x1, sp.y1)]
        for (t, x0, y0, x1, y1) in ws:
            t = t.strip()
            if t:
                out.append(dict(text=t, x0=x0, y0=y0, x1=x1, y1=y1, size=sp.size, span=sp, italic=sp.italic,
                                bold=sp.bold))
    return out


def _dash_between(binary, a, b, d) -> bool:
    """Short horizontal line drawn between two syllables (graphical hyphen)."""
    if binary is None:
        return False
    H, W = binary.shape
    h = max(2.0, a["y1"] - a["y0"])
    x0, x1 = int(a["x1"] + 1), int(b["x0"] - 1)
    if x1 - x0 < 0.2 * d:
        return False
    y0, y1 = int(a["y0"] + 0.3 * h), int(a["y0"] + 0.85 * h)
    if y1 <= y0 or y0 < 0 or y1 > H or x0 < 0 or x1 > W:
        return False
    sub = binary[y0:y1, x0:x1] > 0
    rows = sub.sum(axis=1)
    if rows.max() < 0.15 * d:
        return False
    thick = (rows >= 0.5 * rows.max()).sum()
    return thick <= max(3, 0.3 * d) and rows.max() <= 2.2 * d


def _extender_after(binary, a, nxt_x, d) -> bool:
    """Extender line: long line at baseline level after the syllable."""
    if binary is None:
        return False
    H, W = binary.shape
    h = max(2.0, a["y1"] - a["y0"])
    x0 = int(a["x1"] + 0.1 * d)
    x1 = int(min(W, nxt_x - 0.2 * d if nxt_x else a["x1"] + 6 * d))
    if x1 - x0 < 1.5 * d:
        return False
    y0, y1 = int(a["y1"] - 0.35 * h), int(a["y1"] + 0.25 * h)
    y0, y1 = max(0, y0), min(H, y1)
    if y1 <= y0:
        return False
    sub = binary[y0:y1, x0:x1] > 0
    cols = sub.any(axis=0)
    return cols[: int(1.5 * d)].mean() > 0.85


def read_lyrics(spans, results, d: float, binary=None):
    """Attaches the syllables to the notes of each staff (ev.lyrics). Returns the set of ids of
    the text segments used, to be excluded from the markings (texts, tempos…)."""
    words = [w for w in _words([sp for sp in spans or [] if not _is_marking(sp.text)]) if not _NOT_LYRIC.match(w["text"])]
    used_spans = set()
    if not words or not results:
        return used_spans
    bounds = []
    for r in results:
        st = r.staff
        xm = (st.x0 + st.x1) / 2
        bounds.append((float(st.top(xm)), float(st.bottom(xm))))
    for i, r in enumerate(results):
        st = r.staff
        top, bot = bounds[i]
        lo = bot + 0.6 * d
        hi = bot + 10 * d
        if i + 1 < len(results):
            hi = min(hi, bounds[i + 1][0] - 0.6 * d)
        cand = [w for w in words if lo <= (w["y0"] + w["y1"]) / 2 <= hi and st.x0 - d <= w["x0"] <= st.x1 + d]
        if not cand:
            continue
        notes = []
        for x, ev in r.events:
            if ev.is_rest or ev.grace or ev.bbox is None:
                continue
            notes.append((ev.bbox.x + ev.bbox.w / 2, ev.bbox.x, ev.bbox.x + ev.bbox.w, ev))
        if len(notes) < 2:
            continue
        notes.sort(key=lambda t: t[0])
        # lines: same baseline
        lines: list[list] = []
        for w in sorted(cand, key=lambda w: w["y1"]):
            if lines and abs(w["y1"] - np.median([x["y1"] for x in lines[-1]])) < 0.35 * max(w["size"], 1.0):
                lines[-1].append(w)
            else:
                lines.append([w])
        verse = 0
        for ln in lines:
            ln.sort(key=lambda w: w["x0"])
            sylls = [w for w in ln if w["text"] not in _DASHES and not set(w["text"]) <= set("_")]
            if len(sylls) < 2:
                continue
            if sum(1 for w in sylls if w["italic"]) * 2 >= len(sylls):
                continue  # italic text ("molto pesante", "sempre staccato"): a marking
            taken: dict[int, dict] = {}
            for w in sylls:
                cx = (w["x0"] + w["x1"]) / 2
                core = w["text"].strip("-–_")
                best, bd = None, None
                for k, (ncx, nx0, nx1, ev) in enumerate(notes):
                    dc = abs(ncx - cx)
                    dl = abs(nx0 - w["x0"])  # left-aligned syllable (start of a melisma)
                    dist = min(dc, dl + 0.3 * d)
                    if dist > max(1.6 * d, 0.6 * (w["x1"] - w["x0"])):
                        continue
                    if bd is None or dist < bd:
                        best, bd = k, dist
                if best is not None and core and (best not in taken or bd < taken[best]["_d"]):
                    taken[best] = dict(w, _d=bd)
            if len(taken) < 2 or len(taken) < 0.6 * len(sylls):
                continue
            verse += 1
            # hyphens: text "-", syllable ending with "-", or a short drawn line
            order = sorted(taken.items(), key=lambda kv: kv[0])
            dash_after = {}
            for j, (k, w) in enumerate(order):
                nxt = order[j + 1][1] if j + 1 < len(order) else None
                after = w["text"].endswith(tuple(_DASHES))
                if not after:
                    xs_end = nxt["x0"] if nxt else st.x1
                    after = any(x["text"] in _DASHES and w["x1"] - 2 <= x["x0"] <= xs_end + 2 for x in ln)
                if not after and nxt is not None:
                    after = _dash_between(binary, w, nxt, d)
                if not after and nxt is None:
                    # end of system: hyphen before the margin
                    after = _dash_between(binary, w, dict(x0=min(st.x1, w["x1"] + 3 * d)), d)
                dash_after[k] = after
            prev_dash = False
            for j, (k, w) in enumerate(order):
                ev = notes[k][3]
                after = dash_after[k]
                lead = w["text"].startswith(tuple(_DASHES))
                before = prev_dash or lead
                syl = ("middle" if after else "end") if before else ("begin" if after else "single")
                nxt_x = order[j + 1][1]["x0"] if j + 1 < len(order) else None
                ext = bool((not after) and _extender_after(binary, w, nxt_x, d))
                text = w["text"].strip("".join(_DASHES) + "_")
                ev.lyrics = [ly for ly in ev.lyrics if ly.verse != verse] + [Lyric(text, verse, syl, ext)]
                prev_dash = after
            for w in ln:
                used_spans.add(id(w["span"]))
    return used_spans


def fix_syllabic(score) -> None:
    """After assembly: syllables of a word split by a system break (the hyphen stays at the end
    of the line)."""
    for p in score.parts:
        last: dict[int, Lyric] = {}
        for m in p.measures:
            for e in m.events:
                for ly in e.lyrics:
                    prev = last.get(ly.verse)
                    if prev is not None and prev.syllabic in ("begin", "middle"):
                        if ly.syllabic == "single":
                            ly.syllabic = "end"
                        elif ly.syllabic == "begin":
                            ly.syllabic = "middle"
                    last[ly.verse] = ly
