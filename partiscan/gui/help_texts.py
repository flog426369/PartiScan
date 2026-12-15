# SPDX-License-Identifier: AGPL-3.0-or-later
"""PartiScan guide (Help ▸ Guide) in English, German and Spanish; the French text is in
help_dialog.HELP_HTML."""

HELP_HTML_EN = """
<h2>How to use PartiScan</h2>
<p><a href="#modes">1. The four modes</a> ·
<a href="#etapes">2. How the score is read</a> ·
<a href="#conducteur">3. Full scores</a> ·
<a href="#controle">4. Corrections</a> ·
<a href="#apprentissage">5. Learning</a> ·
<a href="#conseils">6. Tips</a></p>

<h3 id="modes"><a name="modes"></a>1. The four modes</h3>
<p>The work is done in four steps, as in a notation program: the tabs at the top of the
window. Each mode has its own toolbar (undo / redo, pages, mode actions) and, on the right, a
coloured button that leads to the next step. The <b>Pages</b> panel, on the left, shows the pages
as thumbnails: the page selection (Ctrl+click, Shift+click) sets the pages the tools act on.</p>
<p>The <b>Home</b> tab (also File ▸ New project) opens recent projects and creates a project by
choosing its type: <b>one part</b>, <b>a full score or a multi-instrument score</b>, <b>a score from a
screenshot</b> (quick: the screenshot is read automatically up to the Corrections mode), <b>a full score
rebuilt from parts</b> (beta) or <b>a full score improved with parts</b> (beta). The title and composer
are read on the first page; they can be corrected, like the type, in File ▸ Score information… (Ctrl+I).
The notes are read by <b>HOMR</b>; PartiScan provides the structure of the page and everything else, and
takes over the measures HOMR does not read.</p>
<p><b>A full score rebuilt from parts</b> (one or more PDFs of separate parts): PartiScan finds the page where
each part begins (indented first system, title above) and reads its name at the top of the page. In the
Pages panel, each part has its own colour and a “Part 2 · Flute” banner on its first page; right-click ▸
Parts in sequence: new part from this page, attach to the previous part, rename, detect again. Each group
of pages is read as a separate part, then the parts are merged (measure by measure) into the same score;
the export can write one file per instrument.</p>
<ol>
<li><b>1. Source</b> — open PDFs or images, paste a screenshot (Win+Shift+S), rotate, split a sheet
that holds several pages, reorder or delete pages in the panel. On opening, each scanned page is
<b>optimised automatically</b> (resolution, deskewing, cropping, contrast, cleaning, restoration if
needed; ✦ mark on the thumbnail, list in the notifications). The right-hand panel sets each treatment,
automatically or by hand, for the page, the selection or all pages; the tools on the left (hand, crop,
straighten along a line, eraser, line) touch up the image. “Before / after” compares with the original;
right-click ▸ Restore the original image undoes everything. Nothing is lost: the original is kept. The
project type is detected automatically; it can be corrected in the project <b>Information</b> (Pages
panel, or File ▸ Information, Ctrl+I). A page that was already recognised and then modified carries an
orange mark: PartiScan offers to read it again when you leave the mode.</li>
<li><b>2. Recognition</b> — the page with its detected staves. Separate part: the instrument (editable)
and the number of staves per system. Full score: each staff linked to its instrument, to be checked
before reading. “Start recognition” reads the pages; during the reading, progress is shown on the
thumbnails and the pages already read can be corrected. After the reading, the instruments of each
system remain editable.</li>
<li><b>3. Corrections</b> — the original at the top, the recognised score at the bottom; the
<b>Errors</b> area lists the measures to check.</li>
<li><b>4. Export</b> — MusicXML, MIDI, direct sending to your notation program, copy for
MuseScore; choice of the exported parts and file options.</li>
</ol>

<h3 id="etapes"><a name="etapes"></a>2. How the score is read</h3>
<p><i>I first developed my own optical music recognition engine. To my surprise, on my test scores it gave better results than some tools on the market. I finally chose to integrate HOMR, a neural-network staff reader (AGPL licence), which reads notes better, especially on old or lower-quality scores. PartiScan combines the two: its internal engine analyses the page (systems, staves, instruments, measures, clefs, dynamics, text) and handles the specifics of orchestral full scores; HOMR re-reads the notes of each staff; PartiScan then corrects the result with musical rules. The recognised score is displayed with Verovio (LGPL licence).</i></p>
<p>Recognition chains simple, verifiable steps, each one building on the previous one; neural
networks support them (symbols, scan restoration, staff re-reading by HOMR).</p>
<ol>
<li><b>Page image.</b> A digital PDF is rendered at 300 dpi (more for the small staves of full
scores). A scan is deskewed, then binarised. A low-quality scan can first be <i>restored</i> by a
network that rejoins faint or broken lines (Source mode ▸ Restoration; general setting in
Recognition ▸ Neural scan restoration).</li>
<li><b>Staves.</b> The line thickness and the <b>staff space</b> are measured: all the following
thresholds are expressed in staff spaces, so a tight or airy score is handled the same way. Staves are
grouped into systems, then erased.</li>
<li><b>Text.</b> In a digital PDF, title, composer, instrument names, dynamics written in words,
tempos and lyrics are read from the text layer; on a scan, instrument names and markings are read by
character recognition.</li>
<li><b>Objects.</b> Structural rules find stems, noteheads, beams, barlines and slurs; isolated
symbols (clefs, accidentals, rests, figures, dynamics…) are recognised by a classifier and by a
symbol network.</li>
<li><b>Assembly.</b> Pitches, durations, accidentals, articulations, dynamics, slurs, tuplets,
repeats… then measures and voices. The staves are also read by <b>HOMR</b>, which reads a staff like a
sentence.</li>
<li><b>Checking.</b> The rhythm of each measure is checked; a wrong measure is corrected when a single
simple explanation makes it right, otherwise it is flagged in the <b>Errors</b>. Consistency rules
(full score: accidentals, dynamics, time signatures, key signatures between parts) complete the
check.</li>
</ol>

<h3 id="conducteur"><a name="conducteur"></a>3. Full scores</h3>
<p>Each staff must be assigned to the right instrument, even when the engraver hides empty staves or
groups sections together. PartiScan reads the names written to the left of the staves (“Fl.”,
“Cl. 1.2”, “B♭ Tpt.”…) and compares them with the instrument dictionary: from them it deduces the
instrument, its transposition and the actual key signature. Check the instruments in the
<b>2. Recognition</b> mode before starting the reading: this is the main source of errors in a full
score. A staff that was not detected can be added (“Add a staff”); a staff detected by mistake is
deleted by right-click.</p>
<p>Objects that are useless for an instrument (slurs for a drum kit, lyrics for a violin…) are set
aside according to Recognition ▸ Objects recognised per instrument.</p>

<h3 id="controle"><a name="controle"></a>4. Corrections</h3>
<ul>
<li>The <b>Errors</b> area gives the measures to check (wrong rhythm, accidentals, key signatures,
monophonic instrument…), with the rate of correct measures; F8 / Shift+F8 or the “Error” buttons of the
bar move from one to the next. Corrected measures stay in the list, ticked.</li>
<li>Clicking in the original or in the recognised score selects the element in both.</li>
<li>Corrections are made with the keyboard (durations, pitches, accidentals…), with the toolbars on
either side of the score, or by right-click; Help ▸ Keyboard shortcuts (F1). Shortcuts are changed in
the Preferences, or by right-clicking a menu or palette entry.</li>
</ul>

<h3 id="apprentissage"><a name="apprentissage"></a>5. Learning</h3>
<p>PartiScan learns <b>by profile</b>: score type (part or full score) × engraving (modern or old) ×
quality (digital PDF, good, average or poor scan). A modern full score in PDF therefore does not
influence the reading of an old scan. Everything is in the <b>Learning</b> menu (shown in advanced
mode: Preferences ▸ Recognition).</p>
<ul>
<li><b>Your corrections</b>: safe replacements (accidental, rest, dynamic) are remembered; “Learn from
the corrections of this score” adds them to the profile.</li>
<li><b>Reference scores</b>: a PDF and its <i>exact</i> MusicXML. PartiScan compares its reading with
the MusicXML, draws examples from it and tunes its thresholds; a setting is kept only if it improves
the result without degrading any reference of the profile.</li>
<li><b>Instrument names</b>: each staff reassigned in a full score learns the name read in front of it
(“Vons” → Violin).</li>
</ul>
<p>The base model is never modified; learning can be exported and imported again (.pslearn file) to
be shared between computers.</p>

<h3 id="conseils"><a name="conseils"></a>6. Tips for better results</h3>
<ul>
<li>Prefer the original PDF to a scan, and a scan at 300–400 dpi in greyscale.</li>
<li>For a full score, check the instruments before reading (mode 2).</li>
<li>First correct the measures flagged in the Errors: they gather most rhythm mistakes.</li>
<li>A few reference scores <b>in the same style</b> as those you read are worth more than many
different scores.</li>
</ul>
"""

