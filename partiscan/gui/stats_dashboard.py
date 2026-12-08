"""Score dashboard (Statistics tab), laid out like a Grafana dashboard: dark panels, large
figures, SVG charts.

- key figures: correct measures, measures to check, pages read, recognition time, engine
  used;
- errors by type (bars) and by family (ring);
- errors along the measures (bars stacked by type) and a parts × measures map;
- recognition time per page, per stage (OCR, symbols, staves…), and past readings;
- correct measures per part.
The HTML loads nothing from outside (shown by QtWebEngine, otherwise by QTextBrowser)."""
from __future__ import annotations

import html
from collections import Counter, defaultdict

BG, PANEL, BORDER, TEXT, MUTED = "#111217", "#181b1f", "#2c3235", "#ccccdc", "#8e8e9a"
GREEN, YELLOW, ORANGE, RED, BLUE, PURPLE = "#73bf69", "#fade2a", "#ff9830", "#f2495c", "#5794f2", "#b877d9"

KIND_LABELS = {"rhythm": "Rythme faux", "repeated_accidental": "Altération répétée",
               "accidentals": "Altérations entre parties", "monophonic": "Instrument monodique",
               "key_signature": "Armure de début de ligne", "range": "Hors tessiture",
               "length": "Longueur des parties", "time_signature": "Chiffrage oublié"}
KIND_COLORS = {"rhythm": RED, "repeated_accidental": BLUE, "accidentals": "#8ab8ff", "monophonic": PURPLE,
               "key_signature": ORANGE, "range": YELLOW, "length": "#ff7383", "time_signature": "#56d4c4"}
PHASE_COLORS = [BLUE, GREEN, ORANGE, PURPLE, YELLOW, "#56d4c4", RED, "#8ab8ff"]


def _kind(i) -> str:
    return getattr(i, "kind", "") or "rhythm"


def _esc(t) -> str:
    return html.escape(str(t))


def _fmt_s(sec: float) -> str:
    sec = float(sec or 0)
    if sec < 60:
        return f"{sec:.0f} s" if sec >= 10 else f"{sec:.1f} s"
    m, s = divmod(int(round(sec)), 60)
    return f"{m} min {s:02d}" if m < 60 else f"{m // 60} h {m % 60:02d}"


def _rate_color(pct: float) -> str:
    return GREEN if pct >= 95 else (YELLOW if pct >= 85 else (ORANGE if pct >= 70 else RED))


# ------------------------------------------------------------------ data
def collect(score, issues, engine_label: str = "") -> dict:
    """Dashboard figures (independent of the interface: testable)."""
    parts = list(score.parts or [])
    multi = len(parts) > 1
    issues = list(issues or [])
    cells = {(i.part_index, i.measure_index) for i in issues}
    total = sum(len(p.measures) for p in parts) if multi else (len(parts[0].measures) if parts else 0)
    by_kind = Counter()
    seen = set()
    for i in issues:
        k = (i.part_index, i.measure_index, _kind(i))
        if k not in seen:
            seen.add(k)
            by_kind[_kind(i)] += 1
    n_meas = max((len(p.measures) for p in parts), default=0)
    per_measure = [Counter() for _ in range(n_meas)]
    for (pi, mi, k) in seen:
        if mi < n_meas:
            per_measure[mi][k] += 1
    numbers = []
    for mi in range(n_meas):
        num = next((p.measures[mi].number for p in parts if mi < len(p.measures)), mi + 1)
        numbers.append(num)
    heat = defaultdict(set)
    for (pi, mi, k) in seen:
        heat[pi].add(mi)
    part_rows = []
    for pi, p in enumerate(parts):
        n = len(p.measures)
        bad = len({mi for (pj, mi) in cells if pj == pi})
        part_rows.append((p.full_name() if hasattr(p, "full_name") else p.name, n, bad))
    pages = [pg for pg in score.pages if getattr(pg, "read", False)]
    page_times = [(pg.index + 1, float(getattr(pg, "read_seconds", 0) or 0), dict(getattr(pg, "read_phases", {}) or {}),
                   getattr(pg, "read_engine", "") or "") for pg in pages]
    log = list(getattr(score, "read_log", []) or [])
    return dict(total=total, bad=len(cells), by_kind=by_kind, per_measure=per_measure, numbers=numbers,
                heat=heat, part_rows=part_rows, n_pages=len(score.pages), n_read=len(pages), page_times=page_times,
                log=log, engine=engine_label, title=score.title or "", multi=multi)


