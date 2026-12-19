"""Génère les pages du site (accueil et page « alternative à PhotoScore », EN et FR).

Usage, depuis la racine de la branche gh-pages :
    python outils/pages.py
Les textes sont dans TEXTES ; la mise en page dans les fonctions ci-dessous.
"""
import html
import json
import pathlib

SITE = pathlib.Path(__file__).resolve().parent.parent
BASE = "https://flog426369.github.io/PartiScan/"
GH = "https://github.com/flog426369/PartiScan"
DL = GH + "/releases/latest"

URLS = {
    ("home", "en"): "", ("home", "fr"): "fr/",
    ("alt", "en"): "photoscore-alternative/", ("alt", "fr"): "fr/alternative-photoscore/",
}

# Icônes (traits blancs, 22 px)
_P = {
    "score": '<path d="M4 6h16M4 10h16M4 14h16M4 18h10"/><circle cx="17" cy="18" r="2.5"/><path d="M19.5 18V8"/>',
    "eye": '<rect x="3" y="4" width="8" height="16" rx="1.5"/><rect x="13" y="4" width="8" height="16" rx="1.5"/><path d="M6 9h2M6 12h2M16 9h2M16 12h2"/>',
    "check": '<path d="M12 3l7 3v6c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6l7-3z"/><path d="M9 12l2 2 4-4"/>',
    "note": '<path d="M9 18V5l11-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="17" cy="16" r="3"/>',
    "key": '<rect x="2" y="6" width="20" height="12" rx="2"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M7 14h10"/>',
    "export": '<path d="M12 3v12M7 8l5-5 5 5"/><path d="M5 14v5a2 2 0 002 2h10a2 2 0 002-2v-5"/>',
    "wand": '<path d="M15 4V2M15 10V8M11 6h2M17 6h2M4 20L14 10"/><path d="M19 13l1 2 2 1-2 1-1 2-1-2-2-1 2-1z"/>',
    "lock": '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 018 0v4"/>',
    "ok": '<path d="M20 6L9 17l-5-5"/>',
    "sound": '<path d="M11 5L6 9H3v6h3l5 4V5z"/><path d="M15.5 8.5a5 5 0 010 7M18.5 5.5a9 9 0 010 13"/>',
    "shot": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M8 5V3M16 5V3M7 13l3-3 3 3 2-2 3 3"/>',
    "parts": '<rect x="3" y="3" width="7" height="9" rx="1"/><rect x="14" y="3" width="7" height="9" rx="1"/><rect x="6" y="14" width="12" height="7" rx="1"/><path d="M6.5 12v2M17.5 12v2"/>',
}


def ico(name, size=22, color="currentColor"):
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="{color}" '
            f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{_P[name]}</svg>')