HELP_HTML_DE = """
<h2>So verwenden Sie PartiScan</h2>
<p><a href="#modes">1. Die vier Modi</a> ·
<a href="#etapes">2. Wie die Partitur gelesen wird</a> ·
<a href="#conducteur">3. Partituren</a> ·
<a href="#controle">4. Korrekturen</a> ·
<a href="#apprentissage">5. Lernen</a> ·
<a href="#conseils">6. Tipps</a></p>

<h3 id="modes"><a name="modes"></a>1. Die vier Modi</h3>
<p>Die Arbeit erfolgt in vier Schritten, wie in einem Notensatzprogramm: die Registerkarten oben im
Fenster. Jeder Modus hat seine eigene Werkzeugleiste (Rückgängig / Wiederholen, Seiten, Aktionen des
Modus) und rechts eine farbige Schaltfläche zum nächsten Schritt. Der Bereich <b>Seiten</b> links zeigt
die Seiten als Miniaturen: Die Seitenauswahl (Strg+Klick, Umschalt+Klick) bestimmt die Seiten, auf die
die Werkzeuge wirken.</p>
<p>Die Registerkarte <b>Start</b> (auch Datei ▸ Neues Projekt) öffnet zuletzt verwendete Projekte und
erstellt ein Projekt über seinen Typ: <b>eine Stimme</b>, <b>eine Partitur oder eine Partitur für mehrere
Instrumente</b>, <b>eine Partitur aus einem Bildschirmfoto</b> (schnell: das Bildschirmfoto wird automatisch
bis zum Modus Korrekturen gelesen), <b>eine aus Stimmen rekonstruierte Partitur</b> (beta) oder <b>eine mit
Stimmen verbesserte Partitur</b> (beta). Titel und Komponist werden auf der ersten Seite gelesen; sie lassen
sich, wie der Typ, unter Datei ▸ Partiturinformationen… (Strg+I) korrigieren. Die Noten liest <b>HOMR</b>;
PartiScan liefert die Struktur der Seite und alles Übrige und übernimmt die Takte, die HOMR nicht liest.</p>
<p><b>Eine aus Stimmen rekonstruierte Partitur</b> (ein oder mehrere PDFs mit Einzelstimmen): PartiScan findet die
Seite, auf der jede Stimme beginnt (eingerückte erste Akkolade, Titel darüber), und liest ihren Namen oben
auf der Seite. Im Bereich Seiten hat jede Stimme ihre Farbe und auf ihrer ersten Seite ein Banner
„Stimme 2 · Flöte“; Rechtsklick ▸ Stimmen hintereinander: neue Stimme ab dieser Seite, an die vorige Stimme
anhängen, umbenennen, erneut erkennen. Jede Seitengruppe wird als eigene Stimme gelesen, dann werden die
Stimmen (Takt für Takt) in derselben Partitur zusammengeführt; der Export kann eine Datei pro Instrument
schreiben.</p>
<ol>
<li><b>1. Quelle</b> — PDFs oder Bilder öffnen, einen Bildschirmausschnitt einfügen (Win+Umschalt+S),
drehen, ein Blatt mit mehreren Seiten teilen, Seiten im Bereich neu anordnen oder löschen. Beim Öffnen
wird jede gescannte Seite <b>automatisch optimiert</b> (Auflösung, Begradigung, Zuschnitt, Kontrast,
Bereinigung, bei Bedarf Restaurierung; Markierung ✦ auf der Miniatur, Liste in den Benachrichtigungen).
Der rechte Bereich steuert jede Bearbeitung, automatisch oder von Hand, für die Seite, die Auswahl oder
alle Seiten; die Werkzeuge links (Hand, Zuschneiden, an einer Linie begradigen, Radierer, Linie)
bearbeiten das Bild. „Vorher / nachher“ vergleicht mit dem Original; Rechtsklick ▸ Originalbild
wiederherstellen macht alles rückgängig. Nichts geht verloren: Das Original bleibt erhalten. Der
Projekttyp wird automatisch erkannt; er lässt sich in den <b>Informationen</b> des Projekts korrigieren
(Bereich Seiten oder Datei ▸ Informationen, Strg+I). Eine bereits erkannte und dann geänderte Seite trägt
eine orange Markierung: PartiScan bietet beim Verlassen des Modus an, sie erneut zu lesen.</li>
<li><b>2. Erkennung</b> — die Seite mit ihren erkannten Notenzeilen. Einzelstimme: das Instrument
(änderbar) und die Anzahl der Notenzeilen pro Akkolade. Partitur: jede Notenzeile mit ihrem Instrument
verknüpft, vor dem Lesen zu prüfen. „Erkennung starten“ liest die Seiten; während des Lesens wird der
Fortschritt auf den Miniaturen angezeigt, und bereits gelesene Seiten können korrigiert werden. Nach dem
Lesen bleiben die Instrumente jeder Akkolade änderbar.</li>
<li><b>3. Korrekturen</b> — oben das Original, unten die erkannte Partitur; der Bereich <b>Fehler</b>
listet die zu prüfenden Takte auf.</li>
<li><b>4. Export</b> — MusicXML, MIDI, direkte Übergabe an Ihr Notensatzprogramm, Kopie für
MuseScore; Auswahl der exportierten Stimmen und Dateioptionen.</li>
</ol>

<h3 id="etapes"><a name="etapes"></a>2. Wie die Partitur gelesen wird</h3>
<p><i>Ich habe zunächst meine eigene Notenerkennung entwickelt. Zu meiner Überraschung lieferte sie bei meinen Testpartituren bessere Ergebnisse als manche Programme auf dem Markt. Schließlich habe ich HOMR integriert, einen Notensystem-Leser auf Basis eines neuronalen Netzes (AGPL-Lizenz), der Noten besser liest, besonders bei alten oder qualitativ schwächeren Vorlagen. PartiScan verbindet beides: Die eigene Erkennung analysiert die Seite (Systeme, Notenzeilen, Instrumente, Takte, Schlüssel, Dynamik, Texte) und berücksichtigt die Besonderheiten von Orchesterpartituren; HOMR liest die Noten jeder Notenzeile neu; danach korrigiert PartiScan das Ergebnis mit musikalischen Regeln. Die erkannte Partitur wird mit Verovio dargestellt (LGPL-Lizenz).</i></p>
<p>Die Erkennung verkettet einfache, überprüfbare Schritte, die jeweils auf dem vorigen aufbauen;
neuronale Netze unterstützen sie (Symbole, Restaurierung von Scans, erneutes Lesen der Notenzeilen durch
HOMR).</p>
<ol>
<li><b>Seitenbild.</b> Ein digitales PDF wird mit 300 dpi gerendert (mehr für die kleinen Notenzeilen
von Partituren). Ein Scan wird begradigt und dann binarisiert. Ein Scan geringer Qualität kann zuerst
von einem Netz <i>restauriert</i> werden, das blasse oder unterbrochene Linien wieder verbindet (Modus
Quelle ▸ Restaurierung; allgemeine Einstellung unter Erkennung ▸ Scan-Restaurierung per Netz).</li>
<li><b>Notenzeilen.</b> Linienstärke und <b>Linienabstand</b> werden gemessen: Alle folgenden
Schwellenwerte werden in Linienabständen ausgedrückt, eine enge oder luftige Partitur wird also gleich
behandelt. Die Notenzeilen werden zu Akkoladen gruppiert und dann gelöscht.</li>
<li><b>Text.</b> In einem digitalen PDF werden Titel, Komponist, Instrumentennamen, ausgeschriebene
Dynamik, Tempi und Liedtexte aus der Textebene gelesen; bei einem Scan werden Instrumentennamen und
Angaben per Texterkennung gelesen.</li>
<li><b>Objekte.</b> Strukturregeln finden Hälse, Notenköpfe, Balken, Taktstriche und Bögen; einzelne
Symbole (Schlüssel, Vorzeichen, Pausen, Ziffern, Dynamik…) werden von einem Klassifikator und einem
Symbolnetz erkannt.</li>
<li><b>Zusammensetzen.</b> Tonhöhen, Dauern, Vorzeichen, Artikulationen, Dynamik, Bögen, N-tolen,
Wiederholungen… dann die Takte und Stimmen. Die Notenzeilen werden außerdem von <b>HOMR</b> gelesen,
das eine Notenzeile wie einen Satz liest.</li>
<li><b>Prüfung.</b> Der Rhythmus jedes Takts wird geprüft; ein falscher Takt wird korrigiert, wenn eine
einzige einfache Erklärung ihn stimmig macht, andernfalls wird er unter <b>Fehler</b> gemeldet.
Konsistenzregeln (Partitur: Vorzeichen, Dynamik, Taktarten, Tonarten zwischen den Stimmen) ergänzen die
Prüfung.</li>
</ol>

<h3 id="conducteur"><a name="conducteur"></a>3. Partituren</h3>
<p>Jede Notenzeile muss dem richtigen Instrument zugeordnet werden, auch wenn der Notenstecher leere
Notenzeilen ausblendet oder Gruppen zusammenfasst. PartiScan liest die links der Notenzeilen
geschriebenen Namen („Fl.“, „Cl. 1.2“, „B♭ Tpt.“…) und vergleicht sie mit dem Instrumentenverzeichnis:
Daraus leitet es das Instrument, seine Transposition und die tatsächliche Tonart ab. Prüfen Sie die
Instrumente im Modus <b>2. Erkennung</b>, bevor Sie das Lesen starten: Das ist die Hauptfehlerquelle
einer Partitur. Eine nicht erkannte Notenzeile wird hinzugefügt („Notenzeile hinzufügen“), eine
fälschlich erkannte per Rechtsklick gelöscht.</p>
<p>Für ein Instrument unnötige Objekte (Bögen beim Schlagzeug, Liedtext bei einer Violine…) werden
gemäß Erkennung ▸ Erkannte Objekte je Instrument verworfen.</p>

<h3 id="controle"><a name="controle"></a>4. Korrekturen</h3>
<ul>
<li>Der Bereich <b>Fehler</b> nennt die zu prüfenden Takte (falscher Rhythmus, Vorzeichen, Tonarten,
einstimmiges Instrument…) mit dem Anteil korrekter Takte; F8 / Umschalt+F8 oder die Schaltflächen
„Fehler“ der Leiste springen von einem zum nächsten. Korrigierte Takte bleiben abgehakt in der
Liste.</li>
<li>Ein Klick im Original oder in der erkannten Partitur wählt das Element in beiden aus.</li>
<li>Korrigiert wird mit der Tastatur (Dauern, Tonhöhen, Vorzeichen…), mit den Werkzeugleisten zu beiden
Seiten der Partitur oder per Rechtsklick; Hilfe ▸ Tastenkürzel (F1). Tastenkürzel werden in den
Einstellungen geändert oder per Rechtsklick auf einen Menü- oder Palettenbefehl.</li>
</ul>

<h3 id="apprentissage"><a name="apprentissage"></a>5. Lernen</h3>
<p>PartiScan lernt <b>pro Profil</b>: Notentyp (Stimme oder Partitur) × Stich (modern oder alt) ×
Qualität (digitales PDF, guter, mittlerer oder schwacher Scan). Eine moderne Partitur als PDF beeinflusst
also nicht das Lesen eines alten Scans. Alles befindet sich im Menü <b>Lernen</b> (sichtbar im
erweiterten Modus: Einstellungen ▸ Erkennung).</p>
<ul>
<li><b>Ihre Korrekturen</b>: Sichere Ersetzungen (Vorzeichen, Pause, Dynamik) werden gespeichert;
„Korrekturen dieser Partitur übernehmen“ fügt sie dem Profil hinzu.</li>
<li><b>Referenzpartituren</b>: ein PDF und sein <i>exaktes</i> MusicXML. PartiScan vergleicht seine
Lesung mit dem MusicXML, gewinnt daraus Beispiele und stellt seine Schwellenwerte ein; eine Einstellung
wird nur behalten, wenn sie das Ergebnis verbessert, ohne eine Referenz des Profils zu verschlechtern.</li>
<li><b>Instrumentennamen</b>: Jede in einer Partitur neu zugeordnete Notenzeile lernt den davor gelesenen
Namen („Vons“ → Violine).</li>
</ul>
<p>Das Basismodell wird nie verändert; das Gelernte lässt sich exportieren und wieder importieren
(Datei .pslearn), um es zwischen Computern zu teilen.</p>

<h3 id="conseils"><a name="conseils"></a>6. Tipps für bessere Ergebnisse</h3>
<ul>
<li>Bevorzugen Sie das Original-PDF gegenüber einem Scan, und einen Scan mit 300–400 dpi in Graustufen.</li>
<li>Prüfen Sie bei einer Partitur die Instrumente vor dem Lesen (Modus 2).</li>
<li>Korrigieren Sie zuerst die unter Fehler gemeldeten Takte: Sie enthalten die meisten
Rhythmusfehler.</li>
<li>Einige Referenzpartituren <b>im selben Stil</b> wie die gelesenen Noten sind mehr wert als viele
unterschiedliche Partituren.</li>
</ul>
"""

