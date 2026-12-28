"""Configurable dictionaries: dynamics, tempos, playing techniques, free texts, instruments.

Recognition is strictly limited to the terms of these lists. The default values are
provided here; the user edits them in Tools ▸ Dictionaries…, and their version is saved in
a JSON file of their profile:
- Windows: %APPDATA%\\PartiScan\\dictionaries.json
- macOS / Linux: ~/.config/partiscan/dictionaries.json

Internal data is in English: instrument names are English identifiers ("Clarinet"), families
("woodwinds"), keys ("Bb"), tempo types ("relative" / "gradual"). The French display names
(DISPLAY_NAMES) are used for staff labels and generated part names.
"""
from __future__ import annotations

import copy
import json
import os
import re
import unicodedata
from functools import lru_cache

# ------------------------------------------------------------------ dynamics
DYNAMICS = ["ppp", "pp", "p", "mp", "mf", "f", "ff", "fff", "fp", "sfp", "sz", "sf", "sff", "sffz", "sfz",
            "p sub.", "pp sub.", "mp sub.", "mf sub.", "f sub.", "ff sub.", "sub. p", "sub. pp", "sub. f", "sP", "sPP"]
DYNAMIC_WORDS = [
    {"term": "cresc.", "type": "crescendo"}, {"term": "crescendo", "type": "crescendo"},
    {"term": "decresc.", "type": "diminuendo"}, {"term": "decrescendo", "type": "diminuendo"},
    {"term": "dim.", "type": "diminuendo"}, {"term": "diminuendo", "type": "diminuendo"},
]

# ------------------------------------------------------------------- tempos
# type: "relative" (tempo indication) or "gradual" (gradual change)
_T = [
    # italien
    ("Grave", "it", "relative", 40), ("Largo", "it", "relative", 50), ("Larghetto", "it", "relative", 60),
    ("Lento", "it", "relative", 52), ("Adagio", "it", "relative", 66), ("Adagietto", "it", "relative", 72),
    ("Andante", "it", "relative", 80), ("Andantino", "it", "relative", 88), ("Moderato", "it", "relative", 100),
    ("Allegretto", "it", "relative", 112), ("Allegro", "it", "relative", 132), ("Allegro moderato", "it", "relative", 116),
    ("Allegro vivace", "it", "relative", 152), ("Allegro assai", "it", "relative", 160), ("Vivace", "it", "relative", 160),
    ("Vivo", "it", "relative", 160), ("Presto", "it", "relative", 180), ("Prestissimo", "it", "relative", 200),
    ("Maestoso", "it", "relative", 0), ("Animato", "it", "relative", 0), ("Con moto", "it", "relative", 0),
    ("Sostenuto", "it", "relative", 0), ("Tempo di valse", "it", "relative", 0), ("Tempo I", "it", "relative", 0), ("Tempo 1", "it", "relative", 0),
    ("un poco sostenuto", "it", "relative", 0), ("poco sostenuto", "it", "relative", 0),
    ("Tempo primo", "it", "relative", 0), ("A tempo", "it", "relative", 0), ("L'istesso tempo", "it", "relative", 0),
    ("Meno mosso", "it", "relative", 0), ("Più mosso", "it", "relative", 0), ("Più lento", "it", "relative", 0),
    ("Più allegro", "it", "relative", 0), ("Rubato", "it", "relative", 0), ("Tempo rubato", "it", "relative", 0),
    ("rit.", "it", "gradual", 0), ("ritard.", "it", "gradual", 0), ("ritardando", "it", "gradual", 0),
    ("riten.", "it", "gradual", 0), ("ritenuto", "it", "gradual", 0), ("rall.", "it", "gradual", 0),
    ("rallentando", "it", "gradual", 0), ("accel.", "it", "gradual", 0), ("accelerando", "it", "gradual", 0),
    ("string.", "it", "gradual", 0), ("stringendo", "it", "gradual", 0), ("allarg.", "it", "gradual", 0),
    ("allargando", "it", "gradual", 0), ("calando", "it", "gradual", 0), ("morendo", "it", "gradual", 0),
    ("smorzando", "it", "gradual", 0), ("poco rit.", "it", "gradual", 0), ("poco rall.", "it", "gradual", 0),
    ("molto rit.", "it", "gradual", 0), ("poco a poco accel.", "it", "gradual", 0),
    # French
    ("Très lent", "fr", "relative", 40), ("Lent", "fr", "relative", 56), ("Assez lent", "fr", "relative", 66),
    ("Modéré", "fr", "relative", 96), ("Allant", "fr", "relative", 100), ("Animé", "fr", "relative", 126),
    ("Assez vif", "fr", "relative", 132), ("Vif", "fr", "relative", 152), ("Très vif", "fr", "relative", 176),
    ("Calme", "fr", "relative", 0), ("Gai", "fr", "relative", 0), ("Mouvement de valse", "fr", "relative", 0),
    ("Au mouvement", "fr", "relative", 0), ("1er mouvement", "fr", "relative", 0), ("Mouvement", "fr", "relative", 0),
    ("Plus lent", "fr", "relative", 0), ("Plus vite", "fr", "relative", 0), ("Moins vite", "fr", "relative", 0),
    ("Retenu", "fr", "gradual", 0), ("En retenant", "fr", "gradual", 0), ("Cédez", "fr", "gradual", 0),
    ("En cédant", "fr", "gradual", 0), ("Ralentir", "fr", "gradual", 0), ("En ralentissant", "fr", "gradual", 0),
    ("Accélérer", "fr", "gradual", 0), ("En accélérant", "fr", "gradual", 0), ("Pressez", "fr", "gradual", 0),
    ("En pressant", "fr", "gradual", 0), ("Élargir", "fr", "gradual", 0), ("En élargissant", "fr", "gradual", 0),
    ("Serrez", "fr", "gradual", 0), ("En serrant", "fr", "gradual", 0),
    ("En animant", "fr", "gradual", 0), ("Un peu retenu", "fr", "gradual", 0),
    ("Un peu plus lent", "fr", "relative", 0), ("Un peu plus vite", "fr", "relative", 0),
    ("Avec animation", "fr", "relative", 0), ("Avec beaucoup d'animation", "fr", "relative", 0),
    # allemand
    ("Sehr langsam", "de", "relative", 40), ("Langsam", "de", "relative", 56), ("Mäßig", "de", "relative", 96),
    ("Mässig", "de", "relative", 96), ("Gehend", "de", "relative", 92), ("Bewegt", "de", "relative", 112),
    ("Lebhaft", "de", "relative", 144), ("Schnell", "de", "relative", 160), ("Sehr schnell", "de", "relative", 184),
    ("Ruhig", "de", "relative", 0), ("Breit", "de", "relative", 0), ("Rasch", "de", "relative", 0),
    ("Im Tempo", "de", "relative", 0), ("Wieder im Tempo", "de", "relative", 0), ("Etwas langsamer", "de", "relative", 0),
    ("Etwas schneller", "de", "relative", 0), ("Zurückhaltend", "de", "gradual", 0), ("Langsamer werden", "de", "gradual", 0),
    ("Schneller werden", "de", "gradual", 0), ("Breiter", "de", "gradual", 0), ("Drängend", "de", "gradual", 0),
    # anglais
    ("Very slow", "en", "relative", 40), ("Slow", "en", "relative", 60), ("Slowly", "en", "relative", 60),
    ("Moderately", "en", "relative", 100), ("Moderate", "en", "relative", 100), ("Medium", "en", "relative", 108),
    ("Brightly", "en", "relative", 144), ("Lively", "en", "relative", 144), ("Fast", "en", "relative", 160),
    ("Quick", "en", "relative", 160), ("Very fast", "en", "relative", 184), ("Gently", "en", "relative", 0),
    ("Freely", "en", "relative", 0), ("Steady", "en", "relative", 0), ("Swing", "en", "relative", 0),
    ("In tempo", "en", "relative", 0), ("Broadly", "en", "relative", 0), ("Slow down", "en", "gradual", 0),
    ("Slowing", "en", "gradual", 0), ("Speed up", "en", "gradual", 0), ("Getting faster", "en", "gradual", 0),
    ("Broaden", "en", "gradual", 0),
]
TEMPOS = [{"term": t, "lang": l, "type": ty, "bpm": b} for t, l, ty, b in _T]

# ------------------------------------------------------- playing techniques
_TECH = [
    ("pizz.", "it"), ("pizzicato", "it"), ("arco", "it"), ("con sord.", "it"), ("con sordino", "it"),
    ("senza sord.", "it"), ("senza sordino", "it"), ("col legno", "it"), ("sul tasto", "it"),
    ("sul ponticello", "it"), ("div.", "it"), ("unis.", "it"), ("ord.", "it"), ("trem.", "it"),
    ("sourdine", "fr"), ("avec sourdine", "fr"), ("sans sourdine", "fr"), ("ôtez la sourdine", "fr"),
    ("mettez la sourdine", "fr"), ("bouché", "fr"), ("ouvert", "fr"), ("naturel", "fr"),
    ("mit Dämpfer", "de"), ("ohne Dämpfer", "de"), ("gestopft", "de"), ("offen", "de"),
    ("mute", "en"), ("muted", "en"), ("no mute", "en"), ("open", "en"), ("straight mute", "en"),
    ("cup mute", "en"), ("harmon mute", "en"), ("stopped", "en"),
]
TECHNIQUES = [{"term": t, "lang": l} for t, l in _TECH]

# ------------------------------------------------------------ free texts
NAVIGATION_TEXTS = ("D.S. al Coda", "D.S. al Fine", "D.C. al Coda", "D.C. al Fine", "D.S.", "D.C.", "Dal Segno",
            "Da Capo", "To Coda", "al Coda", "Fine", "Coda", "dolce", "espress.", "espr.", "cantabile",
            "leggiero", "marcato", "pesante", "sostenuto", "tranquillo", "grazioso", "simile", "ad lib.",
            "opt.", "div.", "en dehors", "8va", "8vb", "loco")
TEXTS = [{"term": t} for t in ("Solo", "Soli", "Tutti", "a 2", "a2", "a 3", "a3", "Tous", "Seul", "1.", "2.")
         + NAVIGATION_TEXTS]

# --------------------------------------------------------------- instruments
# key: written C → sounds …; octave: extra octave offset; variants: octave to use when the label indicates
# another key
TRANSPOSING_KEYS = {  # name → (semitones, steps) for octave 0
    "C": (0, 0), "Bb": (-2, -1), "A": (-3, -2), "G": (-5, -3), "F": (-7, -4),
    "E": (4, 2), "Eb": (3, 2), "D": (2, 1), "Db": (1, 1),
    "Ab": (-4, -2), "B": (-1, -1),   # natural horns and trumpets (in A♭, in B)
}
# keys of the "Instrument in" choice of a custom instrument, in scale order
KEY_ORDER = ["C", "Db", "D", "Eb", "E", "F", "G", "Ab", "A", "Bb", "B"]

# keys (crooks) of the natural horn and trumpet, from the highest to the lowest: the Instrument window
# offers them as a list (horn in B♭ alto … B♭ basso; trumpet in F … in G)
TONE_SETS = {
    "Horn": [("Bb", 0), ("A", 0), ("Ab", 0), ("G", 0), ("F", 0), ("E", -1), ("Eb", -1), ("D", -1), ("Db", -1),
             ("C", -1), ("B", -1), ("Bb", -1)],
    "Trumpet": [("F", 1), ("E", 0), ("Eb", 0), ("D", 0), ("Db", 0), ("C", 0), ("B", 0), ("Bb", 0), ("A", 0),
                ("Ab", 0), ("G", 0)],
}


def instrument_tones(ins: dict | None) -> list[tuple[str, int]]:
    """Keys (key, octave) in which the instrument can be written, from the highest sounding one: its
    usual key, its variants (clarinet in A, in C…), the crooks of the natural horn and trumpet, and the
    keys of a custom instrument ("tones")."""
    if not ins:
        return []
    out = [(ins.get("key", "C") or "C", int(ins.get("octave", 0) or 0))]
    out += [(k, int(o)) for k, o in (ins.get("variants") or {}).items()]
    out += list(TONE_SETS.get(ins.get("name", ""), []))
    for t in ins.get("tones") or []:
        try:
            out.append((t[0], int(t[1])) if isinstance(t, (list, tuple)) else (t["key"], int(t.get("octave", 0))))
        except (KeyError, IndexError, TypeError, ValueError):
            pass
    seen, uniq = set(), []
    for t in out:
        if t[0] in TRANSPOSING_KEYS and t not in seen:
            seen.add(t)
            uniq.append(t)
    return sorted(uniq, key=lambda t: -transposition_of(*t)[0])


def _i(name, aliases, family, key="C", octave=0, clef="G", variants=None):
    return {"name": name, "aliases": aliases, "family": family, "key": key, "octave": octave,
            "clef": clef, "variants": variants or {}}


