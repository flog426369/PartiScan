# -*- mode: python ; coding: utf-8 -*-
# macOS build of PartiScan: PartiScan.app (then put in a .dmg by build_macos.sh).
# Also used for the Linux build (release.yml): there BUNDLE is skipped, dist/PartiScan is the program.
#   pyinstaller packaging/macos/PartiScan.spec --noconfirm
# Same contents and component check as the Windows build (packaging/windows/PartiScan.spec):
# each embedded Python package must be listed in partiscan/third_party.py (list shown in "About").
import json
import os
import shutil
import sys
from importlib import metadata

from PyInstaller.utils.hooks import collect_all, collect_dynamic_libs

ROOT = os.path.abspath(os.path.join(SPECPATH, "..", ".."))
sys.path.insert(0, ROOT)
import partiscan  # noqa: E402
from partiscan import third_party as TP  # noqa: E402

WORK = os.path.join(ROOT, "build_mac", "extra")
ICNS = os.path.join(ROOT, "build_mac", "PartiScan.icns")      # made by build_macos.sh (iconutil)
shutil.rmtree(WORK, ignore_errors=True)
os.makedirs(WORK, exist_ok=True)

# ------------------------------------------------------------ PartiScan files
datas, binaries, hidden = [], [], ["PySide6.QtSvg"]
pkg = os.path.join(ROOT, "partiscan")
for dp, dns, fns in os.walk(pkg):
    dns[:] = [d for d in dns if d != "__pycache__"]
    for fn in fns:
        if fn.endswith((".py", ".pyc", ".c", ".h")) or fn == "third_party_bundle.json" or fn.endswith(".part"):
            continue    # (sources of the TinySoundFont library: partiscan/native/src)
        src = os.path.join(dp, fn)
        datas.append((src, os.path.relpath(dp, ROOT)))
datas.append((os.path.join(ROOT, "LICENSE"), "partiscan"))
binaries += collect_dynamic_libs("onnxruntime")
for mod in ("verovio", "pymupdf", "rapidocr"):
    d, b, h = collect_all(mod)
    datas += d
    binaries += b
    hidden += h
# audio playback: Qt audio output (QAudioSink) and the SoundFont synthesiser (ctypes, partiscan/native);
# the SoundFont itself (partiscan/sound/*.sf3, tools/get_soundfont.py) is one of the data files above
hidden += ["PySide6.QtMultimedia", "partiscan.tsf", "partiscan.audio", "partiscan.playback"]
if not any(f.endswith((".sf2", ".sf3")) for f in os.listdir(os.path.join(pkg, "sound"))):
    print("ATTENTION : aucune banque de sons dans partiscan/sound (python tools/get_soundfont.py) : "
          "la lecture audio utilisera le synthétiseur MIDI du système")
hidden += ["partiscan.i18n_runtime", "partiscan.i18n_complements", "partiscan.i18n_extra",
           "partiscan.omr.homr_reader", "partiscan.omr.homr.transformer.staff2score",
           "partiscan.omr.homr.music_xml_generator"]

EXCLUDES = ["torch", "torchvision", "tkinter", "_tkinter", "matplotlib", "IPython", "pytest", "cairosvg",
            "pymupdf4llm", "pymupdf_layout", "PyInstaller", "pip", "setuptools",
            # optional dependencies of PyMuPDF / RapidOCR that PartiScan does not use
            "pandas", "scipy", "lxml", "openpyxl", "xlsxwriter", "odf", "fsspec", "jinja2", "markupsafe",
            "cryptography", "cffi", "bs4", "soupsieve", "fontTools", "cuda", "tensorrt", "threadpoolctl",
            "defusedxml", "chardet", "attr", "attrs", "dateutil", "et_xmlfile",
            "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.QtQuick3D", "PySide6.QtCharts",
            "PySide6.QtDataVisualization", "PySide6.QtGraphs", "PySide6.QtBluetooth", "PySide6.QtNfc",
            "PySide6.QtSensors", "PySide6.QtSerialPort", "PySide6.QtDesigner", "PySide6.QtTest"]

