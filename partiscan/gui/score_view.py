"""Recognised score view: Verovio engraving in a QWebEngineView, clickable elements,
highlighting of the selection and of the wrong measures."""
from __future__ import annotations

import json
from collections import OrderedDict

from PySide6.QtCore import QTimer, QUrl, Qt, Signal
from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWebEngineWidgets import QWebEngineView

from ..verovio_worker import load as _vrv_load
from ..verovio_worker import engrave as _vrv_pages
from ..verovio_worker import svg_page
from ..model import Score
from ..musicxml_export import to_musicxml

HTML = r"""<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0;padding:0;background:#dcdcd8;font-family:Segoe UI,Arial,sans-serif;user-select:none}
#pages{padding:14px 0 40px 0}
.page{background:#fff;margin:0 auto 16px auto;box-shadow:0 1px 5px rgba(0,0,0,.28);width:fit-content;position:relative}
body.overview .page{margin-bottom:0;box-shadow:none}
.page svg{display:block;shape-rendering:geometricPrecision;text-rendering:geometricPrecision}
#strip{display:flex;align-items:flex-start;width:max-content;margin:0 auto 16px auto;background:#fff;box-shadow:0 1px 5px rgba(0,0,0,.28)}
#strip > .page{margin:0;box-shadow:none;flex:none}
.chunkph{display:flex;align-items:center;justify-content:center;color:#999;font-size:13px;background:repeating-linear-gradient(90deg,#fff 0,#fff 60px,#f4f4f2 60px,#f4f4f2 62px)}
#empty{color:#555;text-align:center;margin-top:80px;font-size:15px;line-height:1.6}
g.sel, g.sel *{fill:#f07c00 !important;stroke:#f07c00 !important}
g.play, g.play *{fill:#1565c0 !important;stroke:#1565c0 !important}
g.v2 *{fill:#2e7d32;stroke:#2e7d32} g.v3 *{fill:#ad1457;stroke:#ad1457} g.v4 *{fill:#6a1b9a;stroke:#6a1b9a}
rect.bad{fill:rgba(229,57,53,.13);stroke:rgba(229,57,53,.55);stroke-width:10;pointer-events:none}
rect.badlbl{fill:rgba(255,255,255,.55);stroke:rgba(198,40,40,.35);stroke-width:8;pointer-events:none}
text.badlbl{font-family:"Segoe UI Symbol","Noto Music","Segoe UI",sans-serif;font-weight:600;pointer-events:none;fill:#c62828;stroke:none}
g.badnote, g.badnote *{fill:#1e64dc !important;stroke:#1e64dc !important}
rect.bad.alt{fill:rgba(30,100,220,.14);stroke:rgba(30,100,220,.55)}
rect.bad.oth{fill:rgba(156,39,176,.12);stroke:rgba(156,39,176,.5)}
rect.mhl{fill:rgba(240,124,0,.10);stroke:rgba(240,124,0,.55);stroke-width:12;pointer-events:none}
rect.bhit{fill:transparent;stroke:none;pointer-events:all;cursor:pointer}
g.bsel, g.bsel *{fill:#f07c00 !important;stroke:#f07c00 !important}
rect.bselr{fill:rgba(240,124,0,.18);stroke:none;pointer-events:none}
rect.caret{fill:#1976d2;stroke:none;pointer-events:none}
g.okbtn{cursor:pointer;pointer-events:all}
g.okbtn rect{fill:#fff;stroke:#2e7d32 !important;stroke-width:14}
g.okbtn:hover rect{fill:#2e7d32}
g.okbtn path{fill:none;stroke:#2e7d32 !important;stroke-linecap:round;stroke-linejoin:round}
g.okbtn:hover path{stroke:#fff !important}
g.acclink{pointer-events:none}
g.acclink path{fill:none;stroke:#1e64dc !important;stroke-opacity:.6;stroke-linejoin:round;stroke-linecap:round}
g.acclink.hot path{stroke-opacity:1}
rect.handle{fill:#fff;stroke:#f07c00;stroke-width:14;cursor:ew-resize;pointer-events:all}
rect.caret.blink{animation:blink 1s steps(2,start) infinite}
g.ghost *{pointer-events:none}
body.inserting, body.inserting *{cursor:crosshair !important}
body.placing, body.placing *{cursor:copy !important}
@keyframes blink{to{visibility:hidden}}
g.slur, g.tie{cursor:pointer} g.slur path, g.tie path{pointer-events:all}
g.ssel path{fill:#f07c00 !important;stroke:#f07c00 !important;stroke-width:30 !important}
g.label, g.labelAbbr, g.pgHead, g.multiRest{cursor:pointer}
g.pgHead > text:first-of-type tspan tspan tspan{font-size:560px;font-weight:bold}
g.lsel, g.lsel *{fill:#f07c00 !important}
g.note, g.rest, g.mRest, g.chord, g.tuplet, g.keySig, g.meterSig, g.clef, g.dir, g.reh, g.dynam, g.hairpin, g.tempo,
g.trill, g.mordent, g.breath, g.caesura, g.ending{cursor:pointer}
g.ending.systemMilestone > g.voltaBracket{pointer-events:bounding-box}
</style></head><body><div id="pages"><div id="empty">Aucune partition.<br>Ouvrez un PDF puis lancez la lecture des pages.</div></div>
<script>
let PROG_SCROLL = 0, SCROLL_T = null;
let BAD=[], VOICES={}, SELS=[], MSEL=null, BSEL=null, TSEL=null, ASEL=null, ESEL=null, DSEL=null, DSELS=null, CARET=null;
let INSERT=false, GHOST_REST=false, SPSEL=null, LSEL=null, KSEL=null;
function send(cmd, arg){ console.log('PS:'+cmd+':'+arg); }
const NS='http://www.w3.org/2000/svg';
// measures of the score, indexed as in the model: a multi-measure rest
// is engraved only once by Verovio; the measures it groups
// point to the same engraved measure (match by identifier)
let MIDS = [], MCACHE = null;
function measures(){
  if (MCACHE) return MCACHE;
  const raw = Array.from(document.querySelectorAll('g.measure'));
  if (!MIDS.length) return (MCACHE = raw);
  const byId = new Map(raw.map(m => [m.id, m]));
  if (!MIDS.some(id => byId.has(id))) return (MCACHE = raw);
  let last = null;
  MCACHE = MIDS.map((id, i) => {
    const m = byId.get(id); if (m) { last = m; return m; }
    const c = chunkOf(i); if (c && !c.ready) { last = null; return null; }   // chunk not yet engraved
    return last; });
  return MCACHE;
}
// score engraved in chunks (parts in sequence): [{start, n, el, ready}]
let CHUNKS = null;
function chunkOf(i){
  if (!CHUNKS) return null;
  for (const c of CHUNKS) if (i >= c.start && i < c.start + c.n) return c;
  return null;
}
function phHtml(c, h){ return '<div class="chunkph" style="width:' + c.w + 'px;height:' + h + 'px">gravure…</div>'; }
function setChunks(spec, mids, reset){
  const pg = document.getElementById('pages');
  const x = window.scrollX, y = window.scrollY;
  PROG_SCROLL = Date.now();
  MIDS = mids || []; MCACHE = null;
  let strip = document.getElementById('strip');
  const h = Math.max(200, ...(CHUNKS || []).filter(c => c.ready).map(c => c.el.offsetHeight));
  if (reset || !strip || !CHUNKS || CHUNKS.length !== spec.length) {
    pg.innerHTML = '<div id="strip"></div>';
    strip = document.getElementById('strip');
    CHUNKS = spec.map((c, k) => {
      const el = document.createElement('div'); el.className = 'page chunk'; el.dataset.k = k;
      strip.appendChild(el);
      return {start: c.start, n: c.n, w: c.w, el: el, ready: false};
    });
  }
  spec.forEach((c, k) => {
    const ch = CHUNKS[k]; ch.start = c.start; ch.n = c.n; ch.w = c.w;
    if (c.svg !== undefined) { ch.el.innerHTML = c.svg; ch.ready = true; ch.el._tops = null; ch.el._sk = false; ch.el._align = null; ch.el._vb0 = undefined; ch.el._hits = false; }
    else if (!c.keep || !ch.ready) { ch.el.innerHTML = phHtml(c, h); ch.ready = false; }
  });
  MCACHE = null;
  try { alignChunks(); } catch (e) { console.log('align: ' + e); }
  window.scrollTo(x, y);
  barHits();
  applyDecorations();
  requestAnimationFrame(() => send('rendered', ''));
}
function setChunk(k, svg){
  const ch = CHUNKS && CHUNKS[k]; if (!ch) return;
  const r0 = ch.el.getBoundingClientRect(); const w0 = r0.width;
  const x = window.scrollX;
  ch.el.innerHTML = svg; ch.ready = true; ch.el._tops = null; ch.el._sk = false; ch.el._align = null; ch.el._vb0 = undefined; ch.el._hits = false;
  if (MCACHE) {
    // measures of the chunk only (no new search in the whole page)
    const byId = new Map(Array.from(ch.el.querySelectorAll('g.measure')).map(m => [m.id, m]));
    let last = null;
    for (let i = ch.start; i < ch.start + ch.n && i < MIDS.length; i++) {
      const m = byId.get(MIDS[i]); if (m) last = m; MCACHE[i] = m || last; }
  }
  try { alignChunks(); } catch (e) { console.log('align: ' + e); }
  const w1 = ch.el.getBoundingClientRect().width;
  if (w1 !== w0) {
    PROG_SCROLL = Date.now();
    if (r0.right <= 0) window.scrollTo(x + (w1 - w0), window.scrollY);          // chunk to the left of the view
    else if (r0.left < 0) window.scrollTo(x - r0.left * (w1 / Math.max(1, w0) - 1), window.scrollY);   // view inside the chunk: same place
  }
  barHits(ch.el);
  decorateChunk(ch.el);
  drawLinks();
}
function decorateChunk(el){
  // highlights (wrong measures, selection, voices) of the chunk that just arrived only
  const ms = measures();
  const inEl = m => m && el.contains(m);
  el.querySelectorAll('g.note, g.rest, g.mRest, g.chord').forEach(g => { const v = VOICES[g.id]; if (v) g.classList.add('v' + v); });
  const marks = [];
  for (const [mi, si, c] of BAD) if (inEl(ms[mi])) marks.push([ms[mi], si, c ? 'bad ' + c : 'bad']);
  if (MSEL) { for (const [mi, si] of MSEL) if (inEl(ms[mi])) marks.push([ms[mi], si, 'mhl']); }
  const boxes = marks.map(([m, si, cls]) => { const st = stavesOf(m)[si]; return st ? [st, st.getBBox(), cls] : null; });
  boxes.forEach(x => { if (x) { const [st, b, cls] = x; addRect(st, {x: b.x-60, y: b.y-60, width: b.width+120, height: b.height+120}, cls, true); } });
  for (const id of SELS) { const g = document.getElementById(id); if (g && el.contains(g)) g.classList.add('sel'); }
}
function chunkStaffTops(el){
  // top line of each staff (staff no. → y), in the coordinate system of the chunk's SVG
  if (el._tops) return el._tops;
  const m = el.querySelector('g.measure'); const tops = {};
  if (m) m.querySelectorAll(':scope > g.staff').forEach(st => {
    const ls = staffLines(st); if (ls.length) tops[st.getAttribute('data-n') || '1'] = ls[0];
  });
  el._tops = tops;
  return tops;
}
function alignChunks(){
  // staves aligned from one chunk to the next: each staff goes down to the height it has
  // in the chunk where it is lowest (like an engraving in one piece)
  if (!CHUNKS) return;
  const ready = CHUNKS.filter(c => c.ready && c.el.querySelector('svg'));
  const T = {};
  ready.forEach(c => { const t = chunkStaffTops(c.el); for (const k in t) T[k] = Math.max(T[k] || -1e9, t[k]); });
  ready.forEach(c => { if (alignChunk(c.el, T) && c.el._hits) barHits(c.el); c.el._hits = true; });
}
function staffOfY(tops, y){
  // staff of a y coordinate (chunk coordinates): the closest one whose top line is above
  let best = null, by = -1e12;
  for (const k in tops) { const t = tops[k]; if (t - 400 <= y && t > by) { by = t; best = k; } }
  if (best === null) { for (const k in tops) if (best === null || tops[k] < tops[best]) best = k; }
  return best;
}
function alignChunk(el, T){
  const tops = chunkStaffTops(el);
  const d = {}; let dmax = 0;
  for (const k in tops) { d[k] = (T[k] !== undefined ? T[k] - tops[k] : 0); dmax = Math.max(dmax, d[k]); }
  const key = JSON.stringify(d);
  if (el._align === key) return false;
  el._align = key;
  const tr = (g, k) => { const v = d[k] || 0; if (v) g.setAttribute('transform', 'translate(0,' + v + ')'); else if (g.hasAttribute('transform')) g.removeAttribute('transform'); };
  if (!el._sk) {
    // staff of each element (grouped reads, before any write)
    el._sk = true;
    const need = [];
    el.querySelectorAll('g.measure').forEach(m => { for (const ch of m.children) {
      if (ch.tagName === 'rect' || ch.classList.contains('staff') || ch.classList.contains('barLine')) continue;
      const k = (ch.getAttribute('data-staff') || '').split(' ')[0];
      if (!k || tops[k] === undefined) need.push(ch); } });
    el.querySelectorAll('g.system').forEach(sys => { for (const ch of sys.children) {
      if (ch.classList.contains('measure') || ch.tagName === 'path') continue;
      need.push(ch); } });
    const bbs = need.map(ch => { try { return ch.getBBox(); } catch (e) { return null; } });
    need.forEach((ch, i) => { const b = bbs[i]; ch.dataset.sk = b ? (staffOfY(tops, b.y + (ch.classList.contains('grpSym') ? 10 : b.height / 2)) || '') : ''; });
  }
  el.querySelectorAll('g.measure').forEach(m => {
    for (const ch of m.children) {
      if (ch.tagName === 'rect') continue;   // click zones, highlights
      if (ch.classList.contains('staff')) { tr(ch, ch.getAttribute('data-n') || '1'); continue; }
      if (ch.classList.contains('barLine')) { shiftPaths(ch, tops, d); continue; }
      let k = ch.getAttribute('data-staff');
      if (k) k = k.split(' ')[0];
      if (!k || tops[k] === undefined) {
        if (ch.dataset.sk === undefined) { const b = ch.getBBox(); ch.dataset.sk = staffOfY(tops, b.y + b.height / 2) || ''; }
        k = ch.dataset.sk;
      }
      tr(ch, k);
    }
  });
  el.querySelectorAll('g.system').forEach(sys => {
    for (const ch of sys.children) {
      if (ch.classList.contains('measure')) continue;
      if (ch.tagName === 'path' || ch.classList.contains('grpSym')) { shiftPaths(ch, tops, d); continue; }
      if (ch.dataset.sk === undefined) { const b = ch.getBBox(); ch.dataset.sk = staffOfY(tops, b.y + b.height / 2) || ''; }
      tr(ch, ch.dataset.sk);
    }
  });
  // the image grows downwards by the same amount
  const inner = el.querySelector('svg.definition-scale'); const outer = el.querySelector('svg');
  if (inner && outer && inner !== outer) {
    const vb = inner.viewBox.baseVal;
    if (el._vb0 === undefined) { el._vb0 = vb.height; el._h0 = parseFloat(outer.getAttribute('height')); }
    if (vb && el._vb0) {
      inner.setAttribute('viewBox', [vb.x, vb.y, vb.width, el._vb0 + dmax].join(' '));
      outer.setAttribute('height', (el._h0 * (el._vb0 + dmax) / el._vb0).toFixed(0) + 'px');
    }
  }
  return true;
}
function shiftPaths(g, tops, d){
  // vertical strokes (barlines, braces): each end follows its staff
  const paths = g.tagName === 'path' ? [g] : Array.from(g.querySelectorAll('path'));
  let simple = true;
  paths.forEach(p => {
    if (p.dataset.d0 === undefined) p.dataset.d0 = p.getAttribute('d') || '';
    const m = /^M\s*(-?[\d.]+)[ ,]+(-?[\d.]+)\s*L\s*(-?[\d.]+)[ ,]+(-?[\d.]+)\s*$/.exec(p.dataset.d0);
    if (!m) { simple = false; return; }
    const y1 = parseFloat(m[2]), y2 = parseFloat(m[4]);
    const k1 = staffOfY(tops, Math.min(y1, y2)), k2 = staffOfY(tops, Math.max(y1, y2) - 1);
    const a = (d[k1] || 0), b = (d[k2] || 0);
    const ny1 = y1 <= y2 ? y1 + a : y1 + b, ny2 = y1 <= y2 ? y2 + b : y2 + a;
    p.setAttribute('d', 'M' + m[1] + ' ' + ny1 + ' L' + m[3] + ' ' + ny2);
  });
  if (!simple) {   // brace, bracket: follows its first staff
    const k = g.dataset.sk !== undefined ? g.dataset.sk : staffOfY(tops, g.getBBox().y + 10);
    const v = d[k] || 0; if (v) g.setAttribute('transform', 'translate(0,' + v + ')'); else g.removeAttribute('transform');
  }
}
let PMAP = null;  // parts engraved alone (one part of a parts project): staff no. → part
function setPartMap(m){ PMAP = m; }
// instruments grouped on one staff: {measure id: {to: {part: part that has the staff}, names: {part: [names]}}}
let SHARED = {};
function setShared(s){ SHARED = s || {}; }
function partOf(n, m){
  const i = (PMAP && PMAP[n - 1] !== undefined) ? PMAP[n - 1] : n - 1;
  const s = m && SHARED[m.id];
  return s && s.to[i] !== undefined ? s.to[i] : i;
}
function nameShared(root){
  // names of all the instruments of the group, one under the other, in front of their staff
  if (!Object.keys(SHARED).length) return;
  root.querySelectorAll('g.system').forEach(sys => {
    const m = sys.querySelector('g.measure'), s = m && SHARED[m.id]; if (!s) return;
    sys.querySelectorAll('g.label, g.labelAbbr').forEach(g => {
      const names = s.names[labelStaff(g)], t = g.querySelector('text'); if (!names || !t) return;
      const inner = Array.from(t.querySelectorAll('tspan')).pop(); if (!inner) return;
      const fs = parseFloat(inner.getAttribute('font-size')) || 405, x = t.getAttribute('x');
      inner.textContent = '';
      names.forEach((nm, k) => {
        const l = document.createElementNS('http://www.w3.org/2000/svg', 'tspan');
        l.setAttribute('x', x);
        l.setAttribute('dy', k ? fs * 1.05 : -fs * 1.05 * (names.length - 1) / 2);
        l.textContent = nm + (k < names.length - 1 ? ' /' : '');
        inner.appendChild(l);
      });
    });
  });
}
function stavesOf(m){
  // staves of the measure, ordered by number (data-n): a full score whose empty staves
  // are hidden keeps the index of each part (sparse array)
  const a = [];
  m.querySelectorAll(':scope > g.staff').forEach(s => { const n = parseInt(s.getAttribute('data-n'));
    if (n > 0) a[partOf(n, m)] = s; else a.push(s); });
  return a;
}
// ---- aligning the measures on the original: each measure takes the width of the
// corresponding measure of the original (same scale), so that both views line
// up. Verovio cannot impose the width of a measure: the elements are moved
// afterwards (notes, rests, texts: as a block; lines, slurs: stretched).
const RIGID = 'g.chord, g.note, g.rest, g.mRest, g.multiRest, g.clef, g.keySig, g.meterSig, g.dir, g.reh, g.dynam, ' +
  'g.tempo, g.fermata, g.breath, g.caesura, g.trill, g.mordent, g.arpeg, g.mNum, g.harm, g.fing, g.ledgerLines path, ' +
  'g.mRpt, g.mRpt2, g.multiRpt';
// signs centred in the measure: moved by their centre (widened measure: they
// stay in the middle)
const CENTERED = 'g.mRpt, g.mRpt2, g.multiRpt, g.mRest, g.multiRest';
function lineX(st){
  const p = st.querySelector(':scope > path'); if (!p) return null;
  const m = /M\s*(-?[\d.]+)[ ,]+(-?[\d.]+)\s*L\s*(-?[\d.]+)/.exec(p.getAttribute('d') || '');
  return m ? [parseFloat(m[1]), parseFloat(m[3]), parseFloat(m[2])] : null;
}
function mapD(d, f){
  // absolute coordinates (M L C S Q T, H): x transformed
  const toks = d.match(/[A-Za-z]|-?[\d.]+(?:e-?\d+)?/g); if (!toks) return d;
  let cmd = '', k = 0, out = [];
  for (const t of toks) {
    if (/[A-Za-z]/.test(t)) { cmd = t; k = 0; out.push(t); continue; }
    let v = parseFloat(t);
    if ('MLCSQT'.includes(cmd)) { if (k % 2 === 0) v = f(v); }
    else if (cmd === 'H') v = f(v);
    out.push(Math.round(v * 10) / 10); k++;
  }
  return out.join(' ');
}
function shiftEl(el, dx){
  // horizontal offset written into the coordinates themselves (getBBox stays correct)
  if (!dx) return;
  const tag = el.tagName;
  if (tag === 'g') { Array.from(el.children).forEach(ch => shiftEl(ch, dx)); return; }
  if (tag === 'path') { el.setAttribute('d', mapD(el.getAttribute('d') || '', x => x + dx)); return; }
  if (tag === 'polygon' || tag === 'polyline') {
    el.setAttribute('points', (el.getAttribute('points') || '').trim().split(/\s+/).map(q => {
      const [x, y] = q.split(','); return (parseFloat(x) + dx).toFixed(1) + ',' + y; }).join(' ')); return; }
  if (tag === 'ellipse' || tag === 'circle') { el.setAttribute('cx', (parseFloat(el.getAttribute('cx') || '0') + dx).toFixed(1)); return; }
  const t = el.getAttribute('transform') || '';
  const mm = /^\s*translate\(\s*(-?[\d.]+)/.exec(t);
  if (mm) { el.setAttribute('transform', t.replace(mm[1], (parseFloat(mm[1]) + dx).toFixed(1))); return; }
  if (el.hasAttribute('x')) {
    el.setAttribute('x', (parseFloat(el.getAttribute('x')) + dx).toFixed(1));
    if (tag === 'text') el.querySelectorAll('tspan[x]').forEach(ts => ts.setAttribute('x', (parseFloat(ts.getAttribute('x')) + dx).toFixed(1)));
    return;
  }
  el.setAttribute('transform', 'translate(' + dx.toFixed(1) + ',0)' + (t ? ' ' + t : ''));
}
function warpSystem(sys, W){
  const ms = Array.from(sys.querySelectorAll('g.measure'));
  const all = measures();
  const pts = [];  // [Verovio x, wanted x]
  let off = null, ok = 0;
  ms.forEach((m, j) => {
    const st = stavesOf(m).find(Boolean); const lx = st && lineX(st); if (!lx) return;
    const [a, b, y0] = lx;
    const idx = []; all.forEach((x, i) => { if (x === m) idx.push(i); });
    let w = 0; for (const i of idx) { if (W.w[i] === -1) continue; if (!W.w[i]) { w = 0; break; } w += W.w[i]; }
    if (off === null) { off = a; pts.push([a, a]); }
    let start = a;
    if (j === 0) {
      // start of the system: clef, key signature, time signature kept as they are
      let c = b;
      m.querySelectorAll('g.layer g.note, g.layer g.rest, g.layer g.chord, g.layer g.mRest, g.layer g.multiRest')
        .forEach(g => { const bb = g.getBBox(); if (bb.width > 0) c = Math.min(c, bb.x); });
      start = Math.max(a, c - 0.6 * W.inter);
      pts.push([start, start]);
    }
    const prev = pts[pts.length - 1][1];
    const target = w ? Math.max(w * W.s - (j === 0 ? 0.6 * W.inter : 0), 0.6 * (b - start)) : (b - start);
    if (w) ok++;
    pts.push([b, prev + target]);
  });
  if (!ok || pts.length < 2) return;
  const f = x => {
    if (x <= pts[0][0]) return x;
    for (let i = 1; i < pts.length; i++) {
      const [x0, y0] = pts[i - 1], [x1, y1] = pts[i];
      if (x <= x1) return x1 > x0 ? y0 + (x - x0) * (y1 - y0) / (x1 - x0) : y1;
    }
    const [xl, yl] = pts[pts.length - 1]; return x + (yl - xl);
  };
  // rigid elements (the outermost ones): shifted as a block
  const rig = Array.from(sys.querySelectorAll(RIGID)).filter(g => {
    const p = g.parentElement && g.parentElement.closest(RIGID); return !p || !sys.contains(p);
  });
  const shift = new Map();
  rig.forEach(g => { const bb = g.getBBox();
    if (g.matches(CENTERED)) {
      // centre of the next measure (its edges follow f)
      const m = g.closest('g.measure'); const st = m && stavesOf(m).find(Boolean); const lx = st && lineX(st);
      const cx = bb.x + bb.width / 2;
      shift.set(g, lx ? (f(lx[0]) + f(lx[1])) / 2 - cx : f(cx) - cx);
    } else shift.set(g, f(bb.x) - bb.x); });
  // beams: each vertex follows the closest stem
  sys.querySelectorAll('g.beam, g.fTrem').forEach(bm => {
    const stems = [];
    bm.querySelectorAll('g.stem path').forEach(p => {
      const r = p.closest(RIGID); const mm = /M\s*(-?[\d.]+)/.exec(p.getAttribute('d') || '');
      if (r && mm && shift.has(r)) stems.push([parseFloat(mm[1]), shift.get(r)]);
    });
    bm.querySelectorAll(':scope > polygon, :scope > path').forEach(pg => {
      const near = x => { let bd = 1e12, sh = f(x) - x; for (const [sx, d] of stems) { if (Math.abs(sx - x) < bd) { bd = Math.abs(sx - x); sh = d; } } return x + sh; };
      if (pg.tagName === 'polygon') {
        pg.setAttribute('points', (pg.getAttribute('points') || '').trim().split(/\s+/).map(q => {
          const [x, y] = q.split(','); return near(parseFloat(x)).toFixed(1) + ',' + y; }).join(' '));
      } else pg.setAttribute('d', mapD(pg.getAttribute('d') || '', near));
      pg.dataset.warped = '1';
    });
  });
  // tuplets: bracket and number follow the notes of the group (closest note edge)
  sys.querySelectorAll('g.tupletBracket, g.tupletNum').forEach(tb => {
    const tu = tb.closest('g.tuplet'); if (!tu) return;
    const anc = [];
    rig.forEach(g => { if (tu.contains(g)) { const bb = g.getBBox(); const d = shift.get(g) || 0;
      anc.push([bb.x, d]); anc.push([bb.x + bb.width, d]); } });
    if (!anc.length) return;
    const near = x => { let bd = 1e12, sh = f(x) - x; for (const [ax, d] of anc) { if (Math.abs(ax - x) < bd) { bd = Math.abs(ax - x); sh = d; } } return x + sh; };
    if (tb.classList.contains('tupletBracket')) {
      tb.querySelectorAll('polyline, polygon').forEach(pl => {
        pl.setAttribute('points', (pl.getAttribute('points') || '').trim().split(/\s+/).map(q => {
          const [x, y] = q.split(','); return near(parseFloat(x)).toFixed(1) + ',' + y; }).join(' '));
        pl.dataset.warped = '1';
      });
      tb.querySelectorAll('path').forEach(pt => { pt.setAttribute('d', mapD(pt.getAttribute('d') || '', near)); pt.dataset.warped = '1'; });
    } else {
      const bb = tb.getBBox(); const cx = bb.x + bb.width / 2;
      shiftEl(tb, near(cx) - cx);
      tb.querySelectorAll('path, rect, use, text').forEach(el => { el.dataset.warped = '1'; });
    }
  });
  rig.forEach(g => {
    const dx = shift.get(g);
    shiftEl(g, dx);
  });
  // the rest: staff lines, barlines, slurs, hairpins, tuplet brackets…
  sys.querySelectorAll('path, rect, use, text, polyline').forEach(el => {
    if (el.dataset.warped) return;
    const r = el.closest(RIGID); if (r && sys.contains(r)) return;
    if (el.closest('g.label, g.labelAbbr, g.grpSym')) return;
    if (el.tagName === 'path') el.setAttribute('d', mapD(el.getAttribute('d') || '', f));
    else if (el.tagName === 'polyline') {
      el.setAttribute('points', (el.getAttribute('points') || '').trim().split(/\s+/).map(q => {
        const [x, y] = q.split(','); return f(parseFloat(x)).toFixed(1) + ',' + y; }).join(' '));
    }
    else if (el.tagName === 'rect') {
      const x = parseFloat(el.getAttribute('x') || '0'), w = parseFloat(el.getAttribute('width') || '0');
      const nx = f(x); el.setAttribute('x', nx.toFixed(1)); el.setAttribute('width', Math.max(0, f(x + w) - nx).toFixed(1));
    } else if (el.tagName === 'use') {
      const t = el.getAttribute('transform') || '';
      const mm = /translate\(\s*(-?[\d.]+)/.exec(t);
      if (mm) { const x = parseFloat(mm[1]); shiftEl(el, f(x) - x); }
    } else if (el.tagName === 'text') {
      const x = parseFloat(el.getAttribute('x') || 'NaN');
      if (!isNaN(x)) shiftEl(el, f(x) - x);
    }
  });
  // page width: follows the last measure
  return pts[pts.length - 1][1] - pts[pts.length - 1][0];
}
function warpScore(W){
  if (!W || !W.w) return;
  const st = document.querySelector('g.staff'); const lines = st ? Array.from(st.querySelectorAll(':scope > path')) : [];
  if (lines.length < 2) return;
  const y = p => { const m = /M\s*-?[\d.]+[ ,]+(-?[\d.]+)/.exec(p.getAttribute('d') || ''); return m ? parseFloat(m[1]) : 0; };
  W.inter = Math.abs(y(lines[1]) - y(lines[0]));
  if (!W.inter || !W.sp) return;
  W.s = W.inter / W.sp;
  document.querySelectorAll('g.system').forEach(sys => {
    const grow = warpSystem(sys, W) || 0;
    if (grow > 0) {
      // the image widens by the same amount (otherwise the end would be cut off)
      const inner = sys.closest('svg.definition-scale'); const outer = inner && inner.parentElement.closest('svg');
      const vb = inner && inner.viewBox.baseVal;
      if (vb && vb.width && outer) {
        const k = parseFloat(outer.getAttribute('width')) / vb.width;
        inner.setAttribute('viewBox', [vb.x, vb.y, vb.width + grow, vb.height].join(' '));
        outer.setAttribute('width', ((vb.width) * k).toFixed(0) + 'px');
      }
    }
  });
}
function setScore(pages, mids, warp){
  // new engraving (modification): the view keeps its position, without sending back
  // a scroll to the original
  const x = window.scrollX, y = window.scrollY;
  const c = document.getElementById('pages');
  CHUNKS = null;
  MIDS = mids || []; MCACHE = null;
  PROG_SCROLL = Date.now();
  c.innerHTML = pages.map(p => '<div class="page">'+p+'</div>').join('');
  try { nameShared(c); } catch (e) { console.log('names: ' + e); }
  try { warpScore(warp); } catch (e) { console.log('warp: ' + e); }
  window.scrollTo(x, y);
  barHits();
  applyDecorations();
  requestAnimationFrame(() => send('rendered', ''));
}
function setTextFont(f){
  let st = document.getElementById('textfont');
  if (!st) { st = document.createElement('style'); st.id = 'textfont'; document.head.appendChild(st); }
  st.textContent = '.page svg [font-family*="Times"]{font-family:"' + f + '","Times New Roman",serif !important}';
}
// scrolling of the recognised score → the original page follows (first element
// visible at the top left); ignored just after a scroll driven from above
window.addEventListener('scroll', () => {
  if (Date.now() - PROG_SCROLL < 400) return;
  clearTimeout(SCROLL_T);
  SCROLL_T = setTimeout(() => {
    const ms = measures(); let best = null;
    const seen = new Set();
    ms.forEach((m, i) => {
      if (!m || seen.has(m)) return; seen.add(m);
      const r = m.getBoundingClientRect();
      if (r.right <= 30 || r.bottom <= 0 || r.top >= window.innerHeight || r.left >= window.innerWidth) return;
      const key = [Math.max(0, r.top) > window.innerHeight * 0.5 ? 1 : 0, r.top > 40 ? Math.round(r.top / 40) : 0, i];
      if (!best || key[0] < best.k[0] || (key[0] === best.k[0] && (key[1] < best.k[1] || (key[1] === best.k[1] && key[2] < best.k[2]))))
        best = {k: key, i: i, f: Math.max(0, Math.min(1, (30 - r.left) / Math.max(1, r.width)))};
    });
    if (best) {
      // highest visible staff of this measure (full score: linked vertical scrolling)
      let si = 0, fy = 0;
      const sts = stavesOf(ms[best.i]);
      for (let k = 0; k < sts.length; k++) {
        if (!sts[k]) continue;
        const r = sts[k].getBoundingClientRect();
        if (r.bottom > 0) { si = k; fy = Math.max(0, Math.min(1, -r.top / Math.max(1, r.height))); break; }
      }
      send('scrolled', best.i + ',' + best.f.toFixed(3) + ',' + si + ',' + fy.toFixed(3));
    } else if (CHUNKS) {
      // chunk not yet engraved under the view: estimated measure (it is engraved first)
      for (const c of CHUNKS) {
        const r = c.el.getBoundingClientRect();
        if (r.right > 30 && r.left <= 30) {
          const i = c.start + Math.min(c.n - 1, Math.floor(c.n * (30 - r.left) / Math.max(1, r.width)));
          send('scrolled', i + ',0,0,0'); break;
        }
      }
    }
  }, 80);
});
function scrollToMeasure(mi, frac, vert, si, fy){
  PROG_SCROLL = Date.now();
  // measure mi (index in the excerpt) at the left edge; vert: also at the top (part);
  // si: staff brought to the top (full score), fy: fraction of its height already passed
  const m = measures()[mi];
  if (!m) {
    const c = chunkOf(mi); if (!c) return;   // chunk not yet engraved: estimated position
    const rc = c.el.getBoundingClientRect();
    window.scrollTo(Math.max(0, window.scrollX + rc.left + rc.width * (mi - c.start + (frac || 0)) / c.n - 24), window.scrollY);
    return;
  }
  const r = m.getBoundingClientRect();
  let sys = m.closest('g.system'); const rs = sys ? sys.getBoundingClientRect() : r;
  let y = window.scrollY;
  if (si !== undefined && si !== null && si >= 0) {
    const st = stavesOf(m)[si];
    if (st) { const rr = st.getBoundingClientRect(); y = window.scrollY + rr.top + (fy || 0) * rr.height - 24; }
  } else if (vert) y = window.scrollY + rs.top - 24;
  // start of the system (or of the engraved chunk) close by: shown too, so that the instrument names
  // at the left of the staves are not cut ("te 1" instead of "Flûte 1")
  let left = r.left + (frac||0) * r.width - 24;
  const c0 = chunkOf(mi);
  const starts = [rs.left].concat(c0 && c0.el ? [c0.el.getBoundingClientRect().left] : []);
  for (const s0 of starts) {
    if (s0 - 8 < left && left - s0 < window.innerWidth * 0.5) left = Math.min(left, s0 - 8);
  }
  window.scrollTo(Math.max(0, window.scrollX + left), Math.max(0, y));
}
document.addEventListener('wheel', ev => {
  // Ctrl+wheel: PartiScan zoom (linked to the original), not the browser's
  if (ev.ctrlKey) { ev.preventDefault(); send('wheelzoom', ev.deltaY < 0 ? '1' : '-1'); }
}, {passive: false});
function setEmpty(msg){ PROG_SCROLL = Date.now(); CHUNKS = null; MIDS = []; MCACHE = null; document.getElementById('pages').innerHTML='<div id="empty">'+msg+'</div>'; send('rendered', ''); }
function barHits(root){
  // enlarged click zones on the barlines (the stroke is very thin)
  const scope = root || document;
  scope.querySelectorAll('rect.bhit').forEach(r => r.remove());
  const done = new Set(); const todo = [];
  measures().forEach((m, mi) => {
    if (!m || done.has(m) || (root && !root.contains(m))) return;
    done.add(m);
    m.querySelectorAll(':scope > g.barLine').forEach(bl => { todo.push([m, mi, bl.getBBox()]); });
  });
  for (const [m, mi, b] of todo) {   // (reads first, writes afterwards)
    if (!b.height) continue;
    const r = document.createElementNS(NS,'rect');
    r.setAttribute('x', b.x + b.width/2 - 70); r.setAttribute('y', b.y);
    r.setAttribute('width', 140); r.setAttribute('height', b.height);
    r.setAttribute('class', 'bhit'); r.dataset.mi = mi;
    m.appendChild(r);
  }
}
function addRect(parent, b, cls, before){
  const r = document.createElementNS(NS,'rect');
  r.setAttribute('x', b.x); r.setAttribute('y', b.y); r.setAttribute('width', b.width); r.setAttribute('height', b.height);
  r.setAttribute('class', cls);
  if (before) parent.insertBefore(r, parent.firstChild); else parent.appendChild(r);
  return r;
}
function staffFrame(st){
  // staff lines of a measure: horizontal extent and top / bottom line (frames of equal height,
  // whatever goes above or below the staff)
  let x1 = Infinity, x2 = -Infinity; const ys = [];
  st.querySelectorAll(':scope > path').forEach(p => {
    const d = p.getAttribute('d') || '';
    const m = /M\s*([-\d.]+)[ ,]+([-\d.]+)\s*L\s*([-\d.]+)[ ,]+([-\d.]+)/.exec(d);
    if (!m || Math.abs(parseFloat(m[2]) - parseFloat(m[4])) > 1) return;
    x1 = Math.min(x1, parseFloat(m[1]), parseFloat(m[3])); x2 = Math.max(x2, parseFloat(m[1]), parseFloat(m[3]));
    ys.push(parseFloat(m[2]));
  });
  if (ys.length < 2 || !isFinite(x1)) return null;
  ys.sort((a, b) => a - b);
  const top = ys[0], bot = ys[ys.length - 1];
  return {x1, x2, top, bot, gap: (bot - top) / Math.max(1, ys.length - 1)};
}
function frameRect(st, b){
  // frame around a staff in a measure: same height for every measure, rounded corners
  const f = staffFrame(st);
  if (!f) return {x: b.x-60, y: b.y-60, width: b.width+120, height: b.height+120, rx: 40};
  const pad = f.gap * 1.6;
  return {x: f.x1 + f.gap * 0.3, y: f.top - pad, width: f.x2 - f.x1 - f.gap * 0.6, height: f.bot - f.top + 2 * pad,
          rx: f.gap * 0.7, f};
}
const LBL_COL = {1: '#c62828', 2: '#2e7d32', 3: '#ad1457', 4: '#6a1b9a'};
function applyDecorations(){
  document.querySelectorAll('rect.bad, rect.mhl, rect.bselr, rect.caret, rect.handle, text.badlbl, rect.badlbl, g.okbtn').forEach(r => r.remove());
  document.querySelectorAll('g.badnote').forEach(g => g.classList.remove('badnote'));
  document.querySelectorAll('g.bsel').forEach(g => g.classList.remove('bsel'));
  document.querySelectorAll('g.sel').forEach(g => g.classList.remove('sel'));
  document.querySelectorAll('g.v2,g.v3,g.v4').forEach(g => g.classList.remove('v2','v3','v4'));
  for (const [id, v] of Object.entries(VOICES)) { const g=document.getElementById(id); if(g) g.classList.add('v'+v); }
  const ms = measures();
  // reads (getBBox) first, writes afterwards: otherwise each added rectangle forces a
  // new layout computation (very slow on a large score)
  const marks = [];
  for (const [mi, si, c, lbls] of BAD) marks.push([ms[mi], si, c ? 'bad ' + c : 'bad', lbls]);
  if (MSEL) { for (const [mi, si] of MSEL) marks.push([ms[mi], si, 'mhl']); }
  const boxes = marks.map(([m, si, cls, lbls]) => { if (!m) return null; const st = stavesOf(m)[si];
    return st ? [st, frameRect(st, st.getBBox()), cls, lbls] : null; });
  boxes.forEach(x => { if (!x) return; const [st, r, cls, lbls] = x;
    const el = addRect(st, r, cls, true); el.setAttribute('rx', r.rx); el.setAttribute('ry', r.rx);
    if (lbls && lbls.length && r.f) {
      // rhythm: value missing (−) or in excess (+) for each voice, small, at the end of the measure
      const t = document.createElementNS(NS, 'text'); t.setAttribute('class', 'badlbl');
      // above the frame, on a light background: readable over the notes and stems
      t.setAttribute('x', r.x + r.width - r.f.gap * 1.2); t.setAttribute('y', r.y - r.f.gap * 0.5);
      t.setAttribute('text-anchor', 'end'); t.setAttribute('font-size', r.f.gap * 3.2);
      lbls.forEach(([v, txt], k) => { const sp = document.createElementNS(NS, 'tspan');
        sp.textContent = (k ? '  ' : '') + txt; sp.setAttribute('fill', LBL_COL[v] || LBL_COL[1]); t.appendChild(sp); });
      st.appendChild(t);
      try {
        const tb = t.getBBox(), pad = r.f.gap * 0.45;
        const bg = document.createElementNS(NS, 'rect'); bg.setAttribute('class', 'badlbl');
        bg.setAttribute('x', tb.x - pad); bg.setAttribute('y', tb.y - pad * 0.4);
        bg.setAttribute('width', tb.width + 2 * pad); bg.setAttribute('height', tb.height + pad * 0.8);
        bg.setAttribute('rx', r.f.gap * 0.6); bg.setAttribute('ry', r.f.gap * 0.6);
        st.insertBefore(bg, t);
      } catch (e) {}
    } });
  for (const [mi, si, c, lbls, ids] of BAD) for (const id of (ids || [])) {
    const g = document.getElementById(id); if (g) g.classList.add('badnote'); }
  if (BSEL !== null && ms[BSEL]) {
    ms[BSEL].querySelectorAll(':scope > g.barLine').forEach(bl => {
      bl.classList.add('bsel');
      const b = bl.getBBox();
      addRect(ms[BSEL], {x: b.x + b.width/2 - 70, y: b.y - 40, width: 140, height: b.height + 80}, 'bselr', true);
    });
  }
  for (const id of SELS) { const g=document.getElementById(id); if(g) g.classList.add('sel'); }
  drawLinks();
  if (TSEL) {  // tuplet: only the number and the bracket (not the notes of the group)
    const tg = document.getElementById(TSEL.tid);
    if (tg) tg.querySelectorAll('g.tupletBracket, g.tupletNum').forEach(x => {
      if (x.closest('g.tuplet') === tg) x.classList.add('sel'); });
  }
  if (ASEL && ms[ASEL.mi]) {
    const st = stavesOf(ms[ASEL.mi])[ASEL.si];
    let g = null;
    if (st && ASEL.inlayer) { const ls = st.querySelectorAll('g.layer g.' + ASEL.cls); g = ls.length ? ls[ls.length - 1] : null; }
    if (st && !g) g = st.querySelector(':scope > g.' + ASEL.cls);
    if (g) g.classList.add('sel');
  }
  if (ESEL) { const g = clefBefore(document.getElementById(ESEL)); if (g) g.classList.add('sel'); }
  if (KSEL) for (const k of KSEL) if (k.kind === 'volta')
    document.querySelectorAll('g.voltaBracket').forEach(g => { if (voltaMeasure(g) === k.mi) g.classList.add('sel'); });
  if (KSEL && KSEL.length) {  // selected breath marks, caesuras, trills: the sign itself
    const want = {};
    for (const k of KSEL) if (k.ids) { (want[k.kind] = want[k.kind] || new Set()); for (const i of k.ids) want[k.kind].add(i); }
    for (const kind of Object.keys(want)) document.querySelectorAll('g.' + kind).forEach(g => {
      const mi = markInfo(g); if (mi && want[kind].has(mi.id)) g.classList.add('sel'); });
  }
  document.querySelectorAll('.anchorline').forEach(x => x.remove());
  if (DSEL) { const g = findDir(DSEL); if (g) { g.classList.add('sel'); anchorLine(g, DSEL); } }
  if (DSELS) DSELS.forEach(d => { const g = findDir(d); if (g) g.classList.add('sel'); });
  document.querySelectorAll('g.ssel').forEach(g => g.classList.remove('ssel'));
  document.querySelectorAll('g.lsel').forEach(g => g.classList.remove('lsel'));
  if (SPSEL) document.querySelectorAll('g.' + SPSEL.kind).forEach(g => {
    if (g.dataset.startid === '#' + SPSEL.start && g.dataset.endid === '#' + SPSEL.end) g.classList.add('ssel'); });
  if (LSEL !== null) document.querySelectorAll('g.label, g.labelAbbr').forEach(g => { if (labelStaff(g) === LSEL) g.classList.add('lsel'); });
  // handles: start and end of the selected hairpin or slur
  let hg = null;
  if (DSEL && DSEL.cls === 'hairpin') hg = findDir(DSEL);
  if (SPSEL && SPSEL.kind === 'slur') hg = document.querySelector('g.slur.ssel');
  if (hg) {
    const b = hg.getBBox(); const par = hg.parentNode; const sz = 110;
    for (const [which, x] of [['start', b.x], ['end', b.x + b.width]]) {
      const r = addRect(par, {x: x - sz / 2, y: b.y + b.height / 2 - sz / 2, width: sz, height: sz}, 'handle', false);
      r.dataset.which = which;
    }
  }
  drawCaret();
}
let OKTIP = '';
function chosenCell(ms){
  // [measure, staff] of the selection
  if (MSEL && MSEL.length === 1) return MSEL[0];
  if (!SELS.length) return null;
  const g = document.getElementById(SELS[SELS.length-1]);
  const st = g && g.closest('g.staff'), m = st && st.closest('g.measure');
  return m ? [ms.indexOf(m), stavesOf(m).indexOf(st)] : null;
}
function okPlace(st){
  // row of the ✓ buttons, just under the frame of the staff: its height, size of a button, x of the last one
  const r = frameRect(st, st.getBBox()), gap = r.f ? r.f.gap : 180, s = gap * 2.6;
  return {gap, s, y: r.y + r.height + gap * 0.3, right: r.x + r.width - s};
}
function okButton(st, place, x, tip){
  const {gap, s} = place;
  let y = place.y;   // lower under a low note
  st.querySelectorAll('g.notehead').forEach(n => { const b = n.getBBox();
    if (b.x < x + s && b.x + b.width > x) y = Math.max(y, b.y + b.height + gap * 0.3); });
  const g = document.createElementNS(NS, 'g'); g.setAttribute('class', 'okbtn');
  const tt = document.createElementNS(NS, 'title'); tt.textContent = tip; g.appendChild(tt);
  const q = document.createElementNS(NS, 'rect');
  q.setAttribute('x', x); q.setAttribute('y', y); q.setAttribute('width', s); q.setAttribute('height', s);
  q.setAttribute('rx', gap * 0.6); g.appendChild(q);
  const p = document.createElementNS(NS, 'path');
  p.setAttribute('d', `M${x + s*.24} ${y + s*.53}L${x + s*.43} ${y + s*.72}L${x + s*.77} ${y + s*.3}`);
  p.setAttribute('stroke-width', gap * 0.34); g.appendChild(p);
  // over the lyrics and the staves below, with the coordinates of its own staff
  const root = st.closest('g.page-margin') || st, m = root.getScreenCTM().inverse().multiply(st.getScreenCTM());
  g.setAttribute('transform', `matrix(${m.a} ${m.b} ${m.c} ${m.d} ${m.e} ${m.f})`);
  g._st = st;
  root.appendChild(g);
  return g;
}
// ---- accidentals that differ between parts: a line joins the notes concerned. Errors that can be accepted: ✓ on the
// measure under the mouse and on the chosen one
let LINKS = [], LINKTIP = '', LSTAVES = new Map(), OKSTAVES = new Map(), HOT = null;
// LSTAVES: staff → [{key, note, line}]; OKSTAVES: staff with an error that can be declared correct → [measure, staff]
function drawLinks(){
  document.querySelectorAll('g.acclink').forEach(g => g.remove());
  LSTAVES = new Map(); OKSTAVES = new Map();
  const ms = measures();
  for (const [mi, si, c, lbls, ids, ok] of BAD) { const st = ok && ms[mi] && stavesOf(ms[mi])[si];
    if (st) OKSTAVES.set(st, [mi, si]); }
  // reads first, writes afterwards (see applyDecorations)
  const lines = [];
  for (const l of LINKS) {
    const notes = l.ids.map(id => document.getElementById(id)).filter(Boolean);
    if (!notes.length) continue;
    const root = notes[0].closest('g.page-margin'), ctm = root && root.getScreenCTM(); if (!ctm) continue;
    const inv = ctm.inverse();
    const pts = notes.map(n => { const r = (n.querySelector('g.notehead') || n).getBoundingClientRect();
      return new DOMPoint(r.left + r.width / 2, r.top + r.height / 2).matrixTransform(inv); }).sort((a, b) => a.y - b.y);
    lines.push([l.key, notes, root, pts]);
  }
  for (const [key, notes, root, pts] of lines) {
    // behind the notes; outside the measures, whose children follow their staff (alignChunk)
    const g = document.createElementNS(NS, 'g'); g.setAttribute('class', 'acclink');
    if (pts.length > 1) {
      const p = document.createElementNS(NS, 'path');
      p.setAttribute('d', 'M' + pts.map(q => q.x.toFixed(0) + ' ' + q.y.toFixed(0)).join('L'));
      p.setAttribute('stroke-width', 50); g.appendChild(p);
    }
    root.insertBefore(g, root.firstChild);
    for (const n of notes) {
      const st = n.closest('g.staff'), a = LSTAVES.get(st) || [];
      if (!a.some(x => x.key === key)) a.push({key, note: n, line: g});
      LSTAVES.set(st, a);
    }
  }
  drawOkButtons();
}
function drawOkButtons(){
  // small ✓ under the staff (no note hidden): "measure correct" at the lower right corner, and one under each note
  // joined by a line
  document.querySelectorAll('g.okbtn').forEach(g => g.remove());
  document.querySelectorAll('g.acclink.hot').forEach(g => g.classList.remove('hot'));
  if (!LSTAVES.size && !OKSTAVES.size) return;
  const ms = measures(), c = chosenCell(ms), m = c && ms[c[0]];
  for (const st of new Set([HOT, m && stavesOf(m)[c[1]]])) {
    const cell = OKSTAVES.get(st), links = LSTAVES.get(st) || [];
    if (!cell && !links.length) continue;
    const place = okPlace(st);
    let free = Infinity;   // from right to left, side by side
    if (cell) {
      const g = okButton(st, place, place.right, OKTIP);
      g.dataset.mi = cell[0]; g.dataset.si = cell[1];
      free = place.right - place.s * 1.2;
    }
    const todo = links.map(l => { const b = (l.note.querySelector('g.notehead') || l.note).getBBox();
      return [b.x + b.width / 2 - place.s / 2, l]; }).sort((a, b) => b[0] - a[0]);
    for (const [x, l] of todo) {
      const at = Math.min(x, free); free = at - place.s * 1.2;
      okButton(st, place, at, LINKTIP).dataset.key = l.key;
      l.line.classList.add('hot');
    }
  }
}
function okStaffAt(ev){
  // staff with an error to accept under the mouse
  for (const g of document.querySelectorAll('g.okbtn')) {   // (on the way to its ✓ or on it)
    const r = g.getBoundingClientRect();
    if (g._st === HOT && ev.clientX > r.left - 6 && ev.clientX < r.right + 6 && ev.clientY > r.top - 14 &&
        ev.clientY < r.bottom + 4) return HOT;
  }
  const all = new Set([...LSTAVES.keys(), ...OKSTAVES.keys()]);
  const own = ev.target.closest && ev.target.closest('g.staff');
  if (own) return all.has(own) ? own : null;
  let best = null, bd = Infinity;
  for (const st of all) {
    // (as far as its highest and lowest notes)
    const r = st.getBoundingClientRect();
    if (ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom) continue;
    const f = staffFrame(st); if (!f) continue;
    const d = Math.abs(svgPoint(st, ev).y - (f.top + f.bot) / 2);
    if (d < bd) { bd = d; best = st; }
  }
  return best;
}
document.addEventListener('mousemove', ev => {
  if (ev.buttons || (!LSTAVES.size && !OKSTAVES.size && !HOT)) return;
  const st = okStaffAt(ev);
  if (st !== HOT) { HOT = st; drawOkButtons(); }
});
document.documentElement.addEventListener('mouseleave', () => { if (HOT) { HOT = null; drawOkButtons(); } });
function markStaff(m, si, cls){
  if(!m) return;
  const st = stavesOf(m)[si]; if(!st) return;
  const b = st.getBBox();
  addRect(st, {x: b.x-60, y: b.y-60, width: b.width+120, height: b.height+120}, cls, true);
}
function staffLines(st){
  return Array.from(st.querySelectorAll(':scope > path')).map(p => {
    const m = /M\s*([-\d.]+)[ ,]([-\d.]+)/.exec(p.getAttribute('d')||''); return m ? parseFloat(m[2]) : null;
  }).filter(v => v !== null).sort((a,b)=>a-b);
}
function drawCaret(){
  // insert-mode cursor: after the element, or at the start of the measure
  if (!CARET) return;
  let st = null, x = null;
  if (CARET.id) {
    const g = document.getElementById(CARET.id); if (!g) return;
    st = g.closest('g.staff'); const b = g.getBBox(); x = b.x + b.width + 70;
  } else if (CARET.mi !== undefined) {
    const m = measures()[CARET.mi]; if (!m) return; st = stavesOf(m)[CARET.si]; if (!st) return;
    const ls = st.querySelectorAll('g.note, g.rest, g.mRest');
    if (ls.length) { const b = ls[0].getBBox(); x = b.x - 90; } else { const b = st.getBBox(); x = b.x + 300; }
  }
  if (!st) return;
  const lines = staffLines(st); if (!lines.length) return;
  const top = lines[0], bot = lines[lines.length-1];
  addRect(st, {x: x, y: top - 180, width: 34, height: bot - top + 360}, 'caret blink', false);
}
function setBad(bad, links){ BAD = bad; LINKS = links || []; applyDecorations(); }
function setVoices(v){ VOICES = v; applyDecorations(); }
function setMeasureSel(ms){ MSEL = ms; applyDecorations(); }
function setBarSel(mi){ BSEL = mi; applyDecorations(); }
function setCaret(c){ CARET = c; applyDecorations(); }
function setInsertMode(on, rest){
  INSERT = !!on; GHOST_REST = !!rest;
  document.body.classList.toggle('inserting', INSERT);
  if (!INSERT) removeGhost();
}
function setPlacing(on){ document.body.classList.toggle('placing', !!on); }
function removeGhost(){ document.querySelectorAll('g.ghost').forEach(g => g.remove()); }
function drawGhost(ev){
  // greyed ghost note at the cursor position (insert mode)
  removeGhost();
  const st = staffAt(ev); if (!st) return;
  const lines = staffLines(st); if (lines.length < 2) return;
  const top = lines[0], bot = lines[lines.length-1], gap = (bot - top) / 4;
  const sp = staffPos(st, ev); if (!sp) return;
  const pos = Math.max(-8, Math.min(16, sp.pos));
  const y = bot - pos * gap / 2, x = sp.x;
  const g = document.createElementNS(NS, 'g'); g.setAttribute('class', 'ghost');
  const col = 'rgba(70,90,120,0.55)';
  if (GHOST_REST) {
    const r = document.createElementNS(NS, 'rect');
    r.setAttribute('x', x - gap*0.35); r.setAttribute('y', top + gap*1.2); r.setAttribute('width', gap*0.7);
    r.setAttribute('height', gap*1.6); r.setAttribute('fill', col); g.appendChild(r);
  } else {
    const ledger = p => { const l = document.createElementNS(NS, 'line');
      const yy = bot - p * gap / 2; l.setAttribute('x1', x - gap*0.95); l.setAttribute('x2', x + gap*0.95);
      l.setAttribute('y1', yy); l.setAttribute('y2', yy); l.setAttribute('stroke', col); l.setAttribute('stroke-width', gap*0.12);
      g.appendChild(l); };
    for (let p = -2; p >= pos; p -= 2) ledger(p);
    for (let p = 10; p <= pos; p += 2) ledger(p);
    const e = document.createElementNS(NS, 'ellipse');
    e.setAttribute('cx', x); e.setAttribute('cy', y); e.setAttribute('rx', gap*0.62); e.setAttribute('ry', gap*0.45);
    e.setAttribute('transform', 'rotate(-20 ' + x + ' ' + y + ')'); e.setAttribute('fill', col);
    g.appendChild(e);
  }
  st.appendChild(g);
}
document.addEventListener('mousemove', ev => { if (INSERT) drawGhost(ev); });
document.addEventListener('mouseleave', () => removeGhost());
function setSelection(s){
  // s: {ids:[...], tuplet:{tid, ids}, attr:{cls, mi, si}, dir:{...}}
  SELS = s.ids || []; TSEL = s.tuplet || null; ASEL = s.attr || null; DSEL = s.dir || null; DSELS = s.dirs || null;
  SPSEL = s.spanner || null; LSEL = (s.part === undefined) ? null : s.part;
  KSEL = s.marks || null; ESEL = s.eclef || null;
  applyDecorations();
  if (s.scroll && SELS.length) {
    const g = document.getElementById(SELS[SELS.length-1]);
    // pages side by side: the measure may be hidden on the side, at the same height
    if (g) { const r = g.getBoundingClientRect();
      if (r.top < 60 || r.bottom > window.innerHeight - 60 || r.left < 20 || r.right > window.innerWidth - 20)
        g.scrollIntoView({block:'center', inline:'center'}); }
  }
}
function select(id, scroll){ setSelection({ids: id ? [id] : [], scroll: scroll}); }
// playback followed on the score. PLAYSYS: system being played; PLAYFRAC: height of the view in a system taller
// than it (0: its top, 1: its bottom); PLAYED: elements already heard
let PLAYSYS = null, PLAYFRAC = null, PLAYED = new Set();
function playStart(){ PLAYSYS = null; PLAYFRAC = null; PLAYED = new Set(); }
function play(ids){
  document.querySelectorAll('g.play').forEach(g => g.classList.remove('play'));
  const W=window.innerWidth, H=window.innerHeight, m=40;
  // height of the view in the system being played, noted at each call: a page turn replaces the system
  const room = r => r.height - (H - 2*m);
  const old = PLAYSYS && PLAYSYS.isConnected ? PLAYSYS.getBoundingClientRect() : null;
  if (old && room(old) > 0) PLAYFRAC = Math.max(0, Math.min(1, (m - old.top) / room(old)));
  const fresh = [], now = new Set();
  for (const id of ids){ const g=document.getElementById(id); if(!g) continue;
    g.classList.add('play'); now.add(g); if (!PLAYED.has(g)) fresh.push(g); }
  PLAYED = now;
  // only the notes that start move the view: a long note begun further to the left would bring it back
  const first = fresh.find(g => g.closest('g.system'));
  if (!first) return;
  const sys = first.closest('g.system'), sr = sys.getBoundingClientRect();
  let L=1e9, R=0, T=1e9, B=-1e9;
  for (const g of fresh){ if (g.closest('g.system') !== sys) continue; const r=g.getBoundingClientRect();
    if (!r.width && !r.height) continue;
    if (r.left < L) { L=r.left; R=r.right; }
    T=Math.min(T,r.top); B=Math.max(B,r.bottom); }
  if (L > W*1e4) return;
  let dx=0, dy=0;
  if (L < m || R > W-m) dx = L - W*0.2;
  // vertically: nothing moves within a system, even if the instruments heard are out of view (a full score
  // taller than the view went up and down at each reply between instruments). The next system is shown at the
  // same height as the one that ends: the staves being watched stay in view
  const turned = sys !== PLAYSYS;
  if (turned) {
    const beside = old && Math.abs(old.top - sr.top) < Math.min(old.height, sr.height) / 2;   // single line
    if (beside) dy = 0;
    else if (room(sr) <= 0) { if (sr.top < m || sr.bottom > H - m) dy = sr.top - (H - sr.height) / 2; }
    else if (PLAYFRAC !== null) dy = sr.top - m + PLAYFRAC * room(sr);
    else if (B < m || T > H - m) dy = T - m*2;     // start of the playback: the notes heard are shown
    PLAYSYS = sys;
  }
  if (dx || dy) window.scrollBy(dx, dy);
  if (turned && PROG_SCROLL !== Infinity) {        // the original follows, even just after an engraving
    PROG_SCROLL = 0; window.dispatchEvent(new Event('scroll')); }
}
function svgPoint(el, ev){
  const svg = el.ownerSVGElement; const pt = svg.createSVGPoint();
  pt.x = ev.clientX; pt.y = ev.clientY;
  return pt.matrixTransform(el.getScreenCTM().inverse());
}
function staffPos(st, ev){
  // vertical position of the click in half staff spaces above the bottom line
  const lines = staffLines(st);
  if (!lines.length) return null;
  const p = svgPoint(st, ev);
  let top = lines[0], bot = lines[lines.length-1];
  if (lines.length === 1) { top = lines[0] - 360; bot = lines[0] + 360; }
  return {pos: Math.round((bot - p.y) / ((bot - top) / 8)), x: p.x};
}
function elementBefore(st, x){
  let best = null, bx = -1e9;
  st.querySelectorAll('g.note, g.rest, g.mRest').forEach(g => {
    const b = g.getBBox(); const cx = b.x + b.width/2;
    if (cx < x && cx > bx) { bx = cx; best = g.id; }
  });
  return best;
}
function elementNear(st, x){
  // closest note or rest (dynamic copied by Alt+click)
  let best = null, bd = 1e12;
  st.querySelectorAll('g.note, g.rest').forEach(g => {
    if (g.closest('g.chord') && g.closest('g.chord').querySelector('g.note') !== g) return;
    const b = g.getBBox(); const d = Math.abs(b.x + b.width/2 - x);
    if (d < bd) { bd = d; best = g.id; }
  });
  return best;
}
function staffAt(ev){
  // staff under the click, even in the white space (with a margin)
  const t = ev.target.closest ? ev.target.closest('g.staff') : null;
  if (t) return t;
  for (const s of document.querySelectorAll('g.staff')) {
    const r = s.getBoundingClientRect();
    if (ev.clientX >= r.left - 4 && ev.clientX <= r.right + 4 && ev.clientY >= r.top - 12 && ev.clientY <= r.bottom + 12) return s;
  }
  return null;
}
function nearestElement(st, ev){
  const p = svgPoint(st, ev);
  let best = null, bd = 1e9;
  st.querySelectorAll('g.note, g.rest, g.mRest').forEach(g => {
    const b = g.getBBox();
    const dx = Math.max(b.x - p.x, 0, p.x - (b.x + b.width));
    const dy = Math.max(b.y - p.y, 0, p.y - (b.y + b.height));
    const dd = Math.hypot(dx, dy);
    if (dd < bd) { bd = dd; best = g.id; }
  });
  return bd <= 160 ? best : null;
}
function noteTarget(ev){
  let g = ev.target.closest('g.note, g.rest, g.mRest');
  if(!g){ const ch = ev.target.closest('g.chord'); if (ch) g = ch.querySelector('g.note'); }
  return g;
}
function voltaMeasure(g){
  // measure (index) of a volta bracket: Verovio puts the bracket in an empty group just before
  // the first measure of the volta, not around its measures; on the following systems, the
  // continuation refers to that group (class "id-…")
  let en = g.closest('g.ending'); if (!en) return -1;
  const ref = Array.from(en.classList).find(c => c.startsWith('id-'));
  if (ref) en = document.getElementById(ref.slice(3)) || en;
  let m = en.nextElementSibling;
  while (m && !m.matches('g.measure')) m = m.nextElementSibling;
  // start not engraved: first measure of the system (the editor goes back to the start)
  if (!m) { const sys = en.closest('g.system'); m = sys && sys.querySelector('g.measure'); }
  return m ? measures().indexOf(m) : -1;
}
function voltaHit(g){
  const mi = g ? voltaMeasure(g) : -1;
  return mi < 0 ? null : {type: 'mark', info: {kind: 'volta', mi: mi}};
}
function markInfo(mk){
  // trill, mordent: starting note; breath mark, caesura: note just before, same staff
  const kind = ['trill','mordent','breath','caesura','fermata'].find(c => mk.classList.contains(c));
  if (mk.dataset.startid) return {kind: kind, id: mk.dataset.startid.slice(1)};
  const m = mk.closest('g.measure'); if (!m) return {kind: kind, id: ''};
  const b = mk.getBBox(); const cy = b.y + b.height / 2;
  let st = null, sd = 1e12;
  stavesOf(m).forEach(s => { const sb = s.getBBox(); const d = Math.abs(sb.y + sb.height / 2 - cy); if (d < sd) { sd = d; st = s; } });
  if (kind === 'fermata') {
    // fermata: centred over its note or rest (whole-measure rest included)
    const cx = b.x + b.width / 2; let fb = null, fd = 1e12;
    (st || m).querySelectorAll('g.note, g.rest, g.mRest').forEach(n => {
      if (n.closest('g.chord') && n.closest('g.chord').querySelector('g.note') !== n) return;
      const nb = n.getBBox(); const d = Math.abs(nb.x + nb.width / 2 - cx); if (d < fd) { fd = d; fb = n; } });
    return {kind: kind, id: fb ? fb.id : ''};
  }
  let best = null, bx = -1e12;
  (st || m).querySelectorAll('g.note, g.rest').forEach(n => { const nb = n.getBBox();
    if (nb.x <= b.x + 2 && nb.x > bx) { bx = nb.x; best = n; } });
  return {kind: kind, id: best ? best.id : ''};
}
function measureStaff(el){
  const m = el.closest('g.measure'); const st = el.closest('g.staff');
  if (!m) return null;
  return {mi: measures().indexOf(m), si: st ? stavesOf(m).indexOf(st) : 0};
}
function tupletInfo(tg){
  // notes covered by the tuplet bracket / number
  const st = tg.closest('g.staff'); if (!st) return null;
  const b = tg.getBBox();
  const ids = [];
  // notes contained in the tuplet (Verovio nests them): not those of the neighbouring group
  tg.querySelectorAll('g.note, g.rest').forEach(g => {
    if (g.closest('g.chord') && g.closest('g.chord').querySelector('g.note') !== g) return;
    ids.push(g.id); });
  if (ids.length) return {tid: tg.id, ids: ids};
  st.querySelectorAll('g.note, g.rest').forEach(g => {
    if (g.closest('g.chord') && g.closest('g.chord').querySelector('g.note') !== g) return;
    const nb = g.getBBox(); const cx = nb.x + nb.width/2;
    if (cx >= b.x - 120 && cx <= b.x + b.width + 120) ids.push(g.id);
  });
  return {tid: tg.id, ids: ids};
}
const DIR_CLS = ['dir','dynam','hairpin','tempo','octave','reh'];
function dirStaff(g, staves){
  // part of a marking: its staff (data-staff), otherwise the closest staff
  const n = parseInt(g.getAttribute('data-staff'));
  if (n > 0) return partOf(n, g.closest('g.measure'));
  const b = g.getBBox(); const cy = b.y + b.height/2; let bi = 0, bd = 1e12;
  staves.forEach((s, i) => { const sb = s.getBBox(); const d = Math.abs(sb.y + sb.height/2 - cy); if (d < bd) { bd = d; bi = i; } });
  return bi;
}
function dirInfo(dg){
  // measure, staff, category and rank of the marking in the measure
  const m = dg.closest('g.measure'); if (!m) return null;
  const cls = DIR_CLS.find(c => dg.classList.contains(c));
  const staves = stavesOf(m);
  const near = g => dirStaff(g, staves);
  const si = near(dg);
  const same = Array.from(m.querySelectorAll(':scope > g.' + cls)).filter(g => near(g) === si);
  return {mi: measures().indexOf(m), si: si, cls: cls, k: same.indexOf(dg)};
}
function anchorLine(g, d){
  // attachment line (like MuseScore): from the marking to its note, or to the start
  // of the measure
  const pm = g.closest('g.page-margin'); if (!pm) return;
  const b = g.getBBox();
  let tx, ty;
  const tgt = d.anchor ? document.getElementById(d.anchor) : null;
  if (tgt) {
    const nb = (tgt.querySelector('g.notehead') || tgt).getBBox();
    tx = nb.x + nb.width / 2; ty = (b.y > nb.y) ? nb.y + nb.height : nb.y;
  } else {
    const m = measures()[d.mi]; const st = m && stavesOf(m)[d.si || 0]; if (!st) return;
    const lx = lineX(st); if (!lx) return;
    const sb = st.getBBox(); tx = lx[0] + 60; ty = (b.y > sb.y + sb.height / 2) ? sb.y + sb.height : sb.y;
  }
  const fx = b.x + Math.min(b.width / 2, 120), fy = (b.y > ty) ? b.y : b.y + b.height;
  const ln = document.createElementNS(NS, 'path');
  ln.setAttribute('d', `M${fx} ${fy} L${tx} ${ty}`);
  ln.setAttribute('class', 'anchorline');
  ln.setAttribute('stroke', '#f07c00'); ln.setAttribute('stroke-width', '32');
  ln.setAttribute('stroke-dasharray', '70 45'); ln.setAttribute('fill', 'none');
  ln.style.pointerEvents = 'none';
  pm.appendChild(ln);
  const dot = document.createElementNS(NS, 'circle');
  dot.setAttribute('cx', tx); dot.setAttribute('cy', ty); dot.setAttribute('r', '60');
  dot.setAttribute('fill', '#f07c00'); dot.setAttribute('class', 'anchorline'); dot.style.pointerEvents = 'none';
  pm.appendChild(dot);
}
function findDir(d){
  const m = measures()[d.mi]; if (!m) return null;
  const staves = stavesOf(m);
  const near = g => dirStaff(g, staves);
  const same = Array.from(m.querySelectorAll(':scope > g.' + d.cls)).filter(g => near(g) === d.si);
  return same[d.k] || null;
}
function hitBox(ev, selector, pad){
  // element whose rectangle contains the click (key signature: click between two accidentals);
  // several candidates: the closest to the click
  const own = ev.target && ev.target.closest && ev.target.closest(selector);
  if (own) return own;
  let best = null, bd = 1e12;
  for (const g of document.querySelectorAll(selector)) {
    const r = g.getBoundingClientRect();
    if (ev.clientX >= r.left - pad && ev.clientX <= r.right + pad && ev.clientY >= r.top - pad && ev.clientY <= r.bottom + pad) {
      const d = Math.hypot(ev.clientX - (r.left + r.right) / 2, ev.clientY - (r.top + r.bottom) / 2);
      if (d < bd) { bd = d; best = g; }
    }
  }
  return best;
}
function labelStaff(lg, top){
  // staff (index in the system) designated by an instrument name: the vertically closest one
  // (group sign: the top staff of the group)
  const sys = lg.closest('g.system'); if (!sys) return 0;
  const m = sys.querySelector('g.measure'); if (!m) return 0;
  const b = lg.getBBox(); const cy = top ? b.y + 0.15 * Math.min(b.height, 2000) : b.y + b.height / 2;
  let bi = 0, bd = 1e12;
  stavesOf(m).forEach((st, i) => { const sb = st.getBBox(); const d = Math.abs(sb.y + sb.height / 2 - cy); if (d < bd) { bd = d; bi = i; } });
  return bi;
}
function labelMeasure(t){
  // first measure (model index) of the system of an instrument name
  const lg = t.closest && (t.closest('g.label, g.labelAbbr') || t.closest('g.system'));
  const sys = lg && lg.closest('g.system'); if (!sys) return -1;
  const m = sys.querySelector('g.measure'); return m ? measures().indexOf(m) : -1;
}
function clefBefore(el){
  // clef change drawn in the layer just before a note / chord / rest (middle of the measure)
  const ly = el && el.closest('g.layer'); if (!ly) return null;
  let best = null;
  ly.querySelectorAll('g.clef').forEach(c => {
    if (c.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING) best = c; });
  return best;
}
function clefNext(ag){
  // note / chord / rest that follows a clef drawn in a layer (its id), or null
  let s = ag.nextElementSibling;
  while (s) {
    // (the notes and rests carry the identifiers of the model, not the chords)
    if (s.matches && s.matches('g.note, g.rest, g.mRest')) return s.id || null;
    const q = s.querySelector && s.querySelector('g.note, g.rest');
    if (q) return q.id || null;
    if (s.matches && s.matches('g.clef')) return null;
    s = s.nextElementSibling;
  }
  return null;
}
function classify(ev){
  // object under the click
  let t = ev.target;
  // line or number of a volta: nothing else is as close to the click
  const vb = t.closest && t.closest('g.voltaBracket');
  if (vb && vb !== t) { const v = voltaHit(vb); if (v) return v; }
  if (!(t.closest && (t.closest('g.note, g.rest, g.mRest, g.chord') || (t.classList && t.classList.contains('bhit'))))) {
    const h = hitBox(ev, 'g.grpSym, g.keySig, g.meterSig, g.clef, g.tupletNum, g.tupletBracket, g.dir, g.reh, g.dynam, g.hairpin, g.tempo, g.octave, g.multiRest, g.mRpt, g.mRpt2, g.multiRpt, g.syl, g.trill, g.mordent, g.breath, g.caesura, g.fermata', 3);
    if (h) t = h.firstElementChild || h;
  }
  if (t.classList && t.classList.contains('bhit')) return {type: 'bar', mi: t.dataset.mi};
  const vg = t.closest && t.closest('g.verse');
  if (vg) { const ng = vg.closest('g.note');
    if (ng) { const vs = Array.from(ng.querySelectorAll(':scope > g.verse'));
      return {type: 'lyric', info: {id: ng.id, k: vs.indexOf(vg)}}; } }
  const gs = t.closest && t.closest('g.grpSym'); if (gs) return {type: 'group', si: labelStaff(gs, true)};
  const lg = t.closest && t.closest('g.label, g.labelAbbr'); if (lg) return {type: 'label', si: labelStaff(lg)};
  if (t.closest && t.closest('g.pgHead, g.pgFoot')) return {type: 'head'};
  const mr = t.closest && t.closest('g.multiRest');
  if (mr) { const ms = measureStaff(mr); if (ms) return {type: 'mrest', mi: ms.mi, si: ms.si}; }
  // measure repeat sign: the measure (or the two measures) it replaces
  const rp = t.closest && t.closest('g.mRpt, g.mRpt2, g.multiRpt');
  if (rp) { const ms = measureStaff(rp); if (ms) return {type: 'mrpt', mi: ms.mi, si: ms.si}; }
  // tuplet: only its number or its bracket (the notes are nested in the tuplet)
  const tm = t.closest('g.tupletNum, g.tupletBracket');
  const tg = tm && tm.closest('g.tuplet'); if (tg) return {type: 'tuplet', info: tupletInfo(tg)};
  const ag = t.closest('g.keySig, g.meterSig, g.clef');
  if (ag) { const ms = measureStaff(ag); const cls = ['keySig','meterSig','clef'].find(c => ag.classList.contains(c));
    // a clef drawn in a layer is a clef change, placed before the barline:
    // it belongs to the next measure
    return {type: 'attr', info: {kind: {keySig:'key', meterSig:'time', clef:'clef'}[cls], cls: cls, mi: ms.mi, si: ms.si,
            inlayer: !!ag.closest('g.layer'), next: ag.closest('g.layer') ? clefNext(ag) : null}}; }
  const mk = t.closest && t.closest('g.trill, g.mordent, g.breath, g.caesura, g.fermata');
  if (mk) return {type: 'mark', info: markInfo(mk)};
  const dg = t.closest(DIR_CLS.map(c => 'g.' + c).join(', '));
  if (dg) return {type: 'dir', info: dirInfo(dg)};
  const g = noteTarget(ev); if (g) return {type: 'note', id: g.id};
  const sg = t.closest && t.closest('g.slur, g.tie');
  if (sg && sg.dataset.startid && sg.dataset.endid)
    return {type: 'spanner', info: {kind: sg.classList.contains('tie') ? 'tie' : 'slur',
            start: sg.dataset.startid.slice(1), end: sg.dataset.endid.slice(1)}};
  // inside a volta bracket, or very close to its line
  const vh = voltaHit(hitBox(ev, 'g.voltaBracket', 3)); if (vh) return vh;
  const st = staffAt(ev);
  if (st) { const nid = nearestElement(st, ev); if (nid) return {type: 'note', id: nid};
    const m = st.closest('g.measure'); return {type: 'blank', mi: measures().indexOf(m), si: stavesOf(m).indexOf(st), st: st}; }
  return {type: 'none'};
}
document.addEventListener('contextmenu', ev => {
  ev.preventDefault();
  const c = classify(ev);
  if (c.type === 'bar') send('barcontext', c.mi);
  else if (c.type === 'tuplet') send('tupcontext', JSON.stringify(c.info));
  else if (c.type === 'attr') send('attrcontext', JSON.stringify(c.info));
  else if (c.type === 'mark') send('markcontext', JSON.stringify(c.info));
  else if (c.type === 'dir') send('dircontext', JSON.stringify(c.info));
  else if (c.type === 'note') send('context', c.id);
  else if (c.type === 'lyric') send('lyricedit', JSON.stringify(c.info));
  else if (c.type === 'spanner') send('spancontext', JSON.stringify(c.info));
  else if (c.type === 'label') send('partcontext', c.si + ',' + labelMeasure(ev.target));
  else if (c.type === 'group') send('groupedit', c.si);
  else if (c.type === 'head') send('headedit', '');
  else if (c.type === 'mrest') send('mrestedit', c.mi + ',' + c.si);
  else if (c.type === 'blank' || c.type === 'mrpt') send('measurecontext', c.mi + ',' + c.si);
  else send('context', '');
});
let DRAG = null;
function noteNear(hg, x){
  // closest note in x, on the staff of the hairpin / slur, in the same system
  const sys = hg.closest('g.system'); if (!sys) return null;
  const hb = hg.getBBox(); const cy = hb.y + hb.height / 2;
  let si = 0, bd = 1e12;
  const m0 = hg.closest('g.measure') || sys.querySelector('g.measure');
  stavesOf(m0).forEach((st, i) => { const sb = st.getBBox(); const d = Math.abs(sb.y + sb.height / 2 - cy); if (d < bd) { bd = d; si = i; } });
  let best = null, bx = 1e12;
  sys.querySelectorAll('g.measure').forEach(m => {
    const st = stavesOf(m)[si]; if (!st) return;
    st.querySelectorAll('g.note, g.rest').forEach(g => {
      if (g.closest('g.chord') && g.closest('g.chord').querySelector('g.note') !== g) return;
      const b = g.getBBox(); const d = Math.abs(b.x + b.width / 2 - x);
      if (d < bx) { bx = d; best = g.id; }
    });
  });
  return best;
}
document.addEventListener('mousemove', ev => {
  if (!DRAG) return;
  const p = svgPoint(DRAG.r, ev);
  DRAG.r.setAttribute('x', p.x - DRAG.sz / 2);
});
document.addEventListener('mouseup', ev => {
  if (!DRAG) return;
  const d = DRAG; DRAG = null;
  const p = svgPoint(d.r, ev);
  const id = noteNear(d.hg, p.x);
  if (id) send('spanmove', JSON.stringify({which: d.which, id: id}));
});
document.addEventListener('mousedown', ev => {
  if (ev.button !== 0) return;
  const okb = ev.target.closest && ev.target.closest('g.okbtn');
  if (okb) { if (okb.dataset.key) send('accidentalsok', okb.dataset.key);
             else send('measureok', okb.dataset.mi + ',' + okb.dataset.si);
             ev.preventDefault(); ev.stopPropagation(); return; }
  if (ev.target.classList && ev.target.classList.contains('handle')) {
    let hg = null;
    if (DSEL && DSEL.cls === 'hairpin') hg = findDir(DSEL);
    if (SPSEL) hg = document.querySelector('g.slur.ssel');
    if (hg) DRAG = {r: ev.target, which: ev.target.dataset.which, hg: hg, sz: 110};
    ev.preventDefault(); return;
  }
  if (ev.altKey) {
    const st = staffAt(ev); const m = st && st.closest('g.measure');
    if (st && m) {
      const sp = staffPos(st, ev);
      if (sp) send('altclick', JSON.stringify({mi: measures().indexOf(m), si: stavesOf(m).indexOf(st), pos: sp.pos,
                                               after: elementBefore(st, sp.x), near: elementNear(st, sp.x)}));
    }
    ev.preventDefault(); return;
  }
  if (INSERT && !ev.ctrlKey && !ev.shiftKey) {
    // insert mode: the note (or rest) is placed at the clicked location
    const st = staffAt(ev); const m = st && st.closest('g.measure');
    if (st && m) {
      const sp = staffPos(st, ev);
      if (sp) send('insclick', JSON.stringify({mi: measures().indexOf(m), si: stavesOf(m).indexOf(st), pos: sp.pos,
                                               after: elementBefore(st, sp.x)}));
      ev.preventDefault(); return;
    }
  }
  const c = classify(ev);
  if (c.type === 'bar') { send('barline', c.mi); ev.preventDefault(); return; }
  if (c.type === 'tuplet') { send('tuplet', JSON.stringify(c.info)); ev.preventDefault(); return; }
  if (c.type === 'attr') { send('attr', JSON.stringify(c.info)); ev.preventDefault(); return; }
  if (c.type === 'mark') { send('marksel', JSON.stringify(c.info)); ev.preventDefault(); return; }
  if (c.type === 'dir') { send('dirsel', JSON.stringify(Object.assign({}, c.info, {ctrl: !!(ev.ctrlKey || ev.metaKey)})));
                          ev.preventDefault(); return; }
  if (c.type === 'spanner') { send('spanner', JSON.stringify(c.info)); ev.preventDefault(); return; }
  if (c.type === 'label') { send('partsel', c.si); ev.preventDefault(); return; }
  if (c.type === 'group') { send('groupedit', c.si); ev.preventDefault(); return; }
  if (c.type === 'head') { send('select', ''); ev.preventDefault(); return; }
  if (c.type === 'mrest') { send(ev.shiftKey ? 'shiftmeasure' : 'measure', c.mi + ',' + c.si); ev.preventDefault(); return; }
  if (c.type === 'mrpt') { send(ev.ctrlKey || ev.metaKey ? 'ctrlmeasure' : (ev.shiftKey ? 'shiftmeasure' : 'rptmeasure'),
                                c.mi + ',' + c.si); ev.preventDefault(); return; }
  if (c.type === 'lyric') { send('lyricsel', JSON.stringify(c.info)); ev.preventDefault(); return; }
  if (c.type === 'note') {
    send(ev.ctrlKey || ev.metaKey ? 'ctrlselect' : (ev.shiftKey ? 'shiftselect' : 'select'), c.id);
    ev.preventDefault(); return;
  }
  if (c.type === 'blank' && (ev.ctrlKey || ev.metaKey)) { send('ctrlmeasure', c.mi + ',' + c.si); ev.preventDefault(); return; }
  if (ev.shiftKey && !ev.ctrlKey && (c.type === 'blank' || c.type === 'none' || !c.type)) {
    // Shift+drag: selection rectangle (simple Shift+click: range of measures)
    RECT = {x: ev.clientX, y: ev.clientY, c: c, el: null};
    ev.preventDefault(); return;
  }
  if (!ev.ctrlKey && !ev.shiftKey) {
    // empty area: dragging moves the score (hand); simple click: deselection
    PAN = {x: ev.clientX, y: ev.clientY, sx: window.scrollX, sy: window.scrollY, moved: false};
    ev.preventDefault();
  }
});
let PAN = null, RECT = null;
document.addEventListener('mousemove', ev => {
  if (!RECT) return;
  if (!(ev.buttons & 1)) { endRect(ev); return; }
  if (!RECT.el && Math.abs(ev.clientX - RECT.x) + Math.abs(ev.clientY - RECT.y) < 5) return;
  if (!RECT.el) {
    RECT.el = document.createElement('div');
    RECT.el.style.cssText = 'position:fixed;border:1px dashed #1e88e5;background:rgba(30,136,229,0.12);z-index:50;pointer-events:none';
    document.body.appendChild(RECT.el);
  }
  const x0 = Math.min(RECT.x, ev.clientX), y0 = Math.min(RECT.y, ev.clientY);
  Object.assign(RECT.el.style, {left: x0 + 'px', top: y0 + 'px', width: Math.abs(ev.clientX - RECT.x) + 'px',
                                height: Math.abs(ev.clientY - RECT.y) + 'px'});
});
function endRect(ev){
  const r = RECT; RECT = null;
  if (!r) return;
  if (!r.el) {
    if (r.c && r.c.type === 'blank') send('shiftmeasure', r.c.mi + ',' + r.c.si);
    return;
  }
  const x0 = Math.min(r.x, ev.clientX), x1 = Math.max(r.x, ev.clientX);
  const y0 = Math.min(r.y, ev.clientY), y1 = Math.max(r.y, ev.clientY);
  r.el.remove();
  const ids = [];
  document.querySelectorAll('g.note, g.rest').forEach(g => {
    const b = (g.querySelector('g.notehead') || g).getBoundingClientRect();
    if (b.right >= x0 && b.left <= x1 && b.bottom >= y0 && b.top <= y1) ids.push(g.id);
  });
  if (ids.length) { send('rectselect', JSON.stringify(ids)); return; }
  // no note in the rectangle: the dynamics and hairpins it contains
  const dirs = [];
  document.querySelectorAll('g.dynam, g.hairpin').forEach(g => {
    const b = g.getBoundingClientRect();
    if (b.right >= x0 && b.left <= x1 && b.bottom >= y0 && b.top <= y1) { const d = dirInfo(g); if (d) dirs.push(d); }
  });
  if (dirs.length) send('rectdirs', JSON.stringify(dirs));
}
document.addEventListener('mouseup', ev => { if (RECT) endRect(ev); });
document.addEventListener('mousemove', ev => {
  if (!PAN) return;
  if (!(ev.buttons & 1)) { PAN = null; document.body.style.cursor = ''; return; }
  const dx = ev.clientX - PAN.x, dy = ev.clientY - PAN.y;
  if (!PAN.moved && Math.abs(dx) + Math.abs(dy) < 5) return;
  PAN.moved = true; document.body.style.cursor = 'grabbing';
  window.scrollTo(PAN.sx - dx, PAN.sy - dy);
});
document.addEventListener('mouseup', ev => {
  if (!PAN) return;
  const p = PAN; PAN = null; document.body.style.cursor = '';
  if (!p.moved) send('select', '');
});
document.addEventListener('dblclick', ev => {
  const c = classify(ev);
  if (c.type === 'tuplet') send('tupedit', JSON.stringify(c.info));
  else if (c.type === 'attr') send('attredit', JSON.stringify(c.info));
  else if (c.type === 'dir') send('diredit', JSON.stringify(c.info));
  else if (c.type === 'head') send('headedit', '');
  else if (c.type === 'mrest') send('mrestedit', c.mi + ',' + c.si);
  else if (c.type === 'lyric') send('lyricedit', JSON.stringify(c.info));
  else if (c.type === 'note' && c.id && !INSERT) send('noteedit', c.id);   // note or rest: insert mode from it
  else if (c.type === 'blank') {
    // double-click outside the notes: selection of the measure (a simple click no longer selects it)
    const st = staffAt(ev); const m = st && st.closest('g.measure');
    if (st && m) send('measure', measures().indexOf(m)+','+stavesOf(m).indexOf(st));
  }
  ev.preventDefault();
});
document.addEventListener('keydown', ev => {
  if ((ev.ctrlKey || ev.metaKey) && !['ArrowUp','ArrowDown','ArrowLeft','ArrowRight','Delete'].includes(ev.key)
      && !/^(Digit|Numpad)\d$/.test(ev.code || '') && !['KeyC', 'KeyV', 'KeyX', 'KeyL'].includes(ev.code)) return;
  if (['Control','Shift','Alt','Meta'].includes(ev.key)) return;
  // macOS: Cmd plays the part of Ctrl (as in the menus)
  const ctrl = ev.ctrlKey || (/Mac/.test(navigator.platform) && ev.metaKey);
  send('key', JSON.stringify({key: ev.key, code: ev.code, ctrl: ctrl, shift: ev.shiftKey, alt: ev.altKey}));
  ev.preventDefault();
});
</script></body></html>"""