INSTRUMENTS = [
    _i("Piccolo", ["Picc.", "Pic.", "Petite flûte", "Ottavino", "Kleine Flöte"], "woodwinds", "C", 1),
    _i("Flute", ["Fl.", "Flute", "Flauto", "Flöte", "Gr. Fl.", "Grande flûte"], "woodwinds"),
    _i("Alto Flute", ["Fl. a.", "Alto flute", "Flauto contralto", "Altflöte"], "woodwinds", "G"),
    _i("Oboe", ["Hb.", "Htb.", "Oboe", "Ob.", "Hautb."], "woodwinds"),
    _i("English Horn", ["C. A.", "Cor ang.", "English horn", "Eng. Hn.", "Corno inglese", "Englischhorn"], "woodwinds", "F"),
    _i("Bassoon", ["Bsn.", "Bn.", "Bon.", "Bassoon", "Fagotto", "Fagott", "Fg."], "woodwinds", clef="F"),
    _i("Contrabassoon", ["Cbsn.", "Cbn.", "Contrabassoon", "Contrafagotto", "Kontrafagott"], "woodwinds", "C", -1, "F"),
    _i("Piccolo Clarinet", ["Cl. Mi♭", "Petite cl.", "E♭ clarinet", "Eb clarinet", "Clarinetto piccolo"], "woodwinds", "Eb"),
    _i("Clarinet", ["Cl.", "Clar.", "Clarinet", "Clarinetto", "Klarinette", "Klar."], "woodwinds", "Bb",
       variants={"A": 0, "C": 0, "D": 0, "Eb": 0}),
    _i("Alto Clarinet", ["Cl. a.", "Alto clarinet", "Altklarinette"], "woodwinds", "Eb", -1),
    _i("Bass Clarinet", ["Cl. b.", "Cl. B.", "B. Cl.", "Bass clarinet", "Clarinetto basso", "Bassklarinette"],
       "woodwinds", "Bb", -1),
    _i("Contrabass Clarinet", ["Cl. cb.", "Contrabass clarinet", "Kontrabassklarinette"], "woodwinds", "Bb", -2),
    _i("Soprano Saxophone", ["Sax. s.", "Sop. Sax.", "Soprano sax", "Soprano saxophone"], "woodwinds", "Bb"),
    _i("Alto Saxophone", ["Sax. a.", "Sax. alto", "A. Sax.", "Alto sax", "Alto saxophone", "Altsaxophon"],
       "woodwinds", "Eb", -1),
    _i("Tenor Saxophone", ["Sax. t.", "Sax. ten.", "T. Sax.", "Tenor sax", "Tenor saxophone", "Tenorsaxophon"],
       "woodwinds", "Bb", -1),
    _i("Baritone Saxophone", ["Sax. bar.", "Sax. b.", "B. Sax.", "Bari sax", "Baritone sax", "Baritone saxophone",
                             "Baritonsaxophon"], "woodwinds", "Eb", -2),
    _i("Bass Saxophone", ["Sax. bs.", "Bass sax", "Bass saxophone"], "woodwinds", "Bb", -2),
    _i("Horn", ["Cr.", "Cor.", "Cor en Fa", "Horn", "Hn.", "Hr.", "Corno", "Waldhorn", "French horn"], "brass",
       "F", variants={"Eb": -1, "D": -1, "E": -1, "C": -1}),
    _i("Trumpet", ["Tpt.", "Trp.", "Tp.", "Trumpet", "Tromba", "Trompete"], "brass", "Bb",
       variants={"C": 0, "D": 0, "Eb": 0, "A": 0, "F": 1}),   # trumpet in F: a fourth higher
    _i("Cornet", ["Crt.", "Cnt.", "Cornet à pistons", "Cornetto", "Kornett"], "brass", "Bb"),
    _i("Flugelhorn", ["Bgl.", "Flugelhorn", "Flgh.", "Flügelhorn", "Flicorno"], "brass", "Bb"),
    _i("Trombone", ["Tbn.", "Trb.", "Tromb.", "Posaune", "Pos.", "Trombone ténor"], "brass", "C", 0, "F",
       variants={"Bb": -1}),
    _i("Bass Trombone", ["Tbn. b.", "B. Tbn.", "Bass trombone", "Bassposaune"], "brass", "C", 0, "F"),
    _i("Euphonium", ["Euph.", "Euphonie", "Tenor tuba"], "brass", "C", 0, "F", variants={"Bb": -1}),
    _i("Baritone Horn", ["Bar.", "Baryton", "Baritone", "Baritone horn", "Bariton"], "brass", "C", 0, "F",
       variants={"Bb": -1}),
    _i("Tuba", ["Tba.", "Tb.", "Tba", "Bass tuba", "Basstuba", "Saxhorn basse", "Basse"], "brass", "C", 0, "F",
       variants={"Bb": -2, "Eb": -2}),
    _i("Violin", ["Vl.", "Vln.", "Vn.", "Violin", "Violino", "Violine", "Geige"], "strings"),
    _i("Viola", ["Alt.", "Vla.", "Va.", "Viola", "Bratsche"], "strings", clef="C3"),
    _i("Cello", ["Vc.", "Vlc.", "Cello", "Violoncello"], "strings", clef="F"),
    _i("Basso Continuo", ["B.c.", "Bc.", "Continuo", "Basso continuo", "Basso", "Bassi", "Violoncello e Basso",
                          "Cembalo", "Organo"], "strings", clef="F"),
    _i("Double Bass", ["Cb.", "Ctr. b.", "Cbs.", "Double bass", "D.B.", "Contrabbasso", "Kontrabass", "Kb.",
                       "String bass"], "strings", "C", -1, "F"),
    _i("Harp", ["Hp.", "Hrp.", "Harp", "Arpa", "Harfe"], "strings"),
    _i("Guitar", ["Gtr.", "Guit.", "Guitar", "Chitarra", "Gitarre"], "strings", "C", -1),
    _i("Bass Guitar", ["B. Gtr.", "Bass guitar", "Electric bass", "E-Bass"], "strings", "C", -1, "F"),
    # version 14: plucked-string orchestras (mandolins, mandolas)
    _i("Mandolin", ["Mde", "Mde.", "Mdes", "Mdes.", "Mand.", "Mandolines", "Mandolin", "Mandolins", "Mdn.", "Mdln.",
                     "Mandolino", "Mandolini", "Mandolinen", "Mandolina", "Mandolinas", "Bandolim", "Bandolins"],
       "strings"),
    _i("Mandola", ["Mdle", "Mdle.", "Mdles", "Mdles.", "Mandoles", "Mandola", "Mandolas", "Mandole ténor",
                   "Tenor mandola", "Octave mandola", "Mandola tenore", "Mandole", "Mandolen", "Mandòla",
                   "Mandola tenor", "Mandolón"], "strings", "C", -1),
    _i("Piano", ["Pno.", "Pf.", "Pianoforte", "Klavier"], "keyboards"),
    _i("Celesta", ["Cel.", "Celesta"], "keyboards", "C", 1),
    # version 17: organ, harpsichord, accordion (keyboards; "Organo" / "Cembalo" alone stay the basso continuo)
    _i("Organ", ["Org.", "Orgue", "Organ", "Orgel", "Grand orgue", "Grand-orgue", "Orgue positif", "Positif",
                 "Organo pleno", "Órgano", "Pipe organ"], "keyboards"),
    _i("Harpsichord", ["Clav.", "Clavecin", "Harpsichord", "Hpschd.", "Cemb.", "Clavicembalo", "Kielflügel",
                       ], "keyboards"),
    _i("Accordion", ["Acc.", "Accord.", "Accordéon", "Accordion", "Akkordeon", "Fisarmonica", "Fisarm.",
                     "Acordeón", "Bandonéon", "Bandoneon"], "keyboards"),
    _i("Timpani", ["Timb.", "Timbale", "Timp.", "Timpani", "Pauken", "Pk."], "percussion", clef="F"),
    _i("Glockenspiel", ["Glock.", "Glk.", "Jeu de timbres", "Campanelli"], "percussion", "C", 2),
    _i("Crotales", ["Crot.", "Crotali", "Antike Zimbeln", "Ant. Zimb.", "Antique cymbals"], "percussion",
       "C", 2),
    _i("Xylophone", ["Xyl.", "Xylo.", "Xilofono", "Xylophon"], "percussion", "C", 1),
    _i("Marimba", ["Mar.", "Mrb.", "Marimbaphone"], "percussion"),
    _i("Vibraphone", ["Vib.", "Vibr.", "Vibes", "Vibrafono"], "percussion"),
    _i("Tubular Bells", ["Cl. tub.", "Tubular bells", "Chimes", "Campane", "Röhrenglocken"], "percussion"),
    _i("Snare Drum", ["C. cl.", "Cs. cl.", "Snare drum", "S.D.", "Sn. Dr.", "Tamburo", "Kleine Trommel"],
       "percussion", clef="percussion"),
    _i("Bass Drum", ["G. C.", "Gr. c.", "Bass drum", "B.D.", "Gran cassa", "Grosse Trommel"], "percussion",
       clef="percussion"),
    _i("Cymbals", ["Cym.", "Cymb.", "Cymbals", "Piatti", "Becken", "Cymbale suspendue",
                   "Cl. Cym.", "Clash Cymbals", "Clash Cymbal", "Cr. Cym.", "Crash Cymbal",
                   "Sus. Cym.", "Susp. Cym.", "Cymb. clas."], "percussion",
       clef="percussion"),
    _i("Tom-tom", ["Toms", "Tom-tom", "Tom-toms", "Tomtom", "Tom-t."], "percussion", clef="percussion"),
    _i("Triangle", ["Trgl.", "Tri.", "Triangolo"], "percussion", clef="percussion"),
    _i("Tambourine", ["Tamb.", "Tambourine", "Tamburello", "Tambour de basque", "Schellentrommel"], "percussion",
       clef="percussion"),
    _i("Castanets", ["Cast.", "Castanets", "Castagnette", "Kastagnetten", "Nacchere"], "percussion",
       clef="percussion"),
    _i("Tam-tam", ["T.-t.", "Tam-t.", "Gong"], "percussion", clef="percussion"),
    _i("Wood Block", ["W. bl.", "Woodblock", "Wood block", "Temple blocks"], "percussion", clef="percussion"),
    _i("Drum Set", ["Batt.", "Dr.", "Drum set", "Drums", "Drum kit", "Schlagzeug"], "percussion",
       clef="percussion"),
    _i("Percussion", ["Perc.", "Percussions", "Schlagwerk",
                      "Auxiliary percussion", "Aux. perc.", "Perc. aux."], "percussion",
       clef="percussion"),
    _i("Mallets", ["Mallet percussion", "Mallet Perc.", "Mallets", "Mall.", "Mllt. Perc.",
                                 "Mlt. Perc.", "Keyboard percussion", "Claviers"], "percussion"),
    _i("Soprano", ["Sop.", "Soprano voice", "Sopran", "Dessus"], "voices"),
    _i("Mezzo-soprano", ["Mezzo", "Mez.", "Mezzosopran"], "voices"),
    _i("Contralto", ["Alto (voix)", "Alto voix", "Voix d'alto", "Contralto", "Contr.", "Alto voice", "Altus",
                     "Alti", "Contralti", "Alto solo (voix)"], "voices"),
    _i("Tenor", ["Ten.", "Tenor", "Tenore", "Ténor (voix)"], "voices"),
    _i("Baritone Voice", ["Baritone voice", "Baritono", "Bariton (Stimme)"], "voices", clef="F"),
    _i("Bass Voice", ["Bass voice", "Basso", "Bass (Stimme)"], "voices", clef="F"),
    _i("Voice", ["Chant", "Voice", "Vox", "Canto", "Gesang", "Solo voix"], "voices"),
    _i("Choir", ["Choeur", "Chorus", "Choir", "Coro", "Chor", "SATB"], "voices"),
]
# French display names of the instruments (staff labels, generated part names): English identifier → French
DISPLAY_NAMES = {
    "Piccolo": "Piccolo", "Flute": "Flûte", "Alto Flute": "Flûte alto", "Oboe": "Hautbois",
    "English Horn": "Cor anglais", "Bassoon": "Basson", "Contrabassoon": "Contrebasson",
    "Piccolo Clarinet": "Petite clarinette", "Clarinet": "Clarinette", "Alto Clarinet": "Clarinette alto",
    "Bass Clarinet": "Clarinette basse", "Contrabass Clarinet": "Clarinette contrebasse",
    "Soprano Saxophone": "Saxophone soprano", "Alto Saxophone": "Saxophone alto",
    "Tenor Saxophone": "Saxophone ténor", "Baritone Saxophone": "Saxophone baryton",
    "Bass Saxophone": "Saxophone basse", "Horn": "Cor", "Trumpet": "Trompette", "Cornet": "Cornet",
    "Flugelhorn": "Bugle", "Trombone": "Trombone", "Bass Trombone": "Trombone basse", "Euphonium": "Euphonium",
    "Baritone Horn": "Saxhorn baryton", "Tuba": "Tuba", "Violin": "Violon", "Viola": "Alto", "Cello": "Violoncelle",
    "Basso Continuo": "Basse continue", "Double Bass": "Contrebasse", "Harp": "Harpe", "Guitar": "Guitare",
    "Bass Guitar": "Guitare basse", "Mandolin": "Mandoline", "Mandola": "Mandole", "Piano": "Piano",
    "Celesta": "Célesta", "Organ": "Orgue", "Harpsichord": "Clavecin", "Accordion": "Accordéon", "Timpani": "Timbales", "Glockenspiel": "Glockenspiel", "Crotales": "Crotales",
    "Xylophone": "Xylophone", "Marimba": "Marimba", "Vibraphone": "Vibraphone",
    "Tubular Bells": "Cloches tubulaires", "Snare Drum": "Caisse claire", "Bass Drum": "Grosse caisse",
    "Cymbals": "Cymbales", "Tom-tom": "Tom", "Triangle": "Triangle", "Tambourine": "Tambourin",
    "Castanets": "Castagnettes", "Tam-tam": "Tam-tam", "Wood Block": "Wood-block", "Drum Set": "Batterie",
    "Percussion": "Percussion", "Mallets": "Claviers (percussion)", "Soprano": "Soprano",
    "Mezzo-soprano": "Mezzo-soprano", "Contralto": "Alto (voix)", "Tenor": "Ténor",
    "Baritone Voice": "Baryton (voix)", "Bass Voice": "Basse (voix)", "Voice": "Voix", "Choir": "Chœur",
}
# French display names of the keys and families
DISPLAY_KEYS = {"C": "Do", "Bb": "Si♭", "A": "La", "G": "Sol", "F": "Fa", "E": "Mi", "Eb": "Mi♭", "D": "Ré",
                "Db": "Ré♭", "Ab": "La♭", "B": "Si"}
FAMILY_LABELS = {"woodwinds": "Bois", "brass": "Cuivres", "percussion": "Percussions", "keyboards": "Claviers",
                 "voices": "Voix", "strings": "Cordes"}


def entry_of(name: str):
    """Dictionary entry of an instrument identifier (exact name), None if unknown."""
    if not name:
        return None
    return next((ins for ins in load().get("instruments", []) if ins.get("name") == name), None)


def display_name(name: str) -> str:
    """French display name of a dictionary instrument (the identifier itself for a user instrument)."""
    return DISPLAY_NAMES.get(name, name)


def display_key(key: str) -> str:
    """French display name of a key ("Bb" → "Si♭")."""
    return DISPLAY_KEYS.get(key, key)


def sounding_key(part) -> str:
    """Key of a part's instrument ("Bb"), from its transposition (what is played), otherwise its
    chosen key; "" when it is not worth showing (non-transposing instrument that has no other key)."""
    if not hasattr(part, "transpose_chromatic") and hasattr(part, "transposition"):
        tc, td = part.transposition()   # PartSpec (instruments window)
    else:
        tc, td = getattr(part, "transpose_chromatic", 0), getattr(part, "transpose_diatonic", 0)
    octv = getattr(part, "octave", 0) or 0
    key = getattr(part, "instrument_key", "") or "C"
    if transposition_of(key, octv) != (tc, td):
        exact = [k for k in TRANSPOSING_KEYS if transposition_of(k, octv) == (tc, td)]
        near = [k for k in TRANSPOSING_KEYS if TRANSPOSING_KEYS[k][0] % 12 == tc % 12]
        key = (exact or near or [key])[0]
    ent = entry_of(getattr(part, "instrument", "") or "") or {}
    if key == "C" and (ent.get("key", "C") or "C") == "C":
        # in C like most instruments of its kind (trombone, tuba…): nothing to say; a trumpet or a
        # clarinet in C is shown
        return ""
    return key