HELP_HTML_ES = """
<h2>Cómo usar PartiScan</h2>
<p><a href="#modes">1. Los cuatro modos</a> ·
<a href="#etapes">2. Cómo se lee la partitura</a> ·
<a href="#conducteur">3. Partituras generales</a> ·
<a href="#controle">4. Correcciones</a> ·
<a href="#apprentissage">5. Aprendizaje</a> ·
<a href="#conseils">6. Consejos</a></p>

<h3 id="modes"><a name="modes"></a>1. Los cuatro modos</h3>
<p>El trabajo se hace en cuatro etapas, como en un programa de notación: las pestañas de la parte superior
de la ventana. Cada modo tiene su barra de herramientas (deshacer / rehacer, páginas, acciones del modo)
y, a la derecha, un botón de color hacia la etapa siguiente. El panel <b>Páginas</b>, a la izquierda,
muestra las páginas en miniatura: la selección de páginas (Ctrl+clic, Mayús+clic) indica las páginas
sobre las que actúan las herramientas.</p>
<p>La pestaña <b>Inicio</b> (también Archivo ▸ Nuevo proyecto) abre los proyectos recientes y crea un
proyecto eligiendo su tipo: <b>una parte</b>, <b>una partitura general o una partitura para varios
instrumentos</b>, <b>una partitura desde una captura de pantalla</b> (rápido: la captura se lee
automáticamente hasta el modo Correcciones), <b>una partitura general reconstruida a partir de partes</b>
(beta) o <b>una partitura general mejorada con partes</b> (beta). El título y el compositor se leen en la
primera página; se corrigen, como el tipo, en Archivo ▸ Información de la partitura… (Ctrl+I). Las notas
las lee <b>HOMR</b>; PartiScan aporta la estructura de la página y todo lo demás, y retoma los compases que
HOMR no lee.</p>
<p><b>Una partitura general reconstruida a partir de partes</b> (uno o varios PDF de partes separadas): PartiScan localiza la página donde
empieza cada parte (primer sistema sangrado, título encima) y lee su nombre en la parte superior de la
página. En el panel Páginas, cada parte tiene su color y una banda «Parte 2 · Flauta» en su primera página;
clic derecho ▸ Partes seguidas: nueva parte a partir de esta página, unir a la parte anterior, renombrar,
detectar de nuevo. Cada grupo de páginas se lee como una parte separada y luego las partes se reúnen
(compás por compás) en la misma partitura; la exportación puede escribir un archivo por instrumento.</p>
<ol>
<li><b>1. Origen</b> — abrir PDF o imágenes, pegar una captura de pantalla (Win+Mayús+S), girar,
dividir una hoja que contiene varias páginas, reordenar o eliminar páginas en el panel. Al abrirla, cada
página escaneada se <b>optimiza automáticamente</b> (resolución, enderezado, recorte, contraste, limpieza,
restauración si hace falta; marca ✦ en la miniatura, lista en las notificaciones). El panel de la derecha
ajusta cada tratamiento, automático o manual, para la página, la selección o todas las páginas; las
herramientas de la izquierda (mano, recortar, enderezar por una línea, goma, línea) retocan la imagen.
«Antes / después» compara con el original; clic derecho ▸ Restablecer la imagen original lo deshace todo.
No se pierde nada: el original se conserva. El tipo de proyecto se detecta automáticamente; se corrige en
la <b>Información</b> del proyecto (panel Páginas, o Archivo ▸ Información, Ctrl+I). Una página ya
reconocida y después modificada lleva una marca naranja: PartiScan propone volver a leerla al salir del
modo.</li>
<li><b>2. Reconocimiento</b> — la página con sus pentagramas detectados. Parte separada: el instrumento
(modificable) y el número de pentagramas por sistema. Partitura general: cada pentagrama vinculado a su
instrumento, por comprobar antes de la lectura. «Iniciar el reconocimiento» lee las páginas; durante la
lectura, el avance se muestra en las miniaturas y las páginas ya leídas se pueden corregir. Después de la
lectura, los instrumentos de cada sistema siguen siendo modificables.</li>
<li><b>3. Correcciones</b> — el original arriba, la partitura reconocida abajo; la zona
<b>Errores</b> enumera los compases por revisar.</li>
<li><b>4. Exportar</b> — MusicXML, MIDI, envío directo a su programa de notación, copia para
MuseScore; elección de las partes exportadas y opciones del archivo.</li>
</ol>

<h3 id="etapes"><a name="etapes"></a>2. Cómo se lee la partitura</h3>
<p><i>Primero desarrollé mi propio motor de reconocimiento musical. Me sorprendió obtener, con mis partituras de prueba, mejores resultados que con algunas herramientas del mercado. Finalmente decidí integrar HOMR, un lector de pentagramas basado en una red neuronal (licencia AGPL), que lee mejor las notas, sobre todo en partituras antiguas o de menor calidad. PartiScan combina ambos: su motor interno analiza la página (sistemas, pentagramas, instrumentos, compases, claves, matices, textos) y gestiona las particularidades de las partituras de orquesta; HOMR relee las notas de cada pentagrama; después PartiScan corrige el resultado con reglas musicales. La partitura reconocida se muestra gracias a Verovio (licencia LGPL).</i></p>
<p>El reconocimiento encadena etapas sencillas y comprobables, cada una apoyada en la anterior; redes
neuronales las respaldan (símbolos, restauración de escaneos, relectura de los pentagramas por HOMR).</p>
<ol>
<li><b>Imagen de la página.</b> Un PDF digital se representa a 300 ppp (más para los pentagramas
pequeños de las partituras generales). Un escaneo se endereza y luego se binariza. Un escaneo de baja
calidad puede <i>restaurarse</i> primero con una red que vuelve a unir los trazos pálidos o
interrumpidos (modo Origen ▸ Restauración; ajuste general en Reconocimiento ▸ Restauración de escaneos
por red).</li>
<li><b>Pentagramas.</b> Se miden el grosor de las líneas y el <b>interlineado</b>: todos los umbrales
siguientes se expresan en interlineados, de modo que una partitura apretada o espaciada se trata igual.
Los pentagramas se agrupan en sistemas y luego se borran.</li>
<li><b>Texto.</b> En un PDF digital, el título, el compositor, los nombres de instrumentos, las dinámicas
escritas con letras, los tempos y la letra se leen en la capa de texto; en un escaneo, los nombres de
instrumentos y las indicaciones se leen por reconocimiento de caracteres.</li>
<li><b>Objetos.</b> Las reglas de estructura encuentran plicas, cabezas, barras de corchea, barras de
compás y ligaduras; los símbolos aislados (claves, alteraciones, silencios, cifras, dinámicas…) los
reconocen un clasificador y una red de símbolos.</li>
<li><b>Ensamblaje.</b> Alturas, duraciones, alteraciones, articulaciones, dinámicas, ligaduras,
grupos irregulares, repeticiones… y luego los compases y las voces. Los pentagramas también los lee
<b>HOMR</b>, que lee un pentagrama como una frase.</li>
<li><b>Control.</b> Se comprueba el ritmo de cada compás; un compás erróneo se corrige cuando una sola
explicación sencilla lo hace correcto; si no, se señala en <b>Errores</b>. Reglas de coherencia
(partitura general: alteraciones, dinámicas, compases, armaduras entre partes) completan el control.</li>
</ol>

<h3 id="conducteur"><a name="conducteur"></a>3. Partituras generales</h3>
<p>Cada pentagrama debe asignarse al instrumento correcto, incluso cuando el grabador oculta los
pentagramas vacíos o agrupa atriles. PartiScan lee los nombres escritos a la izquierda de los
pentagramas («Fl.», «Cl. 1.2», «B♭ Tpt.»…) y los compara con el diccionario de instrumentos: de ahí deduce
el instrumento, su transposición y la armadura real. Compruebe los instrumentos en el modo
<b>2. Reconocimiento</b> antes de iniciar la lectura: es la principal fuente de errores de una partitura
general. Un pentagrama no detectado se añade («Añadir un pentagrama»); uno detectado por error se elimina
con el clic derecho.</p>
<p>Los objetos inútiles para un instrumento (ligaduras para una batería, letra para un violín…) se
descartan según Reconocimiento ▸ Objetos reconocidos por instrumento.</p>

<h3 id="controle"><a name="controle"></a>4. Correcciones</h3>
<ul>
<li>La zona <b>Errores</b> indica los compases por revisar (ritmo erróneo, alteraciones, armaduras,
instrumento monódico…), con el porcentaje de compases correctos; F8 / Mayús+F8 o los botones «Error» de la
barra pasan de uno a otro. Los compases corregidos permanecen en la lista, marcados.</li>
<li>Hacer clic en el original o en la partitura reconocida selecciona el elemento en ambos.</li>
<li>Las correcciones se hacen con el teclado (duraciones, alturas, alteraciones…), con las barras de
herramientas a ambos lados de la partitura o con el clic derecho; Ayuda ▸ Atajos de teclado (F1). Los
atajos se modifican en las Preferencias, o con un clic derecho en una entrada de menú o de paleta.</li>
</ul>

<h3 id="apprentissage"><a name="apprentissage"></a>5. Aprendizaje</h3>
<p>PartiScan aprende <b>por perfil</b>: tipo de partitura (parte o partitura general) × grabado (moderno
o antiguo) × calidad (PDF digital, escaneo bueno, medio o malo). Así, una partitura general moderna en PDF
no influye en la lectura de un escaneo antiguo. Todo está en el menú <b>Aprendizaje</b> (visible en modo
avanzado: Preferencias ▸ Reconocimiento).</p>
<ul>
<li><b>Sus correcciones</b>: los reemplazos seguros (alteración, silencio, dinámica) se memorizan;
«Integrar las correcciones de esta partitura» los añade al perfil.</li>
<li><b>Las partituras de referencia</b>: un PDF y su MusicXML <i>exacto</i>. PartiScan compara su lectura
con el MusicXML, extrae ejemplos y ajusta sus umbrales; un ajuste solo se conserva si mejora el resultado
sin empeorar ninguna referencia del perfil.</li>
<li><b>Nombres de instrumentos</b>: cada pentagrama reasignado en una partitura general aprende el nombre
leído delante de él («Vons» → Violín).</li>
</ul>
<p>El modelo base nunca se modifica; el aprendizaje se exporta y se vuelve a importar (archivo .pslearn)
para compartirlo entre ordenadores.</p>

<h3 id="conseils"><a name="conseils"></a>6. Consejos para obtener mejores resultados</h3>
<ul>
<li>Prefiera el PDF original a un escaneo, y un escaneo a 300–400 ppp en escala de grises.</li>
<li>En una partitura general, compruebe los instrumentos antes de la lectura (modo 2).</li>
<li>Corrija primero los compases señalados en Errores: reúnen la mayoría de los errores de ritmo.</li>
<li>Unas pocas partituras de referencia <b>del mismo estilo</b> que las que lee valen más que muchas
partituras diferentes.</li>
</ul>
"""