FONTS = {"music": "Bravura", "text": "Academico"}
MUSIC_FONTS = ["Bravura", "Leland", "Leipzig", "Petaluma", "Gootville"]


# spacing (Verovio units: half staff spaces); Verovio: 4 and 12 by default
DEFAULT_SYSTEM_SPACING = 10
DEFAULT_STAFF_SPACING = 12
GROUP_EXTRA_SPACING = 5  # extra space between two staff groups (MEI units)
SPACING = {"system": DEFAULT_SYSTEM_SPACING, "staff": DEFAULT_STAFF_SPACING}


def _condense_conductor(score) -> bool:
    """Read full score (boxes on the original): staves hidden on a system are not engraved."""
    if getattr(score, "kind", "") != "score" or len(score.parts) < 2:
        return False
    return any(m.bbox is not None for p in score.parts for m in p.measures[:200])


_MID_PITCH = {("G", 2): ("B", 4), ("F", 4): ("D", 3), ("C", 3): ("C", 4), ("C", 4): ("A", 3), ("C", 1): ("G", 4),
              ("F", 3): ("F", 3), ("G", 1): ("D", 5)}


def _keep_read_staves(score, xml: str, window=None) -> str:
    """Measures read on the original (box) but without notes: an invisible note, so that Verovio
    does not hide the staff (it hides all empty staves)."""
    import re as _re
    from ..model import attributes_memo
    keep = {}
    rng = window if window is not None else None
    with attributes_memo():   # read-only: clefs computed once per part
        for p in score.parts:
            for mi, m in enumerate(p.measures):
                if rng is not None and mi not in rng:
                    continue
                if m.bbox is None or any(not e.is_rest for e in m.events):
                    continue
                clef = score.attributes_at(p, mi)[0]
                key = (clef.sign, clef.line) if clef is not None else ("G", 2)
                keep[m.id] = _MID_PITCH.get(key, ("B", 4))
    if not keep:
        return xml

    def fix(mo):
        if mo.group(2) not in keep:
            return mo.group(0)
        st, oc = keep[mo.group(2)]
        return (mo.group(1) + mo.group(3) + '<backup><duration>1</duration></backup><note print-object="no">'
                f"<pitch><step>{st}</step><octave>{oc}</octave></pitch><duration>1</duration><voice>9</voice>"
                "<type>256th</type></note></measure>")
    return _re.sub(r'(<measure [^>]*id="([^"]+)"[^>]*>)(.*?)</measure>', fix, xml, flags=_re.S)


