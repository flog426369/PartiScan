"""Conformity check of the exported MusicXML files.

With lxml (if installed), the file is validated against the official MusicXML 4.0 schema
(W3C XSD, "schema" folder). Without lxml, built-in checks verify what makes the import
fail in engraving software: well-formed XML, parts declared and written, same number of
measures, divisions, order of the elements of a note, measure durations (voices that
overflow, impossible backups)."""
from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
from fractions import Fraction

SCHEMA_DIR = os.path.join(os.path.dirname(__file__), "schema")

# order of the elements of a note (MusicXML 4.0, "full-note" group included)
_NOTE_ORDER = ["grace", "cue", "chord", "pitch", "unpitched", "rest", "duration", "tie", "instrument",
               "footnote", "level", "voice", "type", "dot", "accidental", "time-modification", "stem",
               "notehead", "notehead-text", "staff", "beam", "notations", "lyric", "play", "listen"]
_ATTR_ORDER = ["footnote", "level", "divisions", "key", "time", "staves", "part-symbol", "instruments", "clef",
               "staff-details", "transpose", "for-part", "directive", "measure-style"]


def _xsd_check(xml: str):
    """(ok, messages) from the official schema; None if lxml is missing."""
    try:
        from lxml import etree
    except Exception:  # noqa: BLE001
        return None
    try:
        sch = etree.XMLSchema(etree.parse(os.path.join(SCHEMA_DIR, "musicxml.xsd")))
        doc = etree.fromstring(re.sub(r"<!DOCTYPE[^>]*>", "", xml, count=1).encode("utf-8"))
    except Exception as ex:  # noqa: BLE001
        return False, [f"Fichier illisible : {ex}"]
    if sch.validate(doc):
        return True, []
    out = []
    for e in sch.error_log:
        out.append(f"ligne {e.line} : {e.message}")
        if len(out) >= 20:
            break
    return False, out


def _order_ok(children, order) -> str:
    last = -1
    for c in children:
        if c.tag not in order:
            continue
        k = order.index(c.tag)
        if k < last:
            return c.tag
        last = k
    return ""


def builtin_check(xml: str):
    """Built-in checks: (ok, messages)."""
    msgs: list[str] = []
    try:
        root = ET.fromstring(re.sub(r"<!DOCTYPE[^>]*>", "", xml, count=1))
    except ET.ParseError as ex:
        return False, [f"XML mal formé : {ex}"]
    if root.tag != "score-partwise":
        return False, [f"Élément racine inattendu : {root.tag}"]
    declared = [sp.get("id") for sp in root.iter("score-part")]
    parts = root.findall("part")
    ids = [p.get("id") for p in parts]
    for i in declared:
        if i not in ids:
            msgs.append(f"Partie {i} déclarée mais absente")
    for i in ids:
        if i not in declared:
            msgs.append(f"Partie {i} écrite mais non déclarée (part-list)")
    if len(set(declared)) != len(declared):
        msgs.append("Identifiants de parties en double")
    counts = {p.get("id"): len(p.findall("measure")) for p in parts}
    if len(set(counts.values())) > 1:
        msgs.append("Nombre de mesures différent selon les parties : "
                    + ", ".join(f"{k} {v}" for k, v in counts.items()))
    for p in parts:
        pid = p.get("id")
        divisions = None
        beats = Fraction(4)
        nm = len(p.findall("measure"))
        for k, m in enumerate(p.findall("measure")):
            num = m.get("number", "?")
            for at in m.findall("attributes"):
                bad = _order_ok(list(at), _ATTR_ORDER)
                if bad:
                    msgs.append(f"{pid} m. {num} : <{bad}> mal placé dans <attributes>")
                d = at.find("divisions")
                if d is not None:
                    divisions = int(d.text or 0) or None
                t = at.find("time")
                if t is not None and t.find("beats") is not None:
                    try:
                        b = sum(int(x) for x in (t.findtext("beats") or "4").split("+"))
                        bt = int(t.findtext("beat-type") or 4)
                        beats = Fraction(4 * b, bt)
                    except ValueError:
                        pass
            pos = 0
            top = 0
            prev_dur = 0
            for el in m:
                if el.tag == "note":
                    if divisions is None:
                        msgs.append(f"{pid} m. {num} : note avant toute indication de divisions")
                        divisions = 1
                    bad = _order_ok(list(el), _NOTE_ORDER)
                    if bad:
                        msgs.append(f"{pid} m. {num} : <{bad}> mal placé dans <note>")
                    if el.find("grace") is not None:
                        continue
                    d = int(el.findtext("duration") or 0)
                    if el.find("chord") is not None:
                        pos = pos - prev_dur + d
                    else:
                        pos += d
                        prev_dur = d
                    top = max(top, pos)
                elif el.tag == "backup":
                    pos -= int(el.findtext("duration") or 0)
                    if pos < 0:
                        msgs.append(f"{pid} m. {num} : retour en arrière avant le début de la mesure")
                        pos = 0
                elif el.tag == "forward":
                    pos += int(el.findtext("duration") or 0)
                    top = max(top, pos)
                elif el.tag == "direction" and el.find("direction-type") is None:
                    msgs.append(f"{pid} m. {num} : indication sans <direction-type>")
            if divisions and top > beats * divisions and 0 < k < nm - 1 and m.get("implicit") != "yes":
                msgs.append(f"{pid} m. {num} : mesure plus longue que son chiffrage")
        if len(msgs) > 40:
            break
    return not msgs, msgs[:40]


def check_musicxml(xml: str):
    """(ok, messages, method): official schema if possible, otherwise built-in checks."""
    r = _xsd_check(xml)
    if r is not None:
        ok, msgs = r
        if ok:
            ok2, msgs2 = builtin_check(xml)   # measure durations: the schema does not see them
            return ok2, msgs2, "schéma MusicXML 4.0 et contrôles de PartiScan"
        return ok, msgs, "schéma MusicXML 4.0"
    ok, msgs = builtin_check(xml)
    return ok, msgs, "contrôles de PartiScan (lxml absent : schéma officiel non utilisé)"
