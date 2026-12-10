"""Puts a PyInstaller folder (dist/PartiScan) into the portable archive published on GitHub.

    python packaging/portable/package.py windows <dist/PartiScan> <output folder>
    python packaging/portable/package.py linux   <dist/PartiScan> <output folder>

Result: PartiScan-<version>-portable-win64.zip or PartiScan-<version>-linux-x86_64.tar.gz, holding one
folder PartiScan-<version>/ with the program, licences/ (texts of the embedded components), LICENSE.txt,
the read-me and, on Linux, installer-raccourci.sh (applications menu)."""
from __future__ import annotations

import hashlib
import os
import shutil
import sys
import tarfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, ROOT)
from partiscan import __version__ as VERSION  # noqa: E402


def main() -> int:
    kind, dist, out = sys.argv[1], os.path.abspath(sys.argv[2]), os.path.abspath(sys.argv[3])
    top = f"PartiScan-{VERSION}"
    stage = os.path.join(out, "stage")
    shutil.rmtree(stage, ignore_errors=True)
    dest = os.path.join(stage, top)
    shutil.copytree(dist, dest, symlinks=True)
    lic = os.path.join(dest, "_internal", "licences")
    if os.path.isdir(lic):
        shutil.copytree(lic, os.path.join(dest, "licences"))
    shutil.copy(os.path.join(ROOT, "LICENSE"), os.path.join(dest, "LICENSE.txt"))
    with open(os.path.join(HERE, f"LISEZMOI-{kind}.txt"), encoding="utf-8", newline="") as f:
        text = f.read().replace("{VERSION}", VERSION)
    with open(os.path.join(dest, "LISEZMOI - README.txt"), "w", encoding="utf-8", newline="") as f:
        f.write(text)
    if kind == "windows":
        archive = os.path.join(out, f"{top}-portable-win64.zip")
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for dp, _dns, fns in os.walk(stage):
                for fn in fns:
                    p = os.path.join(dp, fn)
                    z.write(p, os.path.relpath(p, stage).replace(os.sep, "/"))
    else:
        sh = os.path.join(dest, "installer-raccourci.sh")
        shutil.copy(os.path.join(HERE, "installer-raccourci.sh"), sh)
        os.chmod(sh, 0o755)
        os.chmod(os.path.join(dest, "PartiScan"), 0o755)
        archive = os.path.join(out, f"{top}-linux-x86_64.tar.gz")
        with tarfile.open(archive, "w:gz", compresslevel=6) as t:
            t.add(dest, arcname=top)
    h = hashlib.sha256()
    with open(archive, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    with open(archive + ".sha256", "w", encoding="ascii") as f:
        f.write(f"{h.hexdigest()}  {os.path.basename(archive)}\n")
    shutil.rmtree(stage)
    print(archive, h.hexdigest())
    return 0


if __name__ == "__main__":
    sys.exit(main())