def verovio_options(score: Score, width_px: int, zoom: int, original_layout: bool,
                    one_line: bool = False, _base: bool = False) -> dict:
    """Engraving options. Original layout: system breaks of the original (full score: each
    system on its own line, with horizontal scrolling)."""
    encoded = original_layout and getattr(score, "kind", "") != "score"
    if original_layout and not one_line and not _base and getattr(score, "kind", "") == "score":
        # full score: the systems of the original, each on its own line (horizontal scrolling if the
        # window is narrower), as on the page being compared
        one_line = True
    if one_line:
        # part like a full score: the systems of the original, each on its own line, the systems of the same
        # page one under the other as on the original (horizontal scrolling if a line is wider than the
        # window)
        return dict(verovio_options(score, width_px, zoom, True, _base=True), breaks="encoded", pageWidth=100000,
                    adjustPageWidth=True)
    return {
        "scale": zoom, "pageWidth": int(width_px * 100 / zoom), "pageHeight": 60000,
        "adjustPageHeight": True, "breaks": "encoded" if encoded else "auto",
        "pageMarginLeft": 60, "pageMarginRight": 60, "pageMarginTop": 60, "pageMarginBottom": 60,
        "footer": "none", "header": "auto", "svgViewBox": False, "mnumInterval": 1,
        # rests of several measures: always the bar with the number (by default, old block signs up to 4 measures)
        "multiRestStyle": "block",
        # lines of the original: the last one full width too (as on the page)
        "minLastJustification": 0.0 if encoded else 0.8,
        "font": FONTS["music"] if FONTS["music"] in MUSIC_FONTS else "Bravura",
        "spacingSystem": int(SPACING["system"]), "spacingStaff": int(SPACING["staff"]),
        # staff groups: a bit more space between groups than inside them
        **(_group_spacing(int(SPACING["staff"])) if getattr(score, "staff_groups", None) else {}),
        **_line_widths(zoom),
        # start and end notes of the slurs: they become clickable
        "svgAdditionalAttribute": ["slur@startid", "slur@endid", "tie@startid", "tie@endid",
                                   "trill@startid", "mordent@startid", "fermata@startid",
                                   # staff of the markings: a dynamic placed far below its staff (closer to
                                   # the next one) is still found
                                   "dynam@staff", "hairpin@staff", "dir@staff", "tempo@staff", "octave@staff",
                                   "reh@staff"],
    }


