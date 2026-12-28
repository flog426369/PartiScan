"""Third-party components bundled with PartiScan ("About" window, build).

COMPONENTS is the reference list. The executable build (packaging/windows/PartiScan.spec)
checks it against the packages actually bundled and stops if one of them is missing from
it: the displayed list thus stays complete. Versions are recorded at build time
(third_party_bundle.json) or, in development, from the Python environment.
"""
from __future__ import annotations

import json
import os
import platform

PARTISCAN_LICENSE = "AGPL-3.0-or-later"
SOURCE_URL = "https://github.com/flog426369/partiscan"
BUNDLE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "third_party_bundle.json")

# dist: Python package name (None: component without its own package) embedded: components included in this
# package, listed separately (C libraries, fonts, models)
COMPONENTS: list[dict] = [
    {"name": "Python", "dist": None, "license": "PSF-2.0", "url": "https://www.python.org",
     "role": "Langage et environnement d'exécution"},
    {"name": "Qt for Python (PySide6, shiboken6)", "dist": ["pyside6", "pyside6_essentials", "pyside6_addons",
                                                             "pyside6_pdf", "pyside6_webengine", "shiboken6"],
     "license": "LGPL-3.0-only", "url": "https://www.qt.io/qt-for-python",
     "role": "Interface graphique (Qt 6)",
     "embedded": ["Qt 6 (LGPL-3.0)", "Qt Multimedia et FFmpeg (LGPL) : sortie audio", "Qt WebEngine, fondé sur Chromium (LGPL-3.0 ; Chromium : BSD-3-Clause et "
                  "licences de ses composants)"]},
    {"name": "Verovio", "dist": ["verovio"], "license": "LGPL-3.0-only", "url": "https://www.verovio.org",
     "role": "Gravure de la partition à l'écran",
     "embedded": ["Polices musicales SMuFL Bravura, Petaluma (Steinberg), Leland (MuseScore), Leipzig, "
                  "Gootville — SIL Open Font License 1.1"]},
    {"name": "PyMuPDF / MuPDF", "dist": ["pymupdf"], "license": "AGPL-3.0-only",
     "url": "https://pymupdf.readthedocs.io", "role": "Lecture et rendu des PDF",
     "embedded": ["MuPDF (Artifex, AGPL-3.0 ; licence commerciale possible)"]},
    {"name": "HOMR (lecteur de portée)", "dist": None, "version": "1.0.0 (modèles 617)", "license": "AGPL-3.0", "url": "https://github.com/liebharc/homr",
     "role": "Lecture des notes de chaque portée (réseau transformer et générateur MusicXML)",
     "embedded": ["Modèles encodeur et décodeur ONNX du projet HOMR, dont un converti en int8 (CC BY-SA 4.0)"]},
    {"name": "Schéma MusicXML 4.0 (W3C)", "dist": None, "version": "4.0", "license": "W3C Community Final Specification Agreement",
     "url": "https://www.w3.org/2021/06/musicxml40/",
     "role": "Contrôle de conformité des fichiers exportés (avec lxml, s'il est installé)",
     "embedded": ["musicxml.xsd, xlink.xsd, xml.xsd (dossier partiscan/schema)"]},
    {"name": "lxml", "dist": ["lxml"], "license": "BSD-3-Clause", "url": "https://lxml.de",
     "role": "Validation des fichiers MusicXML exportés (schéma officiel)",
     "embedded": ["libxml2, libxslt (MIT)"]},
    {"name": "ONNX Runtime", "dist": ["onnxruntime", "onnxruntime_directml"], "license": "MIT", "url": "https://onnxruntime.ai",
     "role": "Exécution des réseaux de neurones"},
    {"name": "NumPy", "dist": ["numpy"], "license": "BSD-3-Clause", "url": "https://numpy.org",
     "role": "Calcul numérique", "embedded": ["OpenBLAS (BSD-3-Clause)"]},
    {"name": "OpenCV (opencv-python-headless)", "dist": ["opencv_python_headless", "opencv_python", "opencv_contrib_python"],
     "license": "Apache-2.0", "url": "https://opencv.org", "role": "Traitement d'image",
     "embedded": ["FFmpeg (LGPL-2.1-or-later)"]},
    {"name": "RapidOCR", "dist": ["rapidocr"], "license": "Apache-2.0", "url": "https://github.com/RapidAI/RapidOCR",
     "role": "Lecture des textes (titres, paroles, indications)",
     "embedded": ["Modèles PP-OCR de PaddleOCR (Apache-2.0)"]},
    {"name": "Shapely", "dist": ["shapely"], "license": "BSD-3-Clause", "url": "https://shapely.readthedocs.io",
     "role": "Géométrie (RapidOCR)", "embedded": ["GEOS (LGPL-2.1-or-later)"]},
    {"name": "pyclipper", "dist": ["pyclipper"], "license": "MIT", "url": "https://github.com/fonttools/pyclipper",
     "role": "Polygones (RapidOCR)", "embedded": ["Clipper (BSL-1.0)"]},
    {"name": "Pillow", "dist": ["pillow"], "license": "MIT-CMU", "url": "https://python-pillow.org",
     "role": "Images"},
    {"name": "PyYAML", "dist": ["pyyaml"], "license": "MIT", "url": "https://pyyaml.org", "role": "Configuration (RapidOCR)"},
    {"name": "OmegaConf", "dist": ["omegaconf"], "license": "BSD-3-Clause", "url": "https://github.com/omry/omegaconf",
     "role": "Configuration (RapidOCR)"},
    {"name": "ANTLR 4 runtime", "dist": ["antlr4_python3_runtime"], "license": "BSD-3-Clause",
     "url": "https://www.antlr.org", "role": "Analyse syntaxique (OmegaConf)"},
    {"name": "Requests", "dist": ["requests"], "license": "Apache-2.0", "url": "https://requests.readthedocs.io",
     "role": "Réseau (RapidOCR)"},
    {"name": "urllib3", "dist": ["urllib3"], "license": "MIT", "url": "https://urllib3.readthedocs.io", "role": "Réseau"},
    {"name": "certifi", "dist": ["certifi"], "license": "MPL-2.0", "url": "https://github.com/certifi/python-certifi",
     "role": "Certificats racine"},
    {"name": "idna", "dist": ["idna"], "license": "BSD-3-Clause", "url": "https://github.com/kjd/idna", "role": "Réseau"},
    {"name": "charset-normalizer", "dist": ["charset_normalizer"], "license": "MIT",
     "url": "https://github.com/jawah/charset_normalizer", "role": "Encodages de texte"},
    {"name": "tqdm", "dist": ["tqdm"], "license": "MPL-2.0 AND MIT", "url": "https://tqdm.github.io", "role": "Progression"},
    {"name": "colorlog", "dist": ["colorlog"], "license": "MIT", "url": "https://github.com/borntyping/python-colorlog",
     "role": "Journal (RapidOCR)"},
    {"name": "coloredlogs / humanfriendly", "dist": ["coloredlogs", "humanfriendly"], "license": "MIT",
     "url": "https://coloredlogs.readthedocs.io", "role": "Journal (ONNX Runtime)"},
    {"name": "colorama", "dist": ["colorama"], "license": "BSD-3-Clause", "url": "https://github.com/tartley/colorama",
     "role": "Couleurs du journal"},
    {"name": "typing_extensions", "dist": ["typing_extensions"], "license": "PSF-2.0",
     "url": "https://github.com/python/typing_extensions", "role": "Compatibilité"},
    {"name": "six", "dist": ["six"], "license": "MIT", "url": "https://github.com/benjaminp/six", "role": "Compatibilité"},
    {"name": "tabulate", "dist": ["tabulate"], "license": "MIT", "url": "https://github.com/astanin/python-tabulate",
     "role": "Tableaux texte"},
    {"name": "Protocol Buffers", "dist": ["protobuf"], "license": "BSD-3-Clause", "url": "https://protobuf.dev",
     "role": "Format des modèles ONNX"},
    {"name": "FlatBuffers", "dist": ["flatbuffers"], "license": "Apache-2.0", "url": "https://flatbuffers.dev",
     "role": "Format des modèles (ONNX Runtime)"},
    {"name": "packaging", "dist": ["packaging"], "license": "Apache-2.0 OR BSD-2-Clause",
     "url": "https://packaging.pypa.io", "role": "Versions"},
    {"name": "sympy / mpmath", "dist": ["sympy", "mpmath"], "license": "BSD-3-Clause",
     "url": "https://www.sympy.org", "role": "Calcul symbolique (ONNX Runtime)"},
    {"name": "psutil", "dist": ["psutil"], "license": "BSD-3-Clause", "url": "https://github.com/giampaolo/psutil",
     "role": "Informations système"},
    {"name": "NetworkX", "dist": ["networkx"], "license": "BSD-3-Clause", "url": "https://networkx.org",
     "role": "Graphes"},
    {"name": "pywin32-ctypes", "dist": ["pywin32_ctypes"], "license": "BSD-3-Clause",
     "url": "https://github.com/enthought/pywin32-ctypes", "role": "Appels Windows"},
    {"name": "TinySoundFont", "dist": None, "license": "MIT",
     "url": "https://github.com/schellingb/TinySoundFont",
     "role": "Synthèse audio de la lecture de la partition (banques SoundFont)",
     "embedded": ["stb_vorbis (Sean Barrett, domaine public / MIT) : décodage des banques .sf3"]},
    {"name": "Banque de sons MuseScore_General", "dist": None, "license": "MIT",
     "url": "https://musescore.org/en/handbook/3/soundfonts-and-sfz-files",
     "role": "Sons des instruments de la lecture audio",
     "embedded": ["FluidR3 (Frank Wen), FluidR3Mono (Michael Cowgill), adaptation S. Christian Collins, "
                  "Temple Blocks (Ethan Winer), Drumline Cymbals (Michael Schorsch)"]},
    {"name": "PyInstaller (chargeur)", "dist": None, "license": "GPL-2.0-or-later + exception", "url": "https://pyinstaller.org",
     "role": "Lancement de l'exécutable (l'exception de licence couvre les programmes fabriqués)"},
]

