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
- **une aide à la reconnaissance des instruments** : sur les conducteurs symphoniques et d'opéra, savoir à qui appartient chaque portée est complexe (instruments présents sur certaines pages seulement, divisi, portées partagées par plusieurs instruments, personnages d'opéra…). PartiScan propose un instrument pour chaque portée, signale les cas douteux et permet de les corriger facilement ;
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

PartiScan garde donc toujours la structure du conducteur et confie à HOMR la lecture des notes, portée par portée ; les deux portées d'un piano, d'une harpe ou d'un orgue sont aussi lues ensemble. Les mesures des deux lectures sont mises en correspondance ; une ligne où HOMR ne retrouve pas le même nombre de mesures reste celle de PartiScan. Les nuances, articulations et liaisons lues par PartiScan sont conservées. Enfin, les règles musicales (tessitures, motifs répétés, altérations, cohérence entre les pupitres) s'appliquent au résultat, et les mesures encore douteuses sont signalées pour la relecture.

La lecture se fait en **HOMR/PS** : HOMR lit toutes les notes, PartiScan fournit la structure et garde sa propre lecture sur les lignes où HOMR ne trouve pas le même nombre de mesures que lui.

![La lecture HOMR/PS](docs/images/moteurs_homr_ps.png)

## En images

**1. Source** : préparation des pages (recadrage, redressement, nettoyage), avant / après.

![Mode Source](docs/images/source.png)

**2. Reconnaissance** : chaque portée lue est rattachée à son instrument, d'après les noms écrits sur la page.

![Mode Reconnaissance, page](docs/images/reconnaissance.png)

Vue d'ensemble du conducteur : les portées de chaque instrument, système par système, et les anomalies à vérifier.