TEXTES = {
 "en": {
  "lang": "en", "locale": "en_US", "manual": "manual/index.en.html",
  "nav": ["Features", "Demo", "Compare", "FAQ", "Manual", "Download"],
  "title": "PartiScan: free optical music recognition (OMR), from single parts to full scores, PDF to MusicXML",
  "desc": "Free, open-source music scanning software for every score, from a single part to an orchestral full score. Scan a PDF, correct it with the original in view and export MusicXML to Dorico, MuseScore or Sibelius. No subscription, no page limit, 100% on your computer.",
  "ogt": "PartiScan: scan any score into MusicXML, for free",
  "pill": "<b>Free &amp; open source</b> · Windows, macOS, Linux",
  "h1": "From printed music to <em>editable score</em>, in minutes",
  "lead": "PartiScan reads a PDF, a scan or a photo of any score, from a single part to a full orchestral score, shows you exactly what to check next to the original page, and sends a clean MusicXML to Dorico, MuseScore or Sibelius.",
  "b1": "Download for free", "b2": "See it in action",
  "assure": ["Free", "No subscription", "No page limit", "Nothing leaves your computer"],
  "strip": "Exports to", "stripi": ["Dorico", "MuseScore", "Sibelius", "Finale", "MusicXML", "MIDI"],
  "stats": [("$0", "no subscription, ever"), ("∞", "pages, no quota"), ("100%", "processed on your computer"), ("3", "systems: Windows, macOS, Linux")],
  "kz": "Proofreading made easy", "h2z": "Designed by an arranger and conductor",
  "pz": ["PartiScan was born from a real need: that of an arranger and conductor who transcribes many scores, and knows that every score has to be checked. No recognition is perfect, and a missed error is paid for in rehearsal.",
         "That is why PartiScan is built around proofreading. It helps you find mistakes quickly and fix them with confidence."],
  "pillars": [("eye", "Compare with the original", "The scanned page and the recognised score side by side, at the same zoom. Every element read is framed on the original."),
              ("check", "Automatic checks", "Measure durations, ranges, accidentals, consistency between parts: suspicious measures are highlighted in red and listed. F8 takes you to the next one."),
              ("sound", "Listen to check", "Play the recognised score with the space bar: a wrong note or a shaky rhythm is heard at once.")],
  "k1": "Why PartiScan", "h2a": "Everything you need to digitise a score, nothing you have to pay for",
  "s2a": "A flute part, a piano piece, a choir score or a symphony: PartiScan reads them all accurately. Built by a conductor, it also masters what other scanners struggle with, complete full scores. And it costs nothing.",
  "feats": [
   ("score", "From single parts to full scores", "Separate parts, piano, choir and vocal scores, up to complete orchestral scores with hidden staves. Each staff is matched to its instrument."),
   ("parts", "Parts and full score", "Rebuild a full score from its separate parts, or use the parts to check the full score. Shared staves (flutes 1-2, horns) are split automatically."),
   ("shot", "From a screenshot too", "Take a screenshot of a score or an excerpt, paste it into PartiScan: it is enlarged and read like a page."),
   ("note", "More than notes", "Dynamics, hairpins, articulations, slurs, tremolos, grace notes, voltas, multi-measure rests, percussion and lyrics."),
   ("key", "Your shortcuts", "A modern editor with Dorico or MuseScore keyboard layouts, fully customisable."),
   ("export", "One-click export", "A clean MusicXML that opens straight in Dorico, MuseScore or Sibelius. Parts or full score, MIDI too."),
   ("wand", "Rescues poor scans", "Old, skewed or faded pages are cleaned and restored automatically before reading."),
   ("lock", "Private by design", "No account, no telemetry, no cloud. Your scores, including copyrighted ones, never leave your computer."),
  ],
  "k2": "Demo", "h2b": "Four steps from scan to score",
  "s2b": "Open, read, correct, export: the workflow is the same for a flute part or a symphony.",
  "steps": [
   ("source", "1. Source", "Open a PDF, images or a screenshot. Pages are cropped, deskewed and cleaned."),
   ("reconnaissance", "2. Recognition", "Every staff is read and assigned to its instrument from the names on the page."),
   ("corrections", "3. Corrections", "Original above, recognised score below. Doubtful measures in red, one click away."),
   ("export", "4. Export", "Full score or parts, to Dorico, MuseScore, Sibelius, MusicXML or MIDI."),
  ],
  "k3": "Who is it for", "h2c": "For every kind of score, from the simplest to complex orchestral full scores",
  "uses": [
   ("Arrangers and orchestrators", "Bring an existing full score into your notation software to arrange or re-orchestrate it, instead of copying it note by note."),
   ("Conductors and librarians", "Rebuild a full score from the separate parts, extract parts from a full score, split shared staves automatically."),
   ("Bands and ensembles", "Keep only the instruments you need, transpose, and print clean parts for your group."),
   ("Instrumentalists and singers", "Scan your own part, a piano piece or a vocal score with lyrics, then edit, transpose and play it back in your notation software."),
   ("Teachers and researchers", "Turn public-domain scores and old editions into digital scores to study and analyse."),
   ("PhotoScore users", "The same open, read, correct workflow, with a modern editor. <a href=\"photoscore-alternative/\">Read more</a>"),
  ],
  "k4": "Compare", "h2d": "How PartiScan compares",
  "s2d": "A fair look at the two usual kinds of music scanning tools.",
  "cols": ["", "PartiScan", "Online scanning apps", "Paid desktop software"],
  "rows": [
   ("Price", ("y", "Free"), ("m", "Subscription or pay per page"), ("m", "About $100 to $400")),
   ("Page limit", ("y", "None"), ("n", "Monthly quota or credits"), ("y", "None")),
   ("Where your scores are processed", ("y", "On your computer"), ("n", "On the vendor's servers"), ("y", "On your computer")),
   ("Single parts, piano, voice", ("y", "Yes"), ("y", "Yes"), ("y", "Yes")),
   ("Orchestral full scores", ("y", "Yes, its speciality"), ("n", "Rarely"), ("m", "Partly")),
   ("Correction next to the original page", ("y", "Yes, same zoom"), ("m", "Rarely"), ("m", "Varies")),
   ("Built-in notation editor", ("y", "Yes"), ("m", "Limited or none"), ("y", "Yes")),
   ("Windows, macOS and Linux", ("y", "All three"), ("m", "Browser or mobile"), ("m", "Windows and macOS")),
   ("Open source", ("y", "Yes, AGPL-3.0"), ("n", "No"), ("n", "No")),
  ],
  "cmpnote": "Based on the public information of the main music scanning products, December 2026.",
  "k5": "FAQ", "h2e": "Frequently asked questions",
  "faq": [
   ("Is PartiScan really free?", "Yes. PartiScan is free software under the AGPL-3.0 licence: no subscription, no advertising, no page limit, no paid version."),
   ("Are my scores sent over the Internet?", "No. Recognition runs entirely on your computer. There is no account and no usage statistics; your files, projects and exports stay on your disk."),
   ("Which notation software can I use?", "PartiScan exports MusicXML for Dorico, MuseScore, Sibelius and Finale, and MIDI. It can open the result directly in Dorico, MuseScore or Sibelius."),
   ("Which systems are supported?", "Windows 10 and 11 (64-bit), macOS 12 or later (Apple Silicon and Intel), and Linux x86_64. The ready-to-use version needs no installation."),
   ("Does it work with single parts, piano or vocal scores?", "Yes, just as well. Separate parts (with multi-measure rests), piano and harp, choir and vocal scores with lyrics are read accurately. Full scores are an extra strength, and parts can even be assembled into a full score."),
   ("What about poor-quality scans?", "Pages are cleaned automatically, and low-quality scans can be restored with a neural network before reading."),
   ("Can it read handwritten music?", "No. PartiScan reads printed and engraved scores, not handwriting."),
   ("Is it an alternative to PhotoScore?", "Yes: the same open, read, correct workflow, with a modern editor and full-score features. See <a href=\"photoscore-alternative/\">PartiScan as a PhotoScore alternative</a>."),
  ],
  "bandh": "Your next score is one click away",
  "bandp": "Download PartiScan for free and turn your first PDF into an editable score today.",
  "bandb": "Download PartiScan",
  "foot": [("Manual", "manual/index.en.html"), ("PhotoScore alternative", "photoscore-alternative/"), ("GitHub", GH), ("Discussions", GH + "/discussions"), ("Français", "fr/")],
  "alt": {
   "title": "A free PhotoScore alternative for orchestral full scores | PartiScan",
   "desc": "Looking for a PhotoScore alternative? PartiScan is free, open-source music scanning software with the same open, read, correct workflow, a modern editor and real full-score support. Windows, macOS, Linux.",
   "kick": "PhotoScore alternative",
   "h1": "A free, modern alternative to PhotoScore",
   "lead": "PartiScan keeps the workflow PhotoScore users know (open, read, correct with the original in view) and adds a modern editor, for single parts as well as orchestral full scores. Free and open source.",
   "why_h": "Why look for an alternative?",
   "why": "PhotoScore &amp; NotateMe Ultimate 2020 is still the latest version, and its product page was last updated in May 2021. PartiScan was written by an arranger and conductor who transcribed his full scores with PhotoScore for years, and wanted the same comfort with today's tools.",
   "same_h": "What stays familiar",
   "same": ["Open a PDF or images and the reading starts on its own.", "The original page sits above the recognised score, at the same zoom.", "Alt+click copies the selected element to where you click, the pitch following the mouse, as in PhotoScore.", "Send the result straight to Sibelius, or to Dorico and MuseScore."],
   "new_h": "What PartiScan adds",
   "new": ["Each staff of a full score matched to its instrument, even when empty staves are hidden.", "Musical rules (ranges, rhythms, accidentals, consistency between parts) and doubtful measures flagged in red.", "Keyboard layouts inspired by Dorico and MuseScore, fully customisable.", "Automatic restoration of poor scans.", "Full scores rebuilt from parts, and shared staves (flutes 1-2, horns) split automatically.", "Linux support, and no licence to buy."],
   "tab_h": "At a glance",
   "tab_cols": ["", "PartiScan", "PhotoScore Ultimate 2020"],
   "tab": [("Price", "Free", "Paid licence"), ("Latest version", "2026", "2020"), ("Systems", "Windows, macOS, Linux", "Windows, macOS"), ("Open source", "Yes", "No"), ("Handwritten music", "No", "Yes, with NotateMe")],
   "tm": "PhotoScore and NotateMe are trademarks of Neuratron Ltd. PartiScan is an independent project, not affiliated with Neuratron.",
  },
 },
 "fr": {
  "lang": "fr", "locale": "fr_FR", "manual": "manual/",
  "nav": ["Atouts", "Démo", "Comparatif", "FAQ", "Manuel", "Télécharger"],
  "title": "PartiScan : reconnaissance optique de partitions gratuite, de la partie séparée au conducteur, du PDF au MusicXML",
  "desc": "Logiciel libre et gratuit de reconnaissance de partitions, de la partie séparée au conducteur d'orchestre. Scannez un PDF, corrigez avec l'original sous les yeux, exportez en MusicXML vers Dorico, MuseScore ou Sibelius. Sans abonnement, sans limite de pages, 100 % sur votre ordinateur.",
  "ogt": "PartiScan : de la partition scannée au MusicXML, gratuitement",
  "pill": "<b>Libre et gratuit</b> · Windows, macOS, Linux",
  "h1": "De la partition imprimée à la <em>partition modifiable</em>, en quelques minutes",
  "lead": "PartiScan lit le PDF, le scan ou la photo de toute partition, de la partie séparée au conducteur d'orchestre, vous montre exactement quoi vérifier à côté de la page originale, et envoie un MusicXML propre vers Dorico, MuseScore ou Sibelius.",
  "b1": "Télécharger gratuitement", "b2": "Voir la démo",
  "assure": ["Gratuit", "Sans abonnement", "Sans limite de pages", "Rien ne quitte votre ordinateur"],
  "strip": "Export vers", "stripi": ["Dorico", "MuseScore", "Sibelius", "Finale", "MusicXML", "MIDI"],
  "stats": [("0 €", "et jamais d'abonnement"), ("∞", "pages, sans quota"), ("100 %", "traité sur votre ordinateur"), ("3", "systèmes : Windows, macOS, Linux")],
  "kz": "La relecture facilitée", "h2z": "Conçu par un arrangeur et chef d'orchestre",
  "pz": ["PartiScan est né d'un besoin concret : celui d'un arrangeur et chef d'orchestre qui transcrit beaucoup de partitions, et qui sait qu'une partition se contrôle. Aucune reconnaissance n'est parfaite, et une erreur oubliée se paie en répétition.",
         "C'est pourquoi PartiScan est construit autour de la relecture : il vous aide à trouver les erreurs vite, et à les corriger en toute confiance."],
  "pillars": [("eye", "Comparer avec l'original", "La page scannée et la partition reconnue côte à côte, au même zoom. Chaque élément lu est encadré sur l'original."),
              ("check", "Des contrôles automatisés", "Durée des mesures, tessitures, altérations, cohérence entre pupitres : les mesures suspectes sont surlignées en rouge et listées. F8 mène à la suivante."),
              ("sound", "Écouter pour vérifier", "Écoutez la partition reconnue avec la barre d'espace : une fausse note ou un rythme bancal s'entend tout de suite.")],
  "k1": "Pourquoi PartiScan", "h2a": "Tout pour numériser une partition, rien à payer",
  "s2a": "Une partie de flûte, une pièce pour piano, une partition de chœur ou une symphonie : PartiScan les lit toutes avec précision. Conçu par un chef d'orchestre, il maîtrise aussi ce qui met les autres en difficulté, les conducteurs complets. Et il ne coûte rien.",
  "feats": [
   ("score", "De la partie séparée au conducteur", "Parties séparées, piano, chœur et chant, jusqu'aux conducteurs d'orchestre complets avec portées masquées. Chaque portée est rattachée à son instrument."),
   ("parts", "Parties et conducteur", "Reconstituez un conducteur à partir des parties séparées, ou servez-vous des parties pour vérifier le conducteur. Les portées partagées (flûtes 1-2, cors) sont séparées automatiquement."),
   ("shot", "Même depuis une capture", "Faites une capture d'écran d'une partition ou d'un extrait, collez-la dans PartiScan : elle est agrandie et lue comme une page."),
   ("note", "Bien plus que les notes", "Nuances, soufflets, articulations, liaisons, trémolos, petites notes, voltas, silences multimesures, percussions et paroles."),
   ("key", "Vos raccourcis", "Un éditeur moderne avec les dispositions de clavier de Dorico ou MuseScore, entièrement personnalisables."),
   ("export", "Export en un clic", "Un MusicXML propre qui s'ouvre directement dans Dorico, MuseScore ou Sibelius. Conducteur ou parties, MIDI aussi."),
   ("wand", "Sauve les mauvais scans", "Les pages anciennes, de travers ou pâles sont nettoyées et restaurées automatiquement avant la lecture."),
   ("lock", "Confidentiel par principe", "Ni compte, ni statistiques, ni nuage. Vos partitions, même sous droits, ne quittent jamais votre ordinateur."),
  ],
  "k2": "Démo", "h2b": "Quatre étapes, du scan à la partition",
  "s2b": "Ouvrir, lire, corriger, exporter : la démarche est la même pour une partie de flûte ou une symphonie.",
  "steps": [
   ("source", "1. Source", "Ouvrez un PDF, des images ou une capture d'écran. Les pages sont recadrées, redressées et nettoyées."),
   ("reconnaissance", "2. Reconnaissance", "Chaque portée est lue et rattachée à son instrument d'après les noms écrits sur la page."),
   ("corrections", "3. Corrections", "L'original en haut, la partition reconnue en bas. Les mesures douteuses en rouge, à un clic."),
   ("export", "4. Export", "Conducteur ou parties, vers Dorico, MuseScore, Sibelius, en MusicXML ou en MIDI."),
  ],
  "k3": "Pour qui", "h2c": "Pour tout type de partitions, de la plus simple aux conducteurs d'orchestre complexes",
  "uses": [
   ("Arrangeurs et orchestrateurs", "Importez un conducteur existant dans votre logiciel pour l'arranger ou le réorchestrer, au lieu de le recopier note à note."),
   ("Chefs et bibliothécaires", "Reconstituez un conducteur à partir des parties, tirez les parties d'un conducteur, séparez automatiquement les portées partagées."),
   ("Harmonies et ensembles", "Gardez seulement les instruments utiles, transposez, et imprimez des parties propres pour votre formation."),
   ("Instrumentistes et chanteurs", "Scannez votre propre partie, une pièce pour piano ou une partition de chant avec paroles, puis modifiez-la, transposez-la et écoutez-la dans votre logiciel de notation."),
   ("Enseignants et chercheurs", "Transformez des partitions du domaine public et des éditions anciennes en partitions numériques à étudier."),
   ("Utilisateurs de PhotoScore", "La même démarche ouvrir, lire, corriger, avec un éditeur moderne. <a href=\"alternative-photoscore/\">En savoir plus</a>"),
  ],
  "k4": "Comparatif", "h2d": "PartiScan face aux autres solutions",
  "s2d": "Un regard honnête sur les deux grandes familles de logiciels de reconnaissance de partitions.",
  "cols": ["", "PartiScan", "Applis de scan en ligne", "Logiciels de bureau payants"],
  "rows": [
   ("Prix", ("y", "Gratuit"), ("m", "Abonnement ou paiement à la page"), ("m", "De 100 à 400 $ environ")),
   ("Limite de pages", ("y", "Aucune"), ("n", "Quota mensuel ou crédits"), ("y", "Aucune")),
   ("Où sont traitées vos partitions", ("y", "Sur votre ordinateur"), ("n", "Sur les serveurs de l'éditeur"), ("y", "Sur votre ordinateur")),
   ("Parties séparées, piano, chant", ("y", "Oui"), ("y", "Oui"), ("y", "Oui")),
   ("Conducteurs d'orchestre", ("y", "Oui, sa spécialité"), ("n", "Rarement"), ("m", "En partie")),
   ("Correction face à la page originale", ("y", "Oui, au même zoom"), ("m", "Rarement"), ("m", "Variable")),
   ("Éditeur musical intégré", ("y", "Oui"), ("m", "Limité ou absent"), ("y", "Oui")),
   ("Windows, macOS et Linux", ("y", "Les trois"), ("m", "Navigateur ou mobile"), ("m", "Windows et macOS")),
   ("Logiciel libre", ("y", "Oui, AGPL-3.0"), ("n", "Non"), ("n", "Non")),
  ],
  "cmpnote": "D'après les informations publiques des principaux logiciels de reconnaissance de partitions, décembre 2026.",
  "k5": "FAQ", "h2e": "Questions fréquentes",
  "faq": [
   ("PartiScan est-il vraiment gratuit ?", "Oui. PartiScan est un logiciel libre sous licence AGPL-3.0 : pas d'abonnement, pas de publicité, pas de limite de pages, pas de version payante."),
   ("Mes partitions sont-elles envoyées sur Internet ?", "Non. La reconnaissance se fait entièrement sur votre ordinateur. Pas de compte, pas de statistiques d'usage : vos fichiers, projets et exports restent sur votre disque."),
   ("Avec quels logiciels de notation fonctionne-t-il ?", "PartiScan exporte en MusicXML pour Dorico, MuseScore, Sibelius et Finale, et en MIDI. Il peut ouvrir le résultat directement dans Dorico, MuseScore ou Sibelius."),
   ("Sur quels systèmes fonctionne-t-il ?", "Windows 10 et 11 (64 bits), macOS 12 ou plus récent (puces Apple et Intel), et Linux x86_64. La version prête à l'emploi ne demande aucune installation."),
   ("Fonctionne-t-il avec des parties séparées, du piano ou du chant ?", "Oui, tout aussi bien. Parties séparées (avec silences multimesures), piano et harpe, chœurs et partitions avec paroles sont lus avec précision. Les conducteurs sont un atout de plus, et les parties peuvent même être assemblées en conducteur."),
   ("Et les scans de mauvaise qualité ?", "Les pages sont nettoyées automatiquement, et les scans de mauvaise qualité peuvent être restaurés par un réseau de neurones avant la lecture."),
   ("Lit-il les partitions manuscrites ?", "Non. PartiScan lit les partitions imprimées et gravées, pas l'écriture manuscrite."),
   ("Est-ce une alternative à PhotoScore ?", "Oui : la même démarche ouvrir, lire, corriger, avec un éditeur moderne et une vraie gestion des conducteurs. Voir <a href=\"alternative-photoscore/\">PartiScan, alternative à PhotoScore</a>."),
  ],
  "bandh": "Votre prochaine partition est à un clic",
  "bandp": "Téléchargez PartiScan gratuitement et transformez dès aujourd'hui votre premier PDF en partition modifiable.",
  "bandb": "Télécharger PartiScan",
  "foot": [("Manuel", "../manual/"), ("Alternative à PhotoScore", "alternative-photoscore/"), ("GitHub", GH), ("Discussions", GH + "/discussions"), ("English", "../")],
  "alt": {
   "title": "Une alternative gratuite à PhotoScore pour les conducteurs d'orchestre | PartiScan",
   "desc": "Vous cherchez une alternative à PhotoScore ? PartiScan est un logiciel libre et gratuit de reconnaissance de partitions, avec la même démarche ouvrir, lire, corriger, un éditeur moderne et une vraie gestion des conducteurs. Windows, macOS, Linux.",
   "kick": "Alternative à PhotoScore",
   "h1": "Une alternative gratuite et moderne à PhotoScore",
   "lead": "PartiScan garde la démarche que connaissent les utilisateurs de PhotoScore (ouvrir, lire, corriger avec l'original sous les yeux) et y ajoute un éditeur moderne, pour les parties séparées comme pour les conducteurs d'orchestre. Libre et gratuit.",
   "why_h": "Pourquoi chercher une alternative ?",
   "why": "PhotoScore &amp; NotateMe Ultimate 2020 est toujours la dernière version, et sa page de présentation n'a pas été mise à jour depuis mai 2021. PartiScan a été écrit par un arrangeur et chef d'orchestre qui a transcrit ses conducteurs avec PhotoScore pendant des années, et voulait le même confort avec les outils d'aujourd'hui.",
   "same_h": "Ce qui reste familier",
   "same": ["Ouvrez un PDF ou des images : la lecture démarre seule.", "La page originale est au-dessus de la partition reconnue, au même zoom.", "Alt+clic copie l'élément sélectionné à l'endroit cliqué, la hauteur suivant la souris, comme dans PhotoScore.", "Envoyez le résultat directement vers Sibelius, ou vers Dorico et MuseScore."],
   "new_h": "Ce que PartiScan apporte en plus",
   "new": ["Chaque portée d'un conducteur rattachée à son instrument, même quand les portées vides sont masquées.", "Des règles musicales (tessitures, rythmes, altérations, cohérence entre pupitres) et les mesures douteuses signalées en rouge.", "Des dispositions de clavier inspirées de Dorico et MuseScore, entièrement personnalisables.", "La restauration automatique des mauvais scans.", "Un conducteur reconstitué à partir des parties, et les portées partagées (flûtes 1-2, cors) séparées automatiquement.", "Linux en plus, et aucune licence à acheter."],
   "tab_h": "En un coup d'œil",
   "tab_cols": ["", "PartiScan", "PhotoScore Ultimate 2020"],
   "tab": [("Prix", "Gratuit", "Licence payante"), ("Dernière version", "2026", "2020"), ("Systèmes", "Windows, macOS, Linux", "Windows, macOS"), ("Logiciel libre", "Oui", "Non"), ("Partitions manuscrites", "Non", "Oui, avec NotateMe")],
   "tm": "PhotoScore et NotateMe sont des marques de Neuratron Ltd. PartiScan est un projet indépendant, sans lien avec Neuratron.",
  },
 },
}


