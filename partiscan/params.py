"""Tunable recognition thresholds.

Each threshold has a default value (modern engraving, good quality) and a search range.
Learning from reference scores tunes these thresholds for a profile (score type ×
engraving style × quality); reading uses the values of the active profile, otherwise the
default values."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Param:
    name: str
    default: float
    lo: float
    hi: float
    step: float
    label: str


PARAMS = {p.name: p for p in [
    Param("bin_bias", 0.0, -30.0, 30.0, 10.0, "Décalage du seuil de binarisation (niveaux de gris)"),
    Param("bin_hyst", 0.0, 0.0, 0.7, 0.15, "Scans : seuil haut de la binarisation à double seuil (0 : désactivée)"),
    Param("faint_vertical", 25.0, 0.0, 60.0, 10.0, "Scans : contraste minimal des hampes / barres pâles récupérées (0 : non)"),
    Param("speckle", 0.0, 0.0, 0.06, 0.02, "Taille des taches parasites effacées (fraction d'interligne²)"),
    Param("symbol_accept", 8.5, 6.5, 11.0, 0.75, "Distance maximale pour accepter un symbole isolé"),
    Param("symbol_conf", 0.55, 0.4, 0.75, 0.05, "Confiance minimale d'un symbole isolé"),
    Param("head_open", 0.58, 0.46, 0.70, 0.04, "Diamètre de l'ouverture des têtes noires (interlignes)"),
    Param("head_fill", 0.45, 0.33, 0.60, 0.05, "Remplissage minimal d'une tête noire"),
    Param("stem_open", 2.0, 1.5, 2.6, 0.2, "Longueur de l'ouverture verticale des hampes (interlignes)"),
    Param("stem_close", 0.3, 0.0, 0.8, 0.2, "Recollage vertical des hampes et barres interrompues (interlignes)"),
    Param("stem_min", 2.2, 1.6, 2.8, 0.2, "Hauteur minimale d'une hampe (interlignes)"),
    Param("barline_max_w", 0.8, 0.5, 1.1, 0.1, "Épaisseur maximale d'une barre de mesure (interlignes)"),
    Param("barline_mass", 0.35, 0.2, 0.6, 0.08, "Masse d'encre tolérée au bout d'une barre (interlignes²)"),
    Param("expr_accept", 7.5, 6.0, 9.5, 0.75, "Distance maximale pour accepter une nuance / un point d'orgue"),
]}

_active: dict = {}


def set_active(values: dict | None) -> None:
    """Values of the active profile (dictionary name → value), or the default values."""
    global _active
    _active = dict(values or {})


def active() -> dict:
    return dict(_active)


def P(name: str) -> float:
    if name in SCAN_ONLY and not _scan[0]:
        return 0.0
    v = _active.get(name)
    if v is None:
        return PARAMS[name].default
    p = PARAMS[name]
    return float(min(p.hi, max(p.lo, v)))


_scan = [False]


def set_scan(flag: bool) -> None:
    """Current page: scan (True) or digital PDF (False). Some settings only apply to scans."""
    _scan[0] = bool(flag)


def is_scan() -> bool:
    return _scan[0]


SCAN_ONLY = {"stem_close", "faint_vertical", "bin_hyst"}


def defaults() -> dict:
    return {k: p.default for k, p in PARAMS.items()}
