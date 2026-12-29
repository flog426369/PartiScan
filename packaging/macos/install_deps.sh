#!/bin/bash
# Installs the components of PartiScan built for the oldest macOS supported (MACOS_MIN), whatever the
# macOS of the build machine: pip would otherwise take the files made for the machine itself, and the
# application would not start on an older Mac.
#   bash packaging/macos/install_deps.sh
set -euo pipefail
cd "$(dirname "$0")/../.."
PY="${PYTHON:-python}"
source packaging/macos/min_version.sh
MIN="${MACOS_MIN%%.*}"
ARCH="$(uname -m)"
TAGS=()
for v in $(seq "$MIN" -1 11); do TAGS+=(--platform "macosx_${v}_0_$ARCH" --platform "macosx_${v}_0_universal2"); done
for v in $(seq 15 -1 9); do TAGS+=(--platform "macosx_10_${v}_$ARCH" --platform "macosx_10_${v}_universal2"); done
WHEELS="build_mac/wheels"
rm -rf "$WHEELS"
"$PY" -m pip install --upgrade pip
"$PY" -m pip download --only-binary=:all: "${TAGS[@]}" -d "$WHEELS" -r requirements.txt
"$PY" -m pip install --no-index --find-links "$WHEELS" -r requirements.txt
"$PY" -m pip install --only-binary=:all: pyinstaller
"$PY" -m pip list