def rel(page, lang, target):
    """Chemin relatif depuis la page vers un chemin du site (racine = '')."""
    depth = URLS[(page, lang)].count("/")
    return "../" * depth + target


def head(page, lang, title, desc, ogt, extra_ld=None):
    t = TEXTES[lang]
    url = BASE + URLS[(page, lang)]
    alts = "".join(f'<link rel="alternate" hreflang="{l}" href="{BASE + URLS[(page, l)]}">\n' for l in ("en", "fr"))
    ld = {
        "@context": "https://schema.org", "@type": "SoftwareApplication", "name": "PartiScan",
        "applicationCategory": "MultimediaApplication", "operatingSystem": "Windows, macOS, Linux",
        "description": desc, "url": url, "downloadUrl": DL, "codeRepository": GH,
        "softwareHelp": BASE + t["manual"], "license": "https://www.gnu.org/licenses/agpl-3.0.html",
        "image": BASE + "manual/images/accueil.jpg", "inLanguage": ["en", "fr", "de", "es"],
        "offers": {"@type": "Offer", "price": "0", "priceCurrency": "EUR"},
    }
    lds = [ld] + ([extra_ld] if extra_ld else [])
    ldtxt = "".join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False)}</script>\n' for x in lds)
    other = "fr_FR" if lang == "en" else "en_US"
    return f"""<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{html.escape(desc)}">
<link rel="canonical" href="{url}">
{alts}<link rel="alternate" hreflang="x-default" href="{BASE + URLS[(page, 'en')]}">
<meta name="theme-color" content="#1e1b4b">
<meta property="og:type" content="website">
<meta property="og:site_name" content="PartiScan">
<meta property="og:title" content="{html.escape(ogt)}">
<meta property="og:description" content="{html.escape(desc)}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{BASE}manual/images/accueil.jpg">
<meta property="og:locale" content="{t['locale']}">
<meta property="og:locale:alternate" content="{other}">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="{rel(page, lang, 'assets/icon.svg')}" type="image/svg+xml">
<link rel="icon" href="{rel(page, lang, 'favicon.ico')}" sizes="any">
<link rel="stylesheet" href="{rel(page, lang, 'assets/site.css')}">
{ldtxt}</head>
<body>
"""