![Mode Reconnaissance, vue d'ensemble](docs/images/vue_ensemble.png)

**3. Corrections** : l'original et la partition reconnue ensemble ; les mesures douteuses sont signalées en rouge et listées avec la nature de l'erreur (rythme, altérations…).

![Mode Corrections](docs/images/corrections.png)

**4. Export** : vers Dorico, MuseScore, Sibelius, en MusicXML ou en MIDI, par conducteur ou par partie.

![Mode Export](docs/images/export.png)

## Libre et ouvert

J'ai d'abord développé PartiScan pour mon propre usage. Je suis très heureux de le publier en open source, pour que d'autres en profitent et contribuent à l'améliorer. Si, comme moi, vous avez rêvé d'un outil qui fait tout cela, PartiScan est fait pour vous.

**Vos retours m'intéressent** : partagez vos expériences, vos idées et les problèmes rencontrés dans les [Discussions](https://github.com/flog426369/partiscan/discussions) et les [Issues](https://github.com/flog426369/partiscan/issues) du projet.

*PartiScan a été entièrement développé en « vibe coding » avec Claude (Anthropic).*

---

# Mode d'emploi

**Manuel complet** (avec captures et schémas) : dans l'application, **Aide ▸ Manuel d'utilisation** (fichier [partiscan/manual/index.html](partiscan/manual/index.html), aussi en anglais, allemand et espagnol). Le résumé ci-dessous reprend l'essentiel.

Reconnaissance optique de partitions (OMR) : on ouvre un PDF ou des images de partitions, le logiciel lit la musique, on corrige les erreurs dans l'éditeur, puis on exporte en **MusicXML** (et en MIDI).

Le travail suit quatre modes, sous forme d'onglets en haut de la fenêtre : **1. Source → 2. Reconnaissance → 3. Corrections → 4. Export**.

## Installation

**Version prête à l'emploi (conseillée)** : téléchargez la [dernière version](https://github.com/flog426369/partiscan/releases/latest).

- **Windows 10/11 (64 bits)** : décompressez `PartiScan-…-portable-win64.zip` où vous voulez, puis lancez `PartiScan.exe`. Au premier lancement, Windows peut afficher « Windows a protégé votre ordinateur » (éditeur inconnu) : cliquez sur « Informations complémentaires », puis « Exécuter quand même ». PartiScan est aussi dans le [Microsoft Store](https://apps.microsoft.com/detail/9nnv2np7919t), avec les mises à jour automatiques et sans cet avertissement.
- **macOS 13.4 ou plus récent** : ouvrez `PartiScan-…-macos-arm64.dmg` (puces Apple M1, M2, M3…) ou `PartiScan-…-macos-intel.dmg` (processeurs Intel), puis glissez PartiScan dans Applications. PartiScan n'est pas signé par Apple, le premier lancement est donc bloqué : ouvrez Réglages Système > Confidentialité et sécurité, puis cliquez sur « Ouvrir quand même ».
- **Linux (x86_64, glibc 2.39 ou plus récente : Ubuntu 24.04+, Debian 13, Fedora 40+…)** : `tar -xzf PartiScan-…-linux-x86_64.tar.gz`, puis lancez `PartiScan`. `installer-raccourci.sh` l'ajoute au menu des applications.

**Depuis le code source** : installez **Python 3.10 ou plus récent** (sous Windows, cochez « Add Python to PATH »), puis lancez **`lancer_partiscan.bat`** (Windows) ou `./lancer_partiscan.sh` (macOS, Linux). Au premier lancement, le script crée un environnement Python dans le dossier et installe les dépendances : comptez quelques minutes, avec une connexion Internet. Les lancements suivants sont immédiats. `construire_exe.bat` fabrique un exécutable autonome (PyInstaller).

## Utilisation

**Le bouton bleu**, en haut, donne toujours la prochaine chose à faire sur la page : valider, lire, aller à l'erreur suivante… **F1** ouvre le manuel complet et **Ctrl+F1** la liste des raccourcis.

### Accueil

Un bouton par type de projet : une partie ; un conducteur ou une partition multi-instruments ; une partition depuis une copie d'écran ; un conducteur reconstitué depuis des parties (beta) ; un conducteur amélioré avec des parties (beta). Vous pouvez aussi déposer des PDF, des images ou un projet dans la fenêtre. Les projets récents se rouvrent là où vous les avez laissés.

- **Une partie** ou **une copie d'écran** se lit aussitôt et s'ouvre en Corrections.
- **Un conducteur** s'arrête en Reconnaissance sur la première page à vérifier ; s'il n'y a aucun doute, il se lit tout seul.

**Fichier ▸ Enregistrer le projet** (Ctrl+S) garde les images des pages et la partition corrigée dans un fichier `.psproj`. **Fichier ▸ Ouvrir un fichier MusicXML…** ouvre une partition existante, sans page d'origine.

### 1. Source

Ajoutez, pivotez, réordonnez ou découpez les pages. Chaque scan est optimisé automatiquement (résolution, redressement, recadrage, contraste, nettoyage, restauration) ; chaque réglage se reprend à la main, pour la page, la sélection ou toutes les pages. **Avant / Après** compare avec l'image d'origine, toujours conservée.

### 2. Reconnaissance

Pour un conducteur, vérifiez ici que chaque portée est reliée au bon instrument **avant** de lire : c'est la première source d'erreurs.

- Onglet **Page** : les portées et les systèmes trouvés sur la page et, à droite, les instruments du système. Cochez les instruments présents, faites-les glisser pour les déplacer, ou clic droit ▸ **Remplacer par un instrument absent**. **Valider et suivant** mène au système suivant à vérifier.
- Onglet **Instruments non détectés** : les noms imprimés dont PartiScan n'est pas sûr, demandés une seule fois chacun.
- Onglet **Vue d'ensemble** : tous les instruments, système par système, pour les renommer, les réordonner, les fusionner ou les grouper sur une seule portée.

**Lire N pages** (Ctrl+R) lit en arrière-plan : vous pouvez déjà corriger les pages terminées. À côté du numéro de page, **Relire la page 3 ▾** donne les autres commandes de lecture et de vérification, dont **Relire toute la partition…**.

**Avec des parties séparées** : lues seules, elles sont réunies mesure par mesure en un conducteur ; lues avec le conducteur, elles servent à corriger ses mesures, ses altérations et ses notes.

### 3. Corrections

L'original et la partition reconnue s'affichent ensemble : un clic sur une note la sélectionne dans les deux.

- **Mesures à corriger** : F8 et Maj+F8 passent d'une erreur à l'autre. L'onglet **Erreurs** du volet Partition les donne toutes, avec un filtre par type. Sur la partition, une mesure fausse est en rouge, avec la valeur en trop ou manquante au-dessus.
- **Signalée à tort ?** Le bouton **✓**, qui apparaît sous la mesure quand la souris passe dessus, la déclare correcte.
- **Édition** : outils de notes à gauche, palettes des autres objets à droite (clés, armures, chiffrages, nuances, textes, reprises…), et toutes les commandes d'un élément au clic droit. **N** active le mode insertion : une note fantôme suit la souris, un clic la pose.
- **Parties décalées** : **Édition ▸ Portées** réaligne les parties sur les systèmes, sur des notes choisies ou sur les repères, décale des mesures, ou sépare deux instruments écrits sur une portée.
- **Écoute** : Espace, avec un réglage de vitesse ou de tempo fixe et un mixer.

### 4. Export

Vers **Dorico**, **MuseScore** ou **Sibelius** (le logiciel s'ouvre avec la partition), en **MusicXML** (`.musicxml` ou `.mxl`) ou en **MIDI**, ou dans le presse-papiers pour MuseScore. Vous choisissez les parties, les mouvements, et des options comme séparer « Cor 1.2 » en deux portées ou la langue des noms d'instruments.

### Préférences

**Fichier ▸ Préférences…** (Ctrl+,) : **Général** (langue, ouverture des PDF, performances, visites guidées), **Apparence**, **Saisie et raccourcis**, **Lecture partitions** (objets à reconnaître, corrections automatiques, dictionnaires, restauration des scans) et **Applications**.

### Raccourcis principaux

Trois modèles : MuseScore (par défaut), Dorico et Sibelius. Chaque raccourci peut être changé.

| Action | MuseScore | Dorico | Sibelius |
|---|---|---|---|
| Mode insertion | N | Maj+N | N |
| Ronde … triple croche | pavé 7 … 2 | 8 … 3 | pavé 6 … 1 |
| Point | . | . | . |
| Silence | 0 | , | 0 |
| Dièse / bémol / bécarre | = / - / Ctrl+Alt+N | = / - / 0 | pavé 8 / 9 / 7 |
| Liaison de prolongation | + | T | Entrée du pavé |
| Liaison de phrasé | S | S | S |
| N-olets | Ctrl+2, Ctrl+3… | Ctrl+2, Ctrl+3… | Ctrl+2, Ctrl+3… |
| Accent / staccato | Maj+V / Maj+S | [ / ] | pavé / et \* |
| Monter / descendre d'une octave | Ctrl+↑ ↓ | Ctrl+Alt+↑ ↓ | Ctrl+↑ ↓ |
| Voix 1 à 4 | Ctrl+Alt+1…4 | Ctrl+Alt+1…4 | Alt+1…4 |
| Paroles | Ctrl+L | Maj+L | Ctrl+L |

| Tous les modèles | Action |
|---|---|
| ← → | élément précédent / suivant |
| Alt+↑ ↓ | monter / descendre d'un degré (avec Maj : d'un demi-ton) |
| Alt+← → | reculer / avancer toute la sélection |
| A … G / Maj+A … G | insérer une note / l'ajouter à l'accord |
| Ctrl+clic, Maj+clic | ajouter à la sélection / l'étendre |
| Double-clic à côté des notes | sélectionner la mesure |
| Double-clic ou Entrée sur une note | mode insertion à partir de cette note |
| F8 / Maj+F8 | erreur suivante / précédente |
| Espace / Maj+Espace | écouter ou arrêter / écouter depuis le début |
| Ctrl+B / Ctrl+Maj+B | ajouter / supprimer une barre de mesure |
| Ctrl+M | pause de plusieurs mesures |
| Ctrl+Maj+1 … 4 | changer de mode |
| Ctrl+Z / Ctrl+Y | annuler / rétablir |

### Plantages

En cas d'erreur, PartiScan écrit un rapport dans le dossier `logs` (à côté du dossier `partiscan`) : la pile d'appels, les versions des logiciels et les dernières actions (clics, touches, commandes ; aucun contenu de partition). Un arrêt brutal est détecté au lancement suivant et signalé. **Aide ▸ Journaux et rapports de plantage** ouvre le dossier, et **Aide ▸ Page du projet sur GitHub** ouvre cette page, où vous pouvez signaler le problème.

### Conversion sans interface

```
python -m partiscan partition.pdf -o partition.musicxml
```

## Comment fonctionne la reconnaissance

Le moteur (`partiscan/omr`) suit l'approche classique des logiciels d'OMR :

1. **Prétraitement** (`image.py`) : rendu du PDF à 300 dpi, binarisation (Otsu, ou adaptative pour les photos), redressement automatique.
2. **Portées** (`staves.py`) : l'épaisseur de ligne et l'interligne sont mesurés par histogramme des plages verticales. Les lignes horizontales sont ajustées par régression, puis regroupées en portées de 5 lignes et en systèmes. Les lignes sont ensuite effacées partout où aucun symbole ne les traverse.
3. **Symboles** (`recognize.py`), portée par portée :
   - un classifieur (k plus proches voisins, `classifier.py`) reconnaît les symboles isolés : clés, altérations, silences, chiffrages, points, rondes, triolets. Il est entraîné sur les glyphes SMuFL de cinq polices (Leland, Bravura, Leipzig, Gootville, Petaluma), avec des variations de taille, d'épaisseur, de rotation et de bruit. Un réseau de symboles (`symbol_net.py`) le complète ;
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
     Sur un PDF numérique, la couche texte est utilisée (polices de texte et polices musicales). Sur un scan, les nuances et les points d'orgue sont lus par un classifieur dédié et les soufflets par géométrie. Les mots (tempos, techniques, textes, noms d'instruments, paroles) sont lus par reconnaissance de caractères (RapidOCR) ;
   - les **pauses de plusieurs mesures** sont reconnues : barre « H » ou signes traditionnels (pause de brève, de longue), avec le nombre de mesures écrit au-dessus. Elles sont développées en autant de mesures, pour garder la numérotation, et exportées en MusicXML (`<multiple-rest>`).
4. **Partition** (`engine.py`, `layout.py`) : découpage en mesures, attribution des portées aux parties, correction rythmique simple, stabilisation de l'armure.
   - Dans un conducteur, les portées sont attribuées aux parties **d'après leurs noms**. C'est ce qui permet de suivre un graveur qui masque les portées vides, ou qui sépare puis regroupe des pupitres (« Bsn. 1 » et « Bsn. 2 » versés comme voix 1 et 2 de « Basson 1.2 »).
   - Les barres de mesure sont communes à tout le système : une barre manquée sur une portée est rétablie à partir des autres.
   - Les chiffrages géants, écrits sur plusieurs portées, sont reconnus. Les portées de percussion à une ligne sont lues.
   - L'armure réelle est votée par toutes les portées, puis réécrite pour chaque instrument transpositeur.
5. **Texte des PDF numériques** (`text.py`) : titre, compositeur et noms d'instruments sont lus dans la couche texte. Le texte est masqué avant la reconnaissance musicale.

Le modèle interne (`model.py`) garde pour chaque élément sa position sur la page, d'où la correspondance entre l'original et le résultat dans l'éditeur. Le contrôle rythmique (`timing.py`) alimente la liste des erreurs.

### Qualité mesurée

Mesures faites avec `tools/evaluate.py` sur des partitions générées au hasard : 1 à 3 portées, clés de sol, de fa et d'ut, armures jusqu'à 4 altérations, accords, rythmes pointés, silences, cinq polices.

| Jeu de test | Barres de mesure | Événements exacts (hauteur + durée) |
|---|---|---|
| PDF gravés (15 partitions jamais vues pendant le développement) | 100 % | 99,2 % |
| Même jeu dégradé façon scan (rotation, flou, bruit, JPEG) | 100 % | 98,5 % |
| Partie réelle exportée de Dorico (clarinette 1, 116 mesures), comparée à son export MusicXML | 100 % | 100 % |
| Même clarinette, extraite du conducteur (27 portées, 116 mesures) | 100 % | 100 % |
| Conducteur d'orchestre d'harmonie gravé avec Finale (37 pages, 24 parties ; percussions exclues), comparé à une transcription MusicXML approximative | 213 / 213 mesures | 93,6 % |

Sur la partie de clarinette :
- nuances : 22 sur 22 ;
- points d'orgue : 4 sur 4 ;
- soufflets : 24 sur 28 ;
- liaisons de phrasé : 86 débuts sur 94 et 87 fins sur 94 retrouvés ; liaisons de prolongation : 12 sur 16, sans fausse détection.

Sur de vrais scans (exemples d'Audiveris), la structure (portées, mesures, armure, chiffrage) et la grande majorité des notes sont justes. Les erreurs restantes concernent surtout les notes d'ornement, certains rythmes pointés et les doigtés. La liste des erreurs permet de les retrouver rapidement.

### Solveur de rythme (conducteurs)

Après les corrections simples, une voix encore fausse est confrontée à la **grille rythmique du système** : dans un conducteur, les attaques des portées d'une même colonne de mesures sont alignées verticalement, et les mesures justes d'au moins deux autres portées donnent la correspondance « abscisse → temps ». Le solveur essaie des lectures voisines des signes douteux (silence supprimé ou d'une autre valeur, point ajouté ou retiré, crochet de plus ou de moins ; au plus trois changements) et garde la combinaison qui remplit la mesure **et** dont les attaques tombent sur la grille. Sans grille fiable (partie séparée), il n'intervient pas : les essais y produisaient plus de mauvaises corrections que de bonnes. Sur les six premières pages du conducteur d'harmonie ci-dessus : 53 → 41 mesures fausses, sans perte d'exactitude ailleurs.

### Mesures répétées et nuances subito

- **Mesures répétées (⁒)** : le signe (barre oblique entre deux points) est reconnu, y compris en début de portée et avec le compteur au-dessus (« 2 », « 3 », « (4) »), qui n'est plus pris pour une pause multiple. La mesure garde le signe et reçoit une copie des notes de la mesure répétée (durée juste, écoute, export). Le signe de deux mesures (deux barres, à cheval sur la barre de mesure) répète les deux mesures précédentes. Édition : clic droit sur des mesures ▸ **Mesure répétée (⁒)** (répète la mesure précédente, les deux précédentes, ou retire le signe en gardant les notes). Export MusicXML : `<measure-repeat>` plus les notes. Sur les partitions de test : 25 signes retrouvés sur 25, 1 en trop.
- **Subito** : « p sub. », « sub. p », « sP » (subito piano, distinct de sfp) sont reconnus comme une seule nuance ; à l'export, la nuance et « sub. » sont écrits séparément (lisibles par tous les logiciels).

### Objets reconnus selon l'instrument

Certains objets n'ont de sens que pour certains instruments ; les reconnaître ailleurs ne produit que des erreurs. **Préférences ▸ Lecture partitions ▸ Objets reconnus par instrument…** ouvre un tableau (une ligne par instrument, regroupés par famille ; cocher une famille coche tous ses instruments). Par défaut :
- **paroles** : voix et chœur seulement (instruments Soprano, Mezzo-soprano, Contralto, Ténor, Baryton, Basse, Voix, Chœur ajoutés au dictionnaire) ;
- **trémolos** : cordes et percussions seulement ;
- **liaisons de phrasé** : tous sauf les percussions ;
- **têtes en croix, losange, carré** : percussions seulement ;
- **glissandos** : harpe et percussions seulement ;
- instrument non identifié : tout est reconnu.

L'instrument d'une partie est celui choisi en mode Reconnaissance, sinon celui reconnu d'après son nom.

### Dictionnaires

**Préférences ▸ Lecture partitions ▸ Dictionnaires de reconnaissance…** ouvre les listes, toutes modifiables :
- nuances (signes et mots) ;
- tempos, avec leur langue, leur type et un tempo indicatif ;
- techniques de jeu ;
- textes libres ;
- instruments : noms, abréviations, tonalité, octave et clé, pour l'orchestre symphonique et l'orchestre d'harmonie.

Les listes sont livrées pré-remplies. Vos modifications sont enregistrées dans `%APPDATA%\PartiScan\dictionaries.json`.

### Restauration des scans de faible qualité

Un petit réseau de neurones (U-Net, 227 000 paramètres, 0,9 Mo, fichier `partiscan/omr/restore_model.onnx`) répare l'image des scans médiocres avant la lecture. Il tourne sur le processeur via ONNX Runtime, en 5 à 10 secondes par page.

Il a été entraîné sur 22 000 paires d'extraits :
- l'extrait propre, tiré d'une partition gravée, est l'image à retrouver ;
- le même extrait est dégradé comme un mauvais scan : basse résolution, JPEG, scan bitonal, traits pâles ou interrompus, lignes ondulées, taches.

Le réseau est utilisé de deux façons :
- **réparation guidée** (cas général) : il ne fait que combler les creux entre deux morceaux d'encre (hampe pâle, barre de mesure ou ligne de portée interrompue) et retirer les taches. Il n'ajoute rien dans les zones vides, et les lignes ne sont prolongées que sur les lignes de portée ;
- **image complète** : quand aucune portée n'est trouvée sur un scan (lignes trop pâles), l'image restaurée sert de base.

**Préférences ▸ Lecture partitions ▸ Restauration des scans** : scans de qualité « faible » seulement (par défaut), tous les scans, ou jamais. Le message de la page indique quand l'image a été restaurée.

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

**Fichiers.** Chaque profil est un fichier `.psprofile` du dossier `%APPDATA%\PartiScan\learning`. **Apprentissage ▸ Gérer, exporter, importer** permet de :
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
- Sur un scan, les paroles sont lues par OCR mais restent à relire (lettres confondues, syllabes manquées).
- Petites notes : environ trois sur dix ne sont pas retrouvées (souvent une petite note collée à une ligne supplémentaire) ; les notes de réplique (en petits caractères, sans note normale juste après) restent des notes ordinaires.
- Conducteur : deux pupitres écrits sur une même portée avec des rythmes différents (hampes opposées) sont parfois mal séparés en deux voix.
- Deux voix par portée au maximum sont détectées automatiquement (hampes opposées). La troisième et la quatrième se règlent à la main.
- Une portée = un instrument : un piano (accolade de deux portées) apparaît comme deux parties dans l'éditeur ; l'export peut les réunir en un seul instrument.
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

- **HOMR** (https://github.com/liebharc/homr), AGPL-3.0 : lecteur de portée (réseau transformer) et générateur MusicXML, repris dans `partiscan/omr/homr`, avec ses modèles ONNX (version 1.0.0, sous licence CC BY-SA 4.0, voir `partiscan/omr/homr/LICENSE_WEIGHTS.md`). Voir `partiscan/omr/homr/LICENSE_FAQ.md` pour l'origine des données d'entraînement de ces modèles.
- **PyMuPDF / MuPDF** (AGPL-3.0), **PySide6 / Qt 6** (LGPL-3.0), **Verovio** (LGPL-3.0), **OpenCV** (Apache-2.0), **ONNX Runtime** (MIT), **RapidOCR** (Apache-2.0), **NumPy** (BSD-3-Clause), polices SMuFL (SIL OFL 1.1).
- La liste complète, avec versions et licences, est affichée dans **Aide ▸ À propos ▸ Composants** (`partiscan/third_party.py`) et les textes de licence sont joints au paquet.

### Modèles de PartiScan

Les réseaux propres à PartiScan (`partiscan/omr/symbols_net.onnx`, `partiscan/omr/restore_model.onnx`) sont distribués sous la même licence que le code. Ils ont été entraînés sur des partitions du domaine public (IMSLP) et des partitions réalisées par l'auteur.

## Confidentialité

PartiScan fonctionne entièrement en local et n'envoie aucune donnée : voir [PRIVACY.md](PRIVACY.md).

## Journal des versions

Voir [CHANGELOG.md](CHANGELOG.md).
