"""Verovio engraving in a separate process (recognised score engraved in chunks in the
background: the interface stays responsive while the next chunks are engraved).
Qt-free module: it is imported by the engraving process."""
from __future__ import annotations

import json

_TK = [None]


def _toolkit():
    if _TK[0] is None:
        import verovio
        try:
            verovio.enableLog(False)
        except Exception:  # noqa: BLE001
            pass
        _TK[0] = verovio.toolkit()
    return _TK[0]


def render_svg(opts_json: str, xml: str) -> str:
    """SVG of the first page (single-line engraving: a single page)."""
    tk = _toolkit()
    tk.setOptions(json.loads(opts_json))
    if not load(tk, xml):
        return ""
    return svg_page(tk) if tk.getPageCount() else ""


def render_pages(xml: str, opts_json: str, condense: bool, zoom) -> tuple:
    """Engraving of a page ahead of its display (other process)."""
    return engrave(_toolkit(), xml, json.loads(opts_json), condense, zoom)


def engrave(tk, xml: str, opts: dict, condense: bool, zoom, known=None, quick: bool = False) -> tuple:
    """(SVG pages, justified width) of an excerpt. known: justified width of the previous engraving, used
    again if quick (edit inside the measures)."""
    import re
    tk.setOptions(opts)
    justify = bool(opts.get("adjustPageWidth") and opts["breaks"] == "encoded")
    jkey = (json.dumps(opts, sort_keys=True, default=str), xml.count("<measure"), zoom, condense)
    if condense:
        # full score: staves absent from the system of the original (hidden) are not engraved; a read but
        # empty staff keeps an invisible note. MusicXML → MEI in a single loading (key changes fixed
        # in the text), then the condensed MEI is loaded once
        mei = mei_of(tk, xml)
        if mei is not None:
            xml = re.sub(r"<scoreDef ", '<scoreDef optimize="true" ', mei, count=1)
            opts = dict(opts, condense="encoded", condenseFirstPage=True)
    same = justify and quick and known is not None and known[0] == jkey
    if same and known[1] is not None:
        # same layout as the previous engraving (an edit inside the measures): directly at the width
        # found then, a single engraving instead of two
        pw, n_sys = known[1], known[2]
        tk.setOptions(dict(opts, pageWidth=pw, adjustPageWidth=False))
        load(tk, xml)
        if tk.getPageCount() == 1:
            p2 = svg_page(tk)
            if p2.count('class="system"') == n_sys:
                return [p2], known
    tk.setOptions(opts)
    load(tk, xml)
    pages = [svg_page(tk, i + 1) for i in range(tk.getPageCount())]
    if same and known[1] is None:
        # the justified engraving did not keep the lines of this excerpt last time: not tried again
        # after an edit inside the measures (it cost two loadings for nothing)
        return pages, known
    if justify and len(pages) == 1:
        # part on its original lines: 2nd engraving at the width of the longest line, so that all staves
        # have the same width (justified)
        mw = re.search(r'width="(\d+)px"', pages[0][:600])
        if mw:
            wpx = int(mw.group(1))
            n_sys = pages[0].count('class="system"')
            # small margin: at the exact width, rounding sometimes pushes the last measure of a line onto
            # a new system
            pw = int(wpx * 100 / zoom) + int(opts.get("pageMarginLeft", 60)) \
                + int(opts.get("pageMarginRight", 60)) + 10
            tk.setOptions(dict(opts, pageWidth=pw, adjustPageWidth=False))
            load(tk, xml)
            if tk.getPageCount() == 1:
                p2 = svg_page(tk)
                if p2.count('class="system"') == n_sys:
                    return [p2], (jkey, pw, n_sys)
                # lines distributed differently: 1st engraving (not justified) kept
                known = (jkey, None, n_sys)
    return pages, known


# ------------------------------------------------------------------ key signature changes per staff
def _key_changes(xml: str):
    """MusicXML: {measure position: [(fifths, changed?) of each part]} for the key signature changes
    (after the first measure) where the parts do not all have the same written key signature
    (transposing instruments), or that do not concern the first part (instrument changing key), and
    the number of staves of each part; None if there is none."""
    import re
    parts = re.findall(r"<part id=\"[^\"]*\">(.*?)</part>", xml, re.S)
    if len(parts) < 2:
        return None
    staves, per_part = [], []
    for body in parts:
        ms = re.search(r"<staves>(\d+)</staves>", body)
        staves.append(int(ms.group(1)) if ms else 1)
        keys, cur = [], None
        for k, m in enumerate(re.finditer(r"<measure\b[^>]*>(.*?)</measure>", body, re.S)):
            mk = re.search(r"<key\b[^>]*>\s*<fifths>(-?\d+)</fifths>", m.group(1))
            changed = mk is not None and k > 0
            if mk is not None:
                cur = int(mk.group(1))
            keys.append((cur, changed))
        per_part.append(keys)
    n = min(len(k) for k in per_part)
    out = {}
    for k in range(1, n):
        if not any(per_part[p][k][1] for p in range(len(parts))):
            continue
        vals = [per_part[p][k][0] for p in range(len(parts))]
        if len(set(vals)) > 1 or not per_part[0][k][1]:
            out[k] = [(v, per_part[p][k][1]) for p, v in enumerate(vals)]
    return (out, staves) if out else None