def header(page, lang):
    t = TEXTES[lang]
    home = rel(page, lang, URLS[("home", lang)]) or "./"
    n = t["nav"]
    a = "" if page == "home" else home
    en = rel(page, lang, URLS[(page, "en")]) or "./"
    fr = rel(page, lang, URLS[(page, "fr")]) or "./"
    return f"""<header class="top"><div class="wrap">
  <a class="brand" href="{home}"><span class="logo">♪</span>PartiScan</a>
  <nav>
    <a class="hide-s" href="{a}#atouts">{n[0]}</a>
    <a class="hide-s" href="{a}#demo">{n[1]}</a>
    <a class="hide-s" href="{a}#comparatif">{n[2]}</a>
    <a class="hide-s" href="{a}#faq">{n[3]}</a>
    <a class="hide-s" href="{rel(page, lang, t['manual'])}">{n[4]}</a>
    <a href="{en}" hreflang="en"{' class="on"' if lang == 'en' else ''}>EN</a>
    <a href="{fr}" hreflang="fr"{' class="on"' if lang == 'fr' else ''}>FR</a>
    <a class="cta" href="{DL}">{n[5]}</a>
  </nav>
</div></header>
"""


def footer(page, lang):
    t = TEXTES[lang]
    links = []
    for label, href in t["foot"]:
        if not href.startswith("http"):
            # chemins exprimés depuis la page d'accueil de la langue
            base = URLS[("home", lang)]
            target = str(pathlib.PurePosixPath(base + href)) if href not in ("../",) else ""
            target = pathlib.PurePosixPath(base, href).as_posix()
            parts = []
            for p in target.split("/"):
                if p == "..":
                    parts.pop()
                elif p:
                    parts.append(p)
            target = "/".join(parts) + ("/" if href.endswith("/") and parts else "")
            href = rel(page, lang, target) or "./"
        links.append(f'<a href="{href}">{label}</a>')
    return f"""<footer><div class="wrap">
  <span>PartiScan · AGPL-3.0</span>
  <nav>{''.join(links)}</nav>
</div></footer>
</body>
</html>
"""


