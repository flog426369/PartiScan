"""The HTML user manual is shipped, its images exist and its internal links resolve."""
import os
import re
from html.parser import HTMLParser

import partiscan


def manual_path(name="index.html"):
    # same folder as partiscan.gui.main_window.manual_path (not imported: needs the full Qt)
    return os.path.join(os.path.dirname(partiscan.__file__), "manual", name)


class _P(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids, self.hrefs, self.srcs = set(), [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.add(a["id"])
        if tag == "a" and a.get("href", "").startswith("#") and len(a["href"]) > 1:
            self.hrefs.append(a["href"][1:])
        if tag == "img" and a.get("src"):
            self.srcs.append(a["src"])


import pytest


@pytest.mark.parametrize("name", ["index.html", "index.en.html", "index.de.html", "index.es.html"])
def test_manual_present_and_consistent(name):
    path = manual_path(name)
    assert os.path.isfile(path)
    html = open(path, encoding="utf-8").read()
    p = _P()
    p.feed(html)
    missing = [h for h in p.hrefs if h not in p.ids]
    assert not missing, missing
    base = os.path.dirname(path)
    for s in p.srcs:
        assert os.path.isfile(os.path.join(base, s)), s
    assert len(re.findall(r'<section class="chap"', html)) >= 10


def test_translations_have_same_chapters():
    ids = []
    for name in ("index.html", "index.en.html", "index.de.html", "index.es.html"):
        html = open(manual_path(name), encoding="utf-8").read()
        ids.append(re.findall(r'<section class="chap" id="([^"]+)"', html))
    assert all(x == ids[0] for x in ids)