# ------------------------------------------------------------------ graphiques
def _t(s: str) -> str:
    from ..i18n import tr
    return tr(s)


def _panel(title: str, body: str, span: int = 1, sub: str = "") -> str:
    title, sub = _t(title), _t(sub)
    return (f"<section class='p' style='grid-column: span {span}'><h3>{_esc(title)}"
            + (f"<span class='sub'>{_esc(sub)}</span>" if sub else "") + f"</h3>{body}</section>")


def _stat(title: str, value: str, color: str, sub: str = "") -> str:
    return _panel(title, f"<div class='big' style='color:{color}'>{_esc(value)}</div>"
                  + (f"<div class='muted'>{_esc(_t(sub))}</div>" if sub else ""))


def _hbars(rows, unit="", w=520) -> str:
    """rows: [(label, value, colour)] → horizontal bars."""
    if not rows:
        return "<div class='muted'>Aucune donnée</div>"
    vmax = max(v for _, v, _ in rows) or 1
    h = 26 * len(rows) + 6
    lw = 190
    out = [f"<svg viewBox='0 0 {w} {h}' width='100%' role='img' aria-label='barres'>"]
    for k, (lab, v, col) in enumerate(rows):
        y = 4 + 26 * k
        bw = max(2, (w - lw - 60) * v / vmax)
        out.append(f"<text x='{lw - 8}' y='{y + 15}' text-anchor='end' class='t'>{_esc(lab)}</text>"
                   f"<rect x='{lw}' y='{y + 3}' width='{bw:.1f}' height='16' rx='2' fill='{col}'/>"
                   f"<text x='{lw + bw + 6:.1f}' y='{y + 15}' class='v'>{_esc(v)}{unit}</text>")
    out.append("</svg>")
    return "".join(out)


def _donut(rows) -> str:
    """rows: [(label, value, colour)] → ring + legend."""
    import math
    tot = sum(v for _, v, _ in rows)
    if not tot:
        return "<div class='muted'>Aucune erreur</div>"
    r, cx, cy, sw = 62, 80, 80, 22
    a0 = -math.pi / 2
    segs = []
    for lab, v, col in rows:
        a1 = a0 + 2 * math.pi * v / tot
        if v == tot:
            segs.append(f"<circle cx='{cx}' cy='{cy}' r='{r}' fill='none' stroke='{col}' stroke-width='{sw}'/>")
        else:
            x0, y0 = cx + r * math.cos(a0), cy + r * math.sin(a0)
            x1, y1 = cx + r * math.cos(a1), cy + r * math.sin(a1)
            large = 1 if a1 - a0 > math.pi else 0
            segs.append(f"<path d='M{x0:.1f} {y0:.1f} A{r} {r} 0 {large} 1 {x1:.1f} {y1:.1f}' fill='none' "
                        f"stroke='{col}' stroke-width='{sw}'/>")
        a0 = a1
    leg = "".join(f"<div class='leg'><i style='background:{col}'></i>{_esc(lab)} <b>{v}</b>"
                  f"<span class='muted'> · {100 * v / tot:.0f} %</span></div>" for lab, v, col in rows)
    return (f"<div class='donut'><svg viewBox='0 0 160 160' width='160' height='160' role='img' aria-label='anneau'>"
            f"{''.join(segs)}<text x='80' y='86' text-anchor='middle' class='dn'>{tot}</text></svg>"
            f"<div>{leg}</div></div>")


