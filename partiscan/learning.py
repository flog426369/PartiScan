"""PartiScan learning, per profile (score type × engraving style × scan quality).

Two sources:
1. the corrections made in the editor (explicit replacement of a symbol);
2. PDF scores together with their exact MusicXML (reference scores).

What is learned:
- examples of symbols (accidentals, rests…) and markings (dynamics, fermatas), added to the
  base model of the classifiers (k nearest neighbours: adding examples is enough, no
  retraining);
- the thresholds of the structure rules (params.py), tuned on the reference scores, adopted
  only if they improve the result without degrading any of them.

The base model is never modified. Each profile is a .psprofile file (zip) in the user's
learning folder; the whole set is exported and imported again as a .pslearn file."""
from __future__ import annotations

import hashlib
import io
import json
import os
import time
import zipfile
from contextlib import contextmanager
from dataclasses import dataclass, field

import numpy as np

from . import params as prm
from .quality import profile_key

PROFILE_EXT = ".psprofile"
EXPORT_EXT = ".pslearn"
FORMAT = "PartiScan-learning 1"
MAX_PER_LABEL = 400         # examples kept per symbol and per profile
LEARNED_WEIGHT = 1.6        # weight of the learned examples against the base model
CATEGORIES = ("symbols", "expressions")
# display labels of the journal actions and of the check results (identifiers stored in English)
ACTION_LABELS = {"import": "import", "corrections": "corrections", "reference": "référence",
                 "reference_rejected": "référence refusée", "check": "vérification", "disable": "désactivation",
                 "enable": "activation", "tuning": "réglage", "reset": "réinitialisation"}
STATUS_LABELS = {"unverifiable": "non vérifiable", "disabled": "désactivé", "kept": "conservé"}


# ------------------------------------------------------------------ data
@dataclass
class ExampleSet:
    X: list = field(default_factory=list)        # descripteurs (np.float32)
    labels: list = field(default_factory=list)
    masks: list = field(default_factory=list)    # binary images (uint8) for a possible recomputation
    sources: list = field(default_factory=list)  # "reference" / "correction"
    extra: list = field(default_factory=list)    # (interligne, pos_haut, pos_bas)

    def __len__(self):
        return len(self.labels)

    def add(self, feat, label, mask, source, extra=(0.0, 0.0, 0.0)) -> bool:
        key = hashlib.sha1(np.asarray(feat, np.float16).tobytes()).hexdigest()
        if not hasattr(self, "_keys"):
            self._keys = {hashlib.sha1(np.asarray(f, np.float16).tobytes()).hexdigest() for f in self.X}
        if key in self._keys:
            return False
        self._keys.add(key)
        self.X.append(np.asarray(feat, np.float32))
        self.labels.append(label)
        self.masks.append(np.asarray(mask, np.uint8))
        self.sources.append(source)
        self.extra.append(tuple(float(v) for v in extra))
        # cap per symbol: the oldest ones are forgotten
        idx = [i for i, lb in enumerate(self.labels) if lb == label]
        if len(idx) > MAX_PER_LABEL:
            self._drop(idx[0])
        return True

    def _drop(self, i):
        for lst in (self.X, self.labels, self.masks, self.sources, self.extra):
            del lst[i]
        if hasattr(self, "_keys"):
            del self._keys

    def counts(self) -> dict:
        out: dict = {}
        for lb in self.labels:
            out[lb] = out.get(lb, 0) + 1
        return out


@dataclass
class ProfileData:
    key: str
    params: dict = field(default_factory=dict)           # tuned thresholds (name → value)
    examples: dict = field(default_factory=lambda: {c: ExampleSet() for c in CATEGORIES})
    stats: dict = field(default_factory=dict)            # correction counters per type
    references: list = field(default_factory=list)       # learned reference scores
    history: list = field(default_factory=list)          # log (date, action, detail)
    engine: str = ""                                     # engine version at the last check
    disabled: str = ""                                   # reason for disabling (empty: active)

    def log(self, action: str, detail: str = "") -> None:
        self.history.append({"date": time.strftime("%Y-%m-%d %H:%M"), "action": action, "detail": detail})
        self.history = self.history[-200:]

    def summary(self) -> str:
        n_s, n_e = len(self.examples["symbols"]), len(self.examples["expressions"])
        return (f"{n_s} exemples de symboles, {n_e} de nuances / points d'orgue, "
                f"{len(self.params)} seuil(s) réglé(s), {len(self.references)} partition(s) de référence")


# ------------------------------------------------------------- serialisation
def _pack_masks(masks):
    shapes = np.array([m.shape for m in masks], np.int32).reshape(-1, 2)
    bits = [np.packbits(m.astype(bool).ravel()) for m in masks]
    offs = np.cumsum([0] + [len(b) for b in bits]).astype(np.int64)
    flat = np.concatenate(bits) if bits else np.zeros(0, np.uint8)
    return shapes, offs, flat


def _unpack_masks(shapes, offs, flat):
    out = []
    for k, (h, w) in enumerate(shapes):
        b = np.unpackbits(flat[offs[k]:offs[k + 1]])[: h * w]
        out.append(b.reshape(h, w).astype(np.uint8))
    return out


