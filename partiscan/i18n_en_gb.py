"""British and American English (as MuseScore offers both).

The English translations are written once; these substitutions give the two variants:
British English uses bar, crotchet, quaver… and the "-ise / -our / -re" spellings; American
English uses measure, quarter note, eighth note… and "-ize / -or / -er" (license, canceled).
Only text is changed, never the inside of HTML tags.
"""
from __future__ import annotations

import re

# (expression, replacement): applied in this order, the capital letter is kept
_GB_TERMS = [
    # sentences where the article changes
    (r"\ba whole or half note\b", "a semibreve or minim"),
    (r"\ban eighth note\b", "a quaver"),
    (r"\ban eighth\b", "a quaver"),
    (r"\ba pickup\b", "an anacrusis"),
    # note and rest values
    (r"\bwhole-measure rests?\b", "full-bar rest"),
    (r"\bdouble whole notes?\b", "breve"),
    (r"\bwhole notes\b", "semibreves"), (r"\bwhole note\b", "semibreve"),
    (r"\bhalf notes\b", "minims"), (r"\bhalf[- ]note\b", "minim"),
    (r"\bquarter notes\b", "crotchets"), (r"\bquarter note\b", "crotchet"),
    (r"\beighth notes\b", "quavers"), (r"\beighth note\b", "quaver"),
    (r"\bsixteenth notes\b", "semiquavers"), (r"\bsixteenth note\b", "semiquaver"),
    (r"\bthirty-second notes\b", "demisemiquavers"), (r"\bthirty-second note\b", "demisemiquaver"),
    (r"\bsixty-fourth notes\b", "hemidemisemiquavers"), (r"\bsixty-fourth note\b", "hemidemisemiquaver"),
    (r"\bthirty-seconds\b", "demisemiquavers"), (r"\bthirty-second\b", "demisemiquaver"),
    (r"\bsixty-fourths\b", "hemidemisemiquavers"), (r"\bsixty-fourth\b", "hemidemisemiquaver"),
    (r"\bsixteenths\b", "semiquavers"), (r"\bsixteenth\b", "semiquaver"),
    (r"\beighths\b", "quavers"), (r"\beighth\b", "quaver"),
    (r"\bwhole rests?\b", "semibreve rest"), (r"\bhalf rests?\b", "minim rest"),
    (r"\bquarter rests?\b", "crotchet rest"),
    (r"\bhalf steps?\b", "semitone"), (r"\bwhole steps?\b", "tone"),
    (r"\bEnglish horns?\b", "cor anglais"),
    # measures
    (r"\bmulti-?measure\b", "multi-bar"),
    (r"\bmeasures\b", "bars"), (r"\bmeasure\b(?!d)", "bar"),
    (r"\bpickups\b", "anacruses"), (r"\bpickup\b", "anacrusis"),
    # spellings
    (r"\bcolor", "colour"), (r"\bcenter(s|ed|ing)?\b", r"centre\1"), (r"\bgray\b", "grey"),
    (r"\bbehavior", "behaviour"), (r"\bfavorite", "favourite"), (r"\bcatalog\b", "catalogue"),
    (r"\banalyz", "analys"),
    ((r"\b(recogn|organ|optim|normal|custom|initial|summar|synchron|minim|maxim|categor|priorit|final"
     r"|standard|visual|memor|quant|author|util|special|real|emphas|stabil|serial|neutral|capital"
     r"|local|harmon|binar|random|personal|character|symbol)iz(e|es|ed|ing|ation|ations|er|ers)\b"), r"\1is\2"),
    (r"\bcanceled\b", "cancelled"), (r"\bcanceling\b", "cancelling"),
    (r"\bprogram\b(?=\s+(?:change|note|notes)\b)", "programme"),
]

_US_TERMS = [
    (r"\blicence(s?)\b", r"license\1"), (r"\bcancelled\b", "canceled"), (r"\bcancelling\b", "canceling"),
    (r"\btowards\b", "toward"), (r"\bcolour", "color"), (r"\bbehaviour", "behavior"),
]


def _compile(terms):
    return [(re.compile(rx, re.I), rep) for rx, rep in terms]


_GB = _compile(_GB_TERMS)
_US = _compile(_US_TERMS)


def _keep_case(rep):
    def f(m):
        out = m.expand(rep)
        src = m.group(0)
        if src.isupper() and len(src) > 1:
            return out.upper()
        if src[:1].isupper():
            return out[:1].upper() + out[1:]
        return out
    return f


def _apply(text: str, rules) -> str:
    if not text:
        return text
    parts = re.split(r"(<[^>]*>|&\w+;|#[0-9a-fA-F]{3,8}\b)", text)   # tags, entities and colours untouched
    for i in range(0, len(parts), 2):
        p = parts[i]
        for rx, rep in rules:
            p = rx.sub(_keep_case(rep), p)
        parts[i] = p
    return "".join(parts)


def british(text: str) -> str:
    return _apply(text, _GB)


def american(text: str) -> str:
    return _apply(text, _US)
