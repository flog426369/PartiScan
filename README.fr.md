# PartiScan

[English](README.md) · **Français**

**Reconnaissance optique de partitions pensée pour les conducteurs : lire, relire, corriger, exporter en MusicXML.**

[![Télécharger PartiScan](https://img.shields.io/github/v/release/flog426369/partiscan?label=T%C3%A9l%C3%A9charger&style=for-the-badge)](https://github.com/flog426369/partiscan/releases/latest)

**⬇️ [Télécharger la dernière version](https://github.com/flog426369/partiscan/releases/latest)** pour Windows, macOS ou Linux : gratuit, sans installation.

![Accueil de PartiScan](docs/images/accueil.png)

## Pourquoi PartiScan ?

Je suis arrangeur et chef d'orchestre, et je produis beaucoup de partitions et d'arrangements. Pendant des années, j'ai transcrit mes conducteurs avec PhotoScore. Mais il n'évolue plus guère, et ses limites finissaient par freiner mon travail. Les autres solutions du marché répondaient mal à mon besoin : transcrire des conducteurs complets, et surtout disposer d'un éditeur qui facilite la relecture et la correction, page originale sous les yeux, comme le faisait PhotoScore.

Au départ, je voulais simplement en créer un équivalent en « vibe coding », sur le modèle d'[ArtCraft](https://getartcraft.com/). Très vite, j'ai pu ajouter tout ce que je n'avais jamais eu :

- **plus d'objets musicaux reconnus** : trémolos, notation des percussions, petites notes, voltas, paroles… ;
- **une reconnaissance guidée par des règles musicales** : tessitures, techniques instrumentales, répétition des motifs, altérations… ;
- **une vraie gestion des portées à géométrie variable** pour les conducteurs symphoniques (portées masquées, pupitres regroupés) ;
- **un éditeur musical moderne**, inspiré des logiciels de notation actuels, avec des **raccourcis clavier personnalisables** pour retrouver ceux de son propre logiciel ;
- **l'amélioration automatique des scans de mauvaise qualité**, avec restauration par réseau de neurones ;
- **un export MusicXML plus propre**, qui passe mieux dans Dorico (souvent capricieux avec ce format), MuseScore ou Sibelius ;
- **la reconstitution d'un conducteur à partir des parties séparées** : lues seules, les parties permettent de reconstruire le conducteur d'orchestre ;
- **une meilleure lecture du conducteur grâce aux parties individuelles** : lues avec le conducteur, elles servent à vérifier et corriger sa reconnaissance ;
- **la séparation automatique des instruments notés sur une même portée** (deux flûtes, cors 1-2…), et l'extraction de seulement ce dont on a besoin.

## Deux moteurs de reconnaissance combinés

Les deux moteurs ne font pas le même travail, et c'est ce qui fait leur force :

- **le moteur PartiScan** comprend la page : il trouve les systèmes et les portées, lit les noms d'instruments, rattache chaque portée à sa partie (même quand le graveur masque les portées vides), découpe les mesures et reconnaît les symboles que HOMR ignore : nuances, soufflets, articulations, liaisons, trémolos, percussions, textes. Il a été entraîné sur des partitions que j'ai réalisées, sur des partitions du domaine public (IMSLP) et sur des partitions générées ;
- **[HOMR](https://github.com/liebharc/homr)**, l'un des meilleurs moteurs open source, lit une portée comme une phrase : son réseau de neurones (un « transformer ») écrit la suite des notes, durées et altérations en tenant compte de ce qu'il a déjà lu. Il excelle sur les gravures anciennes ou abîmées, mais HOMR n'est pas optimisé pour la lecture de conducteurs d'orchestre.

PartiScan garde donc toujours la structure du conducteur et confie à HOMR la lecture des notes, portée par portée. Les mesures des deux lectures sont mises en correspondance ; une ligne où HOMR ne retrouve pas le même nombre de mesures reste celle de PartiScan. Les nuances, articulations et liaisons lues par PartiScan sont conservées. Enfin, les règles musicales (tessitures, motifs répétés, altérations, cohérence entre les pupitres) s'appliquent au résultat, et les mesures encore douteuses sont signalées pour la relecture.

La lecture se fait en **HOMR/PS** : HOMR lit toutes les notes, PartiScan fournit la structure et garde sa propre lecture sur les lignes où HOMR ne trouve pas le même nombre de mesures que lui.

![La lecture HOMR/PS](docs/images/moteurs_homr_ps.png)

## En images

**1. Source** : préparation des pages (recadrage, redressement, nettoyage), avant / après.

![Mode Source](docs/images/source.png)

**2. Reconnaissance** : chaque portée lue est rattachée à son instrument, d'après les noms écrits sur la page.

![Mode Reconnaissance, page](docs/images/reconnaissance.png)

Vue d'ensemble du conducteur : les portées de chaque instrument, système par système, et les anomalies à vérifier.

![Mode Reconnaissance, vue d'ensemble](docs/images/vue_ensemble.png)

**3. Corrections** : l'original et la partition reconnue côte à côte ; les mesures douteuses sont signalées en rouge et listées avec la nature de l'erreur (rythme, altérations…).

![Mode Corrections](docs/images/corrections.png)

**4. Export** : vers Dorico, MuseScore, Sibelius, en MusicXML ou en MIDI, par conducteur ou par partie.

![Mode Export](docs/images/export.png)

## Libre et ouvert

J'ai d'abord développé PartiScan pour mon propre usage. Je suis très heureux de le publier en open source, pour que d'autres en profitent et contribuent à l'améliorer. Si, comme moi, vous avez rêvé d'un outil qui fait tout cela, PartiScan est fait pour vous.

**Vos retours m'intéressent** : partagez vos expériences, vos idées et les problèmes rencontrés dans les [Discussions](https://github.com/flog426369/partiscan/discussions) et les [Issues](https://github.com/flog426369/partiscan/issues) du projet.

*PartiScan a été entièrement développé en « vibe coding » avec Claude (Anthropic).*

---

# Mode d'emploi

**Manuel complet** (avec captures et schémas) : [docs/manuel/index.html](docs/manuel/index.html). Le résumé ci-dessous reprend l'essentiel.

Reconnaissance optique de partitions (OMR) : on ouvre un PDF ou des images de partitions, le logiciel lit la musique, on corrige les erreurs dans l'éditeur, puis on exporte en **MusicXML** (et en MIDI).

Le fonctionnement reprend celui de PhotoScore, sans la reconnaissance manuscrite. On passe par trois étapes : **ouvrir → lire → corriger**.

## Installation (Windows)

1. Installez **Python 3.10 ou plus récent** depuis python.org. Cochez « Add Python to PATH ».
2. Double-cliquez sur **`lancer_partiscan.bat`**.
   - Au premier lancement, le script crée un environnement Python dans le dossier et installe les dépendances (PySide6, PyMuPDF, Verovio, OpenCV, NumPy). Comptez quelques minutes, avec une connexion Internet.
   - Les lancements suivants sont immédiats.

Pour fabriquer un exécutable autonome à distribuer, lancez `construire_exe.bat` (PyInstaller). Le résultat se trouve dans `dist\PartiScan\`.

Sous macOS ou Linux, utilisez `./lancer_partiscan.sh`.

## Installation (macOS)

Téléchargez la [dernière version](https://github.com/flog426369/partiscan/releases/latest) : `PartiScan-…-macos-arm64.dmg` pour les puces Apple (M1, M2, M3…), `PartiScan-…-macos-intel.dmg` pour les processeurs Intel (macOS 12 ou plus récent). Ouvrez l'image disque et faites glisser PartiScan dans Applications. PartiScan n'est pas signé par Apple : le premier lancement est bloqué. Ouvrez alors Réglages Système ▸ Confidentialité et sécurité et cliquez sur « Ouvrir quand même » en face de « PartiScan a été bloqué ».

## Utilisation

1. **Fichier ▸ Ouvrir des PDF ou des images** (Ctrl+O), ou le bouton « Ouvrir PDF/Img » de la barre de commandes (Nouveau, Ouvrir PDF/Img, Enregistrer, Coller capture, Lancer la reconnaissance, Annuler/Rétablir, MusicXML, Dorico, MuseScore, Sibelius, Copier pour MuseScore, Préférences). Chaque page du PDF est rendue à 300 dpi, ou davantage (jusqu'à 600 dpi) quand les portées sont petites, comme dans un conducteur. La reconnaissance démarre ensuite : pour un document de plusieurs pages, PartiScan demande d'abord **quelles pages** traiter. Préférences ▸ Général permet de ne pas la lancer automatiquement (Reconnaissance ▸ Lire les pages non lues, Ctrl+R, ou bouton « Lancer la reconnaissance »).
   - Avant la première lecture, PartiScan détermine le **type de partition** :
     - **partie séparée** (« part ») : un seul instrument ; les pauses de plusieurs mesures sont reconnues. Vous confirmez le **nombre de portées de l'instrument** par système (1 pour une flûte, 2 pour un piano ou une harpe) : les portées de chaque page sont regroupées selon ce nombre, même si un signe (crochet de reprise, hampe) en relie deux ;
     - **conducteur** (« score ») : une fenêtre de validation propose les instruments lus à gauche des portées, avec leur nom, leur numéro de partie et leur tonalité (Si♭, Fa, Mi♭…). Les armures de chaque portée sont recalculées d'après ces tonalités. Les pauses multiples ne sont pas cherchées.
   - **Reconnaissance ▸ Type de partition et instruments…** permet de revenir sur ce choix.
   - **Partie séparée** : au lancement de la reconnaissance, PartiScan propose l'instrument (lu sur la page) et les **objets à reconnaître** pour lui : paroles, trémolos, liaisons de phrasé, têtes en croix ou en losange, glissandos (voir « Objets reconnus selon l'instrument »). Case « Ne plus demander », ou Préférences ▸ Reconnaissance.
   - Le chiffrage de la première mesure propose une case **anacrouse**. S'il est inséré sur une note de la première mesure qui n'est pas la première, les notes qui précèdent forment l'anacrouse.
   - Après la reconnaissance, si le **chiffrage de la première mesure** n'a pas été lu, PartiScan le demande ; si la première mesure est incomplète, il demande si c'est une **anacrouse** (numérotée 0). **Mesures ▸ Chiffrage initial et anacrouse…** y revient à tout moment.
   - **Capture d'écran** : faites Win+Maj+S (outil Capture d'écran de Windows), sélectionnez une partition ou un extrait, puis dans PartiScan **Édition ▸ Coller une capture d'écran** (Ctrl+Maj+V). L'image est agrandie automatiquement (une capture à 100 % d'affichage a des portées d'environ 8 pixels) puis lue comme une page. Vous pouvez aussi glisser-déposer des PDF, des images ou un projet dans la fenêtre.
2. La fenêtre affiche :
   - à gauche, les **pages** (clic droit : relire, pivoter, supprimer) ;
   - en haut, **l'original**, où chaque élément reconnu est encadré (bleu : voix 1, vert : voix 2, framboise : voix 3, orange : silences, violet : nuances et textes) ;
   - en bas, **la partition reconnue**, gravée par Verovio et cliquable, **au même zoom que l'original** (Ctrl+molette sur l'original : les deux vues suivent ; Affichage ▸ Même zoom… pour les dissocier). Les **mesures fausses** (durée qui ne correspond pas au chiffrage) y sont signalées par un fond rouge, purement visuel : un clic dessus sélectionne la note la plus proche ;
   - à gauche, sous les miniatures, les **mesures fausses** : nombre de mesures en erreur sur le total, une ligne par mesure (le détail s'affiche au survol), boutons ‹ › ou F8 / Maj+F8 pour passer de l'une à l'autre.
3. Cliquez sur une note, dans l'original ou dans la partition, puis corrigez-la au clavier ou avec les barres d'outils de la zone d'édition, disposées comme dans Dorico :
   - **à gauche**, les notes et silences : mode insertion, durées, point, silence, n-olet, altérations, liaisons, **petites notes** (barrées ou appoggiatures), **forme de tête** (croix, losange…), **glissando**, **paroles**, articulations (accent, marcato, staccato, staccatissimo, tenuto : le signe seul sur le bouton), **intervalles** (un bouton, avec un menu : +2 à +8 au-dessus, −2 à −8 au-dessous, intervalle personnalisé) et voix 1 à 4 ;
   - **à droite**, les autres objets, chacun avec son menu : clés, armures, chiffrages, tempos, nuances et soufflets, ornements, **trémolos**, point d'orgue, barres, reprises et **voltas**, textes, mesures ;
   - **au-dessus de la partition**, un bandeau décrit la sélection.

   **Sélection** :
   - **clic** : une note ou un silence. Un clic juste à côté d'une tête la sélectionne aussi ;
   - **Ctrl+clic** : ajouter ou retirer un élément de la sélection ;
   - **Maj+clic** ou **Maj+← →** : étendre la sélection dans la même voix. Durée, point, altération, silence, articulations, trémolo, voix, nuance et suppression s'appliquent alors à tous les éléments. Comme dans Dorico ou MuseScore, un **Maj+clic** sur une autre portée, ou après la sélection d'une mesure, sélectionne la **plage de mesures** entre les deux (Maj+clic dans le blanc d'une mesure aussi) ;
   - **double-clic** : la mesure (un simple clic ne la sélectionne plus, pour éviter de supprimer une mesure par erreur). **Maj+← →** ajoute les mesures voisines, **Ctrl+clic** d'autres mesures, même non contiguës. **Suppr** supprime les mesures sélectionnées (dans toutes les portées ; Ctrl+Z pour revenir). Clic droit : copier, coller, transposer, chiffrage, supprimer, vider (pauses de mesure), filtre ;
   - **copier-coller** : Ctrl+C sur une sélection (notes ou mesures), puis Ctrl+V sur la note ou la mesure de départ. Des notes collées remplacent la même durée à partir de la note choisie ; des mesures collées remplacent les mesures à partir de celle choisie ;
   - **R** : répète la note (ou l'accord) juste après elle ;
   - **filtre** (Édition ▸ Filtre…, ou clic droit sur une sélection de notes ou de mesures), comme dans Dorico : ne garder que les notes ou les silences pour les modifier ensemble, ou supprimer de la sélection les notes, nuances et soufflets, textes, tempos, liaisons, n-olets ou articulations ; remplacer toutes les nuances ;
   - **n-olets** : un clic sur le chiffre ou le crochet sélectionne le n-olet. Suppr le supprime ; Entrée ou clic droit le change (triolet, duolet, quintolet, sextolet, autre rapport). Plusieurs notes sélectionnées puis bouton N-olet : elles sont regroupées ;
   - **armure, chiffrage, clé** : un clic les sélectionne ; double-clic ou Entrée pour les modifier ; Suppr retire un changement en cours de morceau ;
   - **textes** (tempo, technique, texte libre, nuance, mot de nuance comme « cresc. ») : un clic les sélectionne, dans la partition ou l'original ; double-clic, clic droit ou Entrée pour modifier le texte ou la nuance. Titre, sous-titre et compositeur : double-clic ou clic droit dessus ;
   - **paroles** : un clic sur une syllabe sélectionne sa note ; double-clic ou clic droit ouvre la saisie des paroles sur cette syllabe ;
   - **liaisons** de phrasé et de prolongation : un clic les sélectionne ; Suppr ou clic droit pour les supprimer. Une liaison de phrasé ou un soufflet sélectionné montre deux **poignées** à faire glisser jusqu'à une autre note ; **Alt+Maj+← →** l'allonge ou le raccourcit d'une note par la fin (avec Ctrl : par le début) ;
   - **nom d'instrument** (à gauche de la portée) : un clic le sélectionne ; clic droit ou double-clic pour changer le nom, l'instrument et sa transposition ;
   - **clic droit** sur une clé, une armure ou un chiffrage : la fenêtre de modification s'ouvre directement ; sur une pause de plusieurs mesures : le nombre de mesures.

   **Mode insertion** (touche **N** dans le modèle MuseScore, **Maj+N** dans Dorico, ou bouton crayon), comme dans Dorico ou Sibelius :
   - une **note fantôme grisée** suit la souris dans la portée ; un **clic** pose la note à cet endroit, à la hauteur indiquée, après la note qui précède, avec la durée de saisie ;
   - durée : boutons de la barre de gauche ou **pavé numérique** (5 = noire…) ; « . » : point ;
   - **silences** : le bouton silence (ou 0, ou « , » dans Dorico) active la saisie de silences ; chaque clic sur une durée insère alors un silence de cette durée, et un clic dans la portée pose un silence ;
   - au clavier : A à G insère la note après le curseur orange, Maj+lettre l'ajoute à l'accord, ← → déplace le curseur, Retour arrière supprime ;
   - une pause de mesure laisse la place aux notes saisies ;
   - **petites notes**, comme dans Dorico : **:** (modifiable dans les raccourcis) ou le bouton de la barre de gauche passe en saisie de petites notes barrées ; choisissez la durée (pavé numérique) puis les notes, comme d'habitude. Elles se placent avant la note qui suit et ne comptent pas dans la durée de la mesure ; les petites notes à crochets consécutives sont ligaturées. Une nouvelle pression revient aux notes normales. Le bouton voisin (ou un raccourci à définir) saisit des appoggiatures (sans barre). Hors du mode insertion, ces touches convertissent la note sélectionnée ;
   - Échap : quitter.

   **Paroles** (Ctrl+L, Maj+L dans le modèle Dorico, bouton « la » ou Notes ▸ Paroles…) : un bandeau s'ouvre au-dessus de la partition pour la note sélectionnée. Tapez la syllabe, puis **Espace** pour passer à la note suivante, **-** pour relier à la syllabe suivante par un trait d'union, **_** pour un trait de prolongation (mélisme), **Retour arrière** dans un champ vide pour revenir à la note précédente, **Entrée** ou **Échap** pour terminer. Le couplet (1 à 9) se choisit dans le bandeau. Les petites notes et les silences sont sautés. Les paroles sont exportées en MusicXML.

   **Liaison de phrasé** (S) : une seule note sélectionnée, la liaison va jusqu'à la note suivante (Alt+Maj+→ l'allonge) ; plusieurs notes : de la première à la dernière ; S sur une prolongation la transforme en phrasé, S sur un début de phrasé le supprime.

   **Forme de tête et glissando** : clic droit ▸ Forme de tête (normale, croix, losange, carrée, triangle, barre oblique) ; clic droit ▸ Liaison ▸ Glissando (vers la note suivante), ou les boutons de la barre de gauche.

   **Rien n'est sélectionné ?** Un clic sur une durée ou sur le bouton silence passe directement en mode insertion. Pour les autres objets (clé, armure, chiffrage, nuance, articulation, ornement, texte, liaison…), choisissez l'objet puis cliquez sur la note ou la mesure où le placer (curseur « copie » ; Échap pour annuler).

   Autres gestes :
   - **Clic droit** sur un élément : menu de modification (durée, altération, articulation, liaison, nuance, soufflet, texte, voix, suppression).
   - **Alt+clic** : copie de l'élément sélectionné à l'endroit cliqué ; la hauteur suit la position verticale du clic, comme dans PhotoScore.
   - **Barres de mesure** : un clic sur une barre (dans la partition reconnue ou dans l'original) la sélectionne. **Suppr** la supprime ; **Alt+clic** sur une note ajoute une barre juste après cette note. Clic droit : menu de la barre. Dans un conducteur, l'ajout et la suppression s'appliquent à toutes les portées, pour que les mesures restent alignées.
4. **Fichier ▸ Exporter en MusicXML** (Ctrl+E). Le fichier s'ouvre dans Sibelius, Dorico, Finale ou MuseScore.
   - **Édition ▸ Copier la partition pour MuseScore** (Ctrl+Maj+C) : la partition va dans le presse-papiers au format de MuseScore. Dans MuseScore, créez une partition avec les mêmes instruments, armure et chiffrage, sélectionnez la première mesure, puis Ctrl+V. Notes, silences, n-olets, liaisons, articulations, trilles, trémolos, nuances et textes sont copiés. MuseScore n'accepte que le format de sa propre version : choisissez-la dans Préférences ▸ MuseScore (4.7 par défaut). Le presse-papiers contient aussi la partition en MusicXML.
   - **Édition ▸ Exporter vers Dorico / MuseScore / Sibelius** (Ctrl+Alt+D, Ctrl+Maj+M, Ctrl+Maj+L) : la partition est enregistrée en MusicXML dans Documents\PartiScan\<logiciel> et ouverte directement dans le logiciel, comme nouvelle partition. Les programmes sont trouvés automatiquement (sinon PartiScan demande le .exe une fois ; Préférences ▸ Général). Dorico ne lit pas le presse-papiers des autres logiciels ; pour verser la partition dans un projet Dorico existant : Fichier ▸ Importer ▸ Mouvements…, avec ce même fichier.

### Préférences

**Édition ▸ Préférences** (Ctrl+,) :
- **Chemins et applis** (premier onglet) : version de MuseScore pour la copie, programmes Dorico, MuseScore et Sibelius, et le mode d'emploi de ces échanges.
- **Reconnaissance** : lancement automatique ou non à l'ouverture, **objets à reconnaître** (liaisons de phrasé, nuances et soufflets, textes, tempos, trilles, trémolos, petites notes, paroles, têtes en croix et en losange, glissandos ; tous par défaut), confirmation des objets au lancement pour une partie séparée, et accès aux **objets reconnus par instrument**.
- **Raccourcis clavier** : trois modèles repris des logiciels, **MuseScore** (par défaut), **Dorico** et **Sibelius**, et chaque raccourci est modifiable. Les lettres A à G, les flèches et Échap restent fixes. Comme dans Sibelius et PhotoScore, les chiffres du **pavé numérique** donnent la durée et ceux de la **rangée du haut** ajoutent un intervalle au-dessus (même en AZERTY), Maj+chiffre au-dessous ; Ctrl+chiffre crée un n-olet (Ctrl+3 : triolet).

  | Action | MuseScore | Dorico | Sibelius |
  |---|---|---|---|
  | Mode insertion | N | Maj+N | N |
  | Ronde … triple croche (pavé numérique) | 7 … 2 | 7 … 2 | 6 … 1 |
  | Intervalle au-dessus (seconde … octave) | 2 … 8 | 2 … 8 | 2 … 8 |
  | Intervalle au-dessous | Maj+2 … 8 | Maj+2 … 8 | Maj+2 … 8 |
  | Point | . | . | . |
  | Silence | 0 | , | 0 |
  | Dièse / bémol / bécarre | (barre d'outils) | 0 / - / = | 8 / 9 / 7 |
  | Liaison de prolongation | + | T | Entrée du pavé |
  | Liaison de phrasé | S | S | S |
  | Duolet, triolet, quartolet… | Ctrl+2, Ctrl+3, Ctrl+4… | Ctrl+2, Ctrl+3… (menu : ;) | Ctrl+2, Ctrl+3… |
  | Accent / staccato | Maj+V / Maj+S | [ / ] | / / * |
  | Tenuto / marcato | Maj+N / Maj+O | ' / — | — |
  | Voix 1 à 4 | Ctrl+Alt+1…4 | Alt+1…4 | Alt+1…4 |
- **Affichage** : polices de la partition reconnue, **Academico** pour le texte (police libre fournie avec Dorico ; à défaut, Times New Roman) et **Bravura** pour la musique (ou Leland, Leipzig, Petaluma, Gootville) ; **espace entre deux systèmes** et entre deux portées d'un système (en demi-interlignes).
5. **Fichier ▸ Enregistrer le projet** (Ctrl+S) crée un fichier `.psproj` qui contient les images des pages et la partition corrigée.

### Raccourcis principaux

| Touche | Action |
|---|---|
| N (MuseScore, Sibelius) / Maj+N (Dorico) | mode insertion : note fantôme, clic pour poser la note |
| Ctrl+clic / Maj+clic / Maj+← → | sélection multiple |
| Double-clic | mesure ; texte, armure, chiffrage : modifier |
| Entrée | modifier le texte, l'armure, le chiffrage ou le n-olet sélectionné |
| ← → | élément précédent / suivant |
| Alt+↑ ↓ | hauteur ± 1 degré, comme Dorico (Ctrl+Alt ou Ctrl : ± 1 octave) |
| Alt+Maj+↑ ↓ | hauteur ± 1 demi-ton (dièses en montant, bémols en descendant) |
| ↑ ↓ | note suivante / précédente dans l'accord |
| Maj+↑ ↓ | portée au-dessus / au-dessous |
| 7 6 5 4 3 2 (pavé numérique) | ronde, blanche, noire, croche, double, triple croche (modèle MuseScore ; voir Préférences) |
| 2 … 8 / Maj+2 … 8 (rangée du haut) | ajouter une seconde … une octave au-dessus / au-dessous |
| . | point d'augmentation |
| 0 | note ↔ silence |
| (selon le modèle) | dièse, bémol, bécarre : voir Préférences |
| A … G | insérer une note après la sélection |
| Maj+A … G | ajouter la note à l'accord |
| + (MuseScore), T (Dorico), Entrée du pavé (Sibelius) | liaison de prolongation (deux notes identiques consécutives) |
| < > | soufflet crescendo / diminuendo : sur la sélection de notes, ou sur la première note puis sur la dernière |
| S | liaison de phrasé : jusqu'à la note suivante, ou de la première à la dernière note sélectionnée ; S sur une prolongation la transforme en phrasé ; S sur un début de phrasé le supprime |
| : (modifiable) | petites notes : saisie (mode insertion) ou conversion de la note sélectionnée |
| Ctrl+L (Maj+L avec Dorico) | paroles |
| Ctrl+2, Ctrl+3, Ctrl+5… | duolet, triolet, quintolet… |
| Ctrl+Alt+1…4 (MuseScore), Alt+1…4 (Dorico, Sibelius) | changer de voix |
| Suppr | supprimer (une note devient un silence ; des mesures sélectionnées sont retirées) |
| Ctrl+B / Ctrl+Maj+B | ajouter une barre après la note / supprimer la barre de fin de mesure (toutes les portées) |
| Ctrl+M | pause de plusieurs mesures (1 = la développer) |
| F8 / Maj+F8 | mesure fausse suivante / précédente |
| Espace | écouter / arrêter (synthétiseur MIDI de Windows) |
| Ctrl+Z / Ctrl+Y | annuler / rétablir |

Les menus **Mesures** (clé, armure, chiffrage, barres de reprise, insertion et suppression de mesures, **pause de plusieurs mesures** avec Ctrl+M) et **Notes ▸ Transposer** complètent le clavier.

### Plantages

En cas d'erreur, PartiScan écrit un rapport dans le dossier `logs` (à côté du dossier `partiscan`) : la pile d'appels, les versions des logiciels et les dernières actions (clics, touches, commandes ; aucun contenu de partition). Un arrêt brutal est détecté au lancement suivant et signalé. **Aide ▸ Journaux et rapports de plantage** ouvre le dossier.

### Conversion sans interface

```
python -m partiscan partition.pdf -o partition.musicxml
```

## Comment fonctionne la reconnaissance

Le moteur (`partiscan/omr`) suit l'approche classique des logiciels d'OMR :

1. **Prétraitement** (`image.py`) : rendu du PDF à 300 dpi, binarisation (Otsu, ou adaptative pour les photos), redressement automatique.
2. **Portées** (`staves.py`) : l'épaisseur de ligne et l'interligne sont mesurés par histogramme des plages verticales. Les lignes horizontales sont ajustées par régression, puis regroupées en portées de 5 lignes et en systèmes. Les lignes sont ensuite effacées partout où aucun symbole ne les traverse.
3. **Symboles** (`recognize.py`), portée par portée :
   - un classifieur (k plus proches voisins, `classifier.py`) reconnaît les symboles isolés : clés, altérations, silences, chiffrages, points, rondes, triolets. Il est entraîné sur les glyphes SMuFL de cinq polices (Leland, Bravura, Leipzig, Gootville, Petaluma), avec des variations de taille, d'épaisseur, de rotation et de bruit ;
   - une analyse morphologique repère le reste : têtes noires (ouverture par un disque), têtes blanches (trous elliptiques, cherchés sur l'image avec lignes), hampes (ouverture verticale), ligatures et crochets (comptés au bout de la hampe), barres de mesure ;
   - l'assemblage produit les accords, les durées, les points, les altérations, l'armure, le chiffrage (y compris ses changements en cours de morceau), les barres de reprise et les deux voix ;
   - les **liaisons** (arcs) sont isolées sur une image amincie (sans têtes, hampes ni symboles), recollées par morceaux puis validées par un ajustement parabolique. Un arc entre deux notes **consécutives de même hauteur** est une liaison de prolongation (*tie*) ; tout autre arc est une **liaison de phrasé** (*slur*). Les arcs coupés en fin de système sont raccordés à la ligne suivante ;
   - les **indications** (`expressions.py`) sont reconnues, **strictement limitées aux termes des dictionnaires** :
     - nuances (ppp … fff, fp, sfp, sf, sff, sffz, sfz, sz), cresc., decresc., dim. ;
     - soufflets, par géométrie : deux traits qui se rejoignent ;
     - tempos relatifs et progressifs en italien, français, allemand et anglais ;
     - techniques de jeu (pizz., arco, con sord., mute…) ;
     - textes libres (Solo, Tutti, a 2…) ;
     - points d'orgue.
     Sur un PDF numérique, la couche texte est utilisée (polices de texte et polices musicales). Sur un scan, les nuances et les points d'orgue sont lus par un classifieur dédié et les soufflets par géométrie. Les mots (tempos, techniques, textes) ne sont lus que dans les PDF numériques, faute d'OCR ;
   - les **pauses de plusieurs mesures** sont reconnues : barre « H » ou signes traditionnels (pause de brève, de longue), avec le nombre de mesures écrit au-dessus. Elles sont développées en autant de mesures, pour garder la numérotation, et exportées en MusicXML (`<multiple-rest>`).
4. **Partition** (`engine.py`, `layout.py`) : découpage en mesures, attribution des portées aux parties, correction rythmique simple, stabilisation de l'armure.
   - Dans un conducteur, les portées sont attribuées aux parties **d'après leurs noms**. C'est ce qui permet de suivre un graveur qui masque les portées vides, ou qui sépare puis regroupe des pupitres (« Bsn. 1 » et « Bsn. 2 » versés comme voix 1 et 2 de « Basson 1.2 »).
   - Les barres de mesure sont communes à tout le système : une barre manquée sur une portée est rétablie à partir des autres.
   - Les chiffrages géants, écrits sur plusieurs portées, sont reconnus. Les portées de percussion à une ligne sont lues.
   - L'armure réelle est votée par toutes les portées, puis réécrite pour chaque instrument transpositeur.
5. **Texte des PDF numériques** (`text.py`) : titre, compositeur et noms d'instruments sont lus dans la couche texte. Le texte est masqué avant la reconnaissance musicale.

Le modèle interne (`model.py`) garde pour chaque élément sa position sur la page, d'où la correspondance entre l'original et le résultat dans l'éditeur. Le contrôle rythmique (`timing.py`) alimente le navigateur des mesures fausses.

### Qualité mesurée

Mesures faites avec `tools/evaluate.py` sur des partitions générées au hasard : 1 à 3 portées, clés de sol, de fa et d'ut, armures jusqu'à 4 altérations, accords, rythmes pointés, silences, cinq polices.

| Jeu de test | Barres de mesure | Événements exacts (hauteur + durée) |
|---|---|---|
| PDF gravés (15 partitions jamais vues pendant le développement) | 100 % | 99,2 % |
| Même jeu dégradé façon scan (rotation, flou, bruit, JPEG) | 100 % | 98,5 % |
| Partie réelle exportée de Dorico (Castillane, clarinette 1, 116 mesures), comparée à son export MusicXML | 100 % | 100 % |
| Même clarinette, extraite du conducteur (27 portées, 116 mesures) | 100 % | 100 % |
| Conducteur Finale « harmonie G » (37 pages, 24 parties, police GCRevere ; percussions exclues), comparé à une transcription MusicXML approximative | 213 / 213 mesures | 93,6 % (pages 1-6 : 65 % avant cette version, 91,5 % après) |

Sur la partie de clarinette :
- nuances : 22 sur 22 ;
- points d'orgue : 4 sur 4 ;
- soufflets : 24 sur 28 ;
- liaisons de phrasé : 86 débuts sur 94 et 87 fins sur 94 retrouvés ; liaisons de prolongation : 12 sur 16, sans fausse détection.

Sur de vrais scans (exemples d'Audiveris), la structure (portées, mesures, armure, chiffrage) et la grande majorité des notes sont justes. Les erreurs restantes concernent surtout les notes d'ornement, certains rythmes pointés et les doigtés. Le navigateur des mesures fausses permet de les retrouver rapidement.

### Solveur de rythme (conducteurs)

Après les corrections simples, une voix encore fausse est confrontée à la **grille rythmique du système** : dans un conducteur, les attaques des portées d'une même colonne de mesures sont alignées verticalement, et les mesures justes d'au moins deux autres portées donnent la correspondance « abscisse → temps ». Le solveur essaie des lectures voisines des signes douteux (silence supprimé ou d'une autre valeur, point ajouté ou retiré, crochet de plus ou de moins ; au plus trois changements) et garde la combinaison qui remplit la mesure **et** dont les attaques tombent sur la grille. Sans grille fiable (partie séparée), il n'intervient pas : les essais y produisaient plus de mauvaises corrections que de bonnes. Sur « harmonie G », pages 1 à 6 : 53 → 41 mesures fausses, sans perte d'exactitude ailleurs. `PS_NOSOLVER=1` le désactive (comparaisons).

### Mesures répétées et nuances subito

- **Mesures répétées (⁒)** : le signe (barre oblique entre deux points) est reconnu, y compris en début de portée et avec le compteur au-dessus (« 2 », « 3 », « (4) »), qui n'est plus pris pour une pause multiple. La mesure garde le signe et reçoit une copie des notes de la mesure répétée (durée juste, écoute, export). Le signe de deux mesures (deux barres, à cheval sur la barre de mesure) répète les deux mesures précédentes. Édition : clic droit sur des mesures ▸ **Mesure répétée (⁒)** (répète la mesure précédente, les deux précédentes, ou retire le signe en gardant les notes). Export MusicXML : `<measure-repeat>` plus les notes. Sur les partitions de test : 25 signes retrouvés sur 25, 1 en trop.
- **Subito** : « p sub. », « sub. p », « sP » (subito piano, distinct de sfp) sont reconnus comme une seule nuance ; à l'export, la nuance et « sub. » sont écrits séparément (lisibles par tous les logiciels).

### Calibrage automatique (expérimental, désactivé par défaut)

Reconnaissance ▸ **Calibrage automatique** : après la lecture, chaque page est analysée (interligne, épaisseur des traits, écart entre portées, densité) et sa cohérence rythmique est mesurée sans tenir compte du chiffrage (dans un système, une mesure doit durer autant dans toutes les parties). Au-delà de 15 % de mesures incohérentes, la page est relue avec d'autres réglages (PDF rendu plus ou moins finement, seuils pour les traits très fins) et la lecture la plus cohérente est gardée ; le compte rendu de lecture l'indique.

Mesure sur le conducteur « harmonie G » (37 pages, 24 parties) : 7 pages relues, 3 améliorées selon le critère de cohérence, mais exactitude globale 93,6 % contre 93,5 % sans calibrage, pour 40 % de temps en plus. Les seuils étant exprimés en interlignes, ils s'adaptent déjà aux gravures serrées ou aérées ; les erreurs restantes viennent de formes mal reconnues (altérations, silences, pupitres partagés), pas de réglages. D'où l'option désactivée par défaut.

**Aide ▸ Fonctionnement de la reconnaissance et de l'apprentissage** explique tout cela dans l'application.

### Objets reconnus selon l'instrument

Certains objets n'ont de sens que pour certains instruments ; les reconnaître ailleurs ne produit que des erreurs. **Reconnaissance ▸ Objets reconnus par instrument…** ouvre un tableau (une ligne par instrument, regroupés par famille ; cocher une famille coche tous ses instruments). Par défaut :
- **paroles** : voix et chœur seulement (instruments Soprano, Mezzo-soprano, Contralto, Ténor, Baryton, Basse, Voix, Chœur ajoutés au dictionnaire) ;
- **trémolos** : cordes et percussions seulement ;
- **liaisons de phrasé** : tous sauf les percussions ;
- **têtes en croix, losange, carré** : percussions seulement ;
- **glissandos** : harpe et percussions seulement ;
- instrument non identifié : tout est reconnu.

L'instrument d'une partie est celui choisi dans « Type de partition et instruments », sinon celui reconnu d'après son nom. Pour une partie séparée, la fenêtre de confirmation au lancement permet de changer l'instrument et les objets pour cette lecture (case « Mémoriser ce choix pour cet instrument »).

### Dictionnaires

**Reconnaissance ▸ Dictionnaires de reconnaissance…** ouvre les listes, toutes modifiables :
- nuances (signes et mots) ;
- tempos, avec leur langue, leur type et un tempo indicatif ;
- techniques de jeu ;
- textes libres ;
- instruments : noms, abréviations, tonalité, octave et clé, pour l'orchestre symphonique et l'orchestre d'harmonie.

Les listes sont livrées pré-remplies. Vos modifications sont enregistrées dans `%APPDATA%\PartiScan\dictionnaires.json`.

### Restauration des scans de faible qualité

Un petit réseau de neurones (U-Net, 227 000 paramètres, 0,9 Mo, fichier `partiscan/omr/restore_model.onnx`) répare l'image des scans médiocres avant la lecture. Il tourne sur le processeur via ONNX Runtime, en 5 à 10 secondes par page.

Il a été entraîné sur 22 000 paires d'extraits :
- l'extrait propre, tiré d'une partition gravée, est l'image à retrouver ;
- le même extrait est dégradé comme un mauvais scan : basse résolution, JPEG, scan bitonal, traits pâles ou interrompus, lignes ondulées, taches.

Le réseau est utilisé de deux façons :
- **réparation guidée** (cas général) : il ne fait que combler les creux entre deux morceaux d'encre (hampe pâle, barre de mesure ou ligne de portée interrompue) et retirer les taches. Il n'ajoute rien dans les zones vides, et les lignes ne sont prolongées que sur les lignes de portée ;
- **image complète** : quand aucune portée n'est trouvée sur un scan (lignes trop pâles), l'image restaurée sert de base.

**Reconnaissance ▸ Restauration des scans par réseau** : scans de qualité « faible » seulement (par défaut), tous les scans, ou jamais. Le message de la page indique quand l'image a été restaurée.

| Document (référence MusicXML exacte) | Sans réseau | Avec réseau |
|---|---|---|
| Clarinette, scan dégradé 300 dpi (bruit, flou) | 95,4 % | 98,1 % |
| Clarinette, scan simulé bitonal à ~100 dpi | 41,1 % | 63,1 % |
| Clarinette, scan simulé gris à ~105 dpi (lignes très pâles) | 0 % (aucune portée trouvée) | 79,6 % |

Réentraînement :

```
python tools/synth.py dossier 160 77                     # partitions propres
python tools/restore_data.py paires.npz 12000 dossier/*.pdf   # paires propre / dégradé
python tools/train_restore.py paires.npz --minutes 100   # entraînement (PyTorch) et export ONNX
python tools/restore_data.py --pdf propre.pdf scan.pdf 7 1 1  # scan simulé pour mesurer
```

### Grandes partitions

Pour un conducteur, l'éditeur ne grave que les mesures de la page affichée dans l'original, afin de rester rapide. Les systèmes sont recalculés à la largeur de l'écran.

## Apprentissage

PartiScan s'améliore avec l'usage. Ce qu'il apprend est rangé par **profil**, qui combine trois critères :

- **type de partition** : partie séparée ou conducteur ;
- **style de gravure** : moderne ou ancienne ;
- **qualité** : PDF numérique, ou scan bon, moyen ou faible.

La qualité est mesurée automatiquement sur les pages (bruit, régularité des traits, contraste, résolution). Le style est proposé (« moderne » par défaut) et se confirme dans **Apprentissage ▸ Profil de la partition**.

Deux sources d'apprentissage :

1. **Les corrections faites dans l'éditeur.** Seuls les remplacements sûrs sont mémorisés :
   - altération remplacée ;
   - durée d'un silence corrigée ;
   - nuance remplacée ou supprimée.

   **Apprentissage ▸ Intégrer les corrections** les ajoute au profil comme exemples, à partir de l'image d'origine. Une correction annulée n'est pas apprise.
2. **Des partitions de référence** : un PDF accompagné de son MusicXML exact (**Apprentissage ▸ Apprendre d'une partition de référence**). PartiScan lit le PDF, l'aligne sur le MusicXML, apprend les symboles et les nuances, puis règle les seuils des règles de structure pour ce profil :
   - binarisation, taches ;
   - têtes de notes, hampes ;
   - barres de mesure ;
   - acceptation des symboles.

   Un réglage n'est adopté que s'il améliore l'exactitude moyenne sur toutes les partitions de référence du profil, sans en dégrader aucune.

Le modèle de base n'est jamais modifié : l'apprentissage s'ajoute par-dessus.

**Fichiers.** Chaque profil est un fichier `.psprofil` du dossier `%APPDATA%\PartiScan\apprentissage`. **Apprentissage ▸ Gérer, exporter, importer** permet de :
- exporter tout ou partie de l'apprentissage dans un fichier `.pslearn` ;
- le réimporter sur un autre poste (les exemples s'ajoutent sans doublon) ;
- réinitialiser ou supprimer un profil.

Exemple mesuré sur un scan dégradé de la clarinette (profil « Partie — gravure moderne — faible ») : l'exactitude passe de **93,5 %** à **99,2 %** après apprentissage sur sa référence. Le même résultat est retrouvé après export puis import du fichier `.pslearn`.

Un réglage appris sur une seule partition peut ne pas se généraliser. Plusieurs références par profil donnent un réglage plus sûr.

En ligne de commande (traitement par lots) :

```
python tools/learn.py reference partition.pdf partition.musicxml [--style ancienne] [--tune 15]
python tools/learn.py list | export f.pslearn | import f.pslearn
```

## Limites actuelles

- Pas de reconnaissance manuscrite.
- Sur un scan, les paroles sont lues par OCR (0.51.27) mais restent à relire (lettres confondues, syllabes manquées).
- Petites notes : environ trois sur dix ne sont pas retrouvées (souvent une petite note collée à une ligne supplémentaire) ; les notes de réplique (en petits caractères, sans note normale juste après) restent des notes ordinaires.
- Conducteur : deux pupitres écrits sur une même portée avec des rythmes différents (hampes opposées) sont parfois mal séparés en deux voix.
- Deux voix par portée au maximum sont détectées automatiquement (hampes opposées). La troisième et la quatrième se règlent à la main.
- Une portée = un instrument : un piano (accolade de deux portées) apparaît comme deux parties.
- Pour les scans, 300 dpi en noir et blanc ou niveaux de gris donnent les meilleurs résultats. Les PDF scannés à basse résolution donnent des résultats médiocres, même après apprentissage : l'image est agrandie automatiquement, mais les traits fins perdus au scan (hampes, barres de mesure pâles) ne se retrouvent qu'en partie. Le réseau de restauration aide surtout quand les lignes sont pâles ou cassées ; il ne recrée pas les détails trop petits pour la résolution.

## Développement

Documentation technique (en anglais) : [combinaison des moteurs PartiScan et HOMR](docs/ENGINES.md).

```
pip install -r requirements-dev.txt
python -m pytest tests                        # tests
python tools/synth.py dossier 10 1 [--ornements]  # génère 10 partitions de test (PDF + vérité)
python tools/evaluate.py dossier [--scan] -v  # mesure la qualité de reconnaissance
python tools/debug_page.py f.pdf 0 sortie.png # image annotée de ce que voit le moteur
python tools/compare.py scan.png sortie.png   # original | résultat côte à côte
python tools/compare_xml.py partie.pdf export.musicxml [--images dossier]
                                              # écarts mesure par mesure + bilan des liaisons
python tools/debug_curves.py f.pdf page y_portée sortie.png  # arcs détectés sur une portée
python tools/train_classifier.py 60           # réentraîne le classifieur de symboles
python tools/train_expressions.py 50          # réentraîne le classifieur des nuances et points d'orgue
python tools/compare_score.py conducteur.pdf ref.musicxml [--pages 1-6] [--sans-perc] [--fusion] [-v]
                                              # conducteur : écarts par partie (appariées par nom)
python tools/render_score.py f.pdf sortie [--pages 2-4] [--score]   # gravure Verovio du résultat en PNG
python tools/train_restore.py paires.npz --minutes 100  # réseau de restauration des scans (voir plus haut)
```

## Licence

PartiScan © 2026 Flog426369. Logiciel libre distribué sous licence **GNU Affero General Public License v3.0 ou ultérieure** (AGPL-3.0-or-later) : voir [LICENSE](LICENSE). Vous pouvez l'utiliser, le modifier et le redistribuer ; toute version modifiée diffusée (y compris comme service en ligne) doit rester sous la même licence, avec son code source.

Code source : https://github.com/flog426369/partiscan

### Composants tiers

- **HOMR** (https://github.com/liebharc/homr), AGPL-3.0 : lecteur de portée (réseau transformer) et générateur MusicXML, repris dans `partiscan/omr/homr`, avec ses modèles ONNX. Voir `partiscan/omr/homr/LICENSE_FAQ.md` pour l'origine des données d'entraînement de ces modèles.
- **PyMuPDF / MuPDF** (AGPL-3.0), **PySide6 / Qt 6** (LGPL-3.0), **Verovio** (LGPL-3.0), **OpenCV** (Apache-2.0), **ONNX Runtime** (MIT), **RapidOCR** (Apache-2.0), **NumPy** (BSD-3-Clause), polices SMuFL (SIL OFL 1.1).
- La liste complète, avec versions et licences, est affichée dans **Aide ▸ À propos ▸ Composants** (`partiscan/third_party.py`) et les textes de licence sont joints au paquet.

### Modèles de PartiScan

Les réseaux propres à PartiScan (`partiscan/omr/symbols_net.onnx`, `partiscan/omr/restore_model.onnx`) sont distribués sous la même licence que le code. Ils ont été entraînés sur des partitions du domaine public (IMSLP) et des partitions réalisées par l'auteur.

## Confidentialité

PartiScan fonctionne entièrement en local et n'envoie aucune donnée : voir [PRIVACY.md](PRIVACY.md).

## Journal des versions

Voir [CHANGELOG.md](CHANGELOG.md).