def profile_bytes(pd: ProfileData) -> bytes:
    from .omr.features import FEATURE_VERSION
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        meta = {"format": FORMAT, "key": pd.key, "params": pd.params, "stats": pd.stats,
                "references": pd.references, "history": pd.history, "feature_version": FEATURE_VERSION,
                "engine": pd.engine, "disabled": pd.disabled}
        z.writestr("profile.json", json.dumps(meta, ensure_ascii=False, indent=1))
        for cat, ex in pd.examples.items():
            if not len(ex):
                continue
            shapes, offs, flat = _pack_masks(ex.masks)
            nb = io.BytesIO()
            np.savez_compressed(nb, X=np.array(ex.X, np.float16), labels=np.array(ex.labels),
                                sources=np.array(ex.sources), extra=np.array(ex.extra, np.float32).reshape(-1, 3),
                                shapes=shapes, offs=offs, flat=flat)
            z.writestr(f"{cat}.npz", nb.getvalue())
    return buf.getvalue()


def profile_from_bytes(data: bytes) -> ProfileData:
    from .omr.features import FEATURE_VERSION
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        meta = json.loads(z.read("profile.json").decode("utf-8"))
        pd = ProfileData(key=meta["key"], params=meta.get("params", {}), stats=meta.get("stats", {}),
                         references=meta.get("references", []), history=meta.get("history", []),
                         engine=meta.get("engine", ""), disabled=meta.get("disabled", ""))
        for cat in CATEGORIES:
            name = f"{cat}.npz"
            if name not in z.namelist():
                continue
            d = np.load(io.BytesIO(z.read(name)), allow_pickle=False)
            ex = pd.examples[cat]
            masks = _unpack_masks(d["shapes"], d["offs"], d["flat"])
            extra = d["extra"] if "extra" in d.files else np.zeros((len(masks), 3), np.float32)
            same = meta.get("feature_version") == FEATURE_VERSION
            for k in range(len(d["labels"])):
                feat = d["X"][k].astype(np.float32) if same else _refeature(cat, masks[k], extra[k])
                if feat is None:
                    continue
                ex.X.append(feat)
                ex.labels.append(str(d["labels"][k]))
                ex.masks.append(masks[k])
                ex.sources.append(str(d["sources"][k]))
                ex.extra.append(tuple(float(v) for v in extra[k]))
    return pd


def _refeature(cat, mask, extra):
    """Descriptors recomputed from the image (descriptor version change)."""
    space, pt, pb = (float(v) for v in extra)
    if space <= 0:
        return None
    if cat == "expressions":
        from .omr.expressions import expression_features
        return expression_features(mask, space)
    from .omr.features import component_features
    return component_features(mask, space, pt, pb)


# ------------------------------------------------------------------ magasin
def store_dir() -> str:
    from .dictionaries import user_file
    return os.environ.get("PARTISCAN_LEARNING_DIR") or os.path.join(os.path.dirname(user_file()), "learning")


def _path(key: str) -> str:
    safe = key.replace("/", "_").replace(" ", "_").replace("|", "__")
    return os.path.join(store_dir(), safe + PROFILE_EXT)


_cache: dict = {}
_version = [0]


def list_profiles() -> list[str]:
    d = store_dir()
    if not os.path.isdir(d):
        return []
    return [name[: -len(PROFILE_EXT)].replace("__", "|") for name in sorted(os.listdir(d))
            if name.endswith(PROFILE_EXT)]


def load_profile_file(path: str) -> ProfileData:
    with open(path, "rb") as f:
        return profile_from_bytes(f.read())


def get_profile(key: str, create: bool = True) -> ProfileData | None:
    if key in _cache:
        return _cache[key]
    p = _path(key)
    if os.path.exists(p):
        try:
            pd = load_profile_file(p)
        except (OSError, KeyError, ValueError, zipfile.BadZipFile):
            pd = ProfileData(key)
    elif create:
        pd = ProfileData(key)
    else:
        return None
    _cache[key] = pd
    return pd


def save_profile(pd: ProfileData) -> None:
    os.makedirs(store_dir(), exist_ok=True)
    tmp = _path(pd.key) + ".tmp"
    with open(tmp, "wb") as f:
        f.write(profile_bytes(pd))
    os.replace(tmp, _path(pd.key))
    _cache[pd.key] = pd
    _version[0] += 1


def delete_profile(key: str) -> None:
    p = _path(key)
    if os.path.exists(p):
        os.remove(p)
    _cache.pop(key, None)
    _version[0] += 1


def export_learning(path: str, keys: list[str] | None = None) -> int:
    """Exports the profiles (all by default) to a .pslearn file."""
    keys = keys if keys is not None else list_profiles()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
        z.writestr("format.txt", FORMAT)
        for k in keys:
            pd = get_profile(k, create=False)
            if pd is not None:
                z.writestr(os.path.basename(_path(k)), profile_bytes(pd))
    return len(keys)


def read_export(path: str) -> list[ProfileData]:
    out = []
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        if names and "profile.json" in names:  # a single profile
            with open(path, "rb") as f:
                return [profile_from_bytes(f.read())]
        for n in names:
            if n.endswith(PROFILE_EXT):
                out.append(profile_from_bytes(z.read(n)))
    return out


