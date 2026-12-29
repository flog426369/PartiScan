#!/bin/bash
# Builds PartiScan.app and PartiScan-<version>-macos-<arch>.dmg (unsigned: ad-hoc signature only).
# Run from the PartiScan folder, after packaging/macos/install_deps.sh (requirements.txt and PyInstaller):
#   bash packaging/macos/build_macos.sh
# Result: build_mac/PartiScan-<version>-macos-<arm64|intel>.dmg
set -euo pipefail
cd "$(dirname "$0")/../.."
PY="${PYTHON:-python}"
source packaging/macos/min_version.sh
VERSION=$("$PY" -c "import partiscan; print(partiscan.__version__)")
case "$(uname -m)" in arm64) ARCH=arm64 ;; *) ARCH=intel ;; esac
OUT="build_mac"
mkdir -p "$OUT"

echo "== Icon"
rm -rf "$OUT/PartiScan.iconset"
"$PY" packaging/macos/make_iconset.py "$OUT/PartiScan.iconset"
iconutil -c icns "$OUT/PartiScan.iconset" -o "$OUT/PartiScan.icns"

echo "== Audio playback: TinySoundFont library and SoundFont"
"$PY" tools/build_tsf.py || echo "ATTENTION : bibliothèque TinySoundFont non compilée (outils Xcode absents ?) : lecture par MIDI système"
"$PY" tools/get_soundfont.py || echo "ATTENTION : banque de sons non téléchargée"

echo "== PyInstaller"
rm -rf dist/PartiScan dist/PartiScan.app
"$PY" -m PyInstaller packaging/macos/PartiScan.spec --noconfirm --distpath dist --workpath "$OUT/work"
APP="dist/PartiScan.app"

echo "== Oldest macOS supported: $MACOS_MIN"
"$PY" packaging/macos/min_macos.py "$APP" "$MACOS_MIN"

echo "== Ad-hoc signature (no Apple Developer certificate)"
codesign --force --deep --sign - "$APP"
codesign --verify --deep --strict "$APP"

echo "== Smoke test"
"$PY" packaging/macos/smoke_test.py "$APP/Contents/MacOS/PartiScan"

echo "== Disk image"
STAGE="$OUT/dmg"
rm -rf "$STAGE"
mkdir -p "$STAGE"
ditto "$APP" "$STAGE/PartiScan.app"
ln -s /Applications "$STAGE/Applications"
cp packaging/macos/LISEZMOI-macOS.txt "$STAGE/LISEZMOI - READ ME.txt"
DMG="$OUT/PartiScan-$VERSION-macos-$ARCH.dmg"
rm -f "$DMG"
hdiutil create -volname "PartiScan $VERSION" -srcfolder "$STAGE" -fs HFS+ -format ULMO -ov "$DMG"
shasum -a 256 "$DMG" | tee "$DMG.sha256"
echo "Disk image: $DMG"