def page_home(lang):
    t = TEXTES[lang]
    img = lambda n: f"manual/images/{n}.jpg" if lang == "en" else f"../manual/images/{n}.jpg"
    faq_ld = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": html.unescape(
            __import__("re").sub("<[^>]+>", "", a))}} for q, a in t["faq"]]}
    o = [head("home", lang, t["title"], t["desc"], t["ogt"], faq_ld), header("home", lang)]
    assure = "".join(f"<li>{ico('ok', 18, '#86efac')}{x}</li>" for x in t["assure"])
    o.append(f"""<section class="hero"><div class="wrap">
  <a class="pill" href="{GH}">{t['pill']}</a>
  <h1>{t['h1']}</h1>
  <p class="lead">{t['lead']}</p>
  <div class="btns">
    <a class="btn primary" href="{DL}">{ico('export', 18, '#fff')}{t['b1']}</a>
    <a class="btn ghost" href="#demo">{t['b2']} →</a>
  </div>
  <ul class="assure">{assure}</ul>
  <div class="shot"><div class="bar"><i></i><i></i><i></i></div>
    <img src="{img('accueil')}" width="1600" height="959" alt="PartiScan" fetchpriority="high"></div>
</div></section>
<div class="strip"><div class="wrap"><span>{t['strip']}</span>{''.join(f'<b>{x}</b>' for x in t['stripi'])}</div></div>
""")
    stats = "".join(f'<div class="stat"><b>{v}</b><span>{l}</span></div>' for v, l in t["stats"])
    feats = "".join(f'<div class="feat"><div class="ico">{ico(i)}</div><h3>{h}</h3><p>{p}</p></div>' for i, h, p in t["feats"])
    pz = "".join(f"<p>{x}</p>" for x in t["pz"])
    pil = "".join(f'<div class="pillar"><div class="ico">{ico(i)}</div><div><h3>{h}</h3><p>{p}</p></div></div>' for i, h, p in t["pillars"])
    o.append(f"""<section class="blk alt" id="relecture"><div class="wrap split">
  <div><div class="kicker">{t['kz']}</div><h2>{t['h2z']}</h2><div class="prose">{pz}</div></div>
  <div class="pillars">{pil}</div>
</div></section>
""")
    o.append(f"""<section class="blk" id="atouts"><div class="wrap">
  <div class="stats">{stats}</div>
  <div style="height:72px"></div>
  <div class="kicker">{t['k1']}</div>
  <h2>{t['h2a']}</h2>
  <p class="sub">{t['s2a']}</p>
  <div class="grid">{feats}</div>
</div></section>
""")
    tabs = "".join(f'<button class="tab{" on" if k == 0 else ""}" data-i="{k}"><b>{h}</b><span>{p}</span><i class="prog"></i></button>'
                   for k, (_, h, p) in enumerate(t["steps"]))
    imgs = "".join(f'<img class="{"on" if k == 0 else ""}" src="{img(n)}" width="1600" height="959" alt="{h}" loading="lazy">'
                   for k, (n, h, _) in enumerate(t["steps"]))
    o.append(f"""<section class="blk alt" id="demo"><div class="wrap">
  <div class="kicker">{t['k2']}</div>
  <h2>{t['h2b']}</h2>
  <p class="sub">{t['s2b']}</p>
  <div class="demo" id="demobox"><div class="tabs">{tabs}</div><div class="screens">{imgs}</div></div>
</div></section>
<script>
(function(){{
  var box=document.getElementById('demobox'), tabs=box.querySelectorAll('.tab'), imgs=box.querySelectorAll('.screens img'), i=0, timer;
  function show(n){{ i=n; tabs.forEach(function(t,k){{ t.classList.toggle('on',k===n); }}); imgs.forEach(function(m,k){{ m.classList.toggle('on',k===n); }});
    var p=tabs[n].querySelector('.prog'); p.style.animation='none'; p.offsetWidth; p.style.animation=''; }}
  function next(){{ show((i+1)%tabs.length); }}
  function start(){{ clearInterval(timer); timer=setInterval(next,5000); }}
  tabs.forEach(function(t,k){{ t.addEventListener('click',function(){{ box.classList.add('paused'); clearInterval(timer); show(k); }}); }});
  if(!window.matchMedia('(prefers-reduced-motion: reduce)').matches){{ start(); }} else {{ box.classList.add('paused'); }}
}})();
</script>
""")
    uses = "".join(f'<div class="feat"><h3>{h}</h3><p>{p}</p></div>' for h, p in t["uses"])
    o.append(f"""<section class="blk"><div class="wrap">
  <div class="kicker">{t['k3']}</div>
  <h2>{t['h2c']}</h2>
  <div class="grid g3" style="margin-top:32px">{uses}</div>
</div></section>
""")
    th = "".join(f'<th{" class=\"us\"" if k == 1 else ""}>{c}</th>' for k, c in enumerate(t["cols"]))
    rows = ""
    for label, *cells in t["rows"]:
        tds = "".join(f'<td class="{"us " if k == 0 else ""}{c}">{"✓ " if c == "y" else ""}{v}</td>' for k, (c, v) in enumerate(cells))
        rows += f"<tr><th>{label}</th>{tds}</tr>"
    o.append(f"""<section class="blk alt" id="comparatif"><div class="wrap">
  <div class="kicker">{t['k4']}</div>
  <h2>{t['h2d']}</h2>
  <p class="sub">{t['s2d']}</p>
  <div class="tablewrap"><table class="cmp"><thead><tr>{th}</tr></thead><tbody>{rows}</tbody></table></div>
  <p class="note">{t['cmpnote']}</p>
</div></section>
""")
    faq = "".join(f"<details><summary>{q}</summary><p>{a}</p></details>" for q, a in t["faq"])
    o.append(f"""<section class="blk" id="faq"><div class="wrap">
  <div class="center"><div class="kicker">{t['k5']}</div><h2>{t['h2e']}</h2></div>
  <div class="faq" style="margin-top:32px">{faq}</div>
</div></section>
<div class="wrap"><div class="band">
  <h2>{t['bandh']}</h2><p>{t['bandp']}</p>
  <div class="btns"><a class="btn primary" href="{DL}">{t['bandb']}</a></div>
</div></div>
""")
    o.append(footer("home", lang))
    return "".join(o)


