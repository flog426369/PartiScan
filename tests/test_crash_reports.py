"""Reports of the previous session: a stop coming from outside (neither a Python stack nor
a minidump: Windows shutdown, remote PC switched off…) is logged without a warning at
startup; a real crash (faulthandler stack) gives a report and the warning."""
import os

from partiscan import crashlog


DEAD = 2 ** 22 + 12345   # process id that does not exist


def _run(tmp_path, fault_text, pid=DEAD):
    d = str(tmp_path)
    lock = f"session-{pid}.lock"
    fault = f"faulthandler-{pid}.log"
    with open(os.path.join(d, lock), "w", encoding="utf-8") as f:
        f.write(f"2026-12-05 10:00:00 pid {pid}")
    with open(os.path.join(d, fault), "w", encoding="utf-8") as f:
        f.write(fault_text)
    saved = dict(crashlog._state)
    crashlog._state.update(dir=d, installed=False)
    try:
        prev = crashlog.install()
        crashlog.shutdown()
    finally:
        for k in ("log", "actions", "fault"):
            try:
                crashlog._state[k] and crashlog._state[k].close()
            except Exception:  # noqa: BLE001
                pass
        crashlog._state.clear()
        crashlog._state.update(saved)
    reports = [n for n in os.listdir(d) if n.startswith("crash-")]
    return prev, reports, d


def test_external_stop_without_warning(tmp_path):
    prev, reports, d = _run(tmp_path, "")
    assert prev is None
    assert len(reports) == 1
    with open(os.path.join(d, reports[0]), encoding="utf-8") as f:
        assert f.readline().startswith("Fin inattendue")
    assert not [n for n in os.listdir(d) if n.endswith(".lock")]


def test_real_crash_reported(tmp_path):
    prev, reports, d = _run(tmp_path, "Fatal Python error: Segmentation fault\n  File \"x.py\", line 1")
    assert prev and os.path.basename(prev) in reports
    with open(prev, encoding="utf-8") as f:
        assert f.readline().startswith("Arrêt brutal")


def test_other_open_instance_no_report(tmp_path):
    import subprocess
    import sys
    import time
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        time.sleep(0.3)
        prev, reports, d = _run(tmp_path, "", pid=other.pid)
        assert prev is None and reports == []
        assert os.path.exists(os.path.join(d, f"session-{other.pid}.lock"))   # left to its instance
    finally:
        other.kill()
