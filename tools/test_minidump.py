"""Test: writes a minidump by crashing on purpose (access to address 0)."""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from partiscan import crashdump
d = os.path.join(tempfile.gettempdir(), "partiscan_dumptest")
os.makedirs(d, exist_ok=True)
print("minidump installé :", crashdump.install_minidump(d), "dossier :", d, flush=True)
import faulthandler
faulthandler._read_null()  # real invalid memory access (outside the ctypes protection)
