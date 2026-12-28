"""End of the process: immediate, with its exit code, without the end code of the libraries nor of Python."""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_leave_ends_at_once_with_the_exit_code():
    code = ("import atexit, sys, threading, time\n"
            "from partiscan.__main__ import _leave\n"
            "atexit.register(lambda: print('atexit', flush=True))\n"
            "threading.Thread(target=time.sleep, args=(60,)).start()\n"   # (a task still running does not hold it)
            "print('saved', flush=True)\n"
            "_leave(7)\n"
            "print('still there', flush=True)\n")
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=30)
    assert r.returncode == 7 and r.stdout.split() == ["saved"]
