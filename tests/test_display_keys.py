"""Display: a key signature change written differently by the transposing instruments keeps the
key signature of each staff (Verovio's MusicXML import gave the first part's one to all)."""
import re

import pytest


def _xml():
    def part(pid, k1, k2):
        return (f'<part id="{pid}"><measure number="1"><attributes><divisions>1</divisions><key><fifths>{k1}'
                '</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign>'
                '<line>2</line></clef></attributes><note><rest measure="yes"/><duration>4</duration></note>'
                f'</measure><measure number="2"><attributes><key><fifths>{k2}</fifths></key></attributes>'
                '<note><rest measure="yes"/><duration>4</duration></note></measure></part>')
    return ('<?xml version="1.0"?><score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Fl'
            '</part-name></score-part><score-part id="P2"><part-name>Cl</part-name></score-part></part-list>'
            + part("P1", 1, 4) + part("P2", -2, 1) + '</score-partwise>')


def test_key_changes_found():
    from partiscan.verovio_worker import _key_changes
    assert _key_changes(_xml()) == ({1: [(4, True), (1, True)]}, [1, 1])


def test_each_staff_keeps_its_key_signature():
    verovio = pytest.importorskip("verovio")
    from partiscan.verovio_worker import load
    tk = verovio.toolkit()
    assert load(tk, _xml())
    mei = tk.getMEI()
    m = re.search(r'<measure [^>]*n="2"', mei)
    block = mei[:m.start()]
    block = block[block.rfind("<scoreDef"):]
    assert re.findall(r'sig="([^"]+)"', block) == ["4s", "1s"]


def test_instrument_key_change_in_first_part_keeps_other_staves():
    # horn (1st part) changes key alone: only its staff gets a key signature, the others keep theirs
    from partiscan.verovio_worker import fix_key_changes
    mei = ('<measure n="1"><staff n="1"/></measure>'
           '<scoreDef><keySig sig="2s" /></scoreDef><measure n="2"><staff n="1"/></measure>')
    out = fix_key_changes(mei, ({1: [(0, True), (1, False), (-2, False)]}, [1, 1, 1]))
    assert '<staffDef n="1"><keySig sig="0" /></staffDef>' in out
    assert 'staffDef n="2"' not in out and 'staffDef n="3"' not in out and 'sig="2s"' not in out