a = Analysis(
    [os.path.join(ROOT, "run_partiscan.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
    optimize=0,
)

# ------------------------------------------------------------ component check
top = set()
for name, *_ in a.pure:
    top.add(name.split(".")[0])
for dest, src, _typ in list(a.binaries) + list(a.datas):
    part = dest.replace("\\", "/").split("/")[0]
    top.add(part.split(".")[0])
pkg_dists = metadata.packages_distributions()
embedded = set()
for t in top:
    for d in pkg_dists.get(t, []):
        embedded.add(TP.norm(d))
unknown = sorted(embedded - TP.known_dists())
if unknown:
    raise SystemExit("Composants embarqués absents de partiscan/third_party.py (À propos) : "
                     + ", ".join(unknown) + "\nAjoutez-les (nom, licence, rôle) ou excluez-les dans le .spec.")
print("Composants embarqués contrôlés :", ", ".join(sorted(embedded - TP.BUILD_ONLY)))

versions = {}
for d in sorted(embedded):
    for cand in (d, d.replace("_", "-")):
        try:
            versions[d] = metadata.version(cand)
            break
        except metadata.PackageNotFoundError:
            continue
bundle = os.path.join(WORK, "third_party_bundle.json")
with open(bundle, "w", encoding="utf-8") as f:
    json.dump({"partiscan": partiscan.__version__, "present": sorted(embedded), "versions": versions}, f,
              indent=1)
a.datas.append(("partiscan/third_party_bundle.json", bundle, "DATA"))

# ------------------------------------------------------------ licence texts
lic_root = os.path.join(WORK, "licences")


def _add_licence(dest_dir, src):
    os.makedirs(os.path.join(lic_root, dest_dir), exist_ok=True)
    shutil.copy(src, os.path.join(lic_root, dest_dir, os.path.basename(src)))


_add_licence("PartiScan", os.path.join(ROOT, "LICENSE"))
_add_licence("HOMR", os.path.join(ROOT, "partiscan", "omr", "homr", "LICENSE"))
_add_licence("HOMR", os.path.join(ROOT, "partiscan", "omr", "homr", "LICENSE_WEIGHTS.md"))
_add_licence("TinySoundFont (MIT)", os.path.join(ROOT, "partiscan", "native", "src", "LICENSE-TinySoundFont.txt"))
for nm in ("MuseScore_General_License.md", "LISEZMOI.md"):
    p = os.path.join(ROOT, "partiscan", "sound", nm)
    if os.path.exists(p):
        _add_licence("Banque de sons MuseScore_General (MIT)", p)
for nm in ("LICENSE.txt", "LICENSE"):
    p = os.path.join(sys.base_prefix, nm)
    if os.path.exists(p):
        _add_licence("Python", p)
        break
for d in sorted(embedded - TP.BUILD_ONLY):
    try:
        dist = metadata.distribution(d)
    except metadata.PackageNotFoundError:
        try:
            dist = metadata.distribution(d.replace("_", "-"))
        except metadata.PackageNotFoundError:
            continue
    for f in dist.files or []:
        fn = str(f).replace("\\", "/")
        base = fn.rsplit("/", 1)[-1].upper()
        lic_name = base.startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE", "THIRDPARTY", "THIRD_PARTY"))
        if (".dist-info/" in fn and (lic_name or "/licenses/" in fn.lower())) \
                or (lic_name and fn.count("/") <= 2 and not fn.endswith((".py", ".pyc"))):
            src = str(f.locate())
            if os.path.isfile(src):
                _add_licence(d, src)
# SMuFL fonts (OFL) and Qt (LGPL-3.0: same text as the one attached to Verovio)
_add_licence("Polices musicales SMuFL (OFL-1.1)", os.path.join(ROOT, "packaging", "windows", "licences_extra", "OFL-1.1.txt"))
for nm in ("COPYING.LESSER", "COPYING"):
    p = os.path.join(lic_root, "verovio", nm)
    if os.path.exists(p):
        _add_licence("Qt 6 - PySide6 (LGPL-3.0)", p)
with open(os.path.join(lic_root, "LISEZMOI.txt"), "w", encoding="utf-8") as f:
    f.write("Textes de licence de PartiScan (AGPL-3.0-or-later) et des composants embarqués.\n"
            "Liste complète avec versions : PartiScan, menu Aide > À propos > Composants.\n"
            "Polices musicales SMuFL (Bravura, Petaluma, Leland, Leipzig, Gootville) : SIL Open Font License 1.1, "
            "https://openfontlicense.org\n"
            "Qt 6 et Qt WebEngine : LGPL-3.0 (https://www.qt.io/licensing) ; Chromium : "
            "https://chromium.googlesource.com/chromium/src/+/HEAD/LICENSE\n"
            "MuPDF : AGPL-3.0 (https://mupdf.com/licensing)\n")
for dp, _dns, fns in os.walk(lic_root):
    for fn in fns:
        src = os.path.join(dp, fn)
        a.datas.append((os.path.join("licences", os.path.relpath(src, lic_root)).replace("\\", "/"), src, "DATA"))

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PartiScan",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="PartiScan")

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="PartiScan.app",
        icon=ICNS if os.path.exists(ICNS) else None,
        bundle_identifier="io.github.flog426369.partiscan",
        version=partiscan.__version__,
        info_plist={
            "CFBundleName": "PartiScan",
            "CFBundleDisplayName": "PartiScan",
            "CFBundleShortVersionString": partiscan.__version__,
            "CFBundleVersion": partiscan.__version__,
            "CFBundleDevelopmentRegion": "en",
            "CFBundleLocalizations": ["fr", "en", "de", "es"],   # languages of the interface, for macOS
            "NSHighResolutionCapable": True,
            "NSHumanReadableCopyright": "PartiScan, AGPL-3.0-or-later",
            "LSApplicationCategoryType": "public.app-category.music",
            "LSMinimumSystemVersion": "12.0",
        },
    )
