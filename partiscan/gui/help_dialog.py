"""Help: how recognition and learning work."""
from __future__ import annotations

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QTextBrowser, QVBoxLayout

HELP_HTML = """
<h2>Comment utiliser PartiScan</h2>
<p><a href="#modes">1. Les quatre modes</a> ·
<a href="#etapes">2. Comment la partition est lue</a> ·
<a href="#conducteur">3. Conducteurs</a> ·
<a href="#controle">4. Corrections</a> ·
<a href="#apprentissage">5. Apprentissage</a> ·
<a href="#conseils">6. Conseils</a></p>

<h3 id="modes"><a name="modes"></a>1. Les quatre modes</h3>
<p>Le travail se fait en quatre étapes, comme dans un logiciel de notation : les onglets en haut
de la fenêtre. Chaque mode a sa barre d'outils (annuler / rétablir, pages, actions du mode)
et, à droite, un bouton de couleur vers l'étape suivante. Le volet <b>Pages</b>, à gauche,
montre les pages en miniatures : la sélection de pages (Ctrl+clic, Maj+clic) désigne les pages
sur lesquelles agissent les outils.</p>
<p>L'onglet <b>Accueil</b> (aussi Fichier ▸ Nouveau projet) ouvre les projets récents et crée un
projet en choisissant son type : <b>une partie</b>, <b>un conducteur ou une partition multi-instruments</b>,
<b>une partition depuis une copie d'écran</b> (rapide : la capture est lue automatiquement jusqu'au mode
Corrections), <b>un conducteur reconstitué depuis des parties</b> (beta) ou <b>un conducteur amélioré avec
des parties</b> (beta). Le titre et le compositeur sont lus sur la première page ; ils se corrigent, comme le
type, dans Fichier ▸ Informations sur la partition… (Ctrl+I). Les notes sont lues par <b>HOMR</b> ; PartiScan
fournit la structure de la page et tout le reste, et reprend les mesures que HOMR ne lit pas.</p>
<p><b>Un conducteur reconstitué depuis des parties</b> (un ou plusieurs PDF de parties séparées) : PartiScan repère la page où
commence chaque partie (premier système en retrait, titre au-dessus) et lit son nom en haut de la page. Dans le
volet Pages, chaque partie a sa couleur et un bandeau « Partie 2 · Flûte » sur sa première page ; clic droit ▸
Parties à la suite : nouvelle partie à partir de cette page, rattacher à la partie précédente, renommer, détecter
de nouveau. Chaque groupe de pages est lu comme une partie séparée, puis les parties sont réunies (mesure par
mesure) en un conducteur, affiché en continu ; l'export peut écrire un fichier par instrument.</p>
<ol>
<li><b>1. Source</b> — ouvrir des PDF ou des images, coller une capture d'écran
(Win+Maj+S), pivoter, découper une feuille qui porte plusieurs pages, réordonner ou supprimer
des pages dans le volet. À l'ouverture, chaque page scannée est <b>optimisée automatiquement</b>
(résolution, redressement, recadrage, contraste, nettoyage, restauration si besoin ; repère ✦ sur
la miniature, liste dans les notifications). Le panneau de droite règle chaque traitement, en
automatique ou à la main, pour la page, la sélection ou toutes les pages ; les outils à gauche
(main, recadrer, redresser par un trait, gomme, trait) retouchent l'image. « Avant/après »
compare avec l'original ; clic droit ▸ Rétablir l'image d'origine annule tout. Rien n'est perdu :
l'original est conservé. Le type de projet est détecté automatiquement ; il se corrige dans les
<b>Informations</b> du projet (volet Pages, ou Fichier ▸ Informations, Ctrl+I). Une page déjà reconnue puis modifiée porte un repère orange : PartiScan propose de la
relire en quittant le mode.</li>
<li><b>2. Reconnaissance</b> — la page avec ses portées détectées. Partie séparée :
l'instrument (modifiable) et le nombre de portées par système. Conducteur : chaque portée
reliée à son instrument, à vérifier avant la lecture. « Lancer la reconnaissance » lit les
pages ; pendant la lecture, l'avancement s'affiche sur les miniatures et les pages déjà lues
sont corrigeables. Après la lecture, les instruments de chaque système restent modifiables.</li>
<li><b>3. Corrections</b> — l'original en haut, la partition reconnue en bas ; la zone
<b>Erreurs</b> liste les mesures à vérifier.</li>
<li><b>4. Export</b> — MusicXML, MIDI, envoi direct vers votre logiciel de notation,
copie pour MuseScore ; choix des parties exportées et options du fichier.</li>
</ol>

<h3 id="etapes"><a name="etapes"></a>2. Comment la partition est lue</h3>
<p><i>J'ai d'abord développé mon propre moteur de reconnaissance musicale. J'ai eu la surprise d'obtenir, sur mes partitions de test, de meilleurs résultats qu'avec certains outils du marché. J'ai finalement choisi d'y intégrer HOMR, un lecteur de portées à réseau de neurones (licence AGPL), qui lit mieux les notes, en particulier sur les partitions anciennes ou de moindre qualité. PartiScan associe les deux : son moteur interne analyse la page (systèmes, portées, instruments, mesures, clés, nuances, textes) et gère les spécificités des conducteurs d'orchestre ; HOMR relit les notes de chaque portée ; PartiScan corrige ensuite le résultat avec des règles musicales. La partition reconnue est affichée grâce à Verovio (licence LGPL).</i></p>
<p>La reconnaissance enchaîne des étapes simples et vérifiables, chacune s'appuyant sur la
précédente ; des réseaux de neurones les épaulent (symboles, restauration des scans, relecture
des portées par HOMR).</p>
<ol>
<li><b>Image de la page.</b> Un PDF numérique est rendu à 300 dpi (davantage pour les
petites portées des conducteurs). Un scan est redressé puis binarisé. Un scan de faible
qualité peut d'abord être <i>restauré</i> par un réseau qui recolle les traits pâles ou
interrompus (mode Source ▸ Restauration ; réglage général dans Reconnaissance ▸ Restauration
des scans par réseau).</li>
<li><b>Portées.</b> L'épaisseur des lignes et l'<b>interligne</b> sont mesurés : tous les
seuils suivants sont exprimés en interlignes, une partition serrée ou aérée est donc traitée
de la même façon. Les portées sont regroupées en systèmes, puis effacées.</li>
<li><b>Texte.</b> Dans un PDF numérique, titre, compositeur, noms d'instruments, nuances
en toutes lettres, tempos et paroles sont lus dans la couche texte ; sur un scan, les noms
d'instruments et les indications sont lus par reconnaissance de caractères.</li>
<li><b>Objets.</b> Les règles de structure trouvent hampes, têtes, ligatures, barres et
liaisons ; les symboles isolés (clés, altérations, silences, chiffres, nuances…) sont
reconnus par classifieur et par un réseau de symboles.</li>
<li><b>Assemblage.</b> Hauteurs, durées, altérations, articulations, nuances, liaisons,
n-olets, reprises… puis les mesures et les voix. Les portées sont aussi lues par <b>HOMR</b>,
qui lit une portée comme une phrase.</li>
<li><b>Contrôle.</b> Le rythme de chaque mesure est vérifié ; une mesure fausse est corrigée
quand une seule explication simple la rend juste, sinon elle est signalée dans les
<b>Erreurs</b>. Des règles de cohérence (conducteur : altérations, nuances, chiffrages,
armures entre parties) complètent le contrôle.</li>
</ol>

<h3 id="conducteur"><a name="conducteur"></a>3. Conducteurs</h3>
<p>Chaque portée doit être attribuée au bon instrument, même quand le graveur masque les
portées vides ou regroupe des pupitres. PartiScan lit les noms écrits à gauche des portées
(« Fl. », « Cl. 1.2 », « B♭ Tpt. »…) et les compare au dictionnaire des instruments : il en
déduit l'instrument, sa transposition et l'armure réelle. Vérifiez les instruments dans le mode
<b>2. Reconnaissance</b> avant de lancer la lecture : c'est la principale source d'erreurs
d'un conducteur. Une portée non détectée s'ajoute (« Ajouter une portée »), une portée
détectée à tort se supprime par clic droit.</p>
<p>Les objets inutiles pour un instrument (liaisons pour une batterie, paroles pour un
violon…) sont écartés selon Reconnaissance ▸ Objets reconnus par instrument.</p>

<h3 id="controle"><a name="controle"></a>4. Corrections</h3>
<ul>
<li>La zone <b>Erreurs</b> donne les mesures à vérifier (rythme faux, altérations, armures,
instrument monodique…), avec le taux de mesures justes ; F8 / Maj+F8 ou les boutons
« Erreur » de la barre pour passer de l'une à l'autre. Les mesures corrigées restent dans la
liste, cochées.</li>
<li>Cliquer dans l'original ou dans la partition reconnue sélectionne l'élément dans les deux.</li>
<li>Les corrections se font au clavier (durées, hauteurs, altérations…), avec les barres
d'outils de part et d'autre de la partition, ou par le clic droit ; Aide ▸ Raccourcis clavier
(F1). Les raccourcis se modifient dans les Préférences, ou par clic droit sur une entrée de
menu ou de palette.</li>
</ul>

<h3 id="apprentissage"><a name="apprentissage"></a>5. Apprentissage</h3>
<p>PartiScan apprend <b>par profil</b> : type de partition (partie ou conducteur) ×
gravure (moderne ou ancienne) × qualité (PDF numérique, bon, moyen ou faible scan). Un
conducteur moderne en PDF n'influence donc pas la lecture d'un vieux scan. Tout se trouve dans
le menu <b>Apprentissage</b> (affiché en mode avancé : Préférences ▸ Reconnaissance).</p>
<ul>
<li><b>Vos corrections</b> : les remplacements sûrs (altération, silence, nuance) sont
mémorisés ; « Intégrer les corrections de cette partition » les ajoute au profil.</li>
<li><b>Les partitions de référence</b> : un PDF et son MusicXML <i>exact</i>. PartiScan
compare sa lecture au MusicXML, en tire des exemples et règle ses seuils ; un réglage n'est
gardé que s'il améliore le résultat sans dégrader aucune référence du profil.</li>
<li><b>Noms d'instruments</b> : chaque portée réaffectée dans un conducteur apprend le nom
lu devant elle (« Vons » → Violon).</li>
</ul>
<p>Le modèle de base n'est jamais modifié ; l'apprentissage s'exporte et se réimporte
(fichier .pslearn) pour être partagé entre ordinateurs.</p>

<h3 id="conseils"><a name="conseils"></a>6. Conseils pour de meilleurs résultats</h3>
<ul>
<li>Préférez le PDF d'origine à un scan, et un scan à 300-400 dpi en niveaux de gris.</li>
<li>Pour un conducteur, vérifiez les instruments avant la lecture (mode 2).</li>
<li>Corrigez d'abord les mesures signalées dans les Erreurs : elles regroupent la plupart des
fautes de rythme.</li>
<li>Quelques partitions de référence <b>du même style</b> que celles que vous lisez
valent mieux que beaucoup de partitions différentes.</li>
</ul>
"""


def help_html(lang: str | None = None) -> str:
    """Guide text in the interface language (French by default)."""
    from .. import i18n
    lang = lang or i18n.LANG[0]
    if lang == "fr":
        return HELP_HTML
    from . import help_texts
    return i18n.english_variant(getattr(help_texts, f"HELP_HTML_{lang.upper()}", HELP_HTML))


def show_help(parent) -> None:
    from ..i18n import tr
    dlg = QDialog(parent)
    dlg.setWindowTitle(tr("Guide de PartiScan"))
    dlg.resize(760, 680)
    lay = QVBoxLayout(dlg)
    tb = QTextBrowser()
    tb.setOpenExternalLinks(False)
    tb.setHtml(help_html())
    lay.addWidget(tb)
    bb = QDialogButtonBox(QDialogButtonBox.Close)
    bb.rejected.connect(dlg.reject)
    lay.addWidget(bb)
    dlg.exec()