def _timeline(per_measure, numbers, w=1100, h=170) -> str:
    """Errors along the measures: bars stacked by type."""
    n = len(per_measure)
    if not n or not any(per_measure):
        return "<div class='muted'>Aucune erreur</div>"
    vmax = max((sum(c.values()) for c in per_measure), default=1) or 1
    pl, pb = 34, 22
    bw = (w - pl - 6) / n
    out = [f"<svg viewBox='0 0 {w} {h}' width='100%' preserveAspectRatio='none' role='img' aria-label='erreurs par mesure'>"]
    for k in range(0, 5):   # quadrillage
        y = 6 + (h - pb - 6) * k / 4
        out.append(f"<line x1='{pl}' x2='{w}' y1='{y:.1f}' y2='{y:.1f}' stroke='{BORDER}' stroke-width='1'/>"
                   f"<text x='{pl - 4}' y='{y + 4:.1f}' text-anchor='end' class='ax'>{round(vmax * (4 - k) / 4)}</text>")
    for mi, c in enumerate(per_measure):
        y = h - pb
        for kind, v in sorted(c.items(), key=lambda kv: kv[0]):
            hh = (h - pb - 6) * v / vmax
            y -= hh
            out.append(f"<rect x='{pl + mi * bw:.2f}' y='{y:.1f}' width='{max(0.8, bw - 0.6):.2f}' height='{hh:.1f}' "
                       f"fill='{KIND_COLORS.get(kind, PURPLE)}'><title>Mesure {numbers[mi]} · "
                       f"{_esc(KIND_LABELS.get(kind, kind))} : {v}</title></rect>")
    step = max(1, int(n / 12))
    for mi in range(0, n, step):
        out.append(f"<text x='{pl + (mi + 0.5) * bw:.1f}' y='{h - 6}' text-anchor='middle' class='ax'>{numbers[mi]}</text>")
    out.append("</svg>")
    return "".join(out)


def _heatmap(heat, part_rows, numbers, w=1100) -> str:
    """Parts × measures map: one coloured cell per measure to check."""
    n = len(numbers)
    if not n or not part_rows:
        return ""
    rh, lw = 16, 150
    h = rh * len(part_rows) + 22
    cw = (w - lw - 6) / n
    out = [f"<svg viewBox='0 0 {w} {h}' width='100%' role='img' aria-label='carte des erreurs'>"]
    for pi, (name, nm, bad) in enumerate(part_rows):
        y = pi * rh
        out.append(f"<text x='{lw - 8}' y='{y + 12}' text-anchor='end' class='t'>{_esc(name[:24])}</text>"
                   f"<rect x='{lw}' y='{y + 1}' width='{w - lw - 6}' height='{rh - 2}' fill='#22252b'/>")
        for mi in sorted(heat.get(pi, ())):
            out.append(f"<rect x='{lw + mi * cw:.2f}' y='{y + 1}' width='{max(1.2, cw):.2f}' height='{rh - 2}' "
                       f"fill='{ORANGE}'><title>{_esc(name)} · mesure {numbers[mi] if mi < n else mi + 1}</title></rect>")
    step = max(1, int(n / 12))
    for mi in range(0, n, step):
        out.append(f"<text x='{lw + (mi + 0.5) * cw:.1f}' y='{h - 4}' text-anchor='middle' class='ax'>{numbers[mi]}</text>")
    out.append("</svg>")
    return "".join(out)


