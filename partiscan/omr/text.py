"""Reading of the text layer of digital PDFs (title, composer, instrument names) and masking
of the text before music recognition."""
from __future__ import annotations

import os
import re

import numpy as np

from dataclasses import dataclass, field

MUSIC_FONT_HINTS = ("bravura", "leland", "opus", "maestro", "petrucci", "emmentaler", "sonata", "engraver",
                    "jazz", "november", "gonville", "feta", "petaluma", "leipzig", "gootville", "finale",
                    "sebastian", "inkpen", "reprise", "musescore", "revere", "broadway", "goldenage",
                    "golden age", "tamburo", "kousaku", "anastasia", "toccata", "susato", "fiddle", "metdemo",
                    "musicalsymbols", "musical symbols", "lassus", "wiede", "plainchant", "sonora")


# accidental glyphs of music fonts (SMuFL, Maestro/Opus/Petrucci, Revere…)
MUSIC_ACCIDENTALS = str.maketrans({"\ue260": "♭", "\ue262": "♯", "\ue261": "♮", "b": "♭", "∫": "♭",
                                   "#": "♯", "n": "♮"})


@dataclass
class TextSpan:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    size: float
    bold: bool
    italic: bool
    words: list = field(default_factory=list)  # [(text, x0, y0, x1, y1)]: words separated by spaces


def _is_music(span) -> bool:
    font = span.get("font", "").lower()
    if any(h in font for h in MUSIC_FONT_HINTS):
        return True
    t = span.get("text", "")
    return any(0xE000 <= ord(ch) <= 0xF8FF or 0x1D100 <= ord(ch) <= 0x1D1FF for ch in t)


def _printed_once(items, key) -> list:
    """Without the texts written several times at the same place in the PDF (object doubled in the engraving
    program, false bold): a single one is seen on the page. key(item): (text, x, y, size)."""
    out, seen = [], {}
    for it in items:
        t, x, y, size = key(it)
        same = seen.setdefault(t, [])
        if any(abs(x - x2) <= 0.08 * size and abs(y - y2) <= 0.08 * size for x2, y2 in same):
            continue
        same.append((x, y))
        out.append(it)
    return out


def _page_text_spans(pdf_path: str, page: int, dpi: int = 300) -> list[TextSpan]:
    """Text of the page in pixels (at the rendering resolution)."""
    import pymupdf
    out = []
    k = dpi / 72.0
    try:
        with pymupdf.open(pdf_path) as doc:
            d = doc[page].get_text("rawdict")
    except Exception:
        return out
    for block in d.get("blocks", []):
        for line in block.get("lines", []):
            for sp in line.get("spans", []):
                chars = sp.get("chars", [])
                raw = "".join(ch.get("c", "") for ch in chars) if chars else sp.get("text", "")
                sp = dict(sp, text=raw)
                t = raw.strip(" \r\n")
                if not t:
                    continue
                if _is_music(sp):
                    # accidentals of instrument names ("B♭ Clarinet") written in the music font: kept as text
                    t2 = t.translate(MUSIC_ACCIDENTALS)
                    if not (t2 and len(t2) <= 2 and all(ch in "♭♯♮" for ch in t2)):
                        continue
                    t = t2
                    for ch in chars:
                        ch["c"] = ch.get("c", "").translate(MUSIC_ACCIDENTALS)
                x0, y0, x1, y1 = sp["bbox"]
                flags = sp.get("flags", 0)
                ts = TextSpan(t, x0 * k, y0 * k, x1 * k, y1 * k, sp.get("size", 10) * k,
                              bool(flags & 16), bool(flags & 2))
                cur = []
                for ch in chars + [None]:
                    if ch is None or ch.get("c", " ").isspace():
                        if cur:
                            bx0 = min(c["bbox"][0] for c in cur) * k
                            by0 = min(c["bbox"][1] for c in cur) * k
                            bx1 = max(c["bbox"][2] for c in cur) * k
                            by1 = max(c["bbox"][3] for c in cur) * k
                            ts.words.append(("".join(c["c"] for c in cur), bx0, by0, bx1, by1))
                        cur = []
                    else:
                        cur.append(ch)
                out.append(ts)
    return _printed_once(out, lambda s: (s.text, s.x0, s.y0, s.size))


@dataclass
class MusicChar:
    char: str
    x0: float
    y0: float
    x1: float
    y1: float
    ox: float  # origin (baseline)
    oy: float
    size: float
    font: str


def _page_music_chars(pdf_path: str, page: int, dpi: int = 300) -> list[MusicChar]:
    """Music-font characters of the page (SMuFL or older Opus/Maestro-type fonts), in pixels,
    with their origin: engraving software writes dynamics, fermatas, noteheads… with them."""
    import pymupdf
    out = []
    k = dpi / 72.0
    try:
        with pymupdf.open(pdf_path) as doc:
            d = doc[page].get_text("rawdict")
    except Exception:
        return out
    for block in d.get("blocks", []):
        for line in block.get("lines", []):
            for sp in line.get("spans", []):
                if not _is_music(sp):
                    continue
                font = sp.get("font", "")
                for ch in sp.get("chars", []):
                    c = ch.get("c", "")
                    if not c or c.isspace():
                        continue
                    x0, y0, x1, y1 = ch["bbox"]
                    ox, oy = ch.get("origin", (x0, y1))
                    out.append(MusicChar(c, x0 * k, y0 * k, x1 * k, y1 * k, ox * k, oy * k,
                                         sp.get("size", 10) * k, font))
    return _printed_once(out, lambda c: ((c.char, c.font), c.ox, c.oy, c.size))


def guess_metadata(spans: list[TextSpan], page_width: float, first_staff_top: float | None):
    """Title (largest text at the top), subtitle, composer (on the right) and part name (top
    left, like "Hautbois 1" on a separate part)."""
    top_limit = first_staff_top if first_staff_top else page_width * 0.35
    head = [s for s in spans if s.y1 <= top_limit + 5]
    title = subtitle = composer = part = ""
    if head:
        biggest = max(head, key=lambda s: s.size)
        title_spans = [s for s in head if abs(s.size - biggest.size) < 0.5 and abs(s.y0 - biggest.y0) < biggest.size]
        title = ""
        prev = None
        for s_ in sorted(title_spans, key=lambda s: s.x0):
            if prev is not None and s_.x0 - prev.x1 > 0.15 * max(1.0, s_.y1 - s_.y0):
                title += " "
            title += s_.text
            prev = s_
        rest = [s for s in head if s not in title_spans]
        centered = [s for s in rest if abs((s.x0 + s.x1) / 2 - page_width / 2) < page_width * 0.12]
        if centered:
            subtitle = max(centered, key=lambda s: s.size).text
        right = [s for s in rest if s.x1 > page_width * 0.65 and s not in centered]
        if right:
            composer = " ".join(s.text for s in sorted(right, key=lambda s: (s.y0, s.x0))[:2])
        left = [s for s in rest if s.x1 < page_width * 0.35 and s not in centered
                and s.y1 < biggest.y1 + biggest.size]
        if left:
            first = min(left, key=lambda s: (s.y0 + s.y1) / 2)
            c0 = (first.y0 + first.y1) / 2
            line = sorted([s for s in left if abs((s.y0 + s.y1) / 2 - c0) < 0.5 * max(1.0, first.y1 - first.y0)],
                          key=lambda s: s.x0)
            part = ""
            for k, s_ in enumerate(line):
                if k and s_.x0 - line[k - 1].x1 > 0.15 * max(1.0, s_.y1 - s_.y0):
                    part += " "
                part += s_.text
    from ..dictionaries import repair_display
    return tuple(repair_display(t).strip() for t in (title, subtitle, composer, part))


