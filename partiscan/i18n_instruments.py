# SPDX-License-Identifier: AGPL-3.0-or-later
"""Instrument names shown in the interface language (English, German, Spanish).

Only the display changes: generated part names are French ("Clarinette en Si♭ 1"; the
dictionary identifiers are English, see dictionaries.DISPLAY_NAMES). Recognised: the French
display name, optionally followed by a key ("en Si♭")
and numbers ("1.2", "2", "I"): "Clarinette en Si♭ 1.2" → "Clarinet in B♭ 1.2". Other texts
(labels read on the page, names typed in) stay as they are.
"""
from __future__ import annotations

import re

# French → (English, German, Spanish)
NAMES = {
    "Piccolo": ("Piccolo", "Piccoloflöte", "Flautín"),
    "Flûte": ("Flute", "Flöte", "Flauta"),
    "Flûte alto": ("Alto Flute", "Altflöte", "Flauta alto"),
    "Hautbois": ("Oboe", "Oboe", "Oboe"),
    "Cor anglais": ("English Horn", "Englischhorn", "Corno inglés"),
    "Basson": ("Bassoon", "Fagott", "Fagot"),
    "Contrebasson": ("Contrabassoon", "Kontrafagott", "Contrafagot"),
    "Petite clarinette": ("Piccolo Clarinet", "Kleine Klarinette", "Requinto"),
    "Clarinette": ("Clarinet", "Klarinette", "Clarinete"),
    "Clarinette alto": ("Alto Clarinet", "Altklarinette", "Clarinete alto"),
    "Clarinette basse": ("Bass Clarinet", "Bassklarinette", "Clarinete bajo"),
    "Clarinette contrebasse": ("Contrabass Clarinet", "Kontrabassklarinette", "Clarinete contrabajo"),
    "Saxophone soprano": ("Soprano Saxophone", "Sopransaxophon", "Saxofón soprano"),
    "Saxophone alto": ("Alto Saxophone", "Altsaxophon", "Saxofón alto"),
    "Saxophone ténor": ("Tenor Saxophone", "Tenorsaxophon", "Saxofón tenor"),
    "Saxophone baryton": ("Baritone Saxophone", "Baritonsaxophon", "Saxofón barítono"),
    "Saxophone basse": ("Bass Saxophone", "Basssaxophon", "Saxofón bajo"),
    "Cor": ("Horn", "Horn", "Trompa"),
    "Trompette": ("Trumpet", "Trompete", "Trompeta"),
    "Cornet": ("Cornet", "Kornett", "Corneta"),
    "Bugle": ("Flugelhorn", "Flügelhorn", "Fliscorno"),
    "Trombone": ("Trombone", "Posaune", "Trombón"),
    "Trombone basse": ("Bass Trombone", "Bassposaune", "Trombón bajo"),
    "Euphonium": ("Euphonium", "Euphonium", "Bombardino"),
    "Saxhorn baryton": ("Baritone Horn", "Baritonhorn", "Bombardino barítono"),
    "Tuba": ("Tuba", "Tuba", "Tuba"),
    "Violon": ("Violin", "Violine", "Violín"),
    "Alto": ("Viola", "Bratsche", "Viola"),
    "Violoncelle": ("Cello", "Violoncello", "Violonchelo"),
    "Basse continue": ("Basso Continuo", "Basso continuo", "Bajo continuo"),
    "Contrebasse": ("Double Bass", "Kontrabass", "Contrabajo"),
    "Harpe": ("Harp", "Harfe", "Arpa"),
    "Guitare": ("Guitar", "Gitarre", "Guitarra"),
    "Guitare basse": ("Bass Guitar", "Bassgitarre", "Bajo eléctrico"),
    "Mandoline": ("Mandolin", "Mandoline", "Mandolina"),
    "Mandole": ("Mandola", "Mandola", "Mandola"),
    "Piano": ("Piano", "Klavier", "Piano"),
    "Célesta": ("Celesta", "Celesta", "Celesta"),
    "Orgue": ("Organ", "Orgel", "Órgano"),
    "Clavecin": ("Harpsichord", "Cembalo", "Clavecín"),
    "Accordéon": ("Accordion", "Akkordeon", "Acordeón"),
    "Timbales": ("Timpani", "Pauken", "Timbales"),
    "Glockenspiel": ("Glockenspiel", "Glockenspiel", "Glockenspiel"),
    "Crotales": ("Crotales", "Crotales", "Crótalos"),
    "Xylophone": ("Xylophone", "Xylophon", "Xilófono"),
    "Marimba": ("Marimba", "Marimba", "Marimba"),
    "Vibraphone": ("Vibraphone", "Vibraphon", "Vibráfono"),
    "Cloches tubulaires": ("Tubular Bells", "Röhrenglocken", "Campanas tubulares"),
    "Caisse claire": ("Snare Drum", "Kleine Trommel", "Caja"),
    "Grosse caisse": ("Bass Drum", "Große Trommel", "Bombo"),
    "Cymbales": ("Cymbals", "Becken", "Platillos"),
    "Tom": ("Tom-tom", "Tomtom", "Tom"),
    "Triangle": ("Triangle", "Triangel", "Triángulo"),
    "Tambourin": ("Tambourine", "Tamburin", "Pandereta"),
    "Castagnettes": ("Castanets", "Kastagnetten", "Castañuelas"),
    "Tam-tam": ("Tam-tam", "Tamtam", "Tam-tam"),
    "Wood-block": ("Wood Block", "Holzblock", "Caja china"),
    "Batterie": ("Drum Set", "Schlagzeug", "Batería"),
    "Percussion": ("Percussion", "Schlagwerk", "Percusión"),
    "Claviers (percussion)": ("Mallets", "Stabspiele", "Láminas"),
    "Soprano": ("Soprano", "Sopran", "Soprano"),
    "Mezzo-soprano": ("Mezzo-soprano", "Mezzosopran", "Mezzosoprano"),
    "Contralto": ("Alto", "Alt", "Contralto"),
    "Alto (voix)": ("Alto", "Alt", "Contralto"),
    "Ténor": ("Tenor", "Tenor", "Tenor"),
    "Baryton (voix)": ("Baritone", "Bariton", "Barítono"),
    "Basse (voix)": ("Bass", "Bass", "Bajo"),
    "Voix": ("Voice", "Stimme", "Voz"),
    "Chœur": ("Choir", "Chor", "Coro"),
}