def import_learning(path: str, replace_params: bool = False) -> list[str]:
    """Merges a .pslearn (or .psprofile) file into the store. Examples are added (without
    duplicates); imported thresholds replace the local thresholds if there are none, or if
    replace_params. Returns a report per profile."""
    report = []
    for imp in read_export(path):
        pd = get_profile(imp.key)
        added = 0
        for cat in CATEGORIES:
            src, dst = imp.examples[cat], pd.examples[cat]
            for k in range(len(src)):
                added += dst.add(src.X[k], src.labels[k], src.masks[k], src.sources[k], src.extra[k])
        took = ""
        if imp.params and (replace_params or not pd.params):
            pd.params = dict(imp.params)
            took = ", seuils importés"
        for k, v in imp.stats.items():
            pd.stats[k] = pd.stats.get(k, 0) + v
        known = {r.get("sha1") for r in pd.references}
        pd.references += [r for r in imp.references if r.get("sha1") not in known]
        pd.log("import", f"{os.path.basename(path)} : {added} exemple(s){took}")
        save_profile(pd)
        report.append(f"{imp.key} : {added} exemple(s) ajouté(s){took}")
    return report


# ------------------------------------------------------- active profile (reading)
_active_key = [None]


def related_profiles(key: str) -> list[ProfileData]:
    """Profiles whose symbol examples apply to this profile: same style and same quality (the
    shape of the symbols does not depend on the score type)."""
    kind, style, quality = (key.split("|") + ["", "", ""])[:3]
    out = []
    for k in list_profiles():
        kk, ss, qq = (k.split("|") + ["", "", ""])[:3]
        if ss == style and qq == quality:
            pd = get_profile(k, create=False)
            if pd is not None and not pd.disabled:
                out.append(pd)
    return out


def resolved_params(key: str) -> dict:
    """Thresholds of the profile; failing that, those of a profile with the same style and
    quality."""
    pd = get_profile(key, create=False)
    if pd is not None and pd.disabled:
        return {}
    if pd is not None and pd.params:
        return dict(pd.params)
    for other in related_profiles(key):
        if other.params:
            return dict(other.params)
    return {}


def set_active_profile(key: str | None) -> None:
    _active_key[0] = key
    prm.set_active(resolved_params(key) if key else None)
    _version[0] += 1


def active_profile() -> str | None:
    return _active_key[0]


@contextmanager
def use_profile(key: str | None, params_override: dict | None = None):
    old_key, old_params = _active_key[0], prm.active()
    set_active_profile(key)
    if params_override is not None:
        prm.set_active(params_override)
    try:
        yield
    finally:
        _active_key[0] = old_key
        prm.set_active(old_params)
        _version[0] += 1


_composed: dict = {}


def composed_classifier(cat: str, base):
    """Base classifier + learned examples (profiles related to the active profile)."""
    key = _active_key[0]
    if base is None or not key:
        return base
    ck = (cat, key, _version[0], id(base))
    if ck in _composed:
        return _composed[ck]
    X, y = [], []
    for pd in related_profiles(key):
        ex = pd.examples[cat]
        X += ex.X
        y += ex.labels
    if not X:
        _composed[ck] = base
        return base
    from .omr.classifier import SymbolClassifier
    labels = list(base.labels)
    for lb in y:
        if lb not in labels:
            labels.append(lb)
    Xa = np.vstack([base.X, np.array(X, np.float32)])
    ya = np.concatenate([base.y, np.array([labels.index(lb) for lb in y], np.int32)])
    wa = np.concatenate([base.w, np.full(len(y), LEARNED_WEIGHT, np.float32)])
    clf = SymbolClassifier(Xa, ya, labels, base.k, wa)
    _composed.clear()
    _composed[ck] = clf
    return clf


# ------------------------------------------------------ extraction d'exemples
REST_LABELS = {"quarter": "rest_quarter", "eighth": "rest_8th", "16th": "rest_16th", "32nd": "rest_32nd",
               "whole": "rest_block", "half": "rest_block"}
ACC_LABELS = {"sharp": "sharp", "flat": "flat", "natural": "natural", "double-sharp": "double_sharp",
              "flat-flat": "double_flat"}