def _sig(fifths) -> str:
    f = int(fifths or 0)
    return "0" if f == 0 else f"{abs(f)}{'s' if f > 0 else 'f'}"


def fix_key_changes(mei: str, changes) -> str:
    """Verovio's MusicXML import turns a key signature change of the first part into a key signature
    of the whole score: the transposing instruments then show the concert key signature (clarinet in
    A with 4 sharps instead of 1). The change is written again staff by staff."""
    import re
    keyed, staves = changes
    measures = list(re.finditer(r"<measure\b[^>]*>", mei))
    out, pos = [], 0
    for k, m in enumerate(measures):
        if k not in keyed:
            continue
        prev_end = mei.rfind("</measure>", 0, m.start())
        sd = mei.rfind("<scoreDef", max(prev_end, 0), m.start())
        end = mei.find("</scoreDef>", sd) if sd >= 0 else -1
        if sd >= 0 and (end < 0 or end > m.start()):
            continue
        defs, n = [], 0
        for (fifths, changed), cnt in zip(keyed[k], staves):
            for _ in range(cnt):
                n += 1
                if changed:   # only the staves that change: the others keep their key signature
                    defs.append(f'<staffDef n="{n}"><keySig sig="{_sig(fifths)}" /></staffDef>')
        if sd < 0:
            # change in another part than the first one (horn in E → in F): ignored by the import, added
            if not defs:
                continue
            out.append(mei[pos:m.start()])
            out.append("<scoreDef><staffGrp>" + "".join(defs) + "</staffGrp></scoreDef>")
            pos = m.start()
            continue
        block = mei[sd:end]
        if "<staffGrp" in block or "<keySig" not in block:
            continue
        block = re.sub(r"<keySig\b[^>]*/>", "", block)
        out.append(mei[pos:sd])
        out.append(block + "<staffGrp>" + "".join(defs) + "</staffGrp>")
        pos = end
    if not out:
        return mei
    out.append(mei[pos:])
    return "".join(out)


# "X" of the free time signature (SMuFL U+E09C, Bravura, font units)
FREE_TIME_PATH = "M405 -377L238 0L405 375H332L202 72L73 375H0L167 0L0 -377H73L202 -72L332 -377Z"


def svg_page(tk, n: int = 1) -> str:
    """tk.renderToSVG(n), with the sign of the free time signature. Never given to Verovio as such (its MusicXML
    import crashes on it when a measure holds a whole-measure rest, and its fonts do not all have the sign): the
    score to display has a "C" there (never written otherwise: 4/4 is always in digits), redrawn here."""
    import re
    svg = tk.renderToSVG(n)
    if 'id="E08A' in svg:
        svg = re.sub(r'((?:<path id="E08A[^"]*"|<g id="E08A[^"]*">\s*<path)[^>]*?\sd=")[^"]*"',
                     lambda m: m.group(1) + FREE_TIME_PATH + '"', svg)
    return svg


def mei_of(tk, xml: str):
    """MEI of a MusicXML score after a single loading, with the key signature changes of transposing
    instruments fixed in the text (see load): the caller loads it, changed or not, only once. None if
    Verovio cannot read the score."""
    if not tk.loadData(xml):
        return None
    mei = tk.getMEI()
    try:
        ch = _key_changes(xml) if "<score-partwise" in xml[:2000] else None
        if ch:
            return fix_key_changes(mei, ch) or mei
    except Exception:  # noqa: BLE001 — display only: the plain engraving stays
        pass
    return mei


def load(tk, xml: str) -> bool:
    """tk.loadData(xml), with the key signature changes of transposing instruments kept staff by
    staff (see fix_key_changes)."""
    ok = tk.loadData(xml)
    if not ok or not xml.lstrip().startswith(("<?xml", "<score-partwise", "<!DOCTYPE")) \
            or "<score-partwise" not in xml[:2000]:
        return ok
    try:
        ch = _key_changes(xml)
        if ch:
            fixed = fix_key_changes(tk.getMEI(), ch)
            if fixed:
                return tk.loadData(fixed) or tk.loadData(xml)
    except Exception:  # noqa: BLE001 — display only: the plain engraving stays
        pass
    return ok
