#!/bin/sh
# Starts PartiScan (macOS / Linux). First launch: installation of the dependencies.
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv && .venv/bin/pip install -r requirements.txt || exit 1
fi
# audio playback: TinySoundFont library built once (needs a C compiler; otherwise system MIDI)
ls partiscan/native/*/libtsf.* >/dev/null 2>&1 || .venv/bin/python tools/build_tsf.py >/dev/null 2>&1 || true
exec .venv/bin/python -m partiscan "$@"