class PageImages:
    """Images of a page as the recognition sees them (binary, lines erased) to cut out the
    symbols to learn."""

    def __init__(self, gray, digital: bool = False):
        from .omr.image import binarize_page, despeckle
        from .omr.staves import detect_staves, remove_staff_lines
        from .params import set_scan
        set_scan(not digital)
        self.binary = binarize_page(gray, digital)
        self.ps = detect_staves(self.binary)
        if self.ps.staves:
            self.binary = despeckle(self.binary, self.ps.space)
        self.removed = remove_staff_lines(self.binary, self.ps.staves) if self.ps.staves else self.binary
        self.d = self.ps.space
        import cv2
        self.n, self.lab, self.stats, _ = cv2.connectedComponentsWithStats(np.ascontiguousarray(self.removed),
                                                                            connectivity=8)

    def staff_at(self, x, y):
        best = None
        for st in self.ps.staves:
            if st.x0 - self.d <= x <= st.x1 + self.d:
                c = (float(st.top(x)) + float(st.bottom(x))) / 2
                if best is None or abs(c - y) < abs(best[0]):
                    best = (c - y, st)
        return best[1] if best else None

    def component_in(self, x0, y0, x1, y1, min_h=0.0, max_h=1e9, prefer=None):
        """Component of plausible size overlapping the area (the largest, or the closest to a
        preferred point)."""
        H, W = self.lab.shape
        xa, ya = int(max(0, x0)), int(max(0, y0))
        xb, yb = int(min(W, x1)), int(min(H, y1))
        if xb <= xa or yb <= ya:
            return None
        ids, cnt = np.unique(self.lab[ya:yb, xa:xb], return_counts=True)
        best = None
        for i, c in zip(ids, cnt):
            if i == 0:
                continue
            x, y, w, h, a = self.stats[i]
            if not (min_h <= h <= max_h) or w > 6 * self.d:
                continue
            score = -c if prefer is None else abs(x + w / 2 - prefer[0]) + abs(y + h / 2 - prefer[1])
            if best is None or score < best[0]:
                best = (score, i)
        if best is None:
            return None
        i = best[1]
        x, y, w, h, _ = self.stats[i]
        return (self.lab[y:y + h, x:x + w] == i).astype(np.uint8), (x, y, w, h)

    def symbol_example(self, comp):
        """"Symbol" descriptors (relative to the staff) of a component."""
        from .omr.features import component_features
        mask, (x, y, w, h) = comp
        st = self.staff_at(x + w / 2, y + h / 2)
        if st is None:
            return None
        pt = float(st.y_to_pos(y, x + w / 2))
        pb = float(st.y_to_pos(y + h, x + w / 2))
        return component_features(mask, st.space, pt, pb), mask, (st.space, pt, pb)

    def expression_examples(self, x0, y0, x1, y1, value):
        """Letters of a dynamic in its box: one letter per component, or the whole dynamic if it
        forms a single component."""
        from .omr.expressions import expression_features
        H, W = self.lab.shape
        xa, ya, xb, yb = int(max(0, x0 - 2)), int(max(0, y0 - 2)), int(min(W, x1 + 2)), int(min(H, y1 + 2))
        if xb <= xa or yb <= ya:
            return []
        ids = [i for i in np.unique(self.lab[ya:yb, xa:xb]) if i]
        comps = []
        for i in ids:
            x, y, w, h, a = self.stats[i]
            if h < 0.35 * self.d or a < 0.08 * self.d * self.d or w > 5 * self.d or h > 3 * self.d:
                continue
            comps.append((x, i))
        comps.sort()
        if value == "other":
            labels = ["other"] * len(comps)
        elif len(comps) == 1:
            labels = ["dyn_" + value]
        elif len(comps) == len(value):
            labels = ["dyn_" + ch for ch in value]
        else:
            return []
        out = []
        for (x, i), lb in zip(comps, labels):
            x, y, w, h, _ = self.stats[i]
            mask = (self.lab[y:y + h, x:x + w] == i).astype(np.uint8)
            out.append((expression_features(mask, self.d), lb, mask, (self.d, 0.0, 0.0)))
        return out


def accidental_component(pi: PageImages, head_bbox):
    """Accidental to the left of a notehead."""
    d = pi.d
    x, y, _w, h = head_bbox.x, head_bbox.y, head_bbox.w, head_bbox.h
    cy = y + h / 2
    return pi.component_in(x - 2.8 * d, cy - 1.6 * d, x - 0.05 * d, cy + 1.6 * d, min_h=0.9 * d, max_h=3.8 * d,
                           prefer=(x - 0.9 * d, cy))


# ----------------------------------------------------- editor corrections
def learn_from_corrections(project, key: str, progress=None) -> tuple[int, int]:
    """Integrates into the profile the safe corrections recorded in the score (accidental or
    rest duration replaced, dynamic replaced or deleted).
    Returns (examples added, corrections processed)."""
    sc = project.score
    todo = [c for c in sc.corrections if not c.get("learned")]
    if not todo:
        return 0, 0
    pd = get_profile(key)
    added = 0
    pages: dict = {}
    with use_profile(key):
        for k, c in enumerate(todo):
            if progress:
                progress(k, len(todo))
            pg = c.get("page")
            if pg is None or not (0 <= pg < len(project.pages)):
                c["learned"] = True
                continue
            if pg not in pages:
                pages[pg] = PageImages(project.load_page_gray(project.pages[pg]),
                                       project.pages[pg].quality == "digital")
            pim = pages[pg]
            from .model import BBox
            bb = BBox(**c["bbox"])
            kind = c["kind"]
            if kind == "accidental" and c["label"] in ACC_LABELS:
                comp = accidental_component(pim, bb)
                ex = pim.symbol_example(comp) if comp else None
                if ex:
                    added += pd.examples["symbols"].add(ex[0], ACC_LABELS[c["label"]], ex[1], "correction", ex[2])
            elif kind == "rest" and c["label"] in REST_LABELS:
                comp = pim.component_in(bb.x, bb.y, bb.x + bb.w, bb.y + bb.h, min_h=0.3 * pim.d)
                ex = pim.symbol_example(comp) if comp else None
                if ex:
                    added += pd.examples["symbols"].add(ex[0], REST_LABELS[c["label"]], ex[1], "correction", ex[2])
            elif kind in ("dynamic", "not_dynamic"):
                value = c["label"] if kind == "dynamic" else "other"
                for feat, lb, mask, extra in pim.expression_examples(bb.x, bb.y, bb.x + bb.w, bb.y + bb.h, value):
                    added += pd.examples["expressions"].add(feat, lb, mask, "correction", extra)
            pd.stats[kind] = pd.stats.get(kind, 0) + 1
            c["learned"] = True
    for c in sc.corrections:
        if c.get("kind") in ("barline_added", "barline_removed", "voice") and not c.get("counted"):
            pd.stats[c["kind"]] = pd.stats.get(c["kind"], 0) + 1
            c["counted"] = True
    pd.log("corrections", f"{len(todo)} correction(s), {added} exemple(s)")
    save_profile(pd)
    return added, len(todo)