# packages present at build time but with no role at run time, or deliberately ignored
BUILD_ONLY = {"pip", "setuptools", "wheel", "pyinstaller", "pyinstaller_hooks_contrib", "altgraph", "pefile",
              "partiscan"}


def norm(name: str) -> str:
    return name.lower().replace("-", "_").replace(".", "_")


def known_dists() -> set[str]:
    """Python packages declared in COMPONENTS (+ build-only ones): checked by the build (PartiScan.spec)."""
    out = set(BUILD_ONLY)
    for c in COMPONENTS:
        for d in c.get("dist") or []:
            out.add(norm(d))
    return out


def _versions_live(names) -> dict:
    from importlib import metadata
    out = {}
    for n in names:
        for cand in (n, n.replace("_", "-")):
            try:
                out[n] = metadata.version(cand)
                break
            except Exception:  # noqa: BLE001
                continue
    return out


def components() -> list[dict]:
    """Components with their version (list shown in "About")."""
    bundle = None
    try:
        with open(BUNDLE_FILE, encoding="utf-8") as f:
            bundle = json.load(f)
    except (OSError, ValueError):
        pass
    if bundle is None:
        names = {norm(d) for c in COMPONENTS for d in (c.get("dist") or [])}
        vers = _versions_live(names)
        present = set(vers)
    else:
        vers = bundle.get("versions", {})
        present = set(bundle.get("present", vers))
    out = []
    for c in COMPONENTS:
        dists = [norm(d) for d in (c.get("dist") or [])]
        if dists and not any(d in present for d in dists):
            continue  # not bundled in this version
        v = next((vers[d] for d in dists if d in vers), "")
        if c["name"] == "Python":
            v = platform.python_version()
        if c["name"].startswith("Qt for Python"):
            try:
                from PySide6 import QtCore
                v = f"{v} (Qt {QtCore.qVersion()})" if v else f"Qt {QtCore.qVersion()}"
            except Exception:  # noqa: BLE001
                pass
        out.append(dict(c, version=v or c.get("version", "")))
    return out


def license_text() -> str:
    """Text of PartiScan's AGPL licence (LICENSE file)."""
    here = os.path.dirname(os.path.abspath(__file__))
    for p in (os.path.join(here, "LICENSE"), os.path.join(os.path.dirname(here), "LICENSE")):
        try:
            with open(p, encoding="utf-8") as f:
                return f.read()
        except OSError:
            continue
    return "GNU Affero General Public License, version 3 : https://www.gnu.org/licenses/agpl-3.0.html"