def _group_spacing(staff: int) -> dict:
    """Staff spacing of a grouped full score: a bit more between two groups than inside a group
    (Verovio ignores the value 12, its default, for groups: it would refer to the general
    spacing)."""
    inner = max(4, staff - 1)
    if inner == 12:
        inner = 11
    return {"spacingStaff": staff + GROUP_EXTRA_SPACING, "spacingBracketGroup": inner, "spacingBraceGroup": inner}


def _line_widths(zoom: int) -> dict:
    """Thicknesses of the thin lines (in half staff spaces): never less than about one pixel on
    screen, otherwise staff lines, stems and ledger lines turn grey and irregular at small
    zooms."""
    unit_px = 0.09 * max(1, zoom)  # half staff space in pixels (staff space = 0.18 × zoom)
    # no "crispEdges": with Windows scaling (125 %, 150 %), pixel rounding makes some lines disappear;
    # thickening is used instead
    px = 1.15 / unit_px

    def w(default, hi):
        return round(min(hi, max(default, px)), 3)
    return {"staffLineWidth": w(0.15, 0.3), "stemWidth": w(0.2, 0.5), "ledgerLineThickness": w(0.25, 0.5),
            "barLineWidth": w(0.3, 0.8)}


class _Page(QWebEnginePage):
    def __init__(self, view):
        super().__init__(view)
        self.view = view

    def javaScriptConsoleMessage(self, level, message, line, source):  # noqa: N802
        if message.startswith("PS:"):
            _, cmd, arg = message.split(":", 2)
            self.view.command.emit(cmd, arg)