# ------------------------------------------------------ reference scores
def _sha1(path: str) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def reference_layout(ref_score, page_labels=None):
    """Type and parts from the reference MusicXML."""
    from .layout import spec_from_label
    if len(ref_score.parts) <= 1:
        return "part", None
    specs = []
    for p in ref_score.parts:
        sp = spec_from_label(p.name, p.name)
        if p.transpose_chromatic or p.transpose_diatonic:
            # exact key given by the MusicXML
            for ton in ("C", "Bb", "A", "G", "F", "E", "Eb", "D", "Db"):
                for octv in (-3, -2, -1, 0, 1, 2):
                    from .dictionaries import transposition_of
                    if transposition_of(ton, octv)[0] == p.transpose_chromatic:
                        sp.instrument_key, sp.octave = ton, octv
                        break
                else:
                    continue
                break
        specs.append(sp)
    return "score", specs


class ReferenceDoc:
    """Reference score ready to be read several times (pages rendered once and for all)."""

    def __init__(self, pdf: str, xml: str):
        from .musicxml_import import load_musicxml
        from .omr.image import pdf_page_count, render_pdf_page
        from .omr.text import page_music_chars, page_text_spans
        from .project import adaptive_dpi
        self.pdf, self.xml = pdf, xml
        self.ref = load_musicxml(xml)
        self.pages = []
        for i in range(pdf_page_count(pdf)):
            g = render_pdf_page(pdf, i, 300)
            dpi = adaptive_dpi(g)
            if dpi > 300:
                g = render_pdf_page(pdf, i, dpi)
            self.pages.append((g, dpi, page_text_spans(pdf, i, dpi), page_music_chars(pdf, i, dpi)))
        self.kind, self.specs = reference_layout(self.ref)

    def read(self, keep=False, progress=None, cancelled=None):
        """Reads the document with the active thresholds and examples. Returns (score, readings)."""
        import copy
        from .model import PageImage
        from .omr.engine import assemble, read_gray_page
        reads = []
        for i, (g, dpi, spans, mchars) in enumerate(self.pages):
            if cancelled and cancelled():
                raise Cancelled()
            if progress:
                progress(i, len(self.pages), f"Lecture de la partition de référence : page {i + 1} / {len(self.pages)}…")
            page = PageImage(index=i, source=self.pdf, source_page=i, dpi=dpi)
            try:
                reads.append(read_gray_page(g, page, text_spans=spans, music_chars=mchars))
            except Exception:  # noqa: BLE001
                continue
        reads = [r for r in reads if r.staves.staves]
        specs = copy.deepcopy(self.specs) if self.specs else None
        score, _ = assemble(reads, kind=self.kind, specs=specs)
        return score, (reads if keep else None)


def evaluate(ref, score) -> dict:
    from .evaluation import compare_scores
    return compare_scores(ref, score)


class Cancelled(Exception):
    """Task stopped by the user."""


