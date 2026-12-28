"""Recognition statistics.

- Open score: pages, parts, measures, notes, measures with a wrong rhythm ("wrong
  measures"), per part and per page.
- History: each finished recognition is added to a user file (one line per file read: a
  re-reading replaces the previous one). Totals are given by score type (part / full
  score), engraving and scan quality.

File: %APPDATA%\\PartiScan\\statistics.json (Windows),
~/.config/partiscan/statistics.json (elsewhere).
"""
from __future__ import annotations

import json
import os
import time
from collections import defaultdict

MAX_RECORDS = 2000


def history_file() -> str:
    if os.name == "nt":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, "PartiScan", "statistics.json")
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "partiscan", "statistics.json")


def silent(measure) -> bool:
    """Measure without any note (whole rest, rests only)."""
    return all(e.is_rest for e in measure.events)


def counted(score, bad) -> list:
    """Measures of each part taken into account in the rates: those with notes, and the silent ones that have an
    error (bad: {(part, measure)}). The long rests of a full score made every rate look better."""
    return [sum(1 for mi, m in enumerate(p.measures) if (pi, mi) in bad or not silent(m))
            for pi, p in enumerate(score.parts)]


def score_stats(score, issues) -> dict:
    """Score figures (issues: result of timing.bad_timing). counted: see counted()."""
    bad = {(i.part_index, i.measure_index) for i in issues}
    n_counted = counted(score, bad)
    parts = []
    pages: dict = defaultdict(lambda: [0, 0])  # page → [counted measures, wrong ones]
    tot = dict(measures=0, counted=0, bad=0, notes=0, rests=0, chords=0, mrests=0)
    for pi, p in enumerate(score.parts):
        row = dict(name=p.full_name() if hasattr(p, "full_name") else p.name, measures=len(p.measures),
                   counted=n_counted[pi], bad=0, notes=0, rests=0, chords=0, mrests=0)
        for mi, m in enumerate(p.measures):
            b = (pi, mi) in bad
            row["bad"] += b
            if m.bbox is not None:
                pages[m.bbox.page][0] += b or not silent(m)
                pages[m.bbox.page][1] += b
            for e in m.events:
                if getattr(e, "measure_rest", False):
                    row["mrests"] += 1
                elif e.is_rest:
                    row["rests"] += 1
                else:
                    row["notes"] += len(e.notes)
                    row["chords"] += len(e.notes) >= 2
        for k in tot:
            tot[k] += row[k]
        parts.append(row)
    return dict(parts=parts, pages={k: tuple(v) for k, v in sorted(pages.items())}, **tot,
                n_parts=len(score.parts), n_pages=len(pages))


def rate(bad: int, measures: int) -> float:
    """Share of measures with nothing to report (in %)."""
    return 100.0 * (1 - bad / measures) if measures else 0.0


# ------------------------------------------------------------------- historique
def load_history() -> list:
    try:
        with open(history_file(), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _save(records: list) -> None:
    path = history_file()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(records[-MAX_RECORDS:], f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def source_of(score) -> str:
    srcs = sorted({p.source for p in score.pages if p.source})
    return " + ".join(os.path.basename(s) for s in srcs[:3]) or (score.title or "?")


def net_name() -> str:
    """Symbol network used: "builtin" or the name of the chosen file."""
    try:
        from .omr import symbol_net as SN
        p = SN.model_path()
        return "builtin" if os.path.abspath(p) == os.path.abspath(SN.BUILTIN_PATH) else os.path.basename(p)
    except Exception:  # noqa: BLE001
        return ""


def record(score, issues, seconds: float = 0.0, restore: str = "") -> dict | None:
    """Adds (or replaces) the line of this score in the history."""
    st = score_stats(score, issues)
    if not st["measures"]:
        return None
    rec = dict(date=time.strftime("%Y-%m-%d %H:%M"), source=source_of(score), title=score.title or "",
               kind=score.kind or "part", style=score.style or "modern", quality=score.quality or "good",
               pages=st["n_pages"], parts=st["n_parts"], measures=st["measures"], counted=st["counted"], bad=st["bad"],
               notes=st["notes"], seconds=round(float(seconds), 1), restore=restore, net=net_name())
    try:
        recs = [r for r in load_history() if r.get("source") != rec["source"]]
        recs.append(rec)
        _save(recs)
    except OSError:
        return None
    return rec


def counted_of(rec: dict) -> int:
    """Measures counted in the rate of a line of the history (older lines: all of them)."""
    return rec.get("counted", rec.get("measures", 0)) or 0


def clear_history() -> None:
    try:
        os.remove(history_file())
    except OSError:
        pass


def aggregate(records: list, keys=("kind", "style", "quality")) -> list:
    """Totals per group: [(key, dict(scores, pages, measures, bad, notes, seconds))], from the
    largest group to the smallest."""
    acc: dict = {}
    for r in records:
        k = tuple(r.get(x, "") for x in keys)
        a = acc.setdefault(k, dict(scores=0, pages=0, measures=0, counted=0, bad=0, notes=0, seconds=0.0))
        a["scores"] += 1
        for f in ("pages", "measures", "bad", "notes", "seconds"):
            a[f] += r.get(f, 0) or 0
        a["counted"] += counted_of(r)
    return sorted(acc.items(), key=lambda kv: -kv[1]["measures"])