class ScoreView(QWebEngineView):
    resized = Signal()     # (other width)
    command = Signal(str, str)  # (command, argument) coming from the page

    def __init__(self, parent=None):
        super().__init__(parent)
        self._page = _Page(self)
        self.setPage(self._page)
        self._ready = False
        self._pending: list[str] = []
        self.loadFinished.connect(self._on_loaded)
        self.setHtml(HTML, QUrl("file:///"))
        self.zoom = 40
        self.original_layout = True
        self._tk = None
        self._justify_width = None
        self._rendered: OrderedDict = OrderedDict()   # {key: (pages, justified width)}
        self._ahead: dict = {}                        # {key: engraving under way in the other process}
        self._ahead_off = False
        self.continuous, self.part_map = False, None
        self.window_start = 0

    def _install_alt_arrows(self):
        """Alt+arrow: the web engine takes it for "previous / next page" before the page sees it; it
        is intercepted on the widget that receives the keyboard and passed on as a score key
        (move the note…)."""
        from PySide6.QtCore import QEvent, QObject
        fp = self.focusProxy()
        if fp is None or fp.property("alt_arrows"):
            return
        fp.setProperty("alt_arrows", True)
        view = self
        names = {Qt.Key_Left: "ArrowLeft", Qt.Key_Right: "ArrowRight", Qt.Key_Up: "ArrowUp", Qt.Key_Down: "ArrowDown"}

        class _AltArrows(QObject):
            def eventFilter(self, obj, ev):  # noqa: N802
                t = ev.type()
                if t not in (QEvent.ShortcutOverride, QEvent.KeyPress):
                    return False
                mods = ev.modifiers()
                if not (mods & Qt.AltModifier) or ev.key() not in names:
                    return False
                if t == QEvent.ShortcutOverride:
                    ev.accept()  # no navigation shortcut
                    return True
                import json as _json
                view.command.emit("key", _json.dumps({
                    "key": names[ev.key()], "code": names[ev.key()], "ctrl": bool(mods & Qt.ControlModifier),
                    "shift": bool(mods & Qt.ShiftModifier), "alt": True}))
                return True
        self._alt_filter = _AltArrows(self)
        fp.installEventFilter(self._alt_filter)

    def showEvent(self, ev):  # noqa: N802
        super().showEvent(ev)
        QTimer.singleShot(0, self._install_alt_arrows)

    def _on_loaded(self, ok):
        self._install_alt_arrows()
        self._ready = True
        for js in self._pending:
            self.page().runJavaScript(js)
        self._pending.clear()

    def js(self, code: str):
        if self._ready:
            self.page().runJavaScript(code)
        else:
            self._pending.append(code)

    def toolkit(self):
        if self._tk is None:
            import verovio
            verovio.enableLog(False)
            self._tk = verovio.toolkit()
        return self._tk

    def render(self, score: Score, window: range | None = None, parts=None, continuous: bool = False,
               quick: bool = False, overview: bool = False):
        """window: excerpt of measures to engrave (large scores); None: everything. parts: indices
        of the engraved parts (the others are absent; clicks always return the index of the part
        in the score). continuous: full score on a single line, without pages (parts in sequence
        merged). overview: one part alone, every measure of the piece, on lines as wide as the view."""
        self.window_start = window.start if window is not None else 0
        self._quick = bool(quick)   # edit: justified width of the previous engraving reused
        self.part_map = list(parts) if parts is not None else None
        shared = {}
        self.continuous = bool(continuous)
        if parts is not None and score.parts:
            import copy as _copy
            from ..shared_staves import expanded, spans
            # an instrument shown without the one whose staff it shares: the notes of that staff
            away = [s for s in spans(score) if s.host not in parts and any(g in parts for g in s.guests)]
            full = expanded(score, fresh_ids=False, only=away) if away else score
            shown = [i for i in parts if 0 <= i < len(full.parts)]
            for s in away:
                for m in full.parts[shown[0]].measures[s.first:s.last + 1]:
                    shared.setdefault(m.id, {"to": {}, "names": {}})["to"].update({g: s.host for g in s.guests})
            score = _copy.copy(full)
            score.parts = [full.parts[i] for i in parts if 0 <= i < len(full.parts)]
            score.freeze_free(full)
            ids = {q.id for q in score.parts}
            score.staff_groups = [g for g in full.staff_groups if g.first in ids and g.last in ids]
            if len({getattr(q, "group", "") for q in score.parts}) == 1:
                score.kind = "part"
        elif continuous:
            import copy as _copy
            score = _copy.copy(score)
            score.kind = "score"
        if parts is None and score.parts:
            shared = self._shared_names(score)
        # (measures sent back while the new excerpt is being engraved would be those of the former one)
        self.js("PROG_SCROLL = Infinity; clearTimeout(SCROLL_T)")
        self.js(f"setShared({json.dumps(shared)})")
        self.js(f"document.body.classList.toggle('overview', {json.dumps(bool(overview))})")
        self.js(f"setPartMap({json.dumps(self.part_map)})")
        if not score.parts or not any(p.measures for p in score.parts):
            self.js("setEmpty('Aucune partition reconnue pour l\\'instant.<br>"
                    "Lancez la reconnaissance des pages (Reconnaissance ▸ Lire les pages non lues).')")
            return
        if window is not None and not len(window):
            # page of the original without recognised measures
            self.js("setEmpty('Aucune mesure reconnue sur cette page.<br>"
                    "Sélectionnez-la et relisez-la (clic droit sur sa miniature ▸ Relire la page).')")
            return
        tk = self.toolkit()
        width_px = max(400, self.width() - 40)
        opts = verovio_options(score, width_px, self.zoom, self.original_layout, getattr(self, "one_line", False))
        if self.continuous:
            # rebuilt full score: a single line, no pages (horizontal scrolling)
            opts = dict(verovio_options(score, width_px, self.zoom, False), breaks="none", pageWidth=100000,
                        adjustPageWidth=True)
        if overview:
            # (Verovio keeps the options of the previous engraving that are not given again)
            opts = dict(verovio_options(score, width_px, self.zoom, False), breaks="auto",
                        adjustPageWidth=False, condense="none", condenseFirstPage=False)
        if self.continuous and opts.get("breaks") == "none" and (window is None or window.start == 0):
            n_ = len(window) if window is not None else max(len(p.measures) for p in score.parts)
            if len(score.parts) * n_ > self.CHUNK_MIN:
                self._render_chunks(score, opts, range(n_))
                return
        self._chunks = None
        xml, opts, condense, key = self._excerpt(score, window, opts)
        self._last_one_line = opts["breaks"] == "none"
        self._last_score_kind_is_conductor = getattr(score, "kind", "") == "score"
        # same excerpt, same settings as in a previous engraving (page seen before, or engraved ahead): the
        # engraved pages are used as they are
        pages = self._pages_of(key)
        if pages is None:
            tk.setOptions(opts)
            pages = self._engrave(tk, xml, opts, condense)
            self._keep_rendered(key, list(pages), self._justify_width)
        rng = window if window is not None else range(len(score.parts[0].measures))
        mids = [score.parts[0].measures[mi].id for mi in rng if mi < len(score.parts[0].measures)]
        try:
            from .. import crashlog
            crashlog.breadcrumb(f"rendu partition : zoom {self.zoom}, {len(pages)} page(s), "
                                f"{sum(len(p) for p in pages) // 1000} ko")
        except Exception:  # noqa: BLE001
            pass
        self.js(f"setScore({json.dumps(pages)}, {json.dumps(mids)}, {json.dumps(None if overview else self._warp_data(score, rng))})")
        self._sharpen()

    @staticmethod
    def _shared_names(score) -> dict:
        """Full score: names shown in front of the staves shared by several instruments."""
        from ..i18n import tr
        from ..shared_staves import spans
        out = {}
        for s in spans(score):
            names = [(p.display_label or "").strip() or tr(p.full_name()) for p in (score.parts[k] for k in s.members)]
            for m in score.parts[0].measures[s.first:s.last + 1]:
                out.setdefault(m.id, {"to": {}, "names": {}})["names"][s.host] = names
        return out

    def _engrave(self, tk, xml: str, opts: dict, condense: bool) -> list:
        """Verovio engraving of an excerpt: SVG pages."""
        pages, self._justify_width = _vrv_pages(tk, xml, opts, condense, self.zoom,
                                                getattr(self, "_justify_width", None), getattr(self, "_quick", False))
        return pages

    # ------------------------------------------------------------------ pages engraved ahead
    RENDERED = 8          # engraved excerpts kept

    def _excerpt(self, score: Score, window, opts: dict):
        """(MusicXML, options, condensed?, key) of an excerpt: same key, same engraving."""
        import hashlib
        if window is not None and window.start > 0:
            opts = dict(opts, header="none")  # title and composer: first page only
        # staff number in addition to the attributes already requested (start and end notes of the slurs:
        # without them, slurs can no longer be selected)
        opts = dict(opts, svgAdditionalAttribute=list(opts.get("svgAdditionalAttribute", [])) + ["staff@n"])
        xml = to_musicxml(score, with_ids=True, layout=opts["breaks"] == "encoded", measures=window)
        condense = _condense_conductor(score) and not self.continuous
        if condense:
            xml = _keep_read_staves(score, xml, window)
        oj = json.dumps(opts, sort_keys=True, default=str)
        key = hashlib.sha1(f"{oj}|{condense}|{self.zoom}|{xml}".encode("utf-8")).hexdigest()
        return xml, opts, condense, key

    def _keep_rendered(self, key: str, pages: list, justify):
        self._rendered[key] = (pages, justify)
        self._rendered.move_to_end(key)
        while len(self._rendered) > self.RENDERED:
            self._rendered.popitem(last=False)

    def _pages_of(self, key: str):
        """Pages already engraved with these settings (shown before, or engraved ahead), or None."""
        job = self._ahead.pop(key, None)
        if job is not None and not job.cancel():
            try:
                self._keep_rendered(key, *job.result(timeout=15))
            except Exception:  # noqa: BLE001 — process lost: engraved here, nothing ahead any more
                self._ahead_off = True
        got = self._rendered.get(key)
        if got is None:
            return None
        self._rendered.move_to_end(key)
        if got[1] is not None:
            self._justify_width = got[1]
        return list(got[0])

    def ahead(self, score: Score, window: range):
        """Engraves the measures of another page in the engraving process, to show it at once when the user
        goes there. A measure changed in the meantime gives another key: the page is engraved again."""
        if self._ahead_off or self.continuous or self.part_map is not None or not len(window):
            return
        for k, job in list(self._ahead.items()):
            if job.done():
                del self._ahead[k]
                try:
                    self._keep_rendered(k, *job.result())
                except Exception:  # noqa: BLE001
                    self._ahead_off = True
                    return
        opts = verovio_options(score, max(400, self.width() - 40), self.zoom, self.original_layout,
                               getattr(self, "one_line", False))
        xml, opts, condense, key = self._excerpt(score, window, opts)
        if key in self._rendered or key in self._ahead:
            return
        pool = self._chunk_pool()
        if pool is None:
            return
        from ..verovio_worker import render_pages
        try:
            self._ahead[key] = pool.submit(render_pages, xml, json.dumps(opts), condense, self.zoom)
        except Exception:  # noqa: BLE001
            self._pool, self._ahead_off = None, True

    # ------------------------------------------------------------------ chunked engraving
    CHUNK_MIN = 1600      # beyond this (staves × measures): chunked engraving
    CHUNK_CELLS = 600     # size of a chunk (staves × measures)

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        if ev.size().width() != ev.oldSize().width():
            self.resized.emit()

    def note_view(self, mi: int):
        """Measure (absolute index) at the left edge of the view: the chunk containing it is engraved
        first."""
        self._view_mi = max(0, int(mi))
        if getattr(self, "_chunks", None):
            self._pump_chunks()

    def _chunk_pool(self):
        pool = getattr(self, "_pool", None)
        if pool is None:
            try:
                import multiprocessing as mp
                from concurrent.futures import ProcessPoolExecutor
                pool = self._pool = ProcessPoolExecutor(max_workers=1, mp_context=mp.get_context("spawn"))
            except Exception:  # noqa: BLE001
                pool = self._pool = None
        return pool

    def _chunk_svg_sync(self, opts_json: str, xml: str) -> str:
        tk = self.toolkit()
        tk.setOptions(json.loads(opts_json))
        _vrv_load(tk, xml)
        return svg_page(tk) if tk.getPageCount() else ""

    def _render_chunks(self, score: Score, opts: dict, rng: range):
        """Single-line score (parts in sequence) engraved in chunks: the whole length of the piece is
        present from the start (chunks not yet engraved: estimated width), the visible chunk is
        engraved right away, the others in the background, from the nearest to the farthest. The
        staves of the chunks are aligned (web page)."""
        import hashlib
        self._last_one_line = True
        self._last_score_kind_is_conductor = getattr(score, "kind", "") == "score"
        self.window_start = 0
        n_parts = max(1, len(score.parts))
        n = len(rng)
        cs = max(8, self.CHUNK_CELLS // n_parts)
        bounds = [(a, min(n, a + cs)) for a in range(0, n, cs)]
        if len(bounds) > 1 and bounds[-1][1] - bounds[-1][0] < cs // 3:
            a0, _b0 = bounds[-2]
            bounds[-2:] = [(a0, n)]   # last chunk too short: merged with the previous one
        extra = ["staff@n"] + [f"{k}@staff" for k in ("dynam", "dir", "reh", "hairpin", "slur", "tie", "tempo", "trill",
                                                      "fermata", "breath", "caesura", "mordent", "octave", "pedal")]
        base = dict(opts, svgAdditionalAttribute=list(opts.get("svgAdditionalAttribute", [])) + extra)
        cache = getattr(self, "_chunk_cache", None)
        if cache is None:
            cache = self._chunk_cache = OrderedDict()
        prev = getattr(self, "_chunks", None) or {}
        gen = getattr(self, "_chunk_gen", 0) + 1
        self._chunk_gen = gen
        items = []
        for k, (a, b) in enumerate(bounds):
            o = dict(base, header="auto" if k == 0 else "none")
            # chunks end to end: no margin between two chunks
            if k > 0:
                o["pageMarginLeft"] = 20
            if k < len(bounds) - 1:
                o["pageMarginRight"] = 0
            oj = json.dumps(o, sort_keys=True)
            xml = to_musicxml(score, with_ids=True, layout=False, measures=range(a, b))
            if k > 0:
                # instrument names: at the start of the piece only
                import re as _re0
                xml = _re0.sub(r"<part-name>[^<]*</part-name>", "<part-name></part-name>", xml)
                xml = _re0.sub(r"<part-abbreviation>[^<]*</part-abbreviation>", "", xml)
                xml = _re0.sub(r"<group-name>[^<]*</group-name>", "", xml)
            key = hashlib.sha1((oj + xml).encode("utf-8")).hexdigest()
            items.append({"a": a, "b": b, "oj": oj, "xml": xml, "key": key})
        mids = [score.parts[0].measures[mi].id for mi in rng if mi < len(score.parts[0].measures)]
        same_shape = prev.get("bounds") == bounds and prev.get("mids") == mids
        shown = list(prev.get("shown", [])) if same_shape else [None] * len(bounds)
        # visible chunk: engraved right away (and the next one, if it is small)
        vm = getattr(self, "_view_mi", 0)
        vis = next((k for k, it in enumerate(items) if it["a"] <= vm < it["b"]), 0)
        now = [vis] + ([vis + 1] if vis + 1 < len(items) and cs < 30 else [])
        for k in now:
            it = items[k]
            if it["key"] not in cache:
                cache[it["key"]] = self._chunk_svg_sync(it["oj"], it["xml"])
        # estimated width of each chunk (pixels): model (start of line + measures + notes of the busiest
        # part), recalibrated on the already engraved chunks; the total length of the scroll bar thus moves
        # very little as chunks arrive
        import re as _re
        z = float(self.zoom)
        dens = []
        for mi in range(n):
            e_ = 0
            for p_ in score.parts:
                if mi < len(p_.measures):
                    e_ = max(e_, sum(1 for e in p_.measures[mi].events if not e.grace and not e.measure_rest))
            dens.append(e_)

        def model(k, it):
            return (3.4 + (6.0 if k == 0 else 0.0)) * z + 1.63 * z * (it["b"] - it["a"]) \
                + 0.38 * z * sum(dens[it["a"]:it["b"]])
        got, pred = 0.0, 0.0
        for k, it in enumerate(items):
            svg = cache.get(it["key"])
            if svg:
                mw = _re.search(r'width="(\d+)px"', svg[:600])
                if mw:
                    got += int(mw.group(1))
                    pred += model(k, it)
        scale = min(2.0, max(0.5, got / pred)) if pred > 0 else 1.0
        spec = []
        for k, it in enumerate(items):
            svg = cache.get(it["key"])
            if svg is not None:
                cache.move_to_end(it["key"])
            entry = {"start": it["a"], "n": it["b"] - it["a"], "w": int(scale * model(k, it))}
            if same_shape and shown[k] == it["key"]:
                entry["keep"] = True
            elif svg is not None:
                entry["svg"] = svg
                shown[k] = it["key"]
            elif same_shape and shown[k] is not None:
                entry["keep"] = True      # old engraving kept until the new one
            else:
                shown[k] = None
            spec.append(entry)
        while len(cache) > max(48, 2 * len(items)):
            cache.popitem(last=False)
        self._chunks = {"gen": gen, "items": items, "bounds": bounds, "mids": mids, "shown": shown,
                        "jobs": {}}
        try:
            from .. import crashlog
            crashlog.breadcrumb(f"rendu partition par morceaux : zoom {self.zoom}, {len(items)} morceau(x) "
                                f"de {cs} mesures, {len(now)} gravé(s) tout de suite")
        except Exception:  # noqa: BLE001
            pass
        self.js(f"setChunks({json.dumps(spec)}, {json.dumps(mids)}, {int(not same_shape)})")
        self._sharpen()
        self._pump_chunks()

    def _pump_chunks(self):
        """Background engraving of the remaining chunks, from the closest to the view to the
        farthest (one chunk at a time in the engraving process)."""
        st = getattr(self, "_chunks", None)
        if not st:
            return
        cache = self._chunk_cache
        jobs = st["jobs"]
        # engraved chunks: sent to the page
        for k, fut in list(jobs.items()):
            if not fut.done():
                continue
            del jobs[k]
            it = st["items"][k]
            try:
                svg = fut.result()
            except Exception:  # noqa: BLE001 — process lost: engraving here
                self._pool = None
                svg = self._chunk_svg_sync(it["oj"], it["xml"])
            cache[it["key"]] = svg
            if st["shown"][k] != it["key"]:
                st["shown"][k] = it["key"]
                self.js(f"setChunk({k}, {json.dumps(svg)})")
        todo = [k for k, it in enumerate(st["items"]) if st["shown"][k] != it["key"] and k not in jobs]
        # already in the cache (engraved for another version): sent right away
        for k in list(todo):
            it = st["items"][k]
            svg = cache.get(it["key"])
            if svg is not None:
                st["shown"][k] = it["key"]
                self.js(f"setChunk({k}, {json.dumps(svg)})")
                todo.remove(k)
        if todo and not jobs:
            vm = getattr(self, "_view_mi", 0)
            vis = next((k for k, it in enumerate(st["items"]) if it["a"] <= vm < it["b"]), 0)
            k = min(todo, key=lambda k: (abs(k - vis), k < vis))
            it = st["items"][k]
            pool = self._chunk_pool()
            if pool is None:
                # without an engraving process: one chunk per pass (the interface breathes)
                svg = self._chunk_svg_sync(it["oj"], it["xml"])
                cache[it["key"]] = svg
                st["shown"][k] = it["key"]
                self.js(f"setChunk({k}, {json.dumps(svg)})")
            else:
                from ..verovio_worker import render_svg
                try:
                    jobs[k] = pool.submit(render_svg, it["oj"], it["xml"])
                except Exception:  # noqa: BLE001
                    self._pool = None
        if any(st["shown"][k] != it["key"] for k, it in enumerate(st["items"])):
            if not hasattr(self, "_chunk_timer"):
                self._chunk_timer = QTimer(self)
                self._chunk_timer.setSingleShot(True)
                self._chunk_timer.timeout.connect(self._pump_chunks)
            self._chunk_timer.start(60)

    def _warp_data(self, score: Score, rng):
        """Measure widths of the original (page pixels), to engrave each measure at the same width
        (views facing each other); single-line score only."""
        if not getattr(self, "one_line", False) or not getattr(self, "align_measures", True) or not score.pages \
                or getattr(self, "continuous", False):
            return None
        sp_by_page = {pg.index: pg.staff_space for pg in score.pages if pg.staff_space}
        ws, sps = [], []
        prev = None
        for mi in rng:
            w = 0
            for p in score.parts:
                if mi < len(p.measures) and p.measures[mi].bbox is not None:
                    b = p.measures[mi].bbox
                    key = (b.page, b.x, b.y, b.w)
                    # multi-measure rest: a single box for all its measures
                    w = -1 if key == prev else b.w
                    prev = key
                    if b.page in sp_by_page:
                        sps.append(sp_by_page[b.page])
                    break
            ws.append(w)
        if not sps or sum(1 for w in ws if w) < max(1, len(ws) // 2):
            return None
        sps.sort()
        return {"w": ws, "sp": sps[len(sps) // 2]}

    def _sharpen(self):
        """After the score is replaced, Chromium sometimes keeps a rendering at an approximate scale
        (blurry): a new paint is forced on the page side (one frame) rather than by changing the
        view's zoom, which restarts the whole layout in Chromium and coincided with crashes during
        rapid successive renderings."""
        self.js("(function(){var b=document.body;if(!b)return;b.style.transform='translateZ(0)';"
                "requestAnimationFrame(function(){requestAnimationFrame(function(){b.style.transform='';});});})()")

    def set_selection(self, element_id, scroll=True):
        self.js(f"select({json.dumps(element_id)}, {json.dumps(scroll)})")

    def set_selection_info(self, info: dict):
        """info: {ids, tuplet, attr, dir, marks, scroll} (absolute measure indices)."""
        off = getattr(self, "window_start", 0)
        info = dict(info)
        if info.get("attr"):
            info["attr"] = dict(info["attr"], mi=info["attr"]["mi"] - off)
        if info.get("dir"):
            info["dir"] = dict(info["dir"], mi=info["dir"]["mi"] - off)
        if info.get("marks"):
            info["marks"] = [dict(k, mi=k["mi"] - off) if "mi" in k else k for k in info["marks"]]
        self.js(f"setSelection({json.dumps(info)})")

    def set_insert_mode(self, on: bool, rest: bool = False):
        self.js(f"setInsertMode({json.dumps(bool(on))}, {json.dumps(bool(rest))})")

    def set_placing(self, on: bool):
        self.js(f"setPlacing({json.dumps(bool(on))})")

    def set_text_font(self, family: str):
        self.js(f"setTextFont({json.dumps(family)})")

    def set_caret(self, caret):
        """Insert mode cursor: {id} or {mi, si} (absolute measure), or None."""
        if caret and "mi" in caret:
            caret = dict(caret, mi=caret["mi"] - getattr(self, "window_start", 0))
        self.js(f"setCaret({json.dumps(caret)})")

    def scroll_to_measure(self, mi: int, frac: float = 0.0, si: int | None = None, fy: float = 0.0):
        """Brings the measure (absolute index) to the left edge; si: staff brought to the top (full
        score)."""
        if getattr(self, "_chunks", None):
            self._view_mi = max(0, int(mi))
            self._pump_chunks()
        mi -= getattr(self, "window_start", 0)
        if mi >= 0:
            # vertical scrolling too, except for a full score engraved on a single line
            vert = "false" if (getattr(self, "_last_score_kind_is_conductor", False)
                               and getattr(self, "_last_one_line", False)) else "true"
            sis = "null" if si is None else str(int(si))
            self.js(f"scrollToMeasure({int(mi)}, {float(frac):.3f}, {vert}, {sis}, {float(fy):.3f})")

    def set_bad(self, bad: list, links: list = ()):
        """bad: (measure, staff) or (measure, staff, category) — category "alt" (accidentals, blue),
        "oth" (other, orange); no category: rhythm (red). links: conflicts of accidentals, {key, ids of the
        notes to join by a line}."""
        from ..i18n import tr
        self.js(f"OKTIP = {json.dumps(tr('Mesure correcte : ne plus la signaler (Ctrl+Z pour annuler)'))}")
        self.js(f"LINKTIP = {json.dumps(tr('Garder ces notes : ne plus signaler leur différence (Ctrl+Z pour annuler)'))}")
        off = getattr(self, "window_start", 0)
        self.js(f"setBad({json.dumps([(b[0] - off, b[1], b[2] if len(b) > 2 else '', b[3] if len(b) > 3 else [], b[4] if len(b) > 4 else [], bool(b[5]) if len(b) > 5 else False) for b in bad if b[0] >= off])}, {json.dumps(list(links))})")

    def set_voices(self, voices: dict):
        self.js(f"setVoices({json.dumps(voices)})")

    def set_measure_selection(self, ms):
        """ms: [measure, staff], or list of [measure, staff] (selection of several measures), or
        None."""
        off = getattr(self, "window_start", 0)
        if ms and not isinstance(ms[0], (list, tuple)):
            ms = [ms]
        ms = [[m - off, s] for m, s in ms if m >= off] if ms else None
        self.js(f"setMeasureSel({json.dumps(ms)})")

    def set_bar_selection(self, mi):
        if mi is not None:
            mi = mi - getattr(self, "window_start", 0)
        self.js(f"setBarSel({json.dumps(mi)})")

    def play_start(self):
        """Playback starts: the view is where the user put it."""
        self.js("playStart()")

    def set_playing(self, ids):
        self.js(f"play({json.dumps(ids)})")