def page_alt(lang):
    t = TEXTES[lang]
    a = t["alt"]
    img = lambda n: rel("alt", lang, f"manual/images/{n}.jpg")
    o = [head("alt", lang, a["title"], a["desc"], a["h1"]), header("alt", lang)]
    li = lambda xs: "".join(f"<li>{x}</li>" for x in xs)
    th = "".join(f'<th{" class=\"us\"" if k == 1 else ""}>{c}</th>' for k, c in enumerate(a["tab_cols"]))
    rows = "".join(f'<tr><th>{l}</th><td class="us">{p}</td><td>{q}</td></tr>' for l, p, q in a["tab"])
    o.append(f"""<main class="article">
  <div class="kicker">{a['kick']}</div>
  <h1>{a['h1']}</h1>
  <p class="lead">{a['lead']}</p>
  <div class="btns" style="margin-top:24px"><a class="btn primary" href="{DL}">{t['b1']}</a>
    <a class="btn line" href="{rel('alt', lang, URLS[('home', lang)]) or './'}">PartiScan →</a></div>
  <figure><img src="{img('corrections')}" width="1600" height="959" alt="PartiScan"></figure>
  <h2>{a['why_h']}</h2>
  <p>{a['why']}</p>
  <h2>{a['same_h']}</h2>
  <ul>{li(a['same'])}</ul>
  <h2>{a['new_h']}</h2>
  <ul>{li(a['new'])}</ul>
  <figure><img src="{img('vue_ensemble')}" width="1600" height="959" alt="PartiScan" loading="lazy"></figure>
  <h2>{a['tab_h']}</h2>
  <div class="tablewrap"><table class="cmp"><thead><tr>{th}</tr></thead><tbody>{rows}</tbody></table></div>
  <div class="btns" style="margin-top:32px"><a class="btn primary" href="{DL}">{t['bandb']}</a></div>
  <p class="tm">{a['tm']}</p>
</main>
""")
    o.append(footer("alt", lang))
    return "".join(o)


if __name__ == "__main__":
    for lang in ("en", "fr"):
        for page, fn in (("home", page_home), ("alt", page_alt)):
            p = SITE / URLS[(page, lang)] / "index.html"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(fn(lang), encoding="utf-8", newline="\n")
            print("écrit", p.relative_to(SITE))
