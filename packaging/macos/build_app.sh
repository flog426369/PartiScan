#!/bin/sh
# Builds dist/PartiScan.app (and dist/PartiScan-<version>-macos-<arch>.dmg) with PyInstaller.
#   packaging/macos/build_app.sh
# Needs the .venv of the project (see README), with Python 3.10 to 3.13 on Intel Macs
# (onnxruntime has no Intel macOS wheel for Python 3.14).
set -e
cd "$(dirname "$0")/../.."
PY=.venv/bin/python
[ -x "$PY" ] || { echo "No .venv: create it first (see README)"; exit 1; }
"$PY" -m pip install -q "pyinstaller>=6"

# Some PySide6 installs leave an empty Versions/Resources folder in the Qt frameworks; PyInstaller then
# takes it for a framework version and misplaces QtWebEngineProcess (score view fails, signature invalid).
QTLIB=$("$PY" -c "import os, PySide6; print(os.path.join(os.path.dirname(PySide6.__file__), 'Qt', 'lib'))")
find "$QTLIB" -path '*.framework/Versions/Resources' -type d -empty -prune -exec rmdir {} \; 2>/dev/null || true

# icon: icon.svg -> 1024 px PNG (Qt) -> iconset -> .icns
ICONSET=build/macos/PartiScan.iconset
rm -rf "$ICONSET" && mkdir -p "$ICONSET"
QT_QPA_PLATFORM=offscreen "$PY" - <<'PYEOF'
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtCore import Qt
app = QGuiApplication([])
img = QImage(1024, 1024, QImage.Format_ARGB32)
img.fill(Qt.transparent)
p = QPainter(img)
QSvgRenderer("icon.svg").render(p)
p.end()
img.save("build/macos/icon_1024.png")
PYEOF
for s in 16 32 128 256 512; do
  sips -z $s $s build/macos/icon_1024.png --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
  d=$((s * 2))
  sips -z $d $d build/macos/icon_1024.png --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o build/macos/PartiScan.icns

"$PY" -m PyInstaller packaging/macos/PartiScan.spec --noconfirm --clean \
  --distpath dist --workpath build/macos/pyinstaller

VERSION=$("$PY" -c "import partiscan; print(partiscan.__version__)")
DMG="dist/PartiScan-$VERSION-macos-$(uname -m).dmg"
rm -f "$DMG"
STAGE=build/macos/dmg && rm -rf "$STAGE" && mkdir -p "$STAGE"
cp -R dist/PartiScan.app "$STAGE/" && ln -s /Applications "$STAGE/Applications"
hdiutil create -volname "PartiScan $VERSION" -srcfolder "$STAGE" -ov -format UDZO "$DMG" >/dev/null
echo
echo "App: dist/PartiScan.app"
echo "DMG: $DMG"