def label_names(ins: dict) -> list:
    """Names under which a dictionary instrument is recognised on a staff label: its display
    name and its aliases."""
    return [display_name(ins.get("name", ""))] + list(ins.get("aliases", []))


# version 6: Spanish and Catalan names (wind bands of Spain and Catalonia)
ALIASES_V6 = {
    "Piccolo": ["Flautín", "Flautí"],
    "Flute": ["Flauta", "Flautas"],
    "Oboe": ["Oboè", "Oboes"],
    "English Horn": ["Corno inglés", "Corn anglès"],
    "Bassoon": ["Fagot", "Fagots"],
    "Piccolo Clarinet": ["Requinto", "Clarinete requinto", "Clarinet requint", "Requint"],
    "Clarinet": ["Clarinete", "Clarinetes"],
    "Bass Clarinet": ["Clarinete bajo", "Clarinet baix", "Clarinete bajo Si♭"],
    "Soprano Saxophone": ["Saxo soprano", "Saxofón soprano", "Saxòfon soprano"],
    "Alto Saxophone": ["Saxo alto", "Saxo alt", "Saxofón alto", "Saxòfon alt"],
    "Tenor Saxophone": ["Saxo tenor", "Saxofón tenor", "Saxòfon tenor"],
    "Baritone Saxophone": ["Saxo barítono", "Saxo baríton", "Saxofón barítono", "Saxòfon baríton", "Saxo bar."],
    "Horn": ["Trompa", "Trompas"],
    "Trumpet": ["Trompeta", "Trompetas"],
    "Flugelhorn": ["Fliscorno", "Fliscorn", "Fiscorn"],
    "Trombone": ["Trombón", "Trombó", "Trombones", "Trombons"],
    "Euphonium": ["Bombardino", "Bombardí"],
    "Timpani": ["Timbals", "Timbal"],
    "Snare Drum": ["Caja", "Caja clara", "Caixa", "Redoblante"],
    "Bass Drum": ["Bombo"],
    "Cymbals": ["Platillos", "Plats"],
    "Percussion": ["Percusión", "Percussió"],
    "Violin": ["Violín", "Violí"],
    "Cello": ["Violonchelo", "Violoncel"],
    "Double Bass": ["Contrabajo", "Contrabaix"],
}
# version 8: German and English plurals of old full scores ("2 Flöten", "2 Klarinetten in B", "4 Hörner"),
# struck cymbals
ALIASES_V8 = {
    "Flute": ["Flöten", "Flutes", "Flauti"],
    "Oboe": ["Oboen", "Hoboen", "Hoboe", "Oboi"],
    "Clarinet": ["Klarinetten", "Clarinetten", "Clarinette (Klar.)", "Clarinets", "Clarinetti"],
    "Bassoon": ["Fagotte", "Bassoons", "Fagotti"],
    "Contrabassoon": ["Kontrafagott", "Contrafagott", "Contrafagotto"],
    "Horn": ["Hörner", "Horner", "Horns", "Corni"],
    "Trumpet": ["Trompeten", "Trumpets", "Trombe"],
    "Trombone": ["Posaunen", "Posaune", "Tromboni"],
    "Tuba": ["Tuben"],
    "Timpani": ["Pauke", "Timpani"],
    "Violin": ["Violinen", "Violini"],
    "Cello": ["Violoncell", "Violoncelli", "Celli", "Violoncelle"],
    "Double Bass": ["Kontrabaß", "Kontrabässe", "Contrabass", "Contrabässe", "Contrabassi"],
    "Cymbals": ["Cl. Cym.", "Clash Cymbals", "Clash Cymbal", "Cr. Cym.", "Crash Cymbal", "Sus. Cym.",
                 "Susp. Cym.", "Becken"],
}
# version 10: "Timbres" (glockenspiel), crotales
ALIASES_V10 = {"Glockenspiel": ["Timbres", "Jeu de timbres", "J. de timbres"]}
# version 11: old German names (late-Romantic full scores)
ALIASES_V11 = {"Tuba": ["Contrabasstuba", "Kontrabasstuba", "Basstuben", "Tuben"], "Triangle": ["Triangel"],
               "Timpani": ["Pauke", "Pauken"], "Harp": ["Harfe", "Harfen"], "Horn": ["Hörner", "Horner"],
               "Trumpet": ["Trompeten"], "Trombone": ["Posaunen", "Posaune"], "Cymbals": ["Becken"],
               "Bass Drum": ["Grosse Trommel", "Große Trommel"], "Snare Drum": ["Kleine Trommel"],
               "Flute": ["Flöte", "Flöten", "Grosse Flöte"], "Oboe": ["Oboe", "Oboen", "Hoboe", "Hoboen"],
               "Bassoon": ["Fagotte"], "Contrabassoon": ["Contrafagott", "Kontrafagott"],
               "English Horn": ["Englisch Horn", "Engl. Horn", "Englischhorn"],
               "Bass Clarinet": ["Bassclarinette", "Bassklarinette", "Bassclar."]}
# version 12: English full scores (Dorico editions): "Double Bassoon", "Dbsn.", "Db.", "Tenor Trombone", "T.
# Tbn."
ALIASES_V12 = {"Contrabassoon": ["Double Bassoon", "Double Bassoons", "Dbsn.", "Dbn.", "D. Bsn.", "C. Bsn.",
                                "Contra Bassoon", "Contra-bassoon"],
               "Double Bass": ["Db.", "Doublebass", "Doublebasses", "Double Basses", "D. Bs.", "Dbs."],
               "Trombone": ["Tenor Trombone", "Tenor Trombones", "T. Tbn.", "Ten. Tbn.", "T. Trb.", "Tbns."],
               "Euphonium": ["Tenor Tuba", "T. Tba.", "Ten. Tba."],
               "Tuba": ["Bass Tuba", "B. Tba.", "B. Tuba"],
               "English Horn": ["E. Hn.", "Eng. Hn.", "English Horn"],
               "Bass Clarinet": ["B. Cl.", "Bass Clarinet"],
               "Bassoon": ["Bsn.", "Bsns."],
               "Piccolo": ["Picc."],
               "Violin": ["Vns.", "Vn.", "Vns", "Vlns."],
               "Viola": ["Vas.", "Vlas.", "Vas"],
               "Timpani": ["Timp."]}
# version 13: classical orchestra (old engraved editions): cellos and double basses on one staff
ALIASES_V13 = {"Cello": ["Violoncello e Contrabasso", "Violoncelli e Contrabassi", "Vc. e Cb.", "Vc.e Cb.",
                               "Vc. e Cb", "Vc. u. Cb.", "Vcl. e Cb.", "Violoncello e Contrabbasso", "Vc. e Kb."]}
# version 15: small wind-band percussion (maracas, claves, shaker…); version 16: 19th-century French full
# scores: "C. Basses" (double basses, not the bass clarinet), "Pistons" (cornets)
ALIASES_V16 = {"Double Bass": ["C. Basses", "C. Basse", "C.-Basses", "C.-Basse", "Contre-basses", "Contre-basse",
                               "C.Basses", "C. B.ses", "C.B.ses"],
               "Cornet": ["Pistons", "Piston", "Pist.", "Pistons en Si♭", "Pist. en Si♭", "Cornets", "Cornets à pistons",
                          "Cnets", "Cnet."]}
ALIASES_V15 = {"Percussion": ["Maracas", "Claves", "Shaker", "Guiro", "Güiro", "Cabasa", "Cowbell", "Cloche",
                              "Bongos", "Congas", "Timbales latines"]}
# version 17: horns of German full scores: valve horns and natural horns, each on its staff
ALIASES_V17 = {"Horn": ["Ventilhorn", "Ventilhörner", "Vh.", "Waldhörner", "Wh."]}
# version 18: "Tbr." (Tamburin) of German full scores, "Tr.ni" of Italian ones
ALIASES_V18 = {"Tambourine": ["Tbr.", "Tamburin"], "Trombone": ["Tr.ni", "Trni"]}
# version 19: plurals of German full scores (late 19th century)
ALIASES_V19 = {"Viola": ["Violen", "Bratschen"], "Trumpet": ["Trmp."], "Triangle": ["Triang."]}
# (19th century engravings)
ALIASES_V20 = {"Contrabassoon": ["K-Fag.", "K. Fag.", "Kontrafag."], "Double Bass": ["K-B.", "K.B."]}
# (Italian scores: the bass clarinet)
ALIASES_V21 = {"Bass Clarinet": ["Clarone", "Claroni", "Claron.", "Clarone basso"]}
# version 9: abbreviations of symphonic full scores (French, Italian, German, English): "Gde Fl.", "Htb.",
# "Bons", "C. Bons", "Vons", "Velles", "C.B.", "Vni", "Vle", "Br.", "Kfg.", "Pk."…
ALIASES_V9 = {
    "Piccolo": ["Pte Fl.", "Pte. Fl.", "P. Fl.", "Kl. Fl.", "Ott.", "Ottav."],
    "Flute": ["Gde Fl.", "Gdes Fl.", "Gde Flûte", "Gdes Flûtes", "Fl. gr.", "Fl.ti", "Fl. gde", "Fl.", "Flûtes"],
    "Oboe": ["Htb.", "Htbs", "Hautb.", "Ob.i", "Ob.", "Hb."],
    "English Horn": ["C.A.", "C. ang.", "C. ingl.", "Cor. ingl.", "C. i.", "E. H.", "E.H.", "Engl. Hr.", "Eh."],
    "Clarinet": ["Clar.", "Cl.ti", "Clar.ti", "Clarinettes", "Kl."],
    "Bass Clarinet": ["Cl. basse", "Clar. basse", "Clar. b.", "Cl. bs.", "Bkl.", "Bass Kl.", "Bassklar."],
    "Bassoon": ["Bons", "Bns", "Bsns", "Bon", "Fag.", "Fag.i", "Fg.", "Bassons"],
    "Contrabassoon": ["C. Bons", "C. Bon", "C.-Bon", "C-Bon", "C. bon.", "Cfg.", "Cfag.", "C. Fag.", "Kfg.",
                     "Contre-basson", "Contrebassons"],
    "Horn": ["Cors", "Cor.ni", "Hrn.", "Hr."],
    "Trumpet": ["Tromp.", "Trp.", "Tr.", "Trbe", "Tr.be", "Trompettes"],
    "Trombone": ["Tromb.", "Trbn.", "Trbni", "Trb.", "Trombones"],
    "Tuba": ["Btb."],
    "Timpani": ["Timb.", "Pauk.", "Pk.", "Timp."],
    "Bass Drum": ["Gde C.", "Gde caisse", "Gr. Caisse", "G. Caisse", "Gr. Cassa", "G. Cassa", "Gr. Tr.",
                      "Gr. Trommel"],
    "Snare Drum": ["Tamb. mil.", "Tambour", "Tambour militaire", "Tamb. milit.", "Kl. Tr.", "Tamb. picc."],
    "Cymbals": ["Ptti", "Piatti", "Beck.", "Cymb.", "Cym."],
    "Triangle": ["Trg.", "Triang.", "Trgl."],
    "Tambourine": ["Tamb. de B.", "Tamb. de Basque", "Tamburino", "Tamb.no", "Tamb. b.", "Schellentr."],
    "Castanets": ["Castagn.", "Cast."],
    "Tam-tam": ["Tam-T.", "Tam-t.", "T.-T."],
    "Glockenspiel": ["Jeu de T.", "J. de T.", "J. de timbres", "Jeu de timbres", "Glsp."],
    "Celesta": ["Cél.", "Cel."],
    "Harp": ["Hpe", "Hpes", "Harpes", "Arpe", "Hfe.", "Hfn."],
    "Violin": ["Vons", "Von", "Violons", "Vni", "Vn.", "Viol.", "Vl.", "Vln.", "Vlni", "Viol"],
    "Viola": ["Altos", "Vle", "Viole", "Vla.", "Br.", "Bratschen", "Brat."],
    "Cello": ["Velles", "Vcelles", "Vlles", "Vcelle", "Vc.", "Vcl.", "Vlc.", "Violoncelles", "Vcll."],
    "Double Bass": ["C.B.", "C.-B.", "C. B.", "C.-b.", "Cbs.", "Cb.", "Kb.", "Cbassi", "Contrebasses", "Kontrab."],
}
for _ins in INSTRUMENTS:
    _ins["aliases"] = _ins["aliases"] + [a for a in ALIASES_V6.get(_ins["name"], []) if a not in _ins["aliases"]]
    _ins["aliases"] = _ins["aliases"] + [a for a in ALIASES_V8.get(_ins["name"], []) if a not in _ins["aliases"]]
    _ins["aliases"] = _ins["aliases"] + [a for a in ALIASES_V9.get(_ins["name"], []) if a not in _ins["aliases"]]
    _ins["aliases"] = _ins["aliases"] + [a for a in ALIASES_V10.get(_ins["name"], []) if a not in _ins["aliases"]]
    _ins["aliases"] = _ins["aliases"] + [a for a in ALIASES_V11.get(_ins["name"], []) if a not in _ins["aliases"]]
    _ins["aliases"] = _ins["aliases"] + [a for a in ALIASES_V12.get(_ins["name"], []) if a not in _ins["aliases"]]
    _ins["aliases"] = _ins["aliases"] + [a for a in ALIASES_V13.get(_ins["name"], []) if a not in _ins["aliases"]]
    _ins["aliases"] = _ins["aliases"] + [a for a in ALIASES_V15.get(_ins["name"], []) if a not in _ins["aliases"]]
    _ins["aliases"] = _ins["aliases"] + [a for a in ALIASES_V16.get(_ins["name"], []) if a not in _ins["aliases"]]
    _ins["aliases"] = _ins["aliases"] + [a for a in ALIASES_V17.get(_ins["name"], []) if a not in _ins["aliases"]]
    _ins["aliases"] = _ins["aliases"] + [a for a in ALIASES_V18.get(_ins["name"], []) if a not in _ins["aliases"]]
    _ins["aliases"] = _ins["aliases"] + [a for a in ALIASES_V19.get(_ins["name"], []) if a not in _ins["aliases"]]
    _ins["aliases"] = _ins["aliases"] + [a for a in ALIASES_V20.get(_ins["name"], []) if a not in _ins["aliases"]]
    _ins["aliases"] = _ins["aliases"] + [a for a in ALIASES_V21.get(_ins["name"], []) if a not in _ins["aliases"]]


DEFAULTS = {
    "version": 1,
    "dynamics": list(DYNAMICS),
    "dynamic_words": DYNAMIC_WORDS,
    "tempos": TEMPOS,
    "techniques": TECHNIQUES,
    "texts": TEXTS,
    "instruments": INSTRUMENTS,
}

