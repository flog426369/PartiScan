"""Met à jour le site GitHub Pages de PartiScan (branche gh-pages).

Copie le manuel depuis le dépôt (partiscan/manual d'une branche, main par défaut),
y ajoute les balises utiles au référencement (description, canonical, hreflang),
puis régénère sitemap.xml.

Usage, depuis la racine de la branche gh-pages :
    python outils/maj_site.py CHEMIN_DU_DEPOT [REF]
Exemple :
    python outils/maj_site.py ../PartiScan origin/main
"""
import datetime
import io
import pathlib
import re
import shutil
import subprocess
import sys
import tarfile

BASE = "https://flog426369.github.io/PartiScan/"
SITE = pathlib.Path(__file__).resolve().parent.parent

# fichier -> (langue, URL publique, description)
MANUEL = {
    "index.html": ("fr", BASE + "manual/",
                   "Manuel de PartiScan, logiciel libre de reconnaissance optique de partitions (OMR) "
                   "pour conducteurs : ouvrir un PDF ou un scan, relire, corriger et exporter en MusicXML."),
    "index.en.html": ("en", BASE + "manual/index.en.html",
                      "PartiScan user manual: free, open-source optical music recognition (OMR) for full "
                      "scores. Open a PDF or scan, review, correct and export to MusicXML."),
    "index.de.html": ("de", BASE + "manual/index.de.html",
                      "PartiScan-Handbuch: freie Notenerkennung (OMR) für Partituren. PDF oder Scan öffnen, "
                      "prüfen, korrigieren und als MusicXML exportieren."),
    "index.es.html": ("es", BASE + "manual/index.es.html",
                      "Manual de PartiScan: reconocimiento óptico de partituras (OMR) libre y gratuito para "
                      "partituras de orquesta. Abrir un PDF o escaneo, revisar, corregir y exportar a MusicXML."),
}
PAGES = [  # (URL, priorité)
    (BASE, "1.0"),
    (BASE + "fr/", "1.0"),
    (BASE + "photoscore-alternative/", "0.9"),
    (BASE + "fr/alternative-photoscore/", "0.9"),
] + [(url, "0.8") for _, url, _ in MANUEL.values()]
MARQUE = "<!-- seo-partiscan -->"


def copier_manuel(depot: str, ref: str) -> None:
    archive = subprocess.run(["git", "-C", depot, "archive", ref, "partiscan/manual"],
                             check=True, capture_output=True).stdout
    cible = SITE / "manual"
    shutil.rmtree(cible, ignore_errors=True)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        for m in tar.getmembers():
            if not m.isfile():
                continue
            rel = pathlib.PurePosixPath(m.name).relative_to("partiscan/manual")
            dest = cible / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(tar.extractfile(m).read())


def balises(fichier: str) -> str:
    lang, url, desc = MANUEL[fichier]
    lignes = [MARQUE,
              f'<meta name="description" content="{desc}">',
              f'<link rel="canonical" href="{url}">']
    for _, (l, u, _) in MANUEL.items():
        lignes.append(f'<link rel="alternate" hreflang="{l}" href="{u}">')
    lignes.append(f'<link rel="alternate" hreflang="x-default" href="{MANUEL["index.en.html"][1]}">')
    lignes.append(f'<meta property="og:image" content="{BASE}manual/images/accueil.jpg">')
    return "\n".join(lignes) + "\n"


def annoter_manuel() -> None:
    for fichier in MANUEL:
        p = SITE / "manual" / fichier
        html = p.read_text(encoding="utf-8")
        if MARQUE in html:
            continue
        html, n = re.subn(r"(</title>\s*\n)", lambda m: m.group(1) + balises(fichier), html, count=1)
        if n != 1:
            sys.exit(f"<title> introuvable dans {fichier}")
        p.write_text(html, encoding="utf-8", newline="\n")


def ecrire_sitemap() -> None:
    jour = datetime.date.today().isoformat()
    corps = "".join(
        f"  <url><loc>{u}</loc><lastmod>{jour}</lastmod><priority>{pr}</priority></url>\n"
        for u, pr in PAGES)
    (SITE / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + corps + "</urlset>\n",
        encoding="utf-8", newline="\n")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    copier_manuel(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "main")
    annoter_manuel()
    ecrire_sitemap()
    print("Site à jour :", SITE)
