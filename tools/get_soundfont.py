"""Downloads the SoundFont shipped with PartiScan for audio playback: MuseScore_General.sf3 (MIT license,
about 36 MB), into partiscan/sound. Run once before building the executable (MSIX, macOS, portable);
in development too, to hear the score with this bank (otherwise: the system MIDI synthesiser).

    python tools/get_soundfont.py

The file is not kept in the Git repository (size): see .gitignore."""
import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEST = os.path.join(ROOT, "partiscan", "sound")
BASE = "https://ftp.osuosl.org/pub/musescore/soundfont/MuseScore_General/"
FILES = [("MuseScore_General.sf3", True), ("MuseScore_General_License.md", False),
         ("MuseScore_General_Readme.md", False)]


def fetch(name: str) -> str:
    path = os.path.join(DEST, name)
    tmp = path + ".part"
    print("Téléchargement :", BASE + name)
    with urllib.request.urlopen(BASE + name, timeout=60) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        got = 0
        while True:
            block = r.read(1 << 20)
            if not block:
                break
            f.write(block)
            got += len(block)
            if total:
                print(f"\r  {got * 100 // total} %", end="", flush=True)
    print()
    os.replace(tmp, path)
    return path


def main() -> int:
    os.makedirs(DEST, exist_ok=True)
    for name, required in FILES:
        path = os.path.join(DEST, name)
        if os.path.isfile(path) and os.path.getsize(path) > 0 and "--force" not in sys.argv:
            print("Déjà présent :", path)
            continue
        try:
            path = fetch(name)
        except OSError as e:
            if required:
                print("Échec du téléchargement :", e)
                return 1
            print("(facultatif, non téléchargé :", name, "-", e, ")")
            continue
        if name.endswith(".sf3"):
            with open(path, "rb") as f:
                head = f.read(12)
            if head[:4] != b"RIFF" or head[8:12] != b"sfbk":
                os.remove(path)
                print("Fichier reçu invalide (pas une SoundFont)")
                return 1
    print("Banque de sons prête :", DEST)
    return 0


if __name__ == "__main__":
    sys.exit(main())