CATEGORY_LABELS = {
    "dynamics": "Nuances (signes)", "dynamic_words": "Nuances (texte)", "tempos": "Tempos",
    "techniques": "Techniques de jeu", "texts": "Textes libres", "instruments": "Instruments",
}


_PART_TAIL = r"(?: \d+(?:[.,]\d+)*)?(?: (?:portée|div\.) \d+)?"


def french_part_name(name: str, instrument: str = "") -> str:
    """Part name written with the English identifier of its instrument ("Oboe 1 div. 2" → "Hautbois 1 div. 2"): the
    names of the parts are French, translated on display. instrument: the one of the part ("": the name tells it);
    any other name is returned unchanged."""
    ids = [instrument] if instrument else sorted(DISPLAY_NAMES, key=len, reverse=True)
    for ident in ids:
        if ident in DISPLAY_NAMES and re.fullmatch(re.escape(ident) + _PART_TAIL, name or ""):
            return DISPLAY_NAMES[ident] + name[len(ident):]
    return name


# ------------------------------------------------------------ fichier utilisateur
def user_file() -> str:
    if os.name == "nt":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, "PartiScan", "dictionaries.json")
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "partiscan", "dictionaries.json")


def name_id(name: str) -> str:
    """English identifier of a French display name ("Clarinette" → "Clarinet": generated part
    names); other names are returned unchanged."""
    rev = {v: k for k, v in DISPLAY_NAMES.items()}
    return rev.get(name, name)


_current: dict | None = None


def defaults() -> dict:
    return copy.deepcopy(DEFAULTS)


def load() -> dict:
    """Dictionaries in force (user file, otherwise default values)."""
    global _current
    if _current is None:
        d = defaults()
        try:
            with open(user_file(), encoding="utf-8") as f:
                user = json.load(f)
            for k in DEFAULTS:
                if k != "version" and isinstance(user.get(k), list):
                    if k == "instruments":
                        # instruments added to PartiScan after the user saved the list (organ…): added
                        have = {x.get("name") for x in user[k] if isinstance(x, dict)}
                        user[k] = list(user[k]) + [x for x in d[k] if x.get("name") not in have]
                    elif k == "tempos":
                        # tempo terms added to PartiScan after the user saved the list ("poco rit."…): added
                        have = {str(x.get("term", "")).strip().lower() for x in user[k] if isinstance(x, dict)}
                        user[k] = list(user[k]) + [x for x in d[k]
                                                   if str(x.get("term", "")).strip().lower() not in have]
                    d[k] = user[k]
        except (OSError, ValueError):
            pass
        _current = d
    return _current


def save(d: dict) -> None:
    global _current
    path = user_file()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    _current = d
    _matchers.cache_clear()


def set_current(d: dict | None) -> None:
    """Replaces the dictionaries in memory (tests)."""
    global _current
    _current = d
    _matchers.cache_clear()


# ------------------------------------------------- learned labels
# Each reassignment of a staff (right-click on the instrument name) learns the label read in front of the
# staff: "Vons" → Violin, "Velles" → Cello. The file is next to the dictionaries (labels.json).
_learned: dict | None = None


def learned_file() -> str:
    return os.path.join(os.path.dirname(user_file()), "labels.json")


def label_key(label: str) -> str:
    """Learned form of a label: name without numbers, key or punctuation."""
    base = parse_label(_ocr_fix(label or ""))[0]
    return re.sub(r"[^a-z0-9]+", "", fold(base))


def learned() -> dict:
    global _learned
    if _learned is None:
        _learned = {}
        try:
            with open(learned_file(), encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d.get("labels"), dict):
                _learned = {str(k): str(v) for k, v in d["labels"].items()}
        except (OSError, ValueError):
            pass
    return _learned


_pending: dict = {}   # label known to the dictionary, assigned once to another instrument


def _is_voice_name(name: str) -> bool:
    return any(i.get("name") == name and i.get("family") == "voices" for i in load().get("instruments", []))


def learn_label(label: str, instrument: str) -> bool:
    """Stores the instrument designated by a label; False if nothing to learn. A label the
    dictionary already recognises as another instrument ("Hr.": Horn) is learned only at the
    second identical assignment (an assignment shifted by one staff must not distort all
    following readings)."""
    key = label_key(label)
    if not key or not instrument or len(key) > 40:
        return False
    d = learned()
    if d.get(key) == instrument:
        return False
    saved = dict(d)
    d.clear()   # the dictionary alone
    try:
        known = _match_instrument(label)[0]   # without the cache: learned names removed
    finally:
        d.update(saved)
    if known is None and _is_voice_name(instrument) and not os.environ.get("PS_LEARNROLES"):
        # opera character ("Florestin", "Meu."): proper to this score, followed from page to page by the
        # labels of its part, not learned for the other scores
        return False
    if known is not None and known.get("name") != instrument:
        if _pending.get(key) != instrument:
            _pending[key] = instrument
            return False
    _pending.pop(key, None)
    d[key] = instrument
    _write_learned(d)
    return True


def forget_labels() -> None:
    global _learned
    _learned = {}
    _pending.clear()
    _LEARN_VER[0] += 1
    try:
        os.remove(learned_file())
    except OSError:
        pass


# ---------------------------------------------------------------- comparaison
# ligatures badly encoded in some PDFs (Dorico's Lato fonts…)
LIGATURES = {"\x04": "ti", "\x1d": "tt", "\x1c": "ff", "\x1e": "fi", "\x1f": "fl"}


def _write_learned(d: dict) -> None:
    _LEARN_VER[0] += 1
    try:
        path = learned_file()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "labels": d}, f, ensure_ascii=False, indent=1)
    except OSError:
        pass


def keep_label(labels, instrument: str) -> None:
    """Names that designate the instrument in every score, asked for by the user: learned at once."""
    d = learned()
    for lb in labels:
        key = label_key(lb)
        if key and len(key) <= 40:
            d[key] = instrument
            _pending.pop(key, None)
    _write_learned(d)


def forget_label(labels, instrument: str) -> None:
    d = learned()
    for key in {label_key(lb) for lb in labels}:
        if d.get(key) == instrument:
            del d[key]
    _write_learned(d)


def fold(text: str) -> str:
    """Comparison form: lowercase, without accents, normalised spaces."""
    t = unicodedata.normalize("NFKD", text)
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    t = t.lower().replace("’", "'").replace("ß", "ss")
    t = re.sub(r"\s+", " ", t).strip()
    return t


def repair_display(text: str) -> str:
    """Like repair(), but replaces the wildcards with the most likely ligature ("tt" between two
    "e": Clarinette, Trompette; otherwise "ti": Castillane)."""
    t = repair(text)
    out = []
    for i, ch in enumerate(t):
        if ch == "?" and 0 < i < len(t) - 1 and t[i - 1].isalpha() and t[i + 1].isalpha():
            out.append("tt" if t[i - 1].lower() == "e" and t[i + 1].lower() == "e" else "ti")
        elif ch == "?":
            continue
        else:
            out.append(ch)
    return "".join(out)


def repair(text: str) -> str:
    """Badly encoded ligatures: known control characters are replaced, the others (and
    punctuation stuck to letters, like "tu<" for "tutti") become a "?" wildcard."""
    for k, v in LIGATURES.items():
        text = text.replace(k, v)
    out = []
    for i, ch in enumerate(text):
        if not ch.isprintable():
            out.append("?")
            continue
        left = i > 0 and text[i - 1].isalpha()
        right = i + 1 < len(text) and text[i + 1].isalpha()
        if not ch.isalnum() and not ch.isspace():
            rare = ch in "<>;[]{}|\\^~`#$%*=+@&"
            if (rare and (left or right)) or (left and right and ch not in ".'’-♭♯/"):
                out.append("?")
                continue
        out.append(ch)
    return "".join(out)


def _pattern(term: str) -> str:
    """Pattern of a term: optional final dot, flexible spaces."""
    t = fold(term)
    t = t[:-1] if t.endswith(".") else t
    parts = [re.escape(p) for p in t.split(" ")]
    return r"\s*".join(parts) + r"\.?"


@lru_cache(maxsize=8)
def _matchers(cat_key: str):
    d = load()
    out = []
    for item in d.get(cat_key, []):
        term = item if isinstance(item, str) else item.get("term", "")
        if term:
            out.append((re.compile(r"(?<![a-z0-9])" + _pattern(term) + r"(?![a-z0-9])"), term, item))
    out.sort(key=lambda m: -len(m[1]))  # longest first ("poco rit." before "rit.")
    return out


def match_term(text: str, category: str, whole: bool = False):
    """Looks for a term of the category in the text. Returns the dictionary entry (str or dict)
    or None. Unreadable characters (ligatures) act as wildcards."""
    t = fold(repair(text))
    if not t:
        return None
    for rx, term, item in _matchers(category):
        if "?" in t:
            # wildcard: "?" is replaced by 1 to 3 arbitrary letters in the text
            alt = re.escape(t).replace(r"\?", ".{1,3}")
            if re.fullmatch(alt, fold(term).rstrip(".")) or re.fullmatch(alt, fold(term)):
                return item
            continue
        m = rx.fullmatch(t) if whole else rx.search(t)
        if m:
            return item
    return None


def dynamic_text(letters: str) -> str | None:
    """A sequence of dynamic letters ("mf", "sfz"…) if it is in the list."""
    raw = letters.strip().replace("ƒ", "f").replace("π", "p")
    if raw in ("sP", "sPP", "sp", "spp", "SP"):
        return "sPP" if raw.lower() == "spp" else "sP"  # subito piano (≠ sfp)
    t = raw.lower()
    return t if t in load().get("dynamics", []) else None


# ---------------------------------------------------------------- instruments
_TRANS_RX = re.compile(
    r"(?:\b(?:en|in)\s+|\()\s*(si\s*[b♭]|sib|si(?![a-z])|b\s*[b♭]|bb|b|es|e\s*[b♭]|eb|mi\s*[b♭]|mib|fa|f|do|ut|c|la|a|re|ré|d|"
    r"sol|g|mi|e|re\s*[b♭]|ré\s*[b♭]|d\s*[b♭])\s*\)?", re.I)
_TRANS_MAP = {
    "sib": "Bb", "si♭": "Bb", "si": "Bb", "bb": "Bb", "b♭": "Bb", "b": "Bb", "mib": "Eb", "mi♭": "Eb", "eb": "Eb",
    "e♭": "Eb", "es": "Eb", "fa": "F", "f": "F", "do": "C", "ut": "C", "c": "C", "la": "A", "a": "A",
    "re": "D", "ré": "D", "d": "D", "sol": "G", "g": "G", "mi": "E", "e": "E",
    "reb": "Db", "réb": "Db", "re♭": "Db", "ré♭": "Db", "db": "Db", "d♭": "Db",
}


def transposition_of(instrument_key: str, octave: int) -> tuple[int, int]:
    """(semitones, steps) between written and concert pitch."""
    c, d = TRANSPOSING_KEYS.get(instrument_key, (0, 0))
    return c + 12 * octave, d + 7 * octave


def key_shift(chromatic: int) -> int:
    """Key signature offset (in fifths) between the written part and concert pitch: written key
    signature = concert key signature + key_shift."""
    s = (-chromatic * 7) % 12
    return s - 12 if s > 6 else s


DIVISI_RX = re.compile(r"(?<![A-Za-zÀ-ÿ])(?:div(?:isi|isée?s?|\.)?\s*(?:en|à|a|in)\s*\d+|div(?:isi|isée?s?|\.)?|unis|unisson|non\s+div\.?|geteilt|get\.|"
                       r"(?:\d\s*(?:f\.?|fach|\.\d\.)\s*)?get[hb]\.?|"
                       r"soli|tutti|a\s*2|à\s*2)(?![A-Za-zÀ-ÿ])\.?", re.I)


def is_divisi(label: str) -> bool:
    """The label announces a divided section ("Vons Div.", "Velles divisi", "geteilt")."""
    t = repair(label or "")
    return bool(re.search(r"(?<![A-Za-zÀ-ÿ])(?:div(?:isi|isée?s?|\.)?|geteilt|get\.|get[hb]\.?)(?![A-Za-zÀ-ÿ])", t, re.I)) \
        and not re.search(r"non\s+div", t, re.I)


def is_playing_text(label: str) -> bool:
    """Only an indication under the name of a section: "geth.", "4 fach", "3 f.geth.", "unis.", "div."."""
    t = re.sub(r"\b\d\s*(?:fach|f\.)", " ", repair(label or ""), flags=re.I)
    return sum(ch.isalpha() for ch in DIVISI_RX.sub(" ", t)) == 0 and sum(ch.isalpha() for ch in label or "") > 2


_SHARED_RX = re.compile(r"(?:^|\s)(?:zu\s+(?:zwei|drei|vier|[2-4])|(?:in\s+)?\w{0,2}l?eichen\s+Th?eilen|(?:in|en)\s+\w+\s+parti\w*)"
                        r"(?:\s|\.|$)", re.I)


def shares_name_above(label: str) -> bool:
    """Text in front of a staff that is not a name but goes on with the one above: "Violoncelle / zu drei / gleichen
    Theilen" (cellos in three equal parts, one staff each), "geth."."""
    if not label:
        return False
    if _SHARED_RX.search(" ".join(label.split())):
        return match_instrument(label)[0] is None
    return is_divisi(label) and sum(ch.isalpha() for ch in _parse_label(label)[0]) < 2


def parse_label(label: str):
    base, ton, nums = _parse_label(label)
    return base, ton, list(nums)


_ROMAN_KEY_RX = re.compile(r"^([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ1]*[A-Za-zÀ-ÿ1](?:\.\s*|\s+))((?:(?:VIII|VII|VI|IV|V|III|II|I)\b[\s.,&]*)+)"
                           r"(?:(?<=[\s.,])([A-H](?:es|is|s|[♭#b])?)\.?)?$")