def _page_times(page_times, w=660, h=200) -> str:
    """Reading time per page, stacked by stage."""
    rows = [pt for pt in page_times if pt[1] > 0]
    if not rows:
        return "<div class='muted'>Temps non mesurés : relisez les pages avec cette version pour les voir.</div>"
    phases = Counter()
    for _, _, ph, _ in rows:
        for k, v in ph.items():
            phases[k] += v
    order = [k for k, _ in phases.most_common(7)]
    cols = {k: PHASE_COLORS[i % len(PHASE_COLORS)] for i, k in enumerate(order)}
    vmax = max(t for _, t, _, _ in rows) or 1
    pl, pb = 40, 22
    bw = (w - pl - 6) / len(rows)
    out = [f"<svg viewBox='0 0 {w} {h}' width='100%' role='img' aria-label='temps par page'>"]
    for k in range(0, 5):
        y = 6 + (h - pb - 6) * k / 4
        out.append(f"<line x1='{pl}' x2='{w}' y1='{y:.1f}' y2='{y:.1f}' stroke='{BORDER}'/>"
                   f"<text x='{pl - 4}' y='{y + 4:.1f}' text-anchor='end' class='ax'>{vmax * (4 - k) / 4:.0f} s</text>")
    for j, (pg, t, ph, eng) in enumerate(rows):
        y = h - pb
        x = pl + j * bw + 0.15 * bw
        rest = t
        for k in order:
            v = min(ph.get(k, 0.0), rest)
            if v <= 0:
                continue
            hh = (h - pb - 6) * v / vmax
            y -= hh
            rest -= v
            out.append(f"<rect x='{x:.1f}' y='{y:.1f}' width='{0.7 * bw:.1f}' height='{hh:.1f}' fill='{cols[k]}'>"
                       f"<title>Page {pg} · {_esc(k)} : {v:.1f} s</title></rect>")
        if rest > 0.05:
            hh = (h - pb - 6) * rest / vmax
            y -= hh
            out.append(f"<rect x='{x:.1f}' y='{y:.1f}' width='{0.7 * bw:.1f}' height='{hh:.1f}' fill='#4a4f57'>"
                       f"<title>Page {pg} · autres : {rest:.1f} s</title></rect>")
        if len(rows) <= 40 or j % max(1, len(rows) // 20) == 0:
            out.append(f"<text x='{pl + (j + 0.5) * bw:.1f}' y='{h - 6}' text-anchor='middle' class='ax'>{pg}</text>")
    out.append("</svg>")
    leg = "".join(f"<span class='leg'><i style='background:{cols[k]}'></i>{_esc(k)}</span>" for k in order)
    leg += "<span class='leg'><i style='background:#4a4f57'></i>autres</span>"
    return "".join(out) + f"<div class='legs'>{leg}</div>"


def _runs(log, short) -> str:
    if not log:
        return "<div class='muted'>Aucune lecture enregistrée avec cette version.</div>"
    rows = "".join(f"<tr><td>{_esc(r.get('date', '').replace('T', ' '))}</td><td>{r.get('pages', 0)}</td>"
                   f"<td>{_fmt_s(r.get('seconds', 0))}</td>"
                   f"<td>{_fmt_s(r.get('seconds', 0) / r['pages']) if r.get('pages') else '—'}</td>"
                   f"<td><span class='tag'>{_esc(short.get(r.get('engine', ''), r.get('engine', '') or '?'))}</span></td></tr>"
                   for r in reversed(log[-12:]))
    return ("<table><thead><tr><th>Date</th><th>Pages</th><th>Durée</th><th>Par page</th><th>Moteur</th></tr>"
            f"</thead><tbody>{rows}</tbody></table>")


CSS = f"""
body{{margin:0;background:{BG};color:{TEXT};font-family:Inter,'Segoe UI',system-ui,sans-serif;font-size:13px}}
.wrap{{padding:14px;display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:10px}}
.p{{background:{PANEL};border:1px solid {BORDER};border-radius:4px;padding:10px 12px;min-width:0}}
h3{{margin:0 0 8px 0;font-size:12px;font-weight:600;color:{TEXT};display:flex;gap:8px;align-items:baseline}}
.sub{{color:{MUTED};font-weight:400}}
.big{{font-size:34px;font-weight:600;line-height:1.1;margin-top:6px}}
.muted{{color:{MUTED}}}
.t{{fill:{TEXT};font-size:12px}} .v{{fill:{TEXT};font-size:12px;font-weight:600}} .ax{{fill:{MUTED};font-size:10px}}
.dn{{fill:{TEXT};font-size:26px;font-weight:600}}
.donut{{display:flex;gap:16px;align-items:center}}
.leg{{display:inline-flex;align-items:center;gap:6px;margin:3px 12px 3px 0}}
.leg i{{display:inline-block;width:10px;height:10px;border-radius:2px}}
.legs{{margin-top:6px}}
table{{width:100%;border-collapse:collapse}} th{{text-align:left;color:{MUTED};font-weight:500;padding:4px 6px;border-bottom:1px solid {BORDER}}}
td{{padding:5px 6px;border-bottom:1px solid #22252b}}
.tag{{background:#22252b;border:1px solid {BORDER};border-radius:3px;padding:1px 6px}}
.head{{grid-column:span 5;display:flex;align-items:baseline;gap:12px}}
.head h2{{margin:0;font-size:16px;font-weight:600}}
"""


def build_html(score, issues, engine_key: str = "", engine_labels: dict | None = None,
               engine_short: dict | None = None) -> str:
    engine_labels = engine_labels or {}
    short = engine_short or {}
    d = collect(score, issues)
    pct = 100.0 * (d["total"] - d["bad"]) / d["total"] if d["total"] else 0.0
    times = [t for _, t, _, _ in d["page_times"] if t > 0]
    last = d["log"][-1] if d["log"] else None
    eng = short.get(engine_key, engine_key or "?")
    out = [f"<!doctype html><html lang='fr'><head><meta charset='utf-8'><style>{CSS}</style></head><body><div class='wrap'>"]
    out.append(f"<div class='head'><h2>{_esc(d['title'] or 'Partition')}</h2>"
               f"<span class='muted'>{d['n_read']} page(s) lue(s) sur {d['n_pages']} · {len(d['part_rows'])} partie(s) · "
               f"{len(d['numbers'])} mesure(s)</span></div>")
    out.append(_stat("Mesures justes", f"{pct:.1f} %", _rate_color(pct), f"{d['total'] - d['bad']} / {d['total']}"))
    out.append(_stat("Mesures à vérifier", str(d["bad"]), RED if d["bad"] else GREEN,
                     f"{len(d['by_kind'])} type(s) d'erreur"))
    out.append(_stat("Pages lues", f"{d['n_read']} / {d['n_pages']}", BLUE))
    if last:
        out.append(_stat("Dernière reconnaissance", _fmt_s(last.get("seconds", 0)), TEXT,
                         f"{last.get('pages', 0)} page(s) · {_fmt_s(last['seconds'] / last['pages'])} par page"
                         if last.get("pages") else ""))
    elif times:
        out.append(_stat("Lecture des pages", _fmt_s(sum(times)), TEXT, f"{_fmt_s(sum(times) / len(times))} par page"))
    else:
        out.append(_stat("Temps de reconnaissance", "—", MUTED, "relisez pour le mesurer"))
    out.append(_stat("Moteur", eng, PURPLE, engine_labels.get(engine_key, "").split(" — ")[-1]))
    kinds = sorted(d["by_kind"].items(), key=lambda kv: -kv[1])
    out.append(_panel("Erreurs par type", _hbars([(_t(KIND_LABELS.get(k, k)), v, KIND_COLORS.get(k, PURPLE))
                                                  for k, v in kinds]), span=3, sub="mesures concernées"))
    fam = Counter()
    for k, v in kinds:
        fam["Rythme" if k == "rhythm" else ("Altérations" if k in ("accidentals", "repeated_accidental") else "Autres")] += v
    out.append(_panel("Familles", _donut([(lab, fam[lab], col) for lab, col in
                                          (("Rythme", RED), ("Altérations", BLUE), ("Autres", PURPLE)) if fam[lab]]),
                      span=2))
    out.append(_panel("Erreurs au fil des mesures", _timeline(d["per_measure"], d["numbers"]), span=5,
                      sub="survol : mesure et type"))
    if d["multi"] and d["heat"]:
        out.append(_panel("Carte des mesures à vérifier", _heatmap(d["heat"], d["part_rows"], d["numbers"]), span=5,
                          sub="une ligne par partie"))
    out.append(_panel("Temps de lecture par page", _page_times(d["page_times"]), span=3, sub="par étape"))
    out.append(_panel("Reconnaissances", _runs(d["log"], short), span=2))
    prow = [(n[:28], round(100.0 * (m - b) / m, 1) if m else 0, _rate_color(100.0 * (m - b) / m if m else 0))
            for n, m, b in d["part_rows"]]
    half = (len(prow) + 1) // 2 if len(prow) > 6 else len(prow)
    cols_ = [prow[:half], prow[half:]] if half < len(prow) else [prow]
    body = "<div style='display:flex;gap:20px'>" + "".join(
        f"<div style='flex:1;min-width:0'>{_hbars(c, unit=' %', w=540)}</div>" for c in cols_) + "</div>"
    out.append(_panel("Mesures justes par partie", body, span=5))
    out.append("</div></body></html>")
    return "".join(out)