def _no_instrument(label: str) -> bool:
    """Label without an instrument name ("in C 1/2.", "in Es 3/4"): only a key and section
    numbers."""
    import re as _re
    keys = {"c", "d", "e", "f", "g", "a", "b", "h", "es", "as", "des", "ges", "bb", "eb", "b♭", "e♭", "a♭",
            "do", "ré", "re", "mi", "fa", "sol", "la", "si", "si♭", "mi♭", "la♭", "u", "und"}
    toks = _re.sub(r"[\d./,()\-]", " ", label or "").lower().split()
    toks = [t for t in toks if t not in ("in", "en")]
    return bool(label) and all(t in keys for t in toks) and bool(_re.search(r"\b(?:in|en)\b", label or ""))


def _band(st):
    """Vertical zone of a staff's name: the staff and one staff space around it; one-line staff
    (percussion): 1.5 staff spaces around the line (its 4 other lines are virtual and overlap
    the neighbouring staves)."""
    xm = (st.x0 + st.x1) / 2
    top, bot = float(st.top(xm)), float(st.bottom(xm))
    if (getattr(st, "n_lines", 5) or 5) < 5:
        ys = [float(y) for y in st.line_ys(xm)] if hasattr(st, "line_ys") else [(top + bot) / 2]
        c = (min(ys) + max(ys)) / 2 if (getattr(st, "n_lines", 5) or 5) > 1 else (top + bot) / 2
        h = (max(ys) - min(ys)) / 2 if (getattr(st, "n_lines", 5) or 5) > 1 else 0.0
        return c - h - 1.5 * st.space, c + h + 1.5 * st.space, top, bot
    return top - st.space, bot + st.space, top, bot


def _span_owners(spans, staves):
    """Staff (or staves) of each margin text: the one whose zone contains the middle of the
    text; text centred in the space between two staves of the same system ("4 Cors en Fa"
    written between the two horn staves): both. None: disabled."""
    from .. import dictionaries as _dic
    sts = sorted(staves, key=lambda st: _band(st)[2])
    bands = [_band(st) for st in sts]
    own = {}
    # "Celli" and "geth." under it, "1.Viol." / "4 fach" / "geth.": one text, placed by its middle
    middle = {}
    x_left = min(st.x0 for st in staves) + 2 if staves else 0
    marg = sorted([s for s in spans if s.x0 < x_left], key=lambda s: s.y0)
    for k, sp in enumerate(marg):
        if _dic.match_instrument(sp.text)[0] is None:
            continue
        block = [sp]
        for o in marg[k + 1:k + 4]:
            if _dic.is_playing_text(o.text) and o.y0 - block[-1].y1 < 0.6 * (sp.y1 - sp.y0) \
                        and o.x0 < sp.x1 and sp.x0 < o.x1:
                block.append(o)
            else:
                break
        if len(block) > 1:
            middle.update({id(o): (block[0].y0 + block[-1].y1) / 2 for o in block})
    for sp in spans:
        c = middle.get(id(sp), (sp.y0 + sp.y1) / 2)
        can_share = id(sp) in middle or _dic.match_instrument(sp.text)[0] is not None
        inside = [k for k, b in enumerate(bands) if b[0] <= c <= b[1]]
        if inside:
            k = min(inside, key=lambda k: abs((bands[k][2] + bands[k][3]) / 2 - c))
            # in the zone of a staff but centred in the space separating it from the next one
            gap = None
            for a in (k - 1, k):
                if 0 <= a < len(sts) - 1 and getattr(sts[a], "system", 0) == getattr(sts[a + 1], "system", 0):
                    ya, yb = bands[a][3], bands[a + 1][2]
                    g = yb - ya
                    if g >= 2.0 * sts[a].space and ya < c < yb and abs(c - (ya + yb) / 2) <= 0.25 * g \
                            and (sts[a].n_lines if hasattr(sts[a], "n_lines") else 5) == 5 \
                            and (sts[a + 1].n_lines if hasattr(sts[a + 1], "n_lines") else 5) == 5:
                        gap = a
            own[id(sp)] = (sts[gap].index, sts[gap + 1].index) if gap is not None and can_share \
                else (sts[k].index,)
            continue
        for a in range(len(sts) - 1):
            ya, yb = bands[a][3], bands[a + 1][2]
            g = yb - ya
            if ya < c < yb and getattr(sts[a], "system", 0) == getattr(sts[a + 1], "system", 0) \
                    and abs(c - (ya + yb) / 2) <= 0.25 * g and can_share:
                own[id(sp)] = (sts[a].index, sts[a + 1].index)
                break
        if id(sp) not in own:
            # outside any zone: the closest staff (as before)
            near = [k for k, b in enumerate(bands) if sp.y1 >= b[2] - sts[k].space and sp.y0 <= b[3] + sts[k].space]
            if near:
                k = min(near, key=lambda k: abs((bands[k][2] + bands[k][3]) / 2 - c))
                own[id(sp)] = (sts[k].index,)
    return own


def _voice_letter(name: str) -> bool:
    """Voice written as its initial alone ("T.", "B.", "S", "A.", "Bar.", "C.")."""
    import re as _re
    return bool(_re.fullmatch(r"\s*(?:S|A|T|B|C|Bar|Br|Ms|Mz|Sop|Ten|Bs)\.?\s*(?:[0-9IV]+)?\s*", name or ""))