def learn_from_reference(pdf: str, xml: str, key: str, progress=None, doc: ReferenceDoc | None = None,
                         cancelled=None) -> dict:
    """Reads the score, aligns it with its reference and learns the symbols and dynamics
    (correct and corrected examples). Saves the reference in the profile.
    Returns a report."""
    from .evaluation import aligned_events
    if progress:
        progress(0, 3, "Lecture de la partition de référence…")
    doc = doc or ReferenceDoc(pdf, xml)
    existed = key in list_profiles()
    pd = get_profile(key)
    snapshot = profile_bytes(pd)
    with use_profile(key):
        score, reads = doc.read(keep=True, progress=progress, cancelled=cancelled)
        before = evaluate(doc.ref, score)
        if progress:
            progress(1, 3, "Extraction des exemples…")
        pages = {}

        def page_images(idx):
            if idx not in pages:
                rr = reads_by_index[idx]
                pages[idx] = PageImages(rr.gray, rr.page.quality == "digital")
            return pages[idx]

        reads_by_index = {r.page.index: r for r in reads}
        added = {"symbols": 0, "expressions": 0}
        corrected = 0
        for ref_ev, ev, m_ref, m in aligned_events(doc.ref, score):
            if ev.bbox is None or ev.bbox.page not in reads_by_index:
                continue
            pim = page_images(ev.bbox.page)
            if ref_ev.is_rest and ev.is_rest and not ref_ev.measure_rest:
                lb = REST_LABELS.get(ref_ev.duration_type)
                b = ev.bbox
                comp = pim.component_in(b.x, b.y, b.x + b.w, b.y + b.h, min_h=0.3 * pim.d)
                ex = pim.symbol_example(comp) if (comp and lb) else None
                if ex:
                    added["symbols"] += pd.examples["symbols"].add(ex[0], lb, ex[1], "reference", ex[2])
                    corrected += ref_ev.duration_type != ev.duration_type
            elif not ref_ev.is_rest and not ev.is_rest and len(ref_ev.notes) == len(ev.notes):
                for rn, n in zip(sorted(ref_ev.notes, key=lambda x: x.pitch.diatonic()),
                                 sorted(ev.notes, key=lambda x: x.pitch.diatonic())):
                    if rn.accidental in ACC_LABELS and n.bbox is not None:
                        comp = accidental_component(pim, n.bbox)
                        ex = pim.symbol_example(comp) if comp else None
                        if ex:
                            added["symbols"] += pd.examples["symbols"].add(
                                ex[0], ACC_LABELS[rn.accidental], ex[1], "reference", ex[2])
                            corrected += rn.accidental != n.accidental
        # time signatures, key signatures, multi-rest numbers: matched measures
        for m_ref, m, att in _measure_attributes(doc.ref, score):
            if m.bbox is None or m.bbox.page not in reads_by_index:
                continue
            pim = page_images(m.bbox.page)
            for feat, lb, mask, extra in _attribute_examples(pim, m, att):
                added["symbols"] += pd.examples["symbols"].add(feat, lb, mask, "reference", extra)
        # dynamics: measure by measure
        for m_ref, m in _aligned_measures(doc.ref, score):
            ref_dyn = [d.value for d in m_ref.directions if d.kind == "dynamic"]
            for dr in m.directions:
                if dr.kind != "dynamic" or dr.bbox is None or dr.bbox.page not in reads_by_index:
                    continue
                pim = page_images(dr.bbox.page)
                b = dr.bbox
                if dr.value in ref_dyn:
                    value = dr.value
                elif not ref_dyn:
                    value = "other"
                elif len(ref_dyn) == 1:
                    value = ref_dyn[0]
                    corrected += 1
                else:
                    continue
                for feat, lb, mask, extra in pim.expression_examples(b.x, b.y, b.x + b.w, b.y + b.h, value):
                    added["expressions"] += pd.examples["expressions"].add(feat, lb, mask, "reference", extra)
        if progress:
            progress(2, 3, "Vérification…")
    sha = _sha1(pdf)
    pd.references = [r for r in pd.references if r.get("sha1") != sha]
    pd.references.append({"pdf": os.path.abspath(pdf), "xml": os.path.abspath(xml), "sha1": sha,
                          "name": os.path.basename(pdf), "date": time.strftime("%Y-%m-%d"),
                          "score_before": round(before["events"], 4)})
    save_profile(pd)
    with use_profile(key):
        score2, _ = doc.read()
        after = evaluate(doc.ref, score2)
    if after["events"] < before["events"] - REJECT_MARGIN:
        # learning makes the reading worse: nothing is kept
        if existed:
            old_pd = profile_from_bytes(snapshot)
            old_pd.log("reference_rejected", f"{os.path.basename(pdf)} : exactitude {before['events']:.1%} → "
                                             f"{after['events']:.1%} (apprentissage annulé)")
            save_profile(old_pd)
        else:
            delete_profile(key)
        _cache_clear()
        return {"before": before, "after": after, "added": added, "corrected": corrected, "rejected": True}
    pd.references[-1]["score_after"] = round(after["events"], 4)
    pd.engine = _engine_version()
    pd.log("reference", f"{os.path.basename(pdf)} : {added['symbols']} symbole(s), "
                        f"{added['expressions']} nuance(s), exactitude {before['events']:.1%} → {after['events']:.1%}")
    save_profile(pd)
    return {"before": before, "after": after, "added": added, "corrected": corrected}


REJECT_MARGIN = 0.002  # tolerated drop (measurement noise)


def _engine_version() -> str:
    from . import __version__
    return __version__


def _cache_clear() -> None:
    _composed.clear()
    _version[0] += 1


def profiles_to_check() -> list[str]:
    """Active profiles created or checked with another engine version."""
    out = []
    for k in list_profiles():
        pd = get_profile(k, create=False)
        if pd is not None and not pd.disabled and pd.engine != _engine_version():
            out.append(k)
    return out