@lru_cache(maxsize=4096)
def _parse_label(label: str):
    """Parses a staff label ("Clarinette en Si♭ 1", "Cr. en Fa 1.2", "Sax. a. 1 2"). Returns
    (name without key or numbers, key or '', numbers)."""
    t = repair(label.replace("–", "-")).replace(" ", " ").strip()
    # French ordinals mangled by the OCR: ":3me et 4me Cors" (stray mark in front), "lère Clarinette" (l
    # for 1), "2m\" Clarinette" (superscript "me" underlined, read as a quote)
    t = re.sub(r"^[\s:;.,'\"]+(?=\d)", "", t)
    t = re.sub(r"^l(?=(?:ères?|ers?|res?)\b)", "1", t)
    t = re.sub(r"(?<=\d)\s*m[\"'”“]+(?=\s|$)", "me", t)
    # "2.Vio1." (l read as 1) after an ordinal in front: the 1 is the l of the name, not a number
    if re.match(r"^\d\s*\.", t):
        t = re.sub(r"(?<=[A-Za-z]{2})1(?=\.|\s|$)", "l", t)
    t = t.split(":")[0]  # "Percussion 2: Snare Drum/…"
    # ordinals read "1º", "3°" (OCR): "1er", "3e"; "1ºret 2º Cors" → "1eret 2e Cors"
    t = re.sub(r"(?<=\d)\s*[º°](?=\s*r?\s*et\b|\s|[A-Za-zÀ-ÿ]|$)", "e", t)
    # a single player announced: "1 Petite flûte", "1 Cor anglais"
    t = re.sub(r"^1\s+(?=[A-Za-zÀ-ÿ]{3,})", "", t)
    t = re.sub(r"[\[\]{}|]", " ", t)
    t = re.sub(r"\((?:optional|opt\.?|facultati[fv]e?|ad lib\.?)\)|\b(?:optional|facultatif)\b", " ", t, flags=re.I)
    # comments in parentheses ("(mit Sordinen versehen)", "(engl. Horn.)", "(Piccolo)"): removed, except a key
    # ("(Si♭)", "(in F)"); fragment of the line above stuck in front ("(im ff3. Flöte"); end of a comment
    # without a start
    t = re.sub(r"^\([^()]*?(?=\d\s*\.)", " ", t)

    def _paren(m):
        inner = m.group(1).strip()
        if re.match(r"^(?:en|in)?\s*(?:[A-H]|do|ré|re|mi|fa|sol|la|si|ut)(?:[♭#b]|es|is|-?dur)?\.?$", inner, flags=re.I):
            return " " + inner + " "
        return " "
    for _ in range(2):
        t = re.sub(r"\(([^()]*)\)", _paren, t)
    if t.count(")") > t.count("("):
        t = re.sub(r"\s[^()]*\)\s*$", " ", t)
    if t.count("(") > t.count(")"):
        t = re.sub(r"\([^()]*$", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    # Roman numerals stuck to the abbreviation, then the key alone: "Fl.I.II.", "Cor. I. II. E", "Cl.III.IV. A"
    mk = _ROMAN_KEY_RX.match(t)
    if mk:
        t = f"{mk.group(1).strip()} in {mk.group(3)} {mk.group(2)}" if mk.group(3) else f"{mk.group(1).strip()} {mk.group(2)}"
    # playing indications stuck to the name: "Vons Div.", "Velles divisi", "Altos unis"
    t = DIVISI_RX.sub(" ", t).strip()
    # solo section: "Solo Clarinet in B♭", "Cornet solo" (the name stays displayed as is)
    t2 = re.sub(r"(?i)^(?:solo|soloist|principal)\s+(?=[A-Za-zÀ-ÿ]{2})|\s+(?:solo|soloist)\.?$", "", t).strip()
    if sum(ch.isalpha() for ch in t2) >= 2:
        t = t2
    ton = ""
    # English ordinal numbers at the start: "1st & 2nd Flutes", "2nd & 3rd B♭ Clarinets"
    ords = [int(x) for x in re.findall(r"\b(\d)\s*(?:st|nd|rd|th)\b", t, flags=re.I)]
    t = re.sub(r"\b\d\s*(?:st|nd|rd|th)\b", " ", t, flags=re.I).strip()
    t = re.sub(r"^(?:&|and|et|,|\+)\s*", "", t).strip()
    # sections spelled out: "1r et 2e Grandes Flûtes", "1er et 2e Trombones"
    mp = re.match(r"^([1-4])\s*(?:r|er|re|ère|ers|e|me|ème)?\s*(?:et|&|,)\s*([1-4])\s*"
                  r"(?:e|d|nd|nde|ème|èmes|es|ds|me|mes)?\.?\s+"
                  r"(?=[A-Za-zÀ-ÿ])", t, flags=re.I)
    if mp:
        ords = ords or list(range(int(mp.group(1)), int(mp.group(2)) + 1))
        t = t[mp.end():].strip()
    # instrument of choice: "Petite flûte ou 3e Grande flûte" → the first
    mo_ = re.match(r"^(.{3,}?)\s+ou\s+\S", t, flags=re.I)
    if mo_ and re.search(r"[A-Za-zÀ-ÿ]{3}", mo_.group(1)):
        first = mo_.group(1).strip()
        if len(first.split()) == 1:
            # "Petite ou 3e grande Flûte": the lone adjective takes the following name
            tail = re.findall(r"[A-Za-zÀ-ÿ][\wÀ-ÿ.-]*", t[mo_.end() - 1:])
            if tail:
                first = f"{first} {tail[-1]}"
        t = first
    # French ordinal at the start: "1rs Vons", "2ds Violons", "1ers Violons", "2e Cor"
    mf = re.match(r"^([1-4])\s*(?:ers?|res?|ères?|rs|r|ds|des?|nds?|èmes?|mes?|es|e|°|º|o)\.?\s+(?=[A-Za-zÀ-ÿ])", t,
                  flags=re.I)
    if mf:
        ords = ords or [int(mf.group(1))]
        t = t[mf.end():].strip()
    # Roman numerals at the end: "Vni II", "Viol. I", "Horn in F III.IV", "Ob. I.II III", "Violin I 1 2" (1
    # above 2: divisi, not sections); label made only of numbers ("I.II", "V.VI": name written on the
    # neighbouring staff)
    _ROM = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8}
    mr = re.search(r"(?:(?<=[A-Za-zÀ-ÿ.♭#])\s+|^)((?:(?:VIII|VII|VI|IV|V|III|II|I)\b\s*[.,&-]?\s*)+?)"
                   r"(?:\s+1\s+2)?\.?\s*$", t)
    if mr:
        ords = ords or [_ROM[x] for x in re.findall(r"VIII|VII|VI|IV|V|III|II|I", mr.group(1))]
        t = t[:mr.start()].strip()
    # German-style sections: "1. 2. Flöte", "1. 2.3. Clarinette", "1.2. Oboe"
    mg = re.match(r"^((?:\d\s*\.\s*){2,})(?=[A-Za-zÀ-ÿ]{3,})", t)
    if mg:
        ords = ords or [int(x) for x in re.findall(r"\d", mg.group(1))]
        t = t[mg.end():].strip()
    # German ordinal at the start: "1. Violine", "2. Violine"
    mo = re.match(r"^(\d)\s*\.\s*(?=[A-Za-zÀ-ÿ]{3,})", t)
    if mo:
        ords = ords or [int(mo.group(1))]
        t = t[mo.end():].strip()
    # sections in front of an abbreviation: "1. Fl.", "1.2.Ob.", "1.2,Clar. in B"
    ma = re.match(r"^((?:\d\s*[.,]\s*)+)(?=[A-ZÀ-Ý][a-zà-ÿ]\.|[A-ZÀ-Ý][a-zà-ÿ]{2})", t)
    if ma:
        ords = ords or [int(x) for x in re.findall(r"\d", ma.group(1))]
        t = t[ma.end():].strip()
    # number of players at the start: "2 Flöten", "4 Hörner" → sections 1 to n
    count = 0
    mc = re.match(r"^([2-8])\s+(?=[A-Za-zÀ-ÿ]{3,}|[A-Za-zÀ-ÿ]{2}\.)", t)
    if mc:
        count = int(mc.group(1))
        t = t[mc.end():].strip()
    # English key in front of the name: "B♭ Clarinet", "E♭ Alto Saxophone", "F Horns"; the flat is sometimes
    # encoded "∫" and pushed to the end of the text by the PDF extraction
    flat = "∫" in t or "♭" in t
    t = t.replace("∫", " ").strip()
    mk = re.match(r"^([A-G])\s*([♭b])?(?=\s+[A-Za-zÀ-ÿ]{3,})", t)
    if mk is None:
        # key in front of an abbreviation: "B♭ Cl. 1", "Bb Tpt. 2", "E♭ A. Sx."
        mk = re.match(r"^([A-G])\s*([♭b])?(?=\s+(?:[A-Z][a-zà-ÿ]{0,3}\.|[A-Z]\.\s*[A-Z][a-z]{0,3}\.?))", t)
        if mk is None:
            mk = re.match(r"^([A-G])\s*([♭b])(?=\s+[A-Z][a-zà-ÿ]{1,3}\b)", t)
    if mk:
        letter = mk.group(1).upper()
        is_flat = bool(mk.group(2)) or (flat and letter in "BE")
        ton = {"B": "Bb", "E": "Eb" if is_flat else "E", "F": "F", "C": "C",
               "A": "A", "D": "D", "G": "G"}[letter]
        t = t[mk.end():].strip()
    m = _TRANS_RX.search(t) if not ton else None
    if m:
        key = re.sub(r"\s+", "", m.group(1).lower())
        ton = _TRANS_MAP.get(key, "")
        if ton:
            t = (t[:m.start()] + " " + t[m.end():]).strip()
    if not ton and not m:
        # key in solfège without "en": "Clar. Si♭", "Cors Fa 1.2"
        ms = re.search(r"\s(si\s*[b♭]|mi\s*[b♭]|sib|mib|si|mi|fa|ut|do|ré|sol|la)\.?(?=[\s\d.,]*(?:(?:et|&)\s*\d\s*)?$)", t, flags=re.I)
        if ms:
            ton = _TRANS_MAP.get(re.sub(r"\s+", "", ms.group(1).lower()), "")
            if ton:
                t = (t[:ms.start()] + " " + t[ms.end():]).strip()
    nums = []
    # "Hautbois 1 et 2", "Trompete 2 und 3"
    t = re.sub(r"(\d)\s*(?:et|and|und|y|e)\s*(\d)\s*$", r"\1.\2", t, flags=re.I)
    mm = re.search(r"((?:\s*\d{1,2}\s*[.,/&+-]?)+)\s*$", t)
    if mm:
        nums = [int(x) for x in re.findall(r"\d{1,2}", mm.group(1))]
        # "12", "23", "34": stacked section numbers (1 above 2) read without a separator → 1.2, 2.3, 3.4
        if len(nums) == 1 and 12 <= nums[0] <= 89 and nums[0] % 10 == nums[0] // 10 + 1:
            nums = [nums[0] // 10, nums[0] % 10]
        t = t[:mm.start()].strip()
    t = re.sub(r"[()]", " ", t)
    t = re.sub(r"\s+", " ", t).strip(" .-&")
    if ords and not nums:
        nums = ords
    if nums == [8, 4]:
        nums = [3, 4]   # "3.4." misread
    if count and not nums:
        nums = list(range(1, count + 1))
    return t, ton, nums


# usual full-score order: woodwinds, brass, percussion, keyboards, harp, voices, strings
_FAMILY_ORDER = {"woodwinds": 0, "brass": 1, "percussion": 2, "keyboards": 3, "voices": 5, "strings": 6}
_STRINGS_LOW = {"Violin", "Viola", "Cello"}
_CLARINETS = {"Clarinet", "Piccolo Clarinet", "Alto Clarinet", "Bass Clarinet"}


def _entries() -> list:
    try:
        return list(load().get("instruments", []))
    except Exception:  # noqa: BLE001
        return []


_WOODS_ORDER = ["Piccolo", "Flute", "Alto Flute", "Oboe", "English Horn", "Piccolo Clarinet", "Clarinet",
                "Alto Clarinet", "Bass Clarinet", "Contrabass Clarinet", "Bassoon", "Contrabassoon",
                "Soprano Saxophone", "Alto Saxophone", "Tenor Saxophone", "Baritone Saxophone", "Bass Saxophone"]


def score_rank(name: str) -> float:
    """Rank of an instrument in the usual full-score order (smaller: higher)."""
    if name in _WOODS_ORDER:
        return _WOODS_ORDER.index(name)
    ins = _entries()
    for k, e in enumerate(ins):
        if e.get("name") == name:
            fam = e.get("family", "")
            f = 4 if name in ("Harp", "Guitar", "Bass Guitar", "Mandolin", "Mandola") \
                else _FAMILY_ORDER.get(fam, 4)
            return f * 1000 + k
    return 4500.0


def family_of(name: str) -> str:
    for e in _entries():
        if e.get("name") == name:
            return e.get("family", "")
    return ""


COMMON_INSTRUMENTS = ("Flute", "Oboe", "Clarinet", "Bassoon", "Alto Saxophone", "Horn", "Trumpet", "Trombone",
                      "Tuba", "Violin", "Viola", "Cello", "Double Bass", "Timpani")


def guess_between(prev: str, nxt: str, used=()) -> str:
    """Most likely instrument between "prev" and "nxt" (dictionary names, one of the two may be
    missing): of the neighbours' family, placed between them in full-score order, not already
    present. Otherwise: the neighbouring instrument (next section). "" if nothing is certain."""
    fams = {family_of(x) for x in (prev, nxt) if x}
    if not fams:
        return ""
    lo = score_rank(prev) if prev else -1.0
    hi = score_rank(nxt) if nxt else 1e9
    used = set(used)
    # same family: an instrument of this family; neighbouring families (last woodwind, first brass): the first
    # usual instrument placed between them
    # (a basso continuo is never guessed: it does not exist beside a double bass of its own)
    cands = [e["name"] for e in _entries() if e["name"] != "Basso Continuo" and (e.get("family") in fams) and lo < score_rank(e["name"]) < hi
             and e["name"] not in used]
    if len(fams) > 1:
        fp, fn = _FAMILY_ORDER.get(family_of(prev), -9), _FAMILY_ORDER.get(family_of(nxt), -9)
        if fn - fp != 1:
            return ""   # distant families: nothing certain
        cands = [c for c in cands if c in COMMON_INSTRUMENTS and family_of(c) == family_of(nxt)]
    # rare instruments (variants) last: alto clarinet, saxhorn…
    cands.sort(key=lambda n: (n not in COMMON_INSTRUMENTS, score_rank(n)))
    if cands:
        return cands[0]
    # nothing between them: neighbouring section of the same instrument, only within the same family
    return (prev or nxt or "") if len(fams) == 1 else ""


_VOICE_TOKENS = [
    ("Soprano", re.compile(r"^\s*(s|sop|sopr|sopranos?|soprani|sopran|soprane)\s*\.?\s*[I1V]*\.?\s*$", re.I)),
    ("Contralto", re.compile(r"^\s*(a|alt|alto|alti|altus|contralto)\s*\.?\s*[I1V]*\.?\s*$", re.I)),
    ("Ténor", re.compile(r"^\s*(t|ten|tenors?|tenore|tenori|ténors?|tenör|tenöre)\s*\.?\s*[I1V]*\.?\s*$", re.I)),
    ("Bass voice", re.compile(r"^\s*(b|bass|basso|bassi|basses?|bässe)\s*\.?\s*[I1V]*\.?\s*$", re.I)),
]


def voice_context(labels: list) -> list:
    """Choir: sequence of staves named Soprano, Alto, Tenore, Basso (or "S.", "A.", "T.", "B."),
    in this order: these are voices. Without this context "Alto" is the viola (strings) and
    "Basso" the basso continuo or the double bass — the lyrics were then not recognised for
    these voices."""
    out = list(labels)

    def kind(lb):
        for k, (nm, rx) in enumerate(_VOICE_TOKENS):
            if lb and rx.match(_ocr_fix(lb) if len(lb) > 2 else lb):
                return k
        return None
    ks = [kind(lb) for lb in labels]
    i = 0
    while i < len(ks):
        if ks[i] is None:
            i += 1
            continue
        j = i
        while j + 1 < len(ks) and ks[j + 1] is not None and ks[j + 1] >= ks[j]:
            j += 1
        run = ks[i:j + 1]
        # at least three different voices, one of them unambiguous (soprano or tenor)
        if len(set(run)) >= 3 and (0 in run or 2 in run):
            for k in range(i, j + 1):
                out[k] = _VOICE_TOKENS[ks[k]][0]
        i = j + 1
    return out


def divided_strings(labels: list, groups=None) -> list:
    """Strings divided over several staves whose name is printed once: at the middle of the group ("", "Celli", "", "",
    "Bässe", "") or on its first staff, followed by other words ("Violoncelle", "zu drei", "gleichen Theilen"). The
    staves without a name take the one of their group: that of the inner brace (groups: (first, last, sign)), otherwise
    the split that leaves each name nearest to the middle of its staves. Nothing changes when two splits are as good."""
    out = [lb or "" for lb in labels]
    n = len(out)
    names = []
    for lb in out:
        e = match_instrument(lb)[0] if lb and not shares_name_above(lb) else None
        names.append(e["name"] if e else "")
    tied = [bool(lb) and shares_name_above(lb) for lb in out]
    low = ("Viola", "Cello", "Double Bass")
    for a, b, *sign in groups or []:
        if sign[:1] != ["brace"] or not (0 <= a < b < n) or b - a > 5:
            continue
        inside = [k for k in range(a, b + 1) if names[k]]
        if len({names[k] for k in inside}) == 1 and names[inside[0]] in low:
            for k in range(a, b + 1):
                out[k], names[k], tied[k] = out[inside[0]], names[inside[0]], False
    for k in range(1, n):   # "Celli geth." over a staff without a name: its other half
        if names[k - 1] in low and is_divisi(out[k - 1]) and not out[k]:
            tied[k] = True
    for k in range(1, n):   # "zu drei", "geth.": with the staff above
        if tied[k] and names[k - 1] in low:
            out[k], names[k] = out[k - 1], names[k - 1]
    strings = {"Violin", *low}
    ks = [k for k in range(n) if names[k] in strings]
    if not ks or any(names[k] and names[k] not in strings for k in range(ks[0], n)):
        return out
    top = ks[0]
    while top > 0 and not names[top - 1] and not out[top - 1]:
        top -= 1
    # blocks of consecutive staves of the same name, and the free staves between them
    blocks = []
    for k in ks:
        if blocks and names[blocks[-1][1]] == names[k] and blocks[-1][1] == k - 1:
            blocks[-1][1] = k
        elif blocks and names[blocks[-1][1]] == names[k]:
            return out   # (same name twice with a hole between: already spread over its staves)
        else:
            blocks.append([k, k])
    last_free = names[ks[-1]] != "Double Bass"   # (below the cellos: perhaps unnamed double basses)
    best, second, pick = None, None, None
    rank_ = {"Violin": 0, "Viola": 1, "Cello": 2, "Double Bass": 3}

    def run(i, start, cost, sizes, cuts):
        """start: first staff of block i."""
        nonlocal best, second, pick
        a, b = blocks[i]
        end = n if i == len(blocks) - 1 else blocks[i + 1][0]
        for e in range(b + 1, end + 1):
            if i == len(blocks) - 1 and not last_free and e != n:
                continue
            c = cost + abs((a - start) - (e - 1 - b))
            sz, cu = sizes + [e - start], cuts + [(start, e)]
            if i == len(blocks) - 1:
                val = (c, sum(x * x for x in sz))
                if best is None or val < best:
                    best, second, pick = val, best, cu
                elif second is None or val < second:
                    second = val
            else:
                run(i + 1, e, c, sz, cu)
                if rank_[names[blocks[i + 1][0]]] - rank_[names[a]] > 1:
                    # violins, a staff without a name, cellos: perhaps the violas
                    for s in range(e + 1, blocks[i + 1][0] + 1):
                        run(i + 1, s, c, sz, cu)
    if n - top > 14:
        return out
    for s0 in range(top, ks[0] + 1):
        run(0, s0, 0, [], [])
    if pick is None or second == best:
        return out
    for (a, b), (s, e) in zip(blocks, pick):
        if names[a] in low:
            for k in range(s, e):
                if not names[k]:
                    out[k] = out[a]
    return out


def neighbour_fix(labels: list, guess: bool = False):
    """Labels of a system corrected by their neighbours. Returns (labels, guessed ranks):
    - contrabassoon / double bass confused ("Cb.", "Kb.", OCR): after a cello, a viola or a
      violin, it is the double bass; between two woodwinds (or a woodwind and a brass), the
      contrabassoon;
    - guess=True: staff without a recognised name between two instruments of the same
      family: the most likely instrument of this family between them (guessed ranks)."""
    out = voice_context(list(labels))
    guessed = []
    labels = out
    ents = [match_instrument(lb)[0] if lb else None for lb in labels]
    ids = [e["name"] if e else "" for e in ents]   # identifiers

    def near(i, step):
        j = i + step
        while 0 <= j < len(ids):
            if ids[j]:
                return ids[j]
            j += step
        return ""
    for i, nm in enumerate(ids):
        if nm in ("Tuba", "Horn"):
            base = _base_of(labels[i])
            if nm == "Tuba" and base in ("bass", "basse", "basses") and near(i, -1) in _STRINGS_LOW:
                # "Bass", "Bässe" just under the cellos: the double basses, not the bass of a wind band
                out[i], ids[i] = display_name("Double Bass"), "Double Bass"
            elif nm == "Horn" and base == "horn" and not parse_label(_ocr_fix(labels[i]))[2] and i and i + 1 < len(ids) \
                    and ids[i - 1] in ("Oboe", "Flute", "Piccolo") and ids[i + 1] in _CLARINETS:
                # "Engl." above "Horn" not read: between the oboes and the clarinets
                out[i], ids[i] = display_name("English Horn"), "English Horn"
            continue
        if nm == "Basso Continuo" and near(i, -1) == "Cello" and _base_of(labels[i]) in ("basso", "bassi") \
                and not near(i, 1) and any(family_of(x) in ("woodwinds", "brass") for x in ids[:i]):
            # "Basso" at the foot of an orchestra whose cellos have their own staff: the double basses
            out[i], ids[i] = display_name("Double Bass"), "Double Bass"
            continue
        if nm not in ("Contrabassoon", "Double Bass"):
            continue
        prev, nxt = near(i, -1), near(i, 1)
        nums = parse_label(labels[i])[2]
        tail = (" " + ".".join(str(n) for n in nums)) if nums else ""
        if nm == "Contrabassoon" and prev in _STRINGS_LOW:
            out[i], ids[i] = display_name("Double Bass") + tail, "Double Bass"
        elif nm == "Double Bass" and family_of(prev) == "woodwinds" and family_of(nxt) in ("woodwinds", "brass"):
            out[i], ids[i] = display_name("Contrabassoon") + tail, "Contrabassoon"
    if guess:
        used = {n for n in ids if n}
        for i, nm in enumerate(ids):
            if nm:
                continue
            prev, nxt = near(i, -1), near(i, 1)
            if not prev or not nxt:
                continue
            g = guess_between(prev, nxt, used - {prev, nxt})
            # next numbered instrument ("Percussion 2"): the previous section
            jn = i + 1
            while jn < len(ids) and not ids[jn]:
                jn += 1
            nn = parse_label(out[jn])[2] if jn < len(ids) else []
            if nn and min(nn) > 1 and (not g or g != prev or family_of(prev) != family_of(nxt)):
                out[i], ids[i] = f"{display_name(nxt)} {min(nn) - 1}", nxt
                guessed.append(i)
                continue
            if g:
                # next section of the same instrument: next number (Violin 1 → Violin 2)
                j = i - 1
                while j >= 0 and not ids[j]:
                    j -= 1
                if g not in COMMON_INSTRUMENTS and j >= 0 and parse_label(out[j])[2]:
                    g = ids[j]   # rare instrument between the two: rather the next section
                pn = parse_label(out[j])[2] if j >= 0 and ids[j] == g else []
                out[i] = f"{display_name(g)} {max(pn) + 1}" if pn else display_name(g)
                ids[i] = g
                guessed.append(i)
    return out, guessed


_BARE_RX = re.compile(r"^[\dIVX][\dIVX .,&]*$")
_COUNT_RX = re.compile(r"^\s*([2-8])\s+(?=[A-Za-zÀ-ÿ])")
_TAIL_ROMAN_RX = re.compile(r"(?:\s+(?:VIII|VII|VI|IV|V|III|II|I|\d)\b\.?)+\s*$")


def _violins_around(labels: list) -> list:
    """Violins whose names are only partly read, set from their place in the system (labels, "" when unnamed):
    - "II." just above the violas: the second violins, and the staff above, unnamed or "I.", the first ones; the
      same for two staves without a name between another instrument and the violas followed by the cellos;
    - one unnamed staff between another instrument and a single "Viol. II": the first violins;
    - divided violins: the name printed in the middle of its group of staves ("", I, I, "", "", II, II, "") goes to
      the whole group; "(get.)" or "div." alone goes with the violins just above."""
    out = [lb or "" for lb in labels]
    for k in range(1, len(out)):
        if out[k] and is_divisi(out[k]) and not parse_label(re.sub(r"\([^)]*\)", " ", out[k]))[0]:
            ins, _t, num = match_instrument(out[k - 1]) if out[k - 1] else (None, "", [])
            if ins is not None and ins["name"] == "Violin" and num:
                out[k] = f"{parse_label(_ocr_fix(out[k - 1]))[0]} {num[0]} (div.)"
    n = len(out)
    ents = [match_instrument(lb) if lb else (None, "", []) for lb in out]
    names = [e[0]["name"] if e[0] else "" for e in ents]
    for k in range(n - 2):
        # "2. Viol. geth." over an unnamed staff: its second half
        if names[k] == "Violin" and is_divisi(out[k]) and ents[k][2] and not out[k + 1] and names[k + 2] \
                and (k == 0 or names[k - 1] != "Violin" or ents[k - 1][2] != ents[k][2]):
            out[k + 1], ents[k + 1], names[k + 1] = out[k], ents[k], "Violin"
    clean = [re.sub(r"\([^)]*\)", " ", _ocr_fix(lb)).strip(" .") if lb else "" for lb in out]
    one = [c in ("I", "1", "l") for c in clean]
    two = [c in ("II", "2", "11") for c in clean]
    for k in range(1, n - 1):
        # "A." between the violins and the cellos: the violas
        if clean[k] in ("A", "Alt") and names[k] in ("", "Alto Voice") and names[k + 1] in ("Cello", "Double Bass") \
                and (names[k - 1] == "Violin" or two[k - 1]):
            out[k], names[k] = "Viola", "Viola"

    def first(k, base):
        """Staff k just above the second violins: the first ones if nothing says otherwise."""
        if k >= 0 and (not out[k] or one[k]) and "Violin" not in names[:k + 1]:
            out[k] = f"{base} I"
    for k in range(1, n):
        if names[k] == "Viola" and two[k - 1]:
            above = names[k - 2] if k >= 2 else ""
            if above and above != "Violin" and 1 in ents[k - 2][2]:
                continue   # "Cor. I" / "II": the second horn, just above the violas
            out[k - 1] = "Viol. II"
            first(k - 2, "Viol.")
        elif names[k] == "Viola" and k >= 2 and k + 1 < n and names[k + 1] in ("Viola", "Cello") and not out[k - 2] \
                and (k == 2 or out[k - 3]) and (not out[k - 1] or names[k - 1] == "Violin" and not ents[k - 1][2]) \
                and "Violin" not in names[:k - 1]:
            # violas and cellos named, two staves just above them without a name (or one "Viol."): the violins
            out[k - 2], out[k - 1] = "Viol. I", "Viol. II"
    k = 0
    while k < n:
        if names[k] != "Violin":
            k += 1
            continue
        a = b = k
        while a > 0 and not out[a - 1]:
            a -= 1
        while b + 1 < n and (names[b + 1] == "Violin" or not out[b + 1]):
            b += 1
        nums = [(ents[j][2] or [0])[0] if names[j] == "Violin" else None for j in range(a, b + 1)]
        base = parse_label(_ocr_fix(out[k]))[0] or "Violin"
        if nums == [None, 2]:
            first(a, base)
        elif 1 in nums and 2 in nums:
            # t staves without a name on each side of the n staves named "I", then as many staves for the second violins
            i0, i1 = nums.index(1), len(nums) - 1 - nums[::-1].index(1)
            n1, rest = i1 - i0 + 1, len(nums) - 1 - i1
            t = (rest - n1) // 3
            if t >= 1 and 3 * t + n1 == rest and i0 >= t and set(nums[i0:i1 + 1]) == {1} \
                    and set(nums[i1 + 1:i1 + 1 + t]) == {None} and set(nums[i1 + 1 + t:]) <= {None, 2}:
                for j in range(i0 - t, len(nums)):
                    if nums[j] is None:
                        out[a + j] = f"{base} {'I' if j <= i1 + t else 'II'}"
        k = b + 1
    return out


def violin_pairs(labels: list) -> list:
    """Two violin staves one under the other (only two): the first is violin 1, the second violin 2,
    whatever the numbers read (lost, or the same number read twice by the OCR). Returns the
    corrected labels ("" when unchanged)."""
    out = [""] * len(labels)
    def is_vn(lb):
        e = match_instrument(lb)[0] if lb else None
        return e is not None and e.get("name") == "Violin"
    vn = [is_vn(lb) for lb in labels]
    k = 0
    while k < len(labels):
        if not vn[k]:
            k += 1
            continue
        j = k
        while j + 1 < len(labels) and vn[j + 1]:
            j += 1
        if j == k + 1 and not any(is_divisi(labels[i_]) for i_ in (k, j)):   # ("1. Viol. geth.": one section)
            na, nb = match_instrument(labels[k])[2], match_instrument(labels[j])[2]
            if not (na and nb and na[0] == 1 and nb[0] == 2):
                for i_, roman in ((k, "I"), (j, "II")):
                    base = parse_label(_ocr_fix(labels[i_]))[0] or "Violin"
                    out[i_] = f"{base} {roman}"
        k = j + 1
    return out


def unread_name_runs(labels: list) -> dict:
    """Staves numbered from 1 ("1.2.", "4.") whose name, printed between them, was not read: {rank of the staff: (first
    rank of the group, names of the instruments above and below, which are not the one)}. The numbers start again at 1
    after the staff above, and the staff below does not go on with them."""
    out = {}
    nums = []
    for lb in labels:
        c = re.sub(r"\([^)]*\)", " ", _ocr_fix(lb) if lb else "").strip()
        nums.append(_parse_label(c)[2] if re.match(r"^\d[\d .,]*$", c) and len(c) <= 8 else [])

    def named(j):
        ins, _t, num = match_instrument(labels[j]) if 0 <= j < len(labels) and labels[j] else (None, "", [])
        return (ins["name"], num) if ins is not None else None
    k = 0
    while k < len(labels):
        e = k
        while e < len(labels) and nums[e] and (e == k or min(nums[e]) > max(nums[e - 1])):
            e += 1
        if e - k >= 2 and min(nums[k]) == 1:
            up, dn = named(k - 1), named(e)
            if up and dn and up[0] != dn[0] and (not dn[1] or min(dn[1]) <= max(nums[e - 1])):
                out.update({j: (k, (up[0], dn[0])) for j in range(k, e)})
        k = max(e, k + 1)
    return out


def complete_bare_numbers(labels: list) -> list:
    """Labels made only of numbers ("I.II", "V.VI", or read "11"): the instrument name is
    written on a neighbouring staff.
    - name with a number of players ("6 Horns in F" centred over three staves, numbers
      "I II / III IV / V VI" in front of each): the same name on each staff, without the
      numbers, so that the sections are distributed (Cor 1.2, 3.4, 5.6);
    - otherwise ("I.II" / "Horn in F III.IV" / "V.VI"): the neighbour's name is added
      ("Horn en Fa I.II").
    Returns a new list."""
    labels = _violins_around(labels)
    out = list(labels)
    # "4 Trumpets in C II" / "4 Trumpets in C III" (centred name, read twice with a piece of the numbers):
    # same name
    for i, lb in enumerate(labels):
        if lb and _COUNT_RX.match(lb) and match_instrument(lb)[0] is not None:
            out[i] = _TAIL_ROMAN_RX.sub("", lb).strip() or lb
    # "(two players) II": comment in parentheses ignored
    _cl = [re.sub(r"\([^)]*\)", " ", _ocr_fix(lb) if lb else "").strip() for lb in labels]
    bare = [bool(c) and bool(_BARE_RX.match(c)) and len(c) <= 8 for c in _cl]
    keyed = [""] * len(labels)
    for i, lb in enumerate(labels):
        if lb and not bare[i]:
            nm_, key_, own_ = _parse_label(_ocr_fix(lb))
            if key_ and own_ and not nm_:   # "in F 2.4." under "Horn 1.3."
                bare[i], keyed[i] = True, key_
    lost = unread_name_runs(labels)
    for i, lb in enumerate(labels):
        if not bare[i] or i in lost:
            continue
        if keyed[i]:
            lb = " ".join(f"{x}." for x in _parse_label(_ocr_fix(lb))[2])
        found = None
        for d in (1, -1, 2, -2):
            j = i + d
            if not (0 <= j < len(labels)) or not labels[j] or bare[j]:
                continue
            between = range(min(i, j) + 1, max(i, j))
            if any(not bare[k] for k in between):
                continue
            mc_ = _COUNT_RX.match(labels[j])
            if mc_ and match_instrument(labels[j])[0] is not None:
                _, _, own = _parse_label(lb)
                if own and max(own) <= 8 and max(own) > int(mc_.group(1)):
                    continue   # "V": 5th section, not one of the "4 Trumpets"
                found = out[j]
                break
        if found:
            out[i] = found
            continue
        name, _, nums = _parse_label(lb)
        if name or not nums or max(nums) > 8:
            continue
        # first the staff whose numbers continue (III.IV before V.VI), then the closest one with numbers ("Horn 1.3."
        # over "in F 2.4."), then the closest
        found = None
        for contiguous, numbered in ((True, True), (False, True), (False, False)):
            for d in (1, -1, 2, -2):
                j = i + d
                if not (0 <= j < len(labels)) or not labels[j]:
                    continue
                n2, ton2, nums2 = _parse_label(labels[j])
                if not n2 or set(nums2) & set(nums) or match_instrument(labels[j])[0] is None:
                    continue
                if abs(d) == 2 and not bare[(i + j) // 2]:
                    continue   # an unnamed staff in between (name missed by the OCR): not this neighbour
                nums2 = nums2 or _parse_label(_ocr_fix(labels[j]))[2]
                if keyed[i] and (ton2 and ton2 != keyed[i] or numbered and not nums2):
                    continue   # "in B 2." over "Horn in F 3.4.": not a horn
                if not contiguous and numbered and not (keyed[i] and nums2):
                    continue
                if nums2 and (
                        (j > i and max(nums2) < min(nums)) or (j < i and min(nums2) > max(nums))):
                    continue   # "II" over "Vno. I": numbers go down the page, not the same instrument
                if contiguous and not (nums2 and (max(nums2) + 1 == min(nums) or max(nums) + 1 == min(nums2))):
                    continue
                found = (n2, ton2)
                break
            if found:
                break
        if found:
            n2, ton2 = found
            out[i] = f"{n2} en {display_key(ton2)} {lb}" if ton2 else f"{n2} {lb}"
    return out


def _subseq(a: str, b: str) -> bool:
    """Is a an abbreviation of b (letters in order, same initial)?"""
    if not a or not b or a[0] != b[0]:
        return False
    i = 0
    for ch in b:
        if i < len(a) and ch == a[i]:
            i += 1
    return i == len(a)


@lru_cache(maxsize=20000)
def _tokens(s: str) -> tuple:
    # plurals ("Flutes", "Clarinets", "Percussions") brought back to the singular
    return tuple(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
                 for w in re.split(r"[\s.\-'/]+", fold(s)) if w)


@lru_cache(maxsize=100000)
def name_score(label: str, name: str) -> float:
    """Similarity between a label (often abbreviated) and a name: 0 = none."""
    a, b = _tokens(label), _tokens(name)
    if not a or not b:
        return 0.0
    if a == b:
        return 3.0
    if len(a) == len(b):
        if all(y.startswith(x) for x, y in zip(a, b)):
            return 2.0 + 0.5 * sum(len(x) for x in a) / sum(len(y) for y in b)
        if all(_subseq(x, y) for x, y in zip(a, b)):
            return 1.0 + 0.5 * sum(len(x) for x in a) / sum(len(y) for y in b)
    ja, jb = "".join(a), "".join(b)
    if len(a) > 1 and _subseq(ja, jb):
        return 0.8 + 0.5 * len(ja) / len(jb)
    return 0.0


_MI_CACHE: dict = {}
_LEARN_VER = [0]


def match_instrument(label: str, instruments=None):
    """Dictionary instrument matching a label. Returns (entry, key read on the label, numbers)
    or (None, key, nums). Memoised (the approximate search goes through the whole
    dictionary)."""
    key = (label, None if instruments is None else tuple(i.get("name") for i in instruments),
           id(load()), _LEARN_VER[0])
    hit = _MI_CACHE.get(key)
    if hit is None:
        if len(_MI_CACHE) > 20000:
            _MI_CACHE.clear()
        hit = _MI_CACHE[key] = _match_instrument(label, instruments)
    return hit


def with_first_letter(label: str) -> str:
    """Name whose first letter is cut by the edge of the scan ("ROMPETTE Sib 2"): the name with its letter, if a
    single instrument of the dictionary fits; "" otherwise."""
    m = re.match(r"[^\W\d_]{4,}", label or "")
    if not m or _match_instrument(label)[0] is not None:
        return ""
    cut = m.group(0).lower()
    letters, shown = set(), set()   # (shown: names of the application, "Clarinette" before "Klarinette")
    for ins in load().get("instruments", []):
        display = display_name(ins.get("name", ""))
        for nm in [*label_names(ins), display]:
            w = re.match(r"[^\W\d_]+", nm or "")
            if w and w.group(0)[1:].lower() == cut:
                (shown if nm == display else letters).add(w.group(0)[0].lower())
    letters = shown or letters
    if len(letters) != 1:
        return ""
    letter = letters.pop()
    whole = (letter.upper() if label[0].isupper() else letter) + label
    return whole if _match_instrument(whole)[0] is not None else ""


_PAREN_KEY_RX = re.compile(r"(?<=\w)[\s.]*\(\s*(?:[A-H]|do|ut|ré|re|mi|fa|sol|la|si)\s*[♭#b]?\s*\)[\s(.]*(?=[\d\s.,]*$)", re.I)


def without_paren_key(label: str) -> str:
    """Without the key alone in parentheses after the name, closed or not: "Hr. (C)" is a horn, not the harpsichord."""
    return _PAREN_KEY_RX.sub("", label) or label


def _match_instrument(label: str, instruments=None):
    if label and "(" in label:
        # exact dictionary name ("Basse (voix)": removing the parenthesis gave the tuba)
        for ins in (instruments if instruments is not None else load().get("instruments", [])):
            if display_name(ins.get("name", "")) == label.strip():
                return ins, None, []
    label = _ocr_fix(label or "")
    base, ton, nums = parse_label(label)
    if not ton:
        base = parse_label(without_paren_key(label))[0]
    instruments = instruments if instruments is not None else load().get("instruments", [])
    if sum(ch.isalpha() for ch in base or "") < 2:
        # a single letter ("o", "e", "n"): notehead or spot read by the OCR in the margin, not an instrument
        # name ("o" gave the oboe, "n" the castanets)
        return None, ton, nums
    lk = learned().get(label_key(label)) if learned() else None
    if lk and _is_voice_name(lk) and not os.environ.get("PS_LEARNROLES"):
        lk = None   # (character name learned by an earlier version: ignored, see learn_label)
    if lk:
        hit = next((ins for ins in instruments if ins["name"] == lk), None)
        if hit is not None:
            return hit, ton, nums

    def best_for(b):
        best, best_s = None, 0.0
        for ins in instruments:
            for nm in label_names(ins):
                nb, nton, _ = _parse_label(nm)
                s = name_score(b, nb)
                if s and nb.lower() == b.lower():
                    s += 0.01   # same spelling, accents included ("Flauti", not "Flautí")
                if s and "(" in nm and "(" not in label:
                    s -= 0.7   # "Bass (Stimme)": the "C Bass" of a wind band is the bass, not the voice
                if s and nton and nton != (ton or ins.get("key", "")):
                    s -= 0.6  # alias of another key ("E♭ clarinet" for a B♭ clarinet)
                elif s and nton and not ton:
                    s -= 0.1  # "Clarinet" alone: the clarinet, not "E♭ clarinet"
                if s > best_s:
                    best, best_s = ins, s
        return best
    best = best_for(base)
    if best is not None:
        best = _whole_first_word(base, instruments) or best
    if best is None:
        # two instruments on one staff ("Alto Saxophone / Alto Clarinet") or extra words: the longest start
        # that matches an instrument
        toks = base.split()
        for k in range(len(toks) - 1, 0, -1):
            part = " ".join(toks[:k])
            # (a name written in full in front wins over letters found here and there in a longer name)
            best = best_for(part)
            if best is not None:
                best = _whole_first_word(part, instruments) or best
                break
        if best is not None and not nums:
            nums = [int(x) for x in re.findall(r"\b(\d{1,2})\b", repair(label))][:4]
    if best is None:
        best = _one_letter_off(base, instruments)
    if best is not None and best["name"] == "Tuba" and nums and base.strip(". ").lower() == "tb":
        # "Tb. 1-2", "Tb3": numbered trombones (the tuba is then "Tba")
        tbn = [e for e in instruments if e["name"] == "Trombone"]
        if tbn:
            best = tbn[0]
    if best is None and "/" in label:
        # "Flute/Piccolo", "Fl./Picc.": the first instrument named
        e2, t2, n2 = match_instrument(label.split("/")[0])
        if e2 is not None:
            return e2, t2 or ton, n2 or nums
    if best is not None and best["name"] == "Timpani" and len(nums) > 1 and nums == list(range(1, len(nums) + 1)):
        nums = []   # "3 Timbales": number of drums, a single timpanist
    return best, ton, nums


def _whole_first_word(base: str, instruments):
    """Instrument whose full name is the first word of the label, when the words after it belong to no name: "Cors Xy"
    is the horn, although c, o, r, x, y may be found in this order in a longer name. None otherwise."""
    toks = _tokens(base)
    if len(toks) < 2 or len(toks[0]) < 3:
        return None
    first = None
    for ins in instruments:
        for nm in label_names(ins):
            nb = _parse_label(nm)[0]
            if name_score(base, nb) >= 1.0 and len(_tokens(nb)) == len(toks):
                return None   # (a name of as many words fits: "Cor angl.")
            if first is None and _tokens(nb) == toks[:1]:
                first = ins
    return first


def _base_of(label: str) -> str:
    return fold(parse_label(without_paren_key(_ocr_fix(label or "")))[0]).strip(". ")


def exact_name(label: str, ins: dict) -> bool:
    """The label is a written name or a known abbreviation of the instrument, not only close to one."""
    base = _base_of(label)
    return bool(base) and any(fold(parse_label(a)[0]).strip(". ") == base for a in label_names(ins))


def sure_name(label: str, ins: dict) -> bool:
    """Name of a scan safe enough to bring in an instrument absent from the full score. A short one ("Gua.", "Ber.")
    has to be a known abbreviation or its first letters (characters of an opera: Rosalba, Clorinde); a longer one
    must not be a few letters found here and there in the name ("bes e.", vertical text of the margin, for
    "Baritone saxophone")."""
    base = _base_of(label)
    known = [fold(parse_label(a)[0]).strip(". ") for a in label_names(ins)]
    if any(k.startswith(base) for k in known):
        return True
    if len(base) <= 4:
        return False
    toks = base.split()
    for k in range(len(toks), 0, -1):   # (extra words left out, as match_instrument does)
        part = " ".join(toks[:k])
        best = max((name_score(part, a) for a in known), default=0.0)
        if best:
            return best >= 1.0
    return True   # (one letter misread, learned name…)


SHORT_NAME = re.compile(r"^[A-Z][a-z1]\.$")


def short_name_of(label: str) -> str:
    """Instrument designated by a two-letter abbreviation known as such ("Fl.", "Pk.", "Cb."), "" otherwise."""
    lb = (label or "").strip()
    ins = match_instrument(lb)[0] if SHORT_NAME.match(lb) else None
    return ins["name"] if ins is not None and exact_name(lb, ins) else ""


def recurring_short_names(systems) -> set:
    """Instruments whose two-letter abbreviation comes back on several systems. systems: labels of each one. Noteheads
    read as letters in the margin do not give the same known abbreviation again and again."""
    seen = {}
    for labels in systems:
        for nm in {short_name_of(lb) for lb in labels if lb}:
            seen[nm] = seen.get(nm, 0) + 1
    return {nm for nm, k in seen.items() if nm and k >= 2}


def _one_letter_off(base: str, instruments):
    """Full name with one letter misread by the OCR ("Grosse calsse", "Flâte"): each word equal to
    the word of a dictionary name, except one letter in words of at least 5 letters (initial kept).
    Only when a single instrument matches."""
    a = _tokens(base)
    if not a or sum(len(w) for w in a) < 5:
        return None

    def close(x, y):
        if x == y:
            return 0
        if len(x) != len(y) or len(x) < 5 or x[0] != y[0]:
            return None
        diff = sum(1 for p, q in zip(x, y) if p != q)
        return diff if diff == 1 else None
    found = []
    for ins in instruments:
        for nm in label_names(ins):
            b = _tokens(parse_label(nm)[0])
            if len(b) != len(a):
                continue
            ds = [close(x, y) for x, y in zip(a, b)]
            if all(d is not None for d in ds) and sum(ds) == 1:
                if all(f is not ins for f in found):
                    found.append(ins)
                break
    return found[0] if len(found) == 1 else None


_OCR_SUBS = [(r"\bGd[oa]s\b", "Gdes"), (r"(?i)^[BR][o0][nDdg][sg]\.?$", "Bons"), (r"^romp\b", "Tromp"),
             (r"^[0O][1lI]\.$", "Cl."), (r"\bT[l1]mb", "Timb"), (r"^H[1lt]?[bUuh6]\.?$", "Htb."), (r"\bTin[hb]\b", "Timb"), (r"^\+\s*(?=[A-Za-zÀ-ÿ]{4})", "4 "), (r"\b([CFG])[I1](?=[.\s,]|$)", r"\1l"), (r"\b([A-Z][a-z]?)\.?C[I1]\.", r"\1. Cl."),
             (r"\bTbll\b", "Tbn"), (r"\bF[LI1l][lI1]?P", "Fl./P"), (r"\.f(?=Picc)", "./"),
             (r"\s+\d{5,}\b", ""), (r"\bM[iIl1]{1,2}t\.?", "Mallet"), (r"\bMllt\.?", "Mallet"), (r"\bP[ec]rc\b", "Perc"),
             (r"\bPcrc\b", "Perc"), (r"\bPere\b", "Perc"),
             # OCR of English scans: "Trn", "Tro." (Trp.); "vils.", "Vos." (Vns.); "Hra.", "Hro." (Hrn.);
             # "Dbo." (Dbn.); "Oh." (Ob.); "Ba." (Bn.); "Vns. 14" (measure number stuck)
             (r"^VI\.?$", "Vl."), (r"^V1\.$", "Vl."),   # "Vl." read "VI.", "V1." (not a number)
             (r"^Tr[no]\.?(?=\s|$)", "Trp."), (r"^[Vv][i1l]ls\.?$", "Vns."), (r"^Vos\.?$", "Vns."),
             (r"^Hr[ao]\.?$", "Hrn."), (r"^Db[o]\.?$", "Dbn."), (r"^Oh\.?$", "Ob."), (r"^Ba\.$", "Bn."),
             (r"^(Vns\.)\s+\d{2,}$", r"\1"),
             # OCR of English scans: "1imp." (Timp.), "V'ns." (Vns.), "Tuh." (Tub.)
             (r"^1imp\b", "Timp"), (r"\bV['’`]ns\b", "Vns"), (r"\bTuh\b", "Tub"),
             # "Double Bassoor", "Bassoo" (end of the word misread): bassoon, not double bass
             (r"(?i)\bbassoo[rnm]?s?\b", "Bassoon"),
             # scans of French full scores: "v" read "y", "o" read "a", ordinal whose digit is lost ("rs Vons"
             # for "1rs Vons")
             (r"\b[yY](ons?|ions?|iolons?|elles?|celles?|lles)\b", r"V\1"), (r"\bCars\b", "Cors"),
             (r"\ben\s+EA\b", "en FA"), (r"\ben\s+E\s*A\b", "en FA"), (r"^\(des\b", "Gdes"), (r"^edl?s\b", "2ds"), (r"^e[l1I]s\b", "2ds"), (r"^[Il](rs|res?|ers?)\b", r"1\1"), (r"^[4AÏ](rs|res?|ers?)(?=\s|$)", r"1\1"), (r"^(\d)(rs|ds|nds|ers|es)(?=[A-Za-zÀ-ÿ])", r"\1\2 "),
             (r"^(?:rs|ers|ds|des|nds)\s+(?=[A-Za-zÀ-ÿ]{3})", ""),
             # keys of French scans: "Mrb", "M1b", "Mlb" (Mi♭), "S1b", "Slb" (Si♭)
             # German and Italian scans: "V1ol.", "V₁ol" (Viol.), "ViolL" (Viol.I.), "Kiar." (Klar.), "k1.F1." (kl.Fl.),
             # "Vicl." (Viol.), "Tri I.II." (Tr.ni I.II.), "Fug." (Fag.), "Vc1. K.B." (Vcl. K.B.), "Vtie" (V-le), "Ai pa" (Arpa)
             (r"^V[₁1!](?=ol)", "Vi"), (r"^Vi(?:o[i)]|cl)\.?(?=\s|$)", "Viol."), (r"^Viol[LI1](?:\.|(?=\s|$))", "Viol. I"),
             (r"^((?:\d\s*)?)K[i1I]ar(?=[.\s]|in)", r"\1Klar"), (r"^k[1Ii]\.\s*(?=[A-Z])", "kl. "),
             (r"^F[ui]g\.?$", "Fag."), (r"^[oO0C][l1]t?ti\b\.?", "Cl.ti"), (r"^Tri\.?\s+(?=I\.\s?II)", "Trni "), (r"^V[ce][1l]\.(?=\s+K)", "Vcl."), (r"^Vt[il][ec]\.?$", "V-le"),
             (r"^A[i1]\s?pa\b", "Arpa"),
             # German scans: "1.0bf", "1. 0b." (Ob.), "Ctar." (Clar.), "2.Violl", "1. Viot." (Viol.), "1Viol." (1. Viol.),
             # "Cell1", "Colli" (Celli), "Ba88" (Bass), "TA 1.2." (Trp. 1.2.), "Tuha", "3.in B" read "Sin B"
             (r"(?<![A-Za-z])0b[.f]?(?=\s|$)", "Ob."), (r"\bCtar\b", "Clar"), (r"^[LlI1][,.]?\s?[tl1i]{0,2}[ce]lar\b", "1. Clar"),
             (r"(?<=[\s.\d])[1tfl]n(?=\s[A-H]\b)", "in"), (r"\b[O0]h[o0]e\b", "Oboe"), (r"\bVio(?:ll|t|tl|lt)\b[!,]?", "Viol."),
             (r"^(\d)(?=V[iI]ol)", r"\1. "), (r"\bC[eo]ll[1il]\b", "Celli"), (r"\bBa88\b", "Bass"), (r"^[\"'“”(]\s?elli\b", "Celli"),
             (r"^TA\.?(?=\s+(?:in\s?[A-H]\s+)?\d)", "Trp."), (r"\bTuha\b", "Tuba"), (r"\bTriangell\b", "Triangel"), (r"(?:^|(?<=\s))[S5]\s?in(?=\s[A-H]$)", "3. in"),
             (r"(?<=[a-z]{4})-\s+(?=[a-z]{3})", ""), (r"^[Hhn]ar[lt]e$", "Harfe"),
             (r"^(\d(?:\s*[.,]\s*\d)*\s*\.?)\s+(in\s+[A-H][.]?)$", r"\2 \1"),
             (r"\bM[rl1I][b6]\b", "Mib"), (r"\bS[l1I][b6]\b", "Sib"), (r"\bR[eé]b\b", "Réb"),
             # small drum: "K1.Tr.", "K1Tr", "KI. Tr." (Kl. Tr.), "Klcine", "C.-Ci.", "C.:Cl." (C.-Cl.)
             (r"^K[1Iil|][.,]?\s*Tr(?=[.,\s]|$)", "Kl. Tr"), (r"^Klcine\b", "Kleine"),
             (r"(?<=Tr)([.,]?)\s+C[.,]?[-:.\s]*C[il1I]\.", r"\1 C.-Cl."), (r"^C\.-Ci\.", "C.-Cl.")]


_ROMAN_CH = {"Ⅰ": "I", "Ⅱ": "II", "Ⅲ": "III", "Ⅳ": "IV", "Ⅴ": "V", "Ⅵ": "VI"}
# the vertical "SOLO" / "ORCH." / "QUINTETTE…" written beside a group of staves, read with the name
_SIDE_WORDS = r"(?:[O0][T1Il][O0]S|S[O0]L[O0]|[O0][1Il][O0]S|ORC[CH.]*B?|RC|OUTTE?|HETRE|QUINTETTE|QUARTETTO)"
_STRING_SUBS = [
    (r"^V[1lI]a\.?$", "Vla."), (r"^V[1lI]e\.?$", "Vle."), (r"^Vie\.?$", "Vle."),
    (r"^(?:V[1lI]|Vi|Vlo)no\.?", "Vlno."), (r"^Vloo\.", "Vlno."),
    (r"^(?:V[1lI]|Vi)n[1lIi]\.", "Vlni."), (r"^Vlai\.", "Vlni."),
    (r"^Vct\.?$", "Vcl."), (r"^[Vv]o\.$", "Vc."), (r"^Vc\.\.+$", "Vc."),
    (r"^Cb[1lIt]\.$", "Cbi."), (r"^Contrabass[oi]$", "Contrabbasso"), (r"^Ot\.(?=\s|$)", "Ob."),
]


_WINDS_LOW = {"Bassoon", "Contrabassoon", "Horn", "Trumpet", "Cornet", "Trombone", "Bass Trombone", "Tuba"}
# instrument: (instruments it may have just above, just below); None: no staff there, or no constraint below
_SHORT_PLACES = {
    "Cello": ({"Viola"}, None),
    "Double Bass": ({"Cello"}, None),
    "Flute": ({None, "Piccolo", "Flute"}, {"Oboe", "English Horn", "Clarinet"}),
    "Timpani": (_WINDS_LOW, {"Violin", "Triangle", "Cymbals", "Percussion", "Bass Drum", "Snare Drum", "Harp"}),
}


def short_name_in_place(label: str, above: str | None, below: str | None) -> bool:
    """Two-letter name of a scan that its place makes certain: "Cb." just under the cellos, "Fl." at the top above the
    oboes, "Pk." between the brass and the violins. (Any other name this short may be noteheads read as letters in
    the margin.) above, below: names of the neighbouring staves, "" if not read, None at the edge of the system."""
    if not SHORT_NAME.match((label or "").strip()):
        return False
    ins = match_instrument(label)[0]
    place = _SHORT_PLACES.get(ins["name"]) if ins is not None else None
    if place is None:
        return False

    def is_in(lb, names):
        if lb is None:
            return None in names
        up = match_instrument(lb)[0] if lb else None
        return up is not None and up["name"] in names
    return is_in(above, place[0]) and (place[1] is None or is_in(below, place[1]))


def _ocr_strings(s: str) -> str:
    """OCR of abbreviated string (and wind) names of old full scores: "V1no.Ⅱ" (Vlno. II), "OTOS V1a."
    (SOLO Vla.), "Cb1." (Cbi.), "∇cl." (Vcl.), "Fag. 11" (Fag. II); "Contrabasso" is the double bass."""
    for a, b in _ROMAN_CH.items():
        s = s.replace(a, b)
    s = s.replace("∇", "V")
    # side words of a group (solo / orchestra), glued or not, before or after the name
    s = re.sub(r"^" + _SIDE_WORDS + r"\.?\s*(?=[A-Z∇V])", "", s)
    s = re.sub(r"(?<=\.)\s*" + _SIDE_WORDS + r"\.?$", "", s)
    # numbers stuck to the name: "Fl.I.II.", "CorniI.II."
    s = re.sub(r"(?<=[a-zà-ÿ1lI]\.)(?=I{1,3}\.\s?I{1,3}\b)|(?<=[a-zà-ÿ]{2})(?=I{1,3}\.\s?I{1,3}\b)", " ", s)
    # one number only: "Viol.II.", "Wh.I in E."
    s = re.sub(r"(?<=[a-zà-ÿ]\.)(?=(?:I{2,3}\.?(?:\s|$)|I\.?\s))", " ", s)
    # Italian "V-le" (viola) read "V-1e", "V-Ic", "V-lu", "V1e": without this it was not known, or taken for a voice,
    # and the "Vc." below took its place ("V-lc" stays a cello)
    s = re.sub(r"^V\s?-\s?(?:[1I][ceu]|l[eu])\.?$|^V1e$", "V-le", s)
    m = re.match(r"^([A-Za-z][A-Za-z1]{0,5}\.+)\s*(I{1,3}|IV|U|11|1|Il|lI|ll)?$", s)
    if m:
        head, num = m.group(1), m.group(2) or ""
        for a, b in _STRING_SUBS:
            head = re.sub(a, b, head)
        num = {"U": "II", "11": "II", "Il": "II", "lI": "II", "ll": "II"}.get(num, num)
        s = (head + (" " + num if num else "")).strip()
    else:
        s = re.sub(r"^Contrabass[oi]\b", "Contrabbasso", s)
        s = re.sub(r"(?<=\.)\s+11$", " II", s)
    return s


@lru_cache(maxsize=20000)
def _ocr_fix(label: str) -> str:
    """Common errors of a text layer produced by OCR ("searchable" scans): key stuck to the name
    ("FHorn", "BTrumpet"), "l" or "I" for "1" at the end of a label ("Tpt.l"), mangled
    abbreviations of "Mallet" ("Milt. Perc")."""
    s = label.strip()
    s = _ocr_strings(s)
    s = re.sub(r"^Eng\S{1,2}\s+(?=Horn\b)", "Engl. ", s)   # ("EngQ Horn")
    s = re.sub(r"^([BEFAD])(?=[A-Z][a-z]{2,})", r"\1 ", s)
    # flat lost by the OCR: "B Clarinet", "E Alto Sax." (no common instrument is in B or E natural)
    s = re.sub(r"^([BE])\s+(?=[A-Za-z])", r"\1♭ ", s)
    s = re.sub(r"(?<=[.\s])[lI|](?=[\s,.]*$)", "1", s)
    s = re.sub(r"(?<=[.\s])[lI|](?=\s*[,.]\s*\d)", "1", s)
    for a, b in _OCR_SUBS:
        s = re.sub(a, b, s)
    return s.rstrip(" ,;")
