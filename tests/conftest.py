"""Tests isolated from personal data: the user's dictionaries, learned labels and learning
profiles (AppData\\Roaming\\PartiScan on Windows) are not read. Without this, a test could
fail on the user's PC and nowhere else (label "Fl./Picc." learned as Piccolo)."""
import os
import tempfile

_TMP = tempfile.mkdtemp(prefix="partiscan_tests_")
os.environ["APPDATA"] = _TMP
os.environ["XDG_CONFIG_HOME"] = _TMP
os.environ.pop("PARTISCAN_LEARNING_DIR", None)