def revalidate_profiles(keys=None, progress=None, cancelled=None) -> list[dict]:
    """After an engine update: each profile is put to the test of its reference scores
    (reading with and without the profile). It is disabled if it makes the reading worse;
    without an available reference, it is left as is (not checkable). Returns a report per
    profile."""
    keys = profiles_to_check() if keys is None else keys
    report = []
    for i, k in enumerate(keys):
        pd = get_profile(k, create=False)
        if pd is None:
            continue
        refs = [r for r in pd.references if os.path.exists(r.get("pdf", "")) and os.path.exists(r.get("xml", ""))]
        if not refs:
            pd.engine = _engine_version()
            pd.log("check", "aucune partition de référence disponible : non vérifiable")
            save_profile(pd)
            report.append({"key": k, "status": "unverifiable"})
            continue
        with_, without = [], []
        for j, r in enumerate(refs):
            if cancelled and cancelled():
                raise Cancelled()
            if progress:
                progress(i, len(keys), f"Profil {i + 1} / {len(keys)} : relecture de {r.get('name', '')}…")
            doc = ReferenceDoc(r["pdf"], r["xml"])
            with use_profile(None):
                s0, _ = doc.read(cancelled=cancelled)
            with use_profile(k):
                s1, _ = doc.read(cancelled=cancelled)
            without.append(evaluate(doc.ref, s0)["events"])
            with_.append(evaluate(doc.ref, s1)["events"])
        a, b = sum(with_) / len(with_), sum(without) / len(without)
        pd = get_profile(k, create=False)
        pd.engine = _engine_version()
        if a < b - REJECT_MARGIN:
            pd.disabled = (f"désactivé le {time.strftime('%Y-%m-%d')} (moteur {pd.engine}) : "
                           f"{a:.1%} avec le profil, {b:.1%} sans")
            pd.log("disable", pd.disabled)
            status = "disabled"
        else:
            pd.log("check", f"{a:.1%} avec le profil, {b:.1%} sans : conservé")
            status = "kept"
        save_profile(pd)
        report.append({"key": k, "status": status, "with": a, "without": b})
    _cache_clear()
    return report


def set_profile_enabled(key: str, enabled: bool) -> None:
    pd = get_profile(key, create=False)
    if pd is None:
        return
    pd.disabled = "" if enabled else f"désactivé à la main le {time.strftime('%Y-%m-%d')}"
    pd.log("enable" if enabled else "disable", pd.disabled or "réactivé à la main")
    save_profile(pd)
    _cache_clear()


def _measure_attributes(ref, score):
    """Matched measures (content alignment) carrying, in the reference, a time signature, a key
    signature or a multi-measure rest; with the expected attribute."""
    import difflib
    from .evaluation import _pairs, event_token
    for pr, ps in _pairs(ref, score):
        # the reference keeps one measure per measure of a multi-measure rest: it is condensed
        ra = []
        k = 0
        while k < len(pr.measures):
            m = pr.measures[k]
            ra.append((k, m))
            k += max(1, m.multi_rest)
        ta = [" ".join(event_token(e) for e in m.events if not e.grace) for _, m in ra]
        sb = []
        k = 0
        while k < len(ps.measures):
            m = ps.measures[k]
            sb.append(m)
            k += max(1, m.multi_rest)
        tb = [" ".join(event_token(e) for e in m.events if not e.grace) for m in sb]
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=ta, b=tb, autojunk=False).get_opcodes():
            if op not in ("equal", "replace") or i2 - i1 != j2 - j1:
                continue
            for i, j in zip(range(i1, i2), range(j1, j2)):
                mr = ra[i][1]
                att = {}
                if mr.time is not None:
                    att["time"] = mr.time
                if mr.key is not None:
                    att["key"] = mr.key
                if mr.multi_rest > 1:
                    att["multi"] = mr.multi_rest
                if att:
                    yield mr, sb[j], att


def _digits_of(comps, number: int):
    """Components (sorted from left to right) that write a number: one per digit."""
    txt = str(number)
    if len(comps) != len(txt):
        return []
    return [(c, "ts_" + ch) for c, ch in zip(sorted(comps, key=lambda c: c[1][0]), txt)]


def _attribute_examples(pim: PageImages, m, att):
    """Examples of time signature digits, key signature accidentals and multi-rest digits taken
    from the image of the measure."""
    out = []
    d = pim.d
    bb = m.bbox
    st = pim.staff_at(bb.x + bb.w / 2, bb.y + bb.h / 2)
    if st is None:
        return out
    x0 = bb.x - 6 * d
    x1 = bb.x + min(bb.w, 5 * d)
    top, bot = float(st.top(bb.x)), float(st.bottom(bb.x))
    H, W = pim.lab.shape
    ids = np.unique(pim.lab[int(max(0, top - 4 * d)):int(min(H, bot + d)), int(max(0, x0)):int(min(W, x1))])
    comps = []
    for i in ids:
        if not i:
            continue
        x, y, w, h, a = pim.stats[i]
        comps.append(((pim.lab[y:y + h, x:x + w] == i).astype(np.uint8), (x, y, w, h)))

    def ex(c, label):
        r = pim.symbol_example(c)
        if r:
            out.append((r[0], label, r[1], r[2]))

    if "time" in att and att["time"][0]:   # (not the free time signature: no digit)
        beats, bt = att["time"]
        mid = (top + bot) / 2
        digit = [c for c in comps if 1.3 * d <= c[1][3] <= 2.6 * d and c[1][2] <= 2.0 * d
                 and top - 0.5 * d <= c[1][1] and c[1][1] + c[1][3] <= bot + 0.5 * d]
        up = [c for c in digit if c[1][1] + c[1][3] / 2 < mid]
        lo = [c for c in digit if c[1][1] + c[1][3] / 2 >= mid]
        # the time signature is the rightmost column of digits before the notes
        for group, number in ((up, beats), (lo, bt)):
            group = sorted(group, key=lambda c: c[1][0])[-len(str(number)):]
            for c, lb in _digits_of(group, number):
                ex(c, lb)
    if "key" in att and att["key"]:
        n = abs(att["key"])
        lb = "sharp" if att["key"] > 0 else "flat"
        acc = [c for c in comps if 1.2 * d <= c[1][3] <= 3.6 * d and c[1][2] <= 1.4 * d
               and c[1][0] < bb.x + 4 * d]
        acc = sorted(acc, key=lambda c: c[1][0])
        if len(acc) >= n:
            for c in acc[:n]:
                ex(c, lb)
    if "multi" in att:
        above = [c for c in comps if 1.3 * d <= c[1][3] <= 2.9 * d and c[1][1] + c[1][3] <= top + 0.3 * d]
        if not above:
            # digits above the staff, in the middle of the measure
            xa, xb = bb.x + 0.2 * bb.w, bb.x + 0.8 * bb.w
            ids2 = np.unique(pim.lab[int(max(0, top - 4 * d)):int(max(1, top - 0.2 * d)), int(xa):int(xb)])
            for i in ids2:
                if i:
                    x, y, w, h, a = pim.stats[i]
                    if 1.3 * d <= h <= 2.9 * d:
                        above.append(((pim.lab[y:y + h, x:x + w] == i).astype(np.uint8), (x, y, w, h)))
        for c, lb in _digits_of(above, att["multi"]):
            ex(c, lb)
    return out