def instrument_names(spans: list[TextSpan], staves) -> dict[int, str]:
    """Name written to the left of each staff (staff index → name)."""
    names = {}
    if staves:
        # margin: a short word much smaller than the names (OCR of the brace or of a dynamic between the two
        # staves of a harp, "pon.." read as "Pistons") is not a name
        x_left = min(st.x0 for st in staves) + 2
        marg = [s for s in spans if s.x1 <= x_left and any(ch.isalpha() for ch in s.text)]
        if len(marg) >= 4:
            hs = sorted(s.y1 - s.y0 for s in marg)
            h_med = hs[len(hs) // 2]
            spans = [s for s in spans if s not in marg or s.y1 - s.y0 >= 0.55 * h_med
                     or sum(ch.isalpha() for ch in s.text) > 4]
            # the lower half of a name read a second time ("narie" inside "Harfe")
            def inside(s, o):
                return o is not s and o.y0 <= s.y0 and s.y1 <= o.y1 + 0.2 * (o.y1 - o.y0) and s.x0 < o.x1 and o.x0 < s.x1 \
                    and s.y1 - s.y0 < 0.6 * (o.y1 - o.y0)
            spans = [s for s in spans if not (s in marg and any(inside(s, o) for o in marg))]
    gone = getattr(staves[0], "dropped", None) if staves else None
    if gone:
        # name in front of a staff deleted by hand: not the name of its neighbour
        left = min(st.x0 for st in staves) + 2

        def on(s, a, b):
            return a - (b - a) / 4 <= (s.y0 + s.y1) / 2 <= b + (b - a) / 4
        spans = [s for s in spans if s.x1 > left or not any(on(s, a, b) for a, b in gone)
                 or any(on(s, float(st.top((st.x0 + st.x1) / 2)), float(st.bottom((st.x0 + st.x1) / 2)))
                        for st in staves)]
    owners = _span_owners(spans, staves)
    for st in staves:
        xm = (st.x0 + st.x1) / 2
        top, bot = float(st.top(xm)), float(st.bottom(xm))
        if owners is not None:
            cand = [s for s in spans if s.x1 <= st.x0 + 2 and owners.get(id(s), ()) == (st.index,)]
        else:
            cand = [s for s in spans if s.x1 <= st.x0 + 2 and s.y1 >= top - st.space and s.y0 <= bot + st.space]
        if cand:
            import re as _re
            # accidental in the music font ("B♭"): attached to the preceding word
            accs_ = [a for a in cand if all(ch in "♭♯♮" for ch in a.text)]
            rest_ = [sp for sp in cand if sp not in accs_]
            for a in accs_:
                h = max(1.0, a.y1 - a.y0)
                best = None
                for sp in rest_:
                    if abs((sp.y0 + sp.y1) / 2 - (a.y0 + a.y1) / 2) > 1.2 * h:
                        continue
                    for wi, (t, x0, y0, x1, y1) in enumerate(sp.words or [(sp.text, sp.x0, sp.y0, sp.x1, sp.y1)]):
                        gap = a.x0 - x1
                        if x0 < a.x0 and -0.5 * h <= gap < 0.6 * h and (best is None or abs(gap) < best[0]):
                            best = (abs(gap), sp, wi)
                if best is None:
                    continue
                _, sp, wi = best
                ws = list(sp.words or [(sp.text, sp.x0, sp.y0, sp.x1, sp.y1)])
                t, x0, y0, x1, y1 = ws[wi]
                ws[wi] = (t + a.text, x0, y0, max(x1, a.x1), y1)
                sp.words = ws
                sp.text = " ".join(w[0] for w in ws)
                cand = [c for c in cand if c is not a]
            nums = [s for s in cand if _re.fullmatch(r"[\d.,\s]+", s.text)]
            words = [s for s in cand if s not in nums]
            # part numbers written one under the other ("1 / 2"): at the end
            lines_: list[list] = []
            accs = [w for w in words if all(ch in "♭♯♮" for ch in w.text)]
            for w in sorted([w for w in words if w not in accs], key=lambda s: (s.y0 + s.y1) / 2):
                c = (w.y0 + w.y1) / 2
                if lines_ and abs(c - lines_[-1][0]) < 0.5 * max(1.0, w.y1 - w.y0):
                    lines_[-1][1].append(w)
                else:
                    lines_.append([c, [w]])
            for a_ in accs:  # "B♭": the accidental (music font, taller) follows the letter
                c = (a_.y0 + a_.y1) / 2
                best = min(lines_, key=lambda ln: abs(ln[0] - c)) if lines_ else None
                if best is not None and abs(best[0] - c) < 1.2 * max(1.0, a_.y1 - a_.y0):
                    best[1].append(a_)
                else:
                    lines_.append([c, [a_]])
            ws = [w for _, ln in lines_ for w in sorted(ln, key=lambda s: s.x0)]
            txt = ""
            for k, w in enumerate(ws):
                is_acc = all(ch in "♭♯♮" for ch in w.text)
                if k and not is_acc and not (abs(w.y0 - ws[k - 1].y0) < 0.5 * max(1.0, w.y1 - w.y0)
                                             and w.x0 - ws[k - 1].x1 < 0.15 * max(1.0, w.y1 - w.y0)):
                    txt += " "
                if is_acc:
                    txt = txt.rstrip()
                txt += w.text
            if nums:
                txt += " " + " ".join(s.text.strip() for s in sorted(nums, key=lambda s: (s.y0, s.x0)))
            from ..dictionaries import repair_display
            names[st.index] = repair_display(txt).strip()
    # name centred between two staves ("4 Cors en Fa", "Hr." between "(C)" and "(Es)"): applies to both;
    # placed in front of an indication without an instrument (key, numbers)
    if owners is not None:
        from ..dictionaries import repair_display
        from .. import dictionaries as _dic
        by_idx = {st.index: st for st in staves}
        for sp in spans:
            own = owners.get(id(sp), ())
            if len(own) != 2 or not any(ch.isalpha() for ch in sp.text):
                continue
            if any(sp.x1 > by_idx[i].x0 + 2 for i in own if i in by_idx):
                continue
            t = repair_display(sp.text).strip()
            for i in own:
                cur = names.get(i, "")
                if not cur:
                    names[i] = t
                elif _dic.is_playing_text(t):
                    names[i] = f"{cur} {t}"
                elif _no_instrument(cur) or _dic.match_instrument(cur)[0] is None:
                    names[i] = f"{t} {cur}"
                elif _voice_letter(cur) and _dic.match_instrument(t)[0] is None:
                    # "T." / "B." on either side of "Dragons" (chorus, character): voices of that group, not
                    # the timpani or the bassoons their letter abbreviates
                    names[i] = f"{t} {cur}"
    # piano, harp: name centred on the brace, between the two staves of the instrument
    sts = sorted(staves, key=lambda st: float(st.top((st.x0 + st.x1) / 2)))
    for a, b in zip(sts, sts[1:]):
        if getattr(a, "system", 0) != getattr(b, "system", 0):
            continue
        na, nb = names.get(a.index), names.get(b.index)
        voices_ = bool(na and nb and _voice_letter(na) and _voice_letter(nb))
        if (na or nb) and not (na and nb and _no_instrument(na) and _no_instrument(nb)) and not voices_:
            continue
        ya = float(a.bottom((a.x0 + a.x1) / 2))
        yb = float(b.top((b.x0 + b.x1) / 2))
        mid = [s for s in spans if s.x1 <= min(a.x0, b.x0) + 2 and ya + a.space < (s.y0 + s.y1) / 2 < yb - a.space
               and any(ch.isalpha() for ch in s.text)]
        if len(mid) == 1:
            from ..dictionaries import repair_display
            from .. import dictionaries as _dic2
            t = repair_display(mid[0].text).strip()
            if voices_ and _dic2.match_instrument(t)[0] is not None:
                continue   # instrument name of a neighbouring staff, not a chorus or a character
            if na and nb:
                # "4 Hörner" centred between "in C 1/2" and "in Es 3/4": common name
                names[a.index], names[b.index] = f"{t} {na}", f"{t} {nb}"
            else:
                names[a.index] = names[b.index] = t
    # "Contrebasses divisées en 3" written in front of the middle staff: applies to the neighbouring staves
    # without a name (one staff per division)
    import re as _re2
    for k, st in enumerate(sts):
        nm = names.get(st.index, "")
        m = _re2.search(r"div\w*\.?\s*(?:en|in|à|a)\s*([2-4])\b", nm or "", flags=_re2.I)
        if not m:
            continue
        n = int(m.group(1))
        for a in sorted(range(k - n + 1, k + 1), key=lambda a: abs((a + (n - 1) / 2) - k)):
            win = sts[a:a + n] if a >= 0 else []
            if len(win) == n and all(getattr(w, "system", 0) == getattr(st, "system", 0) for w in win) \
                    and all(not names.get(w.index) for w in win if w is not st):
                for w in win:
                    names[w.index] = nm
                break
    return names


def _named_count(names: dict, staves) -> int:
    """Staves whose read name designates an instrument of the dictionary."""
    from .. import dictionaries as dic
    return sum(1 for st in staves if names.get(st.index) and dic.match_instrument(names[st.index])[0] is not None)


def check_layer_names(names: dict, staves, gray) -> tuple:
    """Names taken from the text layer of a PDF: OCR layer of a sharing site (kupdf…) often
    wrong — mangled names, shifted from one staff to another. If staves remain without a
    recognised instrument, the margin is re-read by our OCR; its names are kept if they
    recognise clearly more staves. Returns (names, True if the OCR was preferred)."""
    if gray is None or not staves or len(staves) < 3:
        return names, False
    n = len(staves)
    k0 = _named_count(names, staves)
    if k0 >= n or not ocr_available():
        return names, False
    try:
        spans = ocr_spans(gray, staves, top=False, small=False)
        n2 = instrument_names(spans, staves) if spans else {}
    except Exception:  # noqa: BLE001
        return names, False
    k2 = _named_count(n2, staves)
    if k2 >= k0 + max(2, int(0.1 * n)):
        return n2, True
    return names, False


def plausible_ocr_text(t: str) -> bool:
    """Text of an OCR layer that looks like a real word (or measure number, tempo), and not like
    musical signs read as letters ("u-~", "-o-", "~u-", ",")."""
    t = (t or "").strip()
    if not t:
        return False
    letters = sum(ch.isalpha() for ch in t)
    digits = sum(ch.isdigit() for ch in t)
    if digits and not letters:
        return True  # measure number, rehearsal mark, tempo
    if letters < 2:
        return False
    # dots and spaces of abbreviations ("E.H.", "B. Cl.", "T. Sax.") not counted
    core_len = len(t.replace(" ", "").replace(".", "")) or 1
    if (letters + digits) / core_len < 0.6:
        return False
    # runs of "o", "u", "O": round noteheads read as letters
    if set(t.lower()) <= set("ou0-~_=|.,:;'\"`^ "):
        return False
    # notes above the staff read as text ("F5P-~fL'", "f'l-fLf:fLt:"): tilde, colon or alternating case in the
    # middle of a word
    if "~" in t:
        return False
    for w in re.split(r"[\s\-]+", t):
        core = w.strip(".,;:'\"()[]")
        if ":" in core:
            return False
        flips = sum(1 for a, b in zip(core, core[1:]) if a.islower() and b.isupper())
        if flips >= 2 or (flips and len(core) <= 4):
            return False
    return True


def mask_text(binary, spans: list[TextSpan], staves, margin: int = 3):
    """Erases the text located outside the staves (titles, indications, rehearsal marks) so that
    it is not taken for notes. Only strokes entirely contained in the text zone are erased: a
    frame or a slur crossing it is kept. Text inside the staff is preserved."""
    import cv2
    import numpy as np
    out = binary.copy()
    H, W = out.shape
    n, lab, stats, _ = cv2.connectedComponentsWithStats(np.ascontiguousarray(out), connectivity=8)
    for s in spans:
        x0, y0 = max(0, int(s.x0) - margin), max(0, int(s.y0) - margin)
        x1, y1 = min(W, int(s.x1) + margin), min(H, int(s.y1) + margin)
        inside = False
        for st in staves:
            xm = (st.x0 + st.x1) / 2
            if float(st.top(xm)) - 0.5 * st.space <= (y0 + y1) / 2 <= float(st.bottom(xm)) + 0.5 * st.space \
                    and x1 > st.x0:
                inside = True
                break
        if inside or x1 <= x0 or y1 <= y0:
            continue
        ids = np.unique(lab[y0:y1, x0:x1])
        for i in ids:
            if i == 0:
                continue
            bx, by, bw, bh, _ = stats[i]
            if bx >= x0 and by >= y0 and bx + bw <= x1 and by + bh <= y1:
                sub = out[by:by + bh, bx:bx + bw]
                sub[lab[by:by + bh, bx:bx + bw] == i] = 0
    return out


# ---------------------------------------------------------------- OCR of scans
OCR_ENABLED = [True]
_ocr_engine = [None, None]  # (moteur, erreur)


def ocr_available() -> bool:
    if not OCR_ENABLED[0]:
        return False
    if _ocr_engine[0] is None and _ocr_engine[1] is None:
        try:
            from rapidocr import RapidOCR  # module facultatif (requirements.txt)
            params = {"Global.log_level": "error", "Det.limit_type": "max",
                      "Det.limit_side_len": 1600, "Global.max_side_len": 4000}
            import os as _os
            nt = _os.environ.get("PS_ORT_THREADS")
            if nt:
                # parallel reading process: the OCR limits itself to its share of the cores
                params["EngineConfig.onnxruntime.intra_op_num_threads"] = max(1, int(nt))
                params["EngineConfig.onnxruntime.inter_op_num_threads"] = 1
            try:
                _ocr_engine[0] = RapidOCR(params=params)
            except Exception:  # noqa: BLE001 — rapidocr version without these settings
                params.pop("EngineConfig.onnxruntime.intra_op_num_threads", None)
                params.pop("EngineConfig.onnxruntime.inter_op_num_threads", None)
                _ocr_engine[0] = RapidOCR(params=params)
        except Exception as ex:  # noqa: BLE001 — without OCR, reading continues
            _ocr_engine[1] = ex
    return _ocr_engine[0] is not None


def _zoom(d: float) -> float:
    """Enlargement of the small zones passed to the OCR: 2 times (small characters), less when
    the staff space is already large (page rendered at a high scale: needlessly heavy images,
    the OCR reduces them anyway)."""
    if d <= 24:
        return 2.0
    return max(1.0, 48.0 / d)


def _ocr_stacked(imgs, pad: int = 24) -> list:
    """Images stacked into a single one (white border), read in a single OCR call: texts of each
    image (coordinates in the image)."""
    import cv2
    if not imgs:
        return []
    wmax = max(t.shape[1] for t in imgs) + 2 * pad
    rows, spans_y, y = [], [], 0
    for t in imgs:
        b = cv2.copyMakeBorder(t, pad, pad, pad, wmax - t.shape[1] - pad, cv2.BORDER_CONSTANT, value=255)
        rows.append(b)
        spans_y.append(y)
        y += b.shape[0]
    out = [[] for _ in imgs]
    for sp in _ocr_region(np.vstack(rows), 0, 0):
        c = (sp.y0 + sp.y1) / 2
        k = max(i for i, y0_ in enumerate(spans_y) if y0_ <= c) if c >= 0 else 0
        dy, dx = spans_y[k] + pad, pad
        sp.y0, sp.y1, sp.x0, sp.x1 = sp.y0 - dy, sp.y1 - dy, sp.x0 - dx, sp.x1 - dx
        sp.words = [(sp.text, sp.x0, sp.y0, sp.x1, sp.y1)]
        out[k].append(sp)
    return out


def _margin_name(sp, right: float, d: float):
    """Name read in the margin, cut at right (px): the frame given by the OCR goes a little beyond the
    image it was given, and a name reaching over the start of the staff was not taken for its name. A small
    brace stuck to a short name is read with it ("ve.1|" for "Vc." before a brace): the frame is then much
    taller than a line of text (d: staff space), and the strokes at the end are removed."""
    if sp.x1 >= right - d and sp.y1 - sp.y0 > 5 * d:
        t = re.sub(r"(?<=[A-Za-zÀ-ÿ]\.)\s*[1lI]?\s*[|{}\[\]()!]+$", "", sp.text)
        if t != sp.text:
            sp.text = t
            sp.words = []
    if sp.x1 > right > sp.x0:
        sp.x1 = float(right)
        sp.words = [(t, a, b, min(c, sp.x1), e) for t, a, b, c, e in sp.words]
    sp.words = sp.words or [(sp.text, sp.x0, sp.y0, sp.x1, sp.y1)]
    return sp


def _ocr_region(img, x0: int, y0: int) -> list:
    eng = _ocr_engine[0]
    if img.size == 0 or min(img.shape[:2]) < 20:
        return []
    try:
        r = eng(img, use_det=True, use_cls=False, use_rec=True)
    except Exception:  # noqa: BLE001
        return []
    out = []
    if r is None or r.boxes is None:
        return out
    for box, txt, sc in zip(r.boxes, r.txts, r.scores):
        txt = (txt or "").strip()
        if not txt or float(sc) < 0.6:
            continue
        bx0, by0 = float(box[:, 0].min()) + x0, float(box[:, 1].min()) + y0
        bx1, by1 = float(box[:, 0].max()) + x0, float(box[:, 1].max()) + y0
        out.append(TextSpan(txt, bx0, by0, bx1, by1, by1 - by0, False, False, words=[(txt, bx0, by0, bx1, by1)]))
    return out


def _vertical_blocks(margin, d: float) -> list:
    """Blocks of text written at 90° in the margin of a system (d: staff space): [(x0, y0, x1, y1)]. Its letters follow one
    another from top to bottom without a hole over several staff spaces, whereas the horizontal names leave a hole
    at each staff. No OCR here: a few milliseconds per page."""
    import cv2
    ink = (margin < 160).astype(np.uint8)
    n, _lab, st, _c = cv2.connectedComponentsWithStats(ink, connectivity=8)
    letters = np.zeros_like(ink)
    boxes = []
    for x, y, w, h, a in st[1:n]:
        # letters only: neither the brace and the bracket, nor the specks
        if max(w, h) <= 2.6 * d and max(w, h) >= 0.25 * d and a >= 0.03 * d * d:
            letters[y:y + h, x:x + w] = 1
            boxes.append((x, y, w, h))
    if len(boxes) < 6:
        return []
    kv = np.ones((max(3, int(1.1 * d)) | 1, 1), np.uint8)   # joins the letters and the words of a column
    col = cv2.morphologyEx(cv2.copyMakeBorder(letters, 2 * int(d), 2 * int(d), 0, 0, cv2.BORDER_CONSTANT, value=0),
                           cv2.MORPH_CLOSE, kv)[2 * int(d):-2 * int(d) or None]
    n, lab, st, _c = cv2.connectedComponentsWithStats(col, connectivity=4)
    lines = []
    for k in range(1, n):
        x, y, w, h = (int(v) for v in st[k][:4])
        inside = [b for b in boxes if x <= b[0] + b[2] / 2 < x + w and y <= b[1] + b[3] / 2 < y + h]
        # letters one above the other: horizontal lines ("Horn / in F / 2.4.") are much further apart
        steps, low = 0, -1.0
        for b in sorted(inside, key=lambda b: b[1] + b[3] / 2):
            if b[1] + b[3] / 2 > low:
                steps, low = steps + 1, b[1] + b[3]
        if h >= 4.5 * d and 0.6 * d <= w <= 0.75 * h and steps >= 5 and h <= 1.8 * d * steps \
                and len(inside) <= 1.5 * steps:
            lines.append([x, y, x + w, y + h])
    # lines of the same text, side by side; a shorter first line ("Viol. I.") next to a long one
    out = []
    for ln in sorted(lines, key=lambda b: b[1] - b[3]):
        for o in out:
            if ln[0] - o[2] < 1.5 * d and o[0] - ln[2] < 1.5 * d and min(ln[3], o[3]) - max(ln[1], o[1]) > 0:
                o[:] = [min(o[0], ln[0]), min(o[1], ln[1]), max(o[2], ln[2]), max(o[3], ln[3])]
                break
        else:
            out.append(list(ln))
    for o in out:
        grown = True
        while grown:
            grown = False
            for x, y, w, h in boxes:
                if o[1] <= y + h / 2 <= o[3] and x < o[2] + 1.2 * d and x + w > o[0] - 1.2 * d \
                        and not (o[0] <= x and x + w <= o[2]):
                    o[0], o[2], grown = min(o[0], x), max(o[2], x + w), True
    return [tuple(o) for o in out]


def _vertical_names(gray, xl: int, ya: int, yb: int, d: float) -> list:
    """Names written at 90° in the margin ("Viol. I. / in 4 gleich stark besetzten Partien.", from bottom to top along a
    brace): [(block (x0, y0, x1, y1), TextSpan)]. The span is upright, in the middle of its block, as a name
    printed horizontally at the middle of the brace; only the line of the instrument is kept."""
    import cv2
    from .. import dictionaries as dic
    m = gray[ya:yb, :xl]
    out = []
    for x0, y0, x1, y1 in _vertical_blocks(m, d):
        pad = int(0.4 * d)
        crop = m[max(0, y0 - pad):y1 + pad, max(0, x0 - pad):x1 + pad]
        fz = _zoom(d)
        best = None
        for turn in (cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_90_COUNTERCLOCKWISE):
            img = cv2.resize(cv2.rotate(crop, turn), None, fx=fz, fy=fz, interpolation=cv2.INTER_CUBIC)
            img = cv2.copyMakeBorder(img, 24, 24, 24, 24, cv2.BORDER_CONSTANT, value=255)
            rows = sorted(_ocr_region(img, 0, 0), key=lambda sp: ((sp.y0 + sp.y1) / 2, sp.x0))
            texts = [sp.text for sp in rows if any(ch.isalpha() for ch in sp.text)]
            named = next((t for t in texts if dic.match_instrument(t)[0] is not None), None)
            val = (named is not None, sum(ch.isalpha() for t in texts for ch in t))
            if best is None or val > best[0]:
                best = (val, named or " ".join(texts))
            if named:
                break   # from bottom to top: the usual direction
        (named, n), t = best[0], best[1].strip()
        if not named and n < 6:
            continue   # not a text: left to the usual OCR
        c, h = ya + (y0 + y1) / 2, 0.9 * d
        box = (float(x0), c - h, float(x1), c + h)
        sp = TextSpan(t, *box, 2 * h, False, False, words=[(t, *box)])
        out.append(((int(x0), int(ya + y0), int(x1), int(ya + y1)), sp))
    return out


_ocr_cache: dict = {}


def ocr_spans(gray, staves, top: bool = True, small: bool = True) -> list:
    """Text of a scanned page without a text layer, read by OCR (RapidOCR, ONNX models shipped
    with the module): the left margin (instrument names) and the top of the page (title,
    composer). The rest of the page (notes) is not passed to the OCR: faster, and no notes
    taken for letters."""
    if not ocr_available() or not staves:
        return []
    import hashlib
    from .. import dictionaries as dic
    H, W = gray.shape[:2]
    d = float(staves[0].space)
    x_left = int(min(st.x0 for st in staves) - 0.3 * d)
    y_top = int(min(float(st.top((st.x0 + st.x1) / 2)) for st in staves) - 3 * d)
    # the same page is read by the OCR at instrument detection then at reading
    key = (gray.shape, hashlib.md5(gray[::4, ::4].tobytes()).hexdigest(), x_left // 4, y_top // 4, top, small)
    if key in _ocr_cache:
        return list(_ocr_cache[key])
    spans = []
    # left margin, system by system (each system starts at its own x: the first, further right, leaves room
    # for the instrument names)
    groups: dict = {}
    for st in staves:
        groups.setdefault(getattr(st, "system", 0), []).append(st)
    for sts in groups.values():
        # start of the system's staves: the median (a staff read too far left, because of the small chord
        # notes of the timpani in front of it, cut the names)
        xs_ = sorted(st.x0 for st in sts)
        xl = int(min(xs_[len(xs_) // 2], xs_[0] + 6 * d) - 0.3 * d)
        if xl <= 3 * d:
            continue
        # slices of a few staves, cut between two staves (the OCR reduces images that are too tall, and a name
        # cut in two is misread)
        sts = sorted(sts, key=lambda st: float(st.top((st.x0 + st.x1) / 2)))
        up, level = [], []
        mid = [(st.x0 + st.x1) / 2 for st in (sts[0], sts[-1])]
        up = _vertical_names(gray, xl, int(max(0, float(sts[0].top(mid[0])) - 2.5 * d)),
                             int(min(H, float(sts[-1].bottom(mid[1])) + 2.5 * d)), d)
        if up:
            # text at 90°: hidden from the OCR of the horizontal names, which read scraps of it
            gray = gray.copy()
            for (bx0, by0, bx1, by1), _sp in up:
                gray[by0:by1, bx0:bx1] = 255
        chunks, cur = [], []
        for st in sts:
            cur.append(st)
            ya_ = float(cur[0].top((cur[0].x0 + cur[0].x1) / 2))
            if float(st.bottom((st.x0 + st.x1) / 2)) - ya_ > 900:
                chunks.append(cur)
                cur = []
        if cur:
            chunks.append(cur)
        for ch in chunks:
            ya = int(max(0, float(ch[0].top((ch[0].x0 + ch[0].x1) / 2)) - 2.5 * d))
            yb = int(min(H, float(ch[-1].bottom((ch[-1].x0 + ch[-1].x1) / 2)) + 2.5 * d))
            found = _ocr_region(gray[ya:yb, :xl], 0, ya)
            level += found
            for sp in found:
                sp = _margin_name(sp, xl, d)
                sp.x1 = min(sp.x1, float(xl))   # (box a little wider than the margin: the name was lost)
                if not any(abs(o.x0 - sp.x0) < d and abs(o.y0 - sp.y0) < d for o in spans):
                    spans.append(sp)
        for (_x0, by0, _x1, by1), sp in up:
            # without an instrument ("Bläser"): not in front of staves which have their own names
            if (dic.match_instrument(sp.text)[0] is not None
                    or not any(by0 < (o.y0 + o.y1) / 2 < by1 for o in level)):
                spans.append(sp)
    # staves without a name: name in small characters or superscript ("Hᵗᵇ", "Bᵒⁿˢ"), re-read in the margin
    # enlarged twice (small=False: fast analysis, no re-read)
    try:
        if not small:
            raise StopIteration
        import cv2
        fz = _zoom(d)
        todo = []
        for st in staves:
            xm_ = (st.x0 + st.x1) / 2
            t_ = float(st.top(xm_)) - 1.5 * d
            b_ = float(st.bottom(xm_)) + 1.5 * d
            xl_ = int(st.x0 - 0.3 * d)
            if xl_ <= 3 * d or any(t_ <= (o.y0 + o.y1) / 2 <= b_ and o.x1 <= st.x0 + d for o in spans):
                continue
            xa_ = max(0, xl_ - int(14 * d))
            ya_, yb_ = int(max(0, t_)), int(min(H, b_))
            if yb_ - ya_ < 4 or xl_ - xa_ < 4:
                continue
            crop = cv2.resize(gray[ya_:yb_, xa_:xl_], None, fx=fz, fy=fz, interpolation=cv2.INTER_CUBIC)
            todo.append((crop, xa_, ya_, xl_))

        def take(found, xa_, ya_, xr_):
            for sp in found:
                if len(re.findall(r"[A-Za-zÀ-ÿ]", sp.text)) < 2:
                    continue   # "-3": dash, isolated digit
                sp.x0, sp.x1 = xa_ + sp.x0 / fz, xa_ + sp.x1 / fz
                sp.y0, sp.y1 = ya_ + sp.y0 / fz, ya_ + sp.y1 / fz
                sp.size = sp.size / fz
                sp.words = []
                spans.append(_margin_name(sp, xr_, d))
        if len(todo) >= 3:
            # stacked margins (one OCR call for all staves, instead of one per staff: 18 unnamed staves on
            # each page of a full score = 5 s per page); empty bands re-read one by one only if the page
            # carries small names (batches about 1200 pixels high: a taller image is reduced by the OCR, which
            # then no longer sees the small characters)
            got, pk, hh = [], [], 0
            for c, *_ in todo + [(None,)]:
                if pk and (c is None or hh + c.shape[0] + 48 > 1200):
                    got += _ocr_stacked(pk)
                    pk, hh = [], 0
                if c is not None:
                    pk.append(c)
                    hh += c.shape[0] + 48
            any_ = any(len(re.findall(r"[A-Za-zÀ-ÿ]", sp.text)) >= 2 for g_ in got for sp in g_)
            for (crop, xa_, ya_, xl_), g_ in zip(todo, got):
                if not g_ and any_:
                    g_ = _ocr_region(crop, 0, 0)
                take(g_, xa_, ya_, xl_)
        else:
            for crop, xa_, ya_, xl_ in todo:
                take(_ocr_region(crop, 0, 0), xa_, ya_, xl_)
    except (Exception, StopIteration):  # noqa: BLE001
        pass
    # top of the page (title, composer): first page only; elsewhere it is only tempos and rehearsal marks, and
    # the OCR takes high notes for text there
    if top and y_top > 3 * d:
        spans += _ocr_region(gray[:y_top, x_left if x_left > 0 else 0:], max(0, x_left), 0)
    # duplicate texts (the margin and the top overlap in the corner)
    out = []
    for sp in spans:
        if not any(abs(o.x0 - sp.x0) < d and abs(o.y0 - sp.y0) < d and o.text == sp.text for o in out):
            out.append(sp)
    if len(_ocr_cache) > 64:
        _ocr_cache.clear()
    _ocr_cache[key] = list(out)
    return out


_DYN_TOK = re.compile(r"^[pfmrszn]{1,4}\.?$")


def _clean_above_label(txt: str):
    """Text read above a staff → recognised instrument name (or None): dynamics, isolated letters
    and note debris removed; otherwise the first word that designates an instrument."""
    from .. import dictionaries as dic
    t = txt.replace("!", "l").replace(":", ".").strip()
    # "Bⁿˢ", "Vⁿˢ" (superscripts) read as "B!ts", "Bus", "yns", "v!s", "Vis"
    t = re.sub(r"(?i)^(?:\d\s+)?B\s*(?:[lnu][st]s?|n?s|lts|us)\.?$", "Bns", t)
    t = re.sub(r"(?i)\b[yvV](?:[nilu]|l)s\b\.?", "Vns", t)
    t = re.sub(r"\bHant?b", "Hautb", t)
    t = re.sub(r"(?i)^B[.!'lS]{1,3}'?(?=\s|$)", "Bns", t)
    t = re.sub(r"^[yv]s$", "Vns", t)
    t = re.sub(r"^[1l]rom\b[.,]?", "Tromb.", t)
    t = re.sub(r"\bG[il]r\s*[.:]", "Gr.", t)
    # "Gr. Fl." whose "Fl" is read as "I", "l", "1": the flute, not a guitar
    t = re.sub(r"^Gr\.?\s*(?:[FI1l|][lI1|]?\.?)?$", "Gr. Fl.", t)
    t = re.sub(r"\bM[i1l][5S6b]\b\.?", "Mib", t)
    # abbreviation glued to its roman numbers ("Cor.III.IV.", "Viol.I."): separated
    t = re.sub(r"^([A-Z][A-Za-zé]{1,6}\.)(?=[IVXÍ]{1,4}\b)", r"\1 ", t)
    # first letters misread: "Oor." (Cor.), "Fiag." (Fag.)
    t = re.sub(r"^[O0]or\b", "Cor", t)
    t = re.sub(r"^F[il1]{1,2}[ae]?g\b", "Fag", t)
    # accented capital I read in the roman numbers ("Cor.Í.IV.")
    t = re.sub(r"(?<=[.\sIVX])[ÍÌÎÏ](?=[.\sIVX]|$)", "I", t)
    # "I.IV" (no such pair: the III is partly lost)
    t = re.sub(r"(?<![IVX])I\.IV\b", "III.IV", t)
    toks = [w for w in t.split() if not _DYN_TOK.match(w.lower()) and
            (len(w) >= 3 or w.endswith(".")) and any(ch.isalpha() for ch in w)]
    # a name starts with a capital letter ("arco", "are.": not instruments)
    while toks and not toks[0][0].isupper():
        toks.pop(0)
    if not toks:
        return None
    full = " ".join(toks)
    if dic.match_instrument(full)[0] is not None and sum(ch.isalpha() for ch in full) >= 2:
        return full
    for k in range(len(toks)):
        if not toks[k][0].isupper():
            continue
        for n in (3, 2, 1):
            cand = " ".join(toks[k:k + n])
            if len(toks[k:k + n]) == n and dic.match_instrument(cand)[0] is not None:
                return cand
    return None


def ocr_above_names(gray, staves, systems=None) -> dict:
    """Instrument names written above each staff, at the start of the system (19th-century French
    editions: "Clar.", "Bⁿˢ", "Cors en Mi♭", "Vⁿˢ"), when the left margin is empty. Staff
    index → name. A name written between two staves whose upper one has no name ("Vⁿˢ"
    between the two violins, "Cors." between the two horns) applies to both."""
    if not ocr_available() or not staves:
        return {}
    import cv2
    from .. import dictionaries as dic
    H, W = gray.shape[:2]
    groups: dict = {}
    for st in staves:
        groups.setdefault(getattr(st, "system", 0), []).append(st)
    out: dict = {}
    for sts in groups.values():
        sts = sorted(sts, key=lambda st: float(st.top((st.x0 + st.x1) / 2)))
        d = float(np.median([st.space for st in sts]))
        x0 = int(np.median([st.x0 for st in sts]))
        xa, xb = int(max(0, x0 - 4 * d)), int(min(W, x0 + 22 * d))
        found = {}
        # one image per system: the bands above the staves stacked (a single call)
        tiles, spans_y, y = [], [], 0
        for j, st in enumerate(sts):
            xs = st.x0 + 5 * d
            top = float(st.top(xs))
            prevb = float(sts[j - 1].bottom(xs)) if j else top - 4 * d
            ya = int(max(0, max(prevb + 0.3 * d, top - 4 * d)))
            yb = int(min(H, top + 0.6 * d))
            if yb - ya < 1.5 * d:
                continue
            fz = _zoom(d)
            t = cv2.resize(gray[ya:yb, xa:xb], None, fx=fz, fy=fz, interpolation=cv2.INTER_CUBIC)
            t = cv2.copyMakeBorder(t, 24, 24, 24, 24, cv2.BORDER_CONSTANT, value=255)
            tiles.append(t)
            spans_y.append((y, y + t.shape[0], j))
            y += t.shape[0]
        if not tiles:
            continue
        wmax = max(t.shape[1] for t in tiles)
        img = np.vstack([cv2.copyMakeBorder(t, 0, 0, 0, wmax - t.shape[1], cv2.BORDER_CONSTANT, value=255)
                         for t in tiles])
        txts: dict = {}
        for sp in _ocr_region(img, 0, 0):
            c = (sp.y0 + sp.y1) / 2
            for y0_, y1_, j in spans_y:
                if y0_ <= c < y1_:
                    txts.setdefault(j, []).append(sp)
        # text detection sometimes misses everything on the stacked image (tight clefs and notes): bands left
        # without text re-read one by one (only if the stacked image gave nothing at all, or gave at least one
        # instrument name: text read without any name means a page without names above the staves, and about
        # fifteen calls wasted per page)
        named = not txts or any(_clean_above_label(" ".join(s_.text for s_ in v)) for v in txts.values())
        for (y0_, y1_, j), t in zip(spans_y, tiles):
            if j not in txts and named:
                got = _ocr_region(t, 0, 0)
                if got:
                    txts[j] = got
        for j, sps in txts.items():
            sps.sort(key=lambda s: ((s.y0 + s.y1) / 2 // 30, s.x0))
            nm = _clean_above_label(" ".join(s.text for s in sps))
            if os.environ.get("PS_DBGABOVE"):
                print("above", j, repr(" ".join(s.text for s in sps)), "->", nm, flush=True)
            if nm:
                found[j] = nm
        # name between two staves whose upper one has no name ("Vⁿˢ" between the two violins, "Cors." between
        # the two horns): applies to both (violins and horns only: a missed name above a woodwind must not
        # receive the one below)
        full = dict(found)
        for j, nm in found.items():
            ins, ton_, _n = dic.match_instrument(nm)
            # ("Cors en Mi♭": a single horn, named with its key; "Cors.": both)
            if j and (j - 1) not in found and ins is not None and \
                    (ins.get("name") == "Violin" or (ins.get("name") == "Horn" and not ton_)):
                full[j - 1] = nm
        # at least two named staves: an isolated "Fl." (cue announced in a part, indication) does not make
        # instrument names
        if len(full) < 2:
            continue
        for j, nm in full.items():
            out[sts[j].index] = nm
    return out


# ------------------------------------------------- written indications (scans)
DIRECTIONS_OCR = [True]


def ocr_direction_spans(gray, removed, staves, results, d: float) -> list:
    """Indications written above and below the staves of a scan (tempos, "cresc.", "Solo",
    "D.S. al Coda"…). Only groups of small aligned signs, outside the notes, are passed to the
    OCR's recognition (without its text detection, which would take the notes for letters),
    and only a text known to the dictionaries is kept."""
    import cv2
    import numpy as np
    if not DIRECTIONS_OCR[0] or not ocr_available() or not staves:
        return []
    from .expressions import classify_words
    eng = _ocr_engine[0]
    H, W = removed.shape[:2]
    n, lab, stats, _ = cv2.connectedComponentsWithStats(np.ascontiguousarray(removed.astype(np.uint8)),
                                                         connectivity=8)
    # boxes of recognised notes and rests: not text
    busy = np.zeros((H, W), bool)
    for r in results or []:
        for _x, e in r.events:
            bb = e.bbox
            if bb is not None:
                busy[max(0, bb.y):bb.y + bb.h, max(0, bb.x):bb.x + bb.w] = True
    tops = [float(st.top((st.x0 + st.x1) / 2)) for st in staves]
    bots = [float(st.bottom((st.x0 + st.x1) / 2)) for st in staves]
    x_min = min(st.x0 for st in staves) - 2 * d
    cand = []
    for i in range(1, n):
        x, y, w, h, a = stats[i]
        if not (0.12 * d <= h <= 2.4 * d and 0.12 * d <= w <= 3.5 * d) or a < 0.01 * d * d or x < x_min:
            continue
        cy = y + h / 2
        # in a band above or below a staff, not inside the staff
        inside = any(t - 0.3 * d <= cy <= b + 0.3 * d for t, b in zip(tops, bots))
        near = any(t - 5.0 * d <= cy <= b + 5.0 * d for t, b in zip(tops, bots))
        if inside or not near:
            continue
        if busy[y:y + h, x:x + w].mean() > 0.3:
            continue
        cand.append((x, y, x + w, y + h))
    cand.sort()
    # grouping into text lines: same height, small gaps
    groups: list = []
    for b in cand:
        for g in groups:
            gx0, gy0, gx1, gy1 = g[0]
            ov = min(gy1, b[3]) - max(gy0, b[1])
            small = (b[3] - b[1]) < 0.45 * d  # dot ("D.S."), comma
            ok_v = (gy0 - 0.2 * d <= b[1] and b[3] <= gy1 + 0.3 * d) if small else \
                ov >= 0.4 * min(gy1 - gy0, b[3] - b[1])
            if ok_v and -0.2 * d <= b[0] - gx1 <= 1.1 * d:
                g[0] = (min(gx0, b[0]), min(gy0, b[1]), max(gx1, b[2]), max(gy1, b[3]))
                g[1] += 0 if small else 1
                break
        else:
            if (b[3] - b[1]) >= 0.45 * d:
                groups.append([b, 1])
    out = []
    for (x0, y0, x1, y1), k in groups:
        if k < 2 or x1 - x0 < 1.0 * d:
            continue
        pad = int(0.3 * d)
        crop = gray[max(0, y0 - pad):min(H, y1 + pad), max(0, x0 - pad):min(W, x1 + pad)]
        if crop.size == 0:
            continue
        try:
            r = eng(crop, use_det=False, use_cls=False, use_rec=True)
        except Exception:  # noqa: BLE001
            continue
        txts = getattr(r, "txts", None) or ()
        scores = getattr(r, "scores", None) or ()
        if not txts:
            continue
        txt, sc = (txts[0] or "").strip(), float(scores[0]) if scores else 0.0
        if sc < 0.7 or len(txt) < 2:
            continue
        letters = sum(ch.isalpha() for ch in txt)
        cw = classify_words(txt) if letters >= 3 else None
        if cw is None:
            continue  # not a known term: probably notes or a fingering
        term = cw[1] if isinstance(cw[1], str) else cw[1].get("term", "")
        if sum(ch.isalpha() for ch in term) < 0.6 * letters:
            continue  # term found in a longer, doubtful text
        out.append(TextSpan(txt, float(x0), float(y0), float(x1), float(y1), float(y1 - y0), False, True,
                            words=[(txt, float(x0), float(y0), float(x1), float(y1))]))
    return out


# ---------------------------------------------------------------- cropped page
def _crop_box(pdf_path: str, page: int, dpi: int, crop):
    """Rectangle (x0, y0, x1, y1) in pixels of the whole page at this resolution."""
    if not crop:
        return None
    import pymupdf
    try:
        with pymupdf.open(pdf_path) as doc:
            r = doc[page].rect
    except Exception:  # noqa: BLE001
        return None
    k = dpi / 72.0
    W, H = r.width * k, r.height * k
    return crop[0] * W, crop[1] * H, crop[2] * W, crop[3] * H


def page_text_spans(pdf_path: str, page: int, dpi: int = 300, crop=None) -> list[TextSpan]:
    """Text of the page in pixels; crop (fractions x0, y0, x1, y1): split or cropped page,
    coordinates brought back to the cropped image (text outside the frame is ignored)."""
    spans = _page_text_spans(pdf_path, page, dpi)
    box = _crop_box(pdf_path, page, dpi, crop)
    if box is None:
        return spans
    bx0, by0, bx1, by1 = box
    out = []
    for t in spans:
        cx, cy = (t.x0 + t.x1) / 2, (t.y0 + t.y1) / 2
        if not (bx0 <= cx <= bx1 and by0 <= cy <= by1):
            continue
        t.x0, t.x1, t.y0, t.y1 = t.x0 - bx0, t.x1 - bx0, t.y0 - by0, t.y1 - by0
        t.words = [(w[0], w[1] - bx0, w[2] - by0, w[3] - bx0, w[4] - by0) for w in (t.words or [])]
        out.append(t)
    return out


def page_music_chars(pdf_path: str, page: int, dpi: int = 300, crop=None) -> list[MusicChar]:
    chars = _page_music_chars(pdf_path, page, dpi)
    box = _crop_box(pdf_path, page, dpi, crop)
    if box is None:
        return chars
    import dataclasses
    bx0, by0, bx1, by1 = box
    return [dataclasses.replace(c, x0=c.x0 - bx0, x1=c.x1 - bx0, y0=c.y0 - by0, y1=c.y1 - by0,
                                ox=c.ox - bx0, oy=c.oy - by0)
            for c in chars if bx0 <= (c.x0 + c.x1) / 2 <= bx1 and by0 <= (c.y0 + c.y1) / 2 <= by1]


# ------------------------------------------------- paroles (scans)
LYRICS_OCR = [True]


def ocr_lyric_spans(gray, removed, staves, results, d: float) -> list:
    """Lyrics of a scan (no text layer): under each staff, the small signs aligned on the same
    line, outside the notes, are grouped into syllables (separated by a space or a hyphen)
    and each syllable is read by the OCR (recognition only, without its text detection which
    would take the notes for letters). Only lines of at least four syllables are read (a
    dynamic or "TUTTI" is not enough). The read hyphens are rendered as "-" segments
    (lyrics.read_lyrics)."""
    import cv2
    import numpy as np
    if not LYRICS_OCR[0] or not ocr_available() or not staves or removed is None:
        return []
    eng = _ocr_engine[0]
    H, W = removed.shape[:2]
    busy = np.zeros((H, W), bool)
    for r in results or []:
        for _x, e in r.events:
            bb = e.bbox
            if bb is not None and not e.is_rest:
                busy[max(0, bb.y):bb.y + bb.h, max(0, bb.x):bb.x + bb.w] = True
    order = sorted(staves, key=lambda st: float(st.top((st.x0 + st.x1) / 2)))
    out = []
    for k, st in enumerate(order):
        xm = (st.x0 + st.x1) / 2
        bot = float(st.bottom(xm))
        ya = int(bot + 0.4 * d)
        yb = int(bot + 5.5 * d)
        if k + 1 < len(order):
            yb = min(yb, int(float(order[k + 1].top(xm)) - 0.3 * d))
        xa, xb = int(max(0, st.x0 - d)), int(min(W, st.x1 + d))
        if yb - ya < 1.2 * d or ya >= H:
            continue
        band = np.ascontiguousarray(removed[ya:yb, xa:xb].astype(np.uint8))
        n, _lab, stats, _ = cv2.connectedComponentsWithStats(band, connectivity=8)
        comps, dashes = [], []
        for i in range(1, n):
            x, y, w, h, a = stats[i]
            gx, gy = x + xa, y + ya
            if busy[gy:gy + h, gx:gx + w].mean() > 0.3 if h and w else True:
                continue
            if h <= 0.45 * d and w >= 1.4 * h and 0.25 * d <= w <= 1.3 * d and a >= 0.55 * w * h:
                dashes.append((gx, gy, gx + w, gy + h))   # trait d'union
            elif 0.2 * d <= h <= 1.9 * d and w <= 2.6 * d and a >= 0.02 * d * d:
                comps.append((gx, gy, gx + w, gy + h))
        if len(comps) < 6:
            continue
        # text lines: signs tall enough (letters), grouped by the bottom of the letters (vertical overlap: a
        # descending letter, "q", does not make another line)
        tall = sorted([c for c in comps if c[3] - c[1] >= 0.45 * d], key=lambda c: (c[1] + c[3]) / 2)
        rows: list = []
        for c in tall:
            if rows:
                ry0 = float(np.median([x[1] for x in rows[-1]]))
                ry1 = float(np.median([x[3] for x in rows[-1]]))
                ov = min(ry1, c[3]) - max(ry0, c[1])
                if ov >= 0.4 * min(ry1 - ry0, c[3] - c[1]):
                    rows[-1].append(c)
                    continue
            rows.append([c])
        for row in rows:
            if len(row) < 5:
                continue
            base = float(np.median([c[3] for c in row]))
            xh = float(np.median([c[3] - c[1] for c in row]))
            xh = min(xh, 1.2 * d)
            top_ = base - 2.0 * xh
            # all signs of the line (dots, commas, descenders, accents)
            mem = sorted([c for c in comps if top_ - 0.2 * d <= c[1] and c[3] <= base + 0.9 * xh + 0.2 * d
                          and (c[1] + c[3]) / 2 >= top_], key=lambda c: c[0])
            dsh = [c for c in dashes if base - 1.1 * xh <= (c[1] + c[3]) / 2 <= base + 0.1 * xh]
            groups: list = []
            for c in mem:
                if groups and c[0] - groups[-1][2] <= 0.32 * d and \
                        not any(groups[-1][2] - 1 <= q[0] and q[2] <= c[0] + 1 for q in dsh):
                    g = groups[-1]
                    groups[-1] = [min(g[0], c[0]), min(g[1], c[1]), max(g[2], c[2]), max(g[3], c[3])]
                else:
                    groups.append(list(c))
            if len(groups) < 4:
                continue
            found = []
            for gi_, g in enumerate(groups):
                if gi_ >= 5 and len(found) < 2:
                    break   # not text (notes, slurs…): the line is not read any further
                x0, y0, x1, y1 = g
                pad = int(0.25 * d)
                crop = gray[max(0, y0 - pad):min(H, y1 + pad), max(0, x0 - pad):min(W, x1 + pad)]
                if crop.size == 0 or crop.shape[0] < 8:
                    continue
                if crop.shape[0] < 48:
                    # small letters: enlarged (the OCR then confuses "e" and "c" less)
                    f_ = 48.0 / crop.shape[0]
                    crop = cv2.resize(crop, None, fx=f_, fy=f_, interpolation=cv2.INTER_CUBIC)
                try:
                    r = eng(crop, use_det=False, use_cls=False, use_rec=True)
                except Exception:  # noqa: BLE001
                    continue
                txts = getattr(r, "txts", None) or ()
                scores = getattr(r, "scores", None) or ()
                if not txts:
                    continue
                txt = (txts[0] or "").strip()
                sc = float(scores[0]) if scores else 0.0
                txt = txt.strip("|!_~")
                if sc < 0.45 or not txt or not any(ch.isalpha() for ch in txt):
                    continue
                if len(txt) == 1 and txt.lower() not in "aeiouyàéèô":
                    continue   # isolated letter ("T", "V"): piece of a slur, of a bracket…
                # same baseline for the whole line (lyrics groups the words by it)
                fy0, fy1 = base - 1.6 * xh, base
                # syllables joined by a hyphen ("qui-em"): split, width pro rata; two words joined by a comma
                # ("ne,re"): split too
                parts_ = []
                for w_ in re.split(r"(?<=[,.;:])(?=\w)", txt):
                    ps_ = [q for q in re.split(r"(?<=\w)-(?=\w)", w_) if q]
                    parts_ += [q + ("-" if j_ < len(ps_) - 1 else "") for j_, q in enumerate(ps_)]
                tot_ = sum(len(q.rstrip("-")) for q in parts_) or 1
                xa_ = float(x0)
                for q in parts_:
                    xb_ = xa_ + (x1 - x0) * len(q.rstrip("-")) / tot_
                    t_ = q
                    found.append(TextSpan(t_, xa_, fy0, xb_, fy1, 1.6 * xh, False, False,
                                          words=[(t_, xa_, fy0, xb_, fy1)]))
                    xa_ = xb_
            if len(found) < 4:
                continue
            out += found
            for q in dsh:
                out.append(TextSpan("-", float(q[0]), base - 1.6 * xh, float(q[2]), base, 1.6 * xh, False, False,
                                    words=[("-", float(q[0]), base - 1.6 * xh, float(q[2]), base)]))
    return out
