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
    ("Sostenuto", "it", "relative", 0), ("Tempo di valse", "it", "relative", 0), ("Tempo I", "it", "relative", 0),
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
}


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
       variants={"C": 0, "D": 0, "Eb": 0, "A": 0, "F": 0}),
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
                "Db": "Ré♭"}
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
# version 13: classical orchestra (Breitkopf editions): cellos and double basses on one staff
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
        if not os.environ.get("PS_NOLEARNLABEL"):
            try:
                with open(learned_file(), encoding="utf-8") as f:
                    d = json.load(f)
                if isinstance(d.get("labels"), dict):
                    _learned = {str(k): str(v) for k, v in d["labels"].items()}
            except (OSError, ValueError):
                pass
    return _learned


_pending: dict = {}   # label known to the dictionary, assigned once to another instrument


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
    if known is not None and known.get("name") != instrument and not os.environ.get("PS_LEARNFAST"):
        if _pending.get(key) != instrument:
            _pending[key] = instrument
            return False
    _pending.pop(key, None)
    d[key] = instrument
    _LEARN_VER[0] += 1
    try:
        path = learned_file()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "labels": d}, f, ensure_ascii=False, indent=1)
    except OSError:
        pass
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
                       r"soli|tutti|a\s*2|à\s*2)(?![A-Za-zÀ-ÿ])\.?", re.I)


def is_divisi(label: str) -> bool:
    """The label announces a divided section ("Vons Div.", "Velles divisi", "geteilt")."""
    t = repair(label or "")
    return bool(re.search(r"(?<![A-Za-zÀ-ÿ])(?:div(?:isi|isée?s?|\.)?|geteilt|get\.)(?![A-Za-zÀ-ÿ])", t, re.I)) \
        and not re.search(r"non\s+div", t, re.I)


def parse_label(label: str):
    base, ton, nums = _parse_label(label)
    return base, ton, list(nums)