def _aligned_measures(ref, score):
    for pr, ps in zip(ref.parts, score.parts):
        n = min(len(pr.measures), len(ps.measures))
        if abs(len(pr.measures) - len(ps.measures)) > max(2, 0.05 * len(pr.measures)):
            continue
        for k in range(n):
            yield pr.measures[k], ps.measures[k]


# ------------------------------------------------------------ threshold tuning
def optimize_params(key: str, docs: list[ReferenceDoc] | None = None, progress=None, cancelled=None,
                    budget_s: float = 900.0, names: list[str] | None = None) -> dict:
    """Tunes the thresholds of the profile on its reference scores (coordinate descent). A
    setting is only adopted if it improves the mean accuracy without degrading any score by
    more than 0.5 point. Returns a report."""
    pd = get_profile(key)
    if docs is None:
        docs = []
        for r in pd.references:
            if os.path.exists(r.get("pdf", "")) and os.path.exists(r.get("xml", "")):
                try:
                    docs.append(ReferenceDoc(r["pdf"], r["xml"]))
                except Exception:  # noqa: BLE001
                    continue
    if not docs:
        return {"error": "Aucune partition de référence disponible pour ce profil."}
    names = names or list(prm.PARAMS)
    t0 = time.time()
    cur = {**prm.defaults(), **resolved_params(key)}

    def score_with(values):
        res = []
        with use_profile(key, params_override=values):
            for dd in docs:
                s, _ = dd.read()
                res.append(evaluate(dd.ref, s)["events"])
        return res

    base = score_with(cur)
    best_mean = float(np.mean(base))
    start_mean = best_mean
    evals, changed = 1, []
    improved = True
    while improved and time.time() - t0 < budget_s:
        improved = False
        for name in names:
            p = prm.PARAMS[name]
            best_trial = None
            for mult in (1, -1, 2, -2):
                if cancelled and cancelled():
                    break
                if time.time() - t0 > budget_s:
                    break
                v = round(cur[name] + mult * p.step, 4)
                if not (p.lo - 1e-9 <= v <= p.hi + 1e-9):
                    continue
                trial = dict(cur)
                trial[name] = v
                if progress:
                    progress(evals, 0, f"Essai {name} = {v:g} (exactitude {best_mean:.2%})")
                res = score_with(trial)
                evals += 1
                m = float(np.mean(res))
                ref_mean = best_trial[0] if best_trial else best_mean
                if m > ref_mean + 0.001 and all(r >= b - 0.005 for r, b in zip(res, base)):
                    best_trial = (m, trial, res, f"{name} = {v:g}")
                if abs(mult) == 1 and best_trial is None and mult == -1:
                    break  # neither direction helps: no point going further
            if best_trial is not None:
                best_mean, cur, base = best_trial[0], best_trial[1], best_trial[2]
                changed.append(best_trial[3])
                improved = True
    tuned = {k: v for k, v in cur.items() if abs(v - prm.PARAMS[k].default) > 1e-9}
    if best_mean > start_mean:
        pd.params = tuned
        pd.log("tuning", f"{start_mean:.2%} → {best_mean:.2%} ; " + ", ".join(changed))
        save_profile(pd)
    return {"before": start_mean, "after": best_mean, "changed": changed, "evaluations": evals,
            "docs": len(docs), "seconds": round(time.time() - t0)}


def reset_profile(key: str, examples=True, params=True) -> None:
    pd = get_profile(key)
    if examples:
        pd.examples = {c: ExampleSet() for c in CATEGORIES}
    if params:
        pd.params = {}
    pd.log("reset", ("exemples " if examples else "") + ("seuils" if params else ""))
    save_profile(pd)


__all__ = ["profile_key"]