# French key → (English, German, Spanish)
KEYS = {
    "Do": ("C", "C", "Do"), "Si♭": ("B♭", "B", "Si♭"), "La": ("A", "A", "La"), "Sol": ("G", "G", "Sol"),
    "Fa": ("F", "F", "Fa"), "Mi": ("E", "E", "Mi"), "Mi♭": ("E♭", "Es", "Mi♭"), "Ré": ("D", "D", "Re"),
    "Ré♭": ("D♭", "Des", "Re♭"), "La♭": ("A♭", "As", "La♭"), "Si": ("B", "H", "Si"),
}
_IN = {"en": "in", "de": "in", "es": "en"}
_COL = {"en": 0, "de": 1, "es": 2}

_RX = re.compile(
    r"^(?P<name>" + "|".join(re.escape(n) for n in sorted(NAMES, key=len, reverse=True)) + r")"
    r"(?: en (?P<key>" + "|".join(re.escape(k) for k in sorted(KEYS, key=len, reverse=True)) + r"))?"
    r"(?P<num>(?: (?:\d+(?:[.,/]\d+)*|[IVX]+)){0,3})"
    r"(?P<new>\s+·\s+nouveau)?$")   # added staff (instruments window)
_NEW = ("new", "neu", "nuevo")


def translate(text: str, lang: str):
    """Translated instrument name, or None if the text is not one (or the language is French)."""
    col = _COL.get(lang)
    if col is None or not text:
        return None
    m = _RX.match(text)
    if m is None:
        return None
    out = NAMES[m.group("name")][col]
    if m.group("key"):
        out += f" {_IN[lang]} {KEYS[m.group('key')][col]}"
    out += m.group("num") or ""
    if m.group("new"):
        out += m.group("new").replace("nouveau", _NEW[col])
    if lang == "en":
        from .i18n import english_variant
        out = english_variant(out)
    return out


def ui_name(name: str) -> str:
    """Dictionary instrument (English identifier) in the interface language (drop-down lists:
    the identifier stays the entry's data)."""
    from .dictionaries import display_name
    from .i18n import LANG
    fr = display_name(name)
    return translate(fr, LANG[0]) or fr


def ui_key(key: str) -> str:
    """Key (identifier "Bb") in the interface language ("Si♭", "B♭", "B")."""
    from .dictionaries import display_key
    from .i18n import LANG
    fr = display_key(key)
    col = _COL.get(LANG[0])
    return KEYS[fr][col] if col is not None and fr in KEYS else fr


def ui_family(fam: str) -> str:
    """Family (identifier "woodwinds") in the interface language."""
    from .dictionaries import FAMILY_LABELS
    from .i18n import tr
    return tr(FAMILY_LABELS.get(fam, fam))