@lru_cache(maxsize=4096)
def _parse_label(label: str):
    """Parses a staff label ("Clarinette en Si♭ 1", "Cr. en Fa 1.2", "Sax. a. 1 2"). Returns
    (name without key or numbers, key or '', numbers)."""
    t = repair(label).replace(" ", " ").strip()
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
    # playing indications stuck to the name: "Vons Div.", "Velles divisi", "Altos unis"
    t = DIVISI_RX.sub(" ", t).strip()
    # solo section: "Solo Clarinet in B♭", "Cornet solo" (the name stays displayed as is)
    if not os.environ.get("PS_NOSOLOLABEL"):
        t2 = re.sub(r"(?i)^(?:solo|soloist|principal)\s+(?=[A-Za-zÀ-ÿ]{2})|\s+(?:solo|soloist)\.?$", "", t).strip()
        if sum(ch.isalpha() for ch in t2) >= 2:
            t = t2
    ton = ""
    # English ordinal numbers at the start: "1st & 2nd Flutes", "2nd & 3rd B♭ Clarinets"
    ords = [int(x) for x in re.findall(r"\b(\d)\s*(?:st|nd|rd|th)\b", t, flags=re.I)]
    t = re.sub(r"\b\d\s*(?:st|nd|rd|th)\b", " ", t, flags=re.I).strip()
    t = re.sub(r"^(?:&|and|et|,|\+)\s*", "", t).strip()
    # sections spelled out: "1r et 2e Grandes Flûtes", "1er et 2e Trombones"
    mp = re.match(r"^([1-4])\s*(?:r|er|re|ère|ers|e)?\s*(?:et|&|,)\s*([1-4])\s*(?:e|d|nd|nde|ème|es|ds)?\.?\s+"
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
    mf = re.match(r"^([1-4])\s*(?:ers?|res?|rs|ds|des?|nds?|es|e|°|º|o)\.?\s+(?=[A-Za-zÀ-ÿ])", t, flags=re.I)
    if mf:
        ords = ords or [int(mf.group(1))]
        t = t[mf.end():].strip()
    # Roman numerals at the end: "Vni II", "Viol. I", "Horn in F III.IV", "Ob. I.II III", "Violin I 1 2" (1
    # above 2: divisi, not sections); label made only of numbers ("I.II", "V.VI": name written on the
    # neighbouring staff)
    _ROM = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8}
    mr = re.search(r"(?:(?<=[A-Za-zÀ-ÿ.♭#])\s+|^)((?:(?:VIII|VII|VI|IV|V|III|II|I)\b\s*[.,&]?\s*)+?)"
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
    if mk is None and not os.environ.get("PS_NOKEYABBR"):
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
        ms = re.search(r"\s(si\s*[b♭]|mi\s*[b♭]|sib|mib|fa|ut|ré|sol)\.?(?=[\s\d.,]*$)", t, flags=re.I)
        if ms:
            ton = _TRANS_MAP.get(re.sub(r"\s+", "", ms.group(1).lower()), "")
            if ton:
                t = (t[:ms.start()] + " " + t[ms.end():]).strip()
    nums = []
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
    if count and not nums:
        nums = list(range(1, count + 1))
    return t, ton, nums


# usual full-score order: woodwinds, brass, percussion, keyboards, harp, voices, strings
_FAMILY_ORDER = {"woodwinds": 0, "brass": 1, "percussion": 2, "keyboards": 3, "voices": 5, "strings": 6}
_STRINGS_LOW = {"Violin", "Viola", "Cello"}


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
    cands = [e["name"] for e in _entries() if (e.get("family") in fams) and lo < score_rank(e["name"]) < hi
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
    ("Soprano", re.compile(r"^\s*(s|sop|sopr|soprano|soprani|sopran)\s*\.?\s*[I1V]*\.?\s*$", re.I)),
    ("Contralto", re.compile(r"^\s*(a|alt|alto|alti|altus|contralto)\s*\.?\s*[I1V]*\.?\s*$", re.I)),
    ("Ténor", re.compile(r"^\s*(t|ten|tenor|tenore|tenori|ténor)\s*\.?\s*[I1V]*\.?\s*$", re.I)),
    ("Bass voice", re.compile(r"^\s*(b|bass|basso|bassi|basse)\s*\.?\s*[I1V]*\.?\s*$", re.I)),
]


def voice_context(labels: list) -> list:
    """Choir: sequence of staves named Soprano, Alto, Tenore, Basso (or "S.", "A.", "T.", "B."),
    in this order: these are voices. Without this context "Alto" is the viola (strings) and
    "Basso" the basso continuo or the double bass — the lyrics were then not recognised for
    these voices. PS_NOVOICECTX: disabled."""
    out = list(labels)
    if os.environ.get("PS_NOVOICECTX"):
        return out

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


def neighbour_fix(labels: list, guess: bool = False):
    """Labels of a system corrected by their neighbours. Returns (labels, guessed ranks):
    - contrabassoon / double bass confused ("Cb.", "Kb.", OCR): after a cello, a viola or a
      violin, it is the double bass; between two woodwinds (or a woodwind and a brass), the
      contrabassoon;
    - guess=True: staff without a recognised name between two instruments of the same
      family: the most likely instrument of this family between them (guessed ranks)."""
    out = voice_context(list(labels))
    guessed = []
    if os.environ.get("PS_NONEIGHBOUR"):
        return out, guessed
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


def violin_pairs(labels: list) -> list:
    """Two violin staves one under the other (only two): the first is violin 1, the second violin 2,
    whatever the numbers read (lost, or the same number read twice by the OCR). Returns the
    corrected labels ("" when unchanged)."""
    out = [""] * len(labels)
    if os.environ.get("PS_NOVIOLINPAIR"):
        return out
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
        if j == k + 1:
            na, nb = match_instrument(labels[k])[2], match_instrument(labels[j])[2]
            if not (na and nb and na[0] == 1 and nb[0] == 2):
                for i_, roman in ((k, "I"), (j, "II")):
                    base = parse_label(_ocr_fix(labels[i_]))[0] or "Violin"
                    out[i_] = f"{base} {roman}"
        k = j + 1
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
    out = list(labels)
    # "4 Trumpets in C II" / "4 Trumpets in C III" (centred name, read twice with a piece of the numbers):
    # same name
    for i, lb in enumerate(labels):
        if lb and _COUNT_RX.match(lb) and match_instrument(lb)[0] is not None:
            out[i] = _TAIL_ROMAN_RX.sub("", lb).strip() or lb
    # "(two players) II": comment in parentheses ignored
    _cl = [re.sub(r"\([^)]*\)", " ", _ocr_fix(lb) if lb else "").strip() for lb in labels]
    bare = [bool(c) and bool(_BARE_RX.match(c)) and len(c) <= 8 for c in _cl]
    for i, lb in enumerate(labels):
        if not bare[i]:
            continue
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
        # first the staff whose numbers continue (III.IV before V.VI), then the closest
        found = None
        for contiguous in (True, False):
            for d in (1, -1, 2, -2):
                j = i + d
                if not (0 <= j < len(labels)) or not labels[j]:
                    continue
                n2, ton2, nums2 = _parse_label(labels[j])
                if not n2 or set(nums2) & set(nums) or match_instrument(labels[j])[0] is None:
                    continue
                if abs(d) == 2 and not bare[(i + j) // 2] and not os.environ.get("PS_NOBAREORDER"):
                    continue   # an unnamed staff in between (name missed by the OCR): not this neighbour
                nums2 = nums2 or _parse_label(_ocr_fix(labels[j]))[2]
                if nums2 and not os.environ.get("PS_NOBAREORDER") and (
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


def _match_instrument(label: str, instruments=None):
    if label and "(" in label:
        # exact dictionary name ("Basse (voix)": removing the parenthesis gave the tuba)
        for ins in (instruments if instruments is not None else load().get("instruments", [])):
            if display_name(ins.get("name", "")) == label.strip():
                return ins, None, []
    label = _ocr_fix(label or "")
    base, ton, nums = parse_label(label)
    instruments = instruments if instruments is not None else load().get("instruments", [])
    if sum(ch.isalpha() for ch in base or "") < 2 and not os.environ.get("PS_SHORTLABEL"):
        # a single letter ("o", "e", "n"): notehead or spot read by the OCR in the margin, not an instrument
        # name ("o" gave the oboe, "n" the castanets)
        return None, ton, nums
    lk = learned().get(label_key(label)) if learned() else None
    if lk:
        hit = next((ins for ins in instruments if ins["name"] == lk), None)
        if hit is not None:
            return hit, ton, nums

    def best_for(b):
        best, best_s = None, 0.0
        for ins in instruments:
            for nm in label_names(ins):
                nb, nton, _ = parse_label(nm)
                s = name_score(b, nb)
                if s and nb.lower() == b.lower():
                    s += 0.01   # same spelling, accents included ("Flauti", not "Flautí")
                if s and "(" in nm and "(" not in label and not os.environ.get("PS_NOPARENALIAS"):
                    s -= 0.7   # "Bass (Stimme)": the "C Bass" of a wind band is the bass, not the voice
                if s and nton and nton != (ton or ins.get("key", "")):
                    s -= 0.6  # alias of another key ("E♭ clarinet" for a B♭ clarinet)
                elif s and nton and not ton:
                    s -= 0.1  # "Clarinet" alone: the clarinet, not "E♭ clarinet"
                if s > best_s:
                    best, best_s = ins, s
        return best
    best = best_for(base)
    if best is None:
        # two instruments on one staff ("Alto Saxophone / Alto Clarinet") or extra words: the longest start
        # that matches an instrument
        toks = base.split()
        for k in range(len(toks) - 1, 0, -1):
            best = best_for(" ".join(toks[:k]))
            if best is not None:
                break
        if best is not None and not nums:
            nums = [int(x) for x in re.findall(r"\b(\d{1,2})\b", repair(label))][:4]
    if best is None and not os.environ.get("PS_NOOCRLETTER"):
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
             (r"\bM[rl1I][b6]\b", "Mib"), (r"\bS[l1I][b6]\b", "Sib"), (r"\bR[eé]b\b", "Réb")]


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


def _ocr_strings(s: str) -> str:
    """OCR of abbreviated string (and wind) names of old full scores: "V1no.Ⅱ" (Vlno. II), "OTOS V1a."
    (SOLO Vla.), "Cb1." (Cbi.), "∇cl." (Vcl.), "Fag. 11" (Fag. II); "Contrabasso" is the double bass."""
    for a, b in _ROMAN_CH.items():
        s = s.replace(a, b)
    s = s.replace("∇", "V")
    # side words of a group (solo / orchestra), glued or not, before or after the name
    s = re.sub(r"^" + _SIDE_WORDS + r"\.?\s*(?=[A-Z∇V])", "", s)
    s = re.sub(r"(?<=\.)\s*" + _SIDE_WORDS + r"\.?$", "", s)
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


def _ocr_fix(label: str) -> str:
    """Common errors of a text layer produced by OCR ("searchable" scans): key stuck to the name
    ("FHorn", "BTrumpet"), "l" or "I" for "1" at the end of a label ("Tpt.l"), mangled
    abbreviations of "Mallet" ("Milt. Perc")."""
    s = label.strip()
    if not os.environ.get("PS_NOOCRSTRINGS"):
        s = _ocr_strings(s)
    s = re.sub(r"^([BEFAD])(?=[A-Z][a-z]{2,})", r"\1 ", s)
    # flat lost by the OCR: "B Clarinet", "E Alto Sax." (no common instrument is in B or E natural)
    s = re.sub(r"^([BE])\s+(?=[A-Za-z])", r"\1♭ ", s)
    s = re.sub(r"(?<=[.\s])[lI|](?=[\s,.]*$)", "1", s)
    s = re.sub(r"(?<=[.\s])[lI|](?=\s*[,.]\s*\d)", "1", s)
    for a, b in _OCR_SUBS:
        s = re.sub(a, b, s)
    return s.rstrip(" ,;")
