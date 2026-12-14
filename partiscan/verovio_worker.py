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
    return tk.renderToSVG(1) if tk.getPageCount() else ""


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
