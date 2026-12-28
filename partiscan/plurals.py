"""Plurals of the interface texts: "3 mesure(s) corrigée(s)" → "3 mesures corrigées".

The code writes its counted texts once, with "(s)" ("{n} page(s)"), which keeps a single
translation per text in the catalogues. Just before display, each word ending with a
parenthesised suffix takes the form that matches the nearest number before it in the same
sentence: French singular for 0 and 1, English, German and Spanish singular for 1 only.
German adjectives (lowercase: "korrigierte(r)", "falsche(n)") carry the singular ending in the
parentheses; nouns ("Takt(e)", "Seite(n)") carry the plural ending, as in the other languages.
A word with no number before it in its sentence ("Supprimer la ou les page(s) ?") is left as is.
"""
from __future__ import annotations

import re

# a number standing alone ("11", "1,5", "2 400"), or a word followed by a parenthesised ending
_TOKEN = re.compile(r"(?<![\w+#&.,])(\d+(?:[.,]\d+)?)(?![\w%])|(\w+)\((s|x|es|e|en|n|r)\)")
# end of sentence: the number of the previous sentence no longer counts
_STOP = re.compile(r"[.!?;:\n](?:\s|$)|<br\s*/?>|\s[—–]\s")


def _singular(n: str, lang: str) -> bool:
    try:
        v = float(n.replace(",", "."))
    except ValueError:
        return False
    return v < 2 if lang == "fr" else v == 1


_UNACCENT = str.maketrans("áéíóú", "aeiou")


def _plural_stem(word: str, suffix: str, lang: str) -> str:
    """Spanish: the written accent of the last syllable goes away ("compás" → "compases",
    "alteración" → "alteraciones")."""
    if lang == "es" and suffix == "es" and any(c in word[-3:] for c in "áéíóú"):
        return word[:-3] + word[-3:].translate(_UNACCENT)
    return word


def plurals(text: str, lang: str = "fr") -> str:
    """The text with each "(s)" resolved by the number before it (unchanged without "(")."""
    if not isinstance(text, str) or "(" not in text:
        return text
    out, last, pos = [], None, 0
    stops = [m.start() for m in _STOP.finditer(text)]
    si = 0
    for m in _TOKEN.finditer(text):
        while si < len(stops) and stops[si] < m.start():
            last = None   # a new sentence starts before this token
            si += 1
        if m.group(1) is not None:
            last = m.group(1)
            continue
        if last is None:
            continue
        word, suffix = m.group(2), m.group(3)
        one = _singular(last, lang)
        if lang == "de" and word[:1].islower():
            form = word + suffix if one else word   # adjective: ending of the singular
        else:
            form = word if one else _plural_stem(word, suffix, lang) + suffix
            if lang == "en" and form.lower() == "staffs":
                form = form[:3] + "ves"
        out.append(text[pos:m.start()])
        out.append(form)
        pos = m.end()
    if not out:
        return text
    out.append(text[pos:])
    return "".join(out)
