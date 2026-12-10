# PyInstaller runtime hook (macOS): crash logs go to ~/Library/Logs/PartiScan,
# never inside the .app bundle (writing there would break its code signature).
import os

from partiscan import crashlog

_d = os.path.join(os.path.expanduser("~"), "Library", "Logs", "PartiScan")
try:
    os.makedirs(_d, exist_ok=True)
    crashlog._state["dir"] = _d
except OSError:
    pass
