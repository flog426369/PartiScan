# PartiScan

**English** · [Français](README.fr.md)

**Optical music recognition built for full scores: read, review, correct, export to MusicXML.**

[![Download PartiScan](https://img.shields.io/github/v/release/flog426369/partiscan?label=Download&style=for-the-badge)](https://github.com/flog426369/partiscan/releases/latest)

**⬇️ [Download the latest release](https://github.com/flog426369/partiscan/releases/latest)** for Windows, macOS or Linux: free, no installation needed.

![PartiScan home screen](docs/images/accueil.png)

## Why PartiScan?

I am an arranger and conductor, and I produce a lot of scores and arrangements. For years I transcribed my full scores with PhotoScore. But it has hardly evolved, and its limits ended up slowing my work down. The other solutions on the market did not meet my needs: transcribing complete full scores and, above all, having an editor that makes reviewing and correcting easy, with the original page in front of you, as PhotoScore did.

At first I simply wanted to build an equivalent through "vibe coding", in the spirit of [ArtCraft](https://getartcraft.com/). Very quickly, I was able to add everything I had never had:

- **more musical objects recognised**: tremolos, percussion notation, grace notes, voltas, lyrics…;
- **recognition guided by musical rules**: instrument ranges, playing techniques, repeated patterns, accidentals…;
- **real handling of variable staff layouts** in symphonic full scores (hidden staves, combined players);
- **a modern music editor**, inspired by today's notation software, with **customisable keyboard shortcuts** so you can keep those of your own software;
- **automatic enhancement of poor-quality scans**, with neural-network restoration;
- **a cleaner MusicXML export**, which imports better into Dorico (often fussy with this format), MuseScore or Sibelius;
- **rebuilding a full score from the separate parts**: read on their own, the parts are assembled into the orchestral full score;
- **better full-score recognition thanks to the individual parts**: read together with the full score, they are used to check and correct its reading;
- **automatic splitting of instruments written on a single staff** (two flutes, horns 1-2…), and extraction of only what you need.

## Two recognition engines combined

The two engines do not do the same job, and that is their strength:

- **the PartiScan engine** understands the page: it finds systems and staves, reads instrument names, assigns each staff to its part (even when the engraver hides empty staves), splits measures and recognises the symbols HOMR ignores: dynamics, hairpins, articulations, slurs, tremolos, percussion, text. It was trained on scores I engraved, on public-domain scores (IMSLP) and on generated scores;
- **[HOMR](https://github.com/liebharc/homr)**, one of the best open-source engines, reads a staff like a sentence: its neural network (a "transformer") writes out the sequence of notes, durations and accidentals, taking into account what it has already read. It excels on old or damaged engravings, but HOMR is not optimised for reading orchestral full scores.

So PartiScan always keeps the structure of the full score and lets HOMR read the notes, staff by staff. The measures of both readings are matched; a line where HOMR does not find the same number of measures keeps PartiScan's reading. The dynamics, articulations and slurs read by PartiScan are kept. Finally, the musical rules (ranges, repeated patterns, accidentals, consistency between parts) are applied to the result, and measures that are still doubtful are flagged for review.

Recognition runs in **HOMR/PS** mode: HOMR reads all the notes, and PartiScan provides the structure and keeps its own reading on the lines where HOMR does not find the same number of measures.

![HOMR/PS recognition](docs/images/engines_homr_ps.png)

## In pictures

**1. Source**: page preparation (cropping, deskewing, cleaning), before / after.

![Source mode](docs/images/source.png)

**2. Recognition**: each staff read is assigned to its instrument, based on the names written on the page.

![Recognition mode, page](docs/images/reconnaissance.png)

Overview of the full score: each instrument's staves, system by system, and the anomalies to check.

![Recognition mode, overview](docs/images/vue_ensemble.png)

**3. Corrections**: the original and the recognised score side by side; doubtful measures are highlighted in red and listed with the kind of error (rhythm, accidentals…).

![Corrections mode](docs/images/corrections.png)

**4. Export**: to Dorico, MuseScore, Sibelius, as MusicXML or MIDI, as a full score or by part.

![Export mode](docs/images/export.png)

## Free and open

I first developed PartiScan for my own use. I am very happy to publish it as open source, so that others can benefit from it and help improve it. If, like me, you have dreamed of a tool that does all this, PartiScan is for you.

**Your feedback is welcome**: share your experience, ideas and problems in the project's [Discussions](https://github.com/flog426369/partiscan/discussions) and [Issues](https://github.com/flog426369/partiscan/issues).

*PartiScan was developed entirely through "vibe coding" with Claude (Anthropic).*

---

# User guide

**Full manual** (with screenshots and diagrams): in the application, **Help ▸ User manual** (also available in [English](partiscan/manual/index.en.html), French, German and Spanish in `partiscan/manual`). The summary below covers the essentials.

Optical music recognition (OMR): you open a PDF or images of sheet music, the software reads the music, you correct the errors in the editor, then export to **MusicXML** (and MIDI).

It works like PhotoScore, without handwriting recognition, in three steps: **open → read → correct**.

## Installation

**Ready-to-use version (recommended)**: download the [latest release](https://github.com/flog426369/partiscan/releases/latest).

- **Windows 10/11 (64-bit)**: unzip `PartiScan-…-portable-win64.zip` anywhere, then run `PartiScan.exe`. On first launch Windows may show "Windows protected your PC" (unknown publisher): click "More info", then "Run anyway". A Microsoft Store version is on its way.
- **macOS 12 or later**: open `PartiScan-…-macos-arm64.dmg` (Apple M1, M2, M3… chips) or `PartiScan-…-macos-intel.dmg` (Intel processors), then drag PartiScan into Applications. PartiScan is not signed by Apple, so the first launch is blocked: open System Settings > Privacy & Security and click "Open Anyway" next to "PartiScan was blocked".
- **Linux (x86_64, glibc 2.39 or later: Ubuntu 24.04+, Debian 13, Fedora 40+…)**: `tar -xzf PartiScan-…-linux-x86_64.tar.gz`, then run `PartiScan`. `installer-raccourci.sh` adds it to the applications menu.

**From the source code**: install **Python 3.10 or later** (on Windows, tick "Add Python to PATH"), then run **`lancer_partiscan.bat`** (Windows) or `./lancer_partiscan.sh` (macOS, Linux). On first launch the script creates a Python environment in the folder and installs the dependencies (PySide6, PyMuPDF, Verovio, OpenCV, NumPy, ONNX Runtime): allow a few minutes, with an Internet connection. Later launches are immediate.

## Usage

1. **File ▸ Open PDFs or images…** (Ctrl+O), or the "Open PDF/Img" button of the command bar (New, Open PDF/Img, Save, Paste screenshot, Start recognition, Undo/Redo, MusicXML, Dorico, MuseScore, Sibelius, Copy for MuseScore, Preferences). Each PDF page is rendered at 300 dpi, or more (up to 600 dpi) when the staves are small, as in a full score. Recognition then starts: for a multi-page document, PartiScan first asks **which pages** to process. Preferences ▸ General lets you turn off automatic start (Recognition ▸ Read unread pages, Ctrl+R, or the "Start recognition" button).
   - Before the first reading, PartiScan determines the **score type**:
     - **separate part**: a single instrument; multi-measure rests are recognised. You confirm the **number of staves of the instrument** per system (1 for a flute, 2 for a piano or harp): each page's staves are grouped by that number, even if a sign (repeat bracket, stem) joins two of them;
     - **full score**: a confirmation window proposes the instruments read to the left of the staves, with their name, part number and key (B♭, F, E♭…). Each staff's key signature is recomputed from these keys. Multi-measure rests are not searched for.
   - **Recognition ▸ Score type and instruments…** lets you change this choice.
   - **Separate part**: when recognition starts, PartiScan proposes the instrument (read on the page) and the **objects to recognise** for it: lyrics, tremolos, slurs, cross or diamond noteheads, glissandos (see "Objects recognised per instrument"). Tick "Don't ask again", or use Preferences ▸ Recognition.
   - The time signature of the first measure offers a **pickup** box. If it is inserted on a note of the first measure that is not the first one, the preceding notes form the pickup.
   - After recognition, if the **time signature of the first measure** was not read, PartiScan asks for it; if the first measure is incomplete, it asks whether it is a **pickup** (numbered 0). **Measures ▸ Initial time signature and pickup…** returns to this at any time.
   - **Screenshot**: press Win+Shift+S (Windows Snipping Tool), select a score or an excerpt, then in PartiScan **Edit ▸ Paste a screenshot** (Ctrl+Shift+V). The image is enlarged automatically (a screenshot at 100 % display has staves about 8 pixels high), then read as a page. You can also drag and drop PDFs, images or a project into the window.
2. The window shows:
   - on the left, the **pages** (right-click: re-read, rotate, delete);
   - at the top, **the original**, where each recognised element is framed (blue: voice 1, green: voice 2, raspberry: voice 3, orange: rests, purple: dynamics and text);
   - at the bottom, **the recognised score**, engraved by Verovio and clickable, **at the same zoom as the original** (Ctrl+wheel on the original: both views follow; View ▸ Same zoom… to separate them). **Incorrect measures** (duration not matching the time signature) are highlighted with a red background, purely visual: clicking on it selects the nearest note;
   - on the left, under the thumbnails, the **incorrect measures**: number of measures in error out of the total, one line per measure (details on hover), ‹ › buttons or F8 / Shift+F8 to move from one to the next.
3. Click a note, in the original or in the score, then correct it with the keyboard or with the toolbars of the editing area, laid out as in Dorico:
   - **on the left**, notes and rests: input mode, durations, dot, rest, tuplet, accidentals, ties, **grace notes** (slashed or appoggiaturas), **notehead shape** (cross, diamond…), **glissando**, **lyrics**, articulations (accent, marcato, staccato, staccatissimo, tenuto: just the sign on the button), **intervals** (one button with a menu: +2 to +8 above, −2 to −8 below, custom interval) and voices 1 to 4;
   - **on the right**, the other objects, each with its menu: clefs, key signatures, time signatures, tempos, dynamics and hairpins, ornaments, **tremolos**, fermata, barlines, repeats and **voltas**, text, measures;
   - **above the score**, a banner describes the selection.

   **Selection**:
   - **click**: a note or a rest. A click right next to a notehead also selects it;
   - **Ctrl+click**: add or remove an element from the selection;
   - **Shift+click** or **Shift+← →**: extend the selection in the same voice. Duration, dot, accidental, rest, articulations, tremolo, voice, dynamic and deletion then apply to all elements. As in Dorico or MuseScore, **Shift+click** on another staff, or after selecting a measure, selects the **range of measures** between the two (Shift+click in an empty part of a measure too);
   - **double-click**: the measure (a single click no longer selects it, to avoid deleting a measure by mistake). **Shift+← →** adds neighbouring measures, **Ctrl+click** other measures, even non-contiguous ones. **Delete** removes the selected measures (in all staves; Ctrl+Z to undo). Right-click: copy, paste, transpose, time signature, delete, clear (whole-measure rests), filter;
   - **copy and paste**: Ctrl+C on a selection (notes or measures), then Ctrl+V on the starting note or measure. Pasted notes replace the same duration from the chosen note; pasted measures replace the measures from the chosen one;
   - **R**: repeats the note (or chord) right after it;
   - **filter** (Edit ▸ Filter…, or right-click on a selection of notes or measures), as in Dorico: keep only the notes or the rests to change them together, or remove notes, dynamics and hairpins, text, tempos, slurs, tuplets or articulations from the selection; replace all dynamics;
   - **tuplets**: clicking the number or bracket selects the tuplet. Delete removes it; Enter or right-click changes it (triplet, duplet, quintuplet, sextuplet, other ratio). Several notes selected, then the Tuplet button: they are grouped;
   - **key signature, time signature, clef**: a click selects them; double-click or Enter to change them; Delete removes a change in the middle of the piece;
   - **text** (tempo, technique, free text, dynamic, dynamic word such as "cresc."): a click selects it, in the score or the original; double-click, right-click or Enter to change the text or dynamic. Title, subtitle and composer: double-click or right-click on them;
   - **lyrics**: clicking a syllable selects its note; double-click or right-click opens lyric entry on that syllable;
   - **slurs** and **ties**: a click selects them; Delete or right-click to remove them. A selected slur or hairpin shows two **handles** you can drag to another note; **Alt+Shift+← →** lengthens or shortens it by one note at the end (with Ctrl: at the start);
   - **instrument name** (left of the staff): a click selects it; right-click or double-click to change the name, the instrument and its transposition;
   - **right-click** on a clef, key signature or time signature: the editing window opens directly; on a multi-measure rest: the number of measures.

   **Input mode** (key **N** in the MuseScore layout, **Shift+N** in Dorico, or the pencil button), as in Dorico or Sibelius:
   - a **greyed ghost note** follows the mouse on the staff; a **click** places the note there, at the pitch shown, after the preceding note, with the input duration;
   - duration: buttons of the left toolbar or **numeric keypad** (5 = crotchet…); ".": dot;
   - **rests**: the rest button (or 0, or "," in Dorico) turns on rest input; each click on a duration then inserts a rest of that duration, and a click on the staff places a rest;
   - from the keyboard: A to G inserts the note after the orange cursor, Shift+letter adds it to the chord, ← → moves the cursor, Backspace deletes;
   - a whole-measure rest makes room for the notes entered;
   - **grace notes**, as in Dorico: **:** (**/** in Dorico; can be changed in the shortcuts) or the left-toolbar button switches to slashed grace-note input; choose the duration (numeric keypad) then the notes as usual. They are placed before the following note and do not count in the measure's duration; consecutive flagged grace notes are beamed. Pressing again returns to normal notes. The neighbouring button (or a shortcut you define) enters appoggiaturas (unslashed). Outside input mode, these keys convert the selected note;
   - Esc: exit.

   **Lyrics** (Ctrl+L, Shift+L in the Dorico layout, "la" button or Notes ▸ Lyrics…): a banner opens above the score for the selected note. Type the syllable, then **Space** to move to the next note, **-** to join to the next syllable with a hyphen, **_** for an extender line (melisma), **Backspace** in an empty field to go back to the previous note, **Enter** or **Esc** to finish. The verse (1 to 9) is chosen in the banner. Grace notes and rests are skipped. Lyrics are exported to MusicXML.

   **Slur** (S): with a single note selected, the slur goes to the next note (Alt+Shift+→ lengthens it); with several notes: from the first to the last; S on a tie turns it into a slur, S on the start of a slur removes it.

   **Notehead shape and glissando**: right-click ▸ Notehead (normal, cross, diamond, square, triangle, slash); right-click ▸ Slur ▸ Glissando (to the next note), or the buttons of the left toolbar.

   **Nothing selected?** Clicking a duration or the rest button goes straight into input mode. For the other objects (clef, key signature, time signature, dynamic, articulation, ornament, text, slur…), choose the object then click the note or measure where it goes ("copy" cursor; Esc to cancel).

   Other gestures:
   - **Right-click** on an element: editing menu (duration, accidental, articulation, slur, dynamic, hairpin, text, voice, deletion).
   - **Alt+click**: copies the selected element to the clicked position; the pitch follows the vertical position of the click, as in PhotoScore.
   - **Barlines**: clicking a barline (in the recognised score or in the original) selects it. **Delete** removes it; **Alt+click** on a note adds a barline right after that note. Right-click: barline menu. In a full score, adding and removing apply to all staves so that measures stay aligned.
4. **File ▸ Export to MusicXML…** (Ctrl+E). The file opens in Sibelius, Dorico, Finale or MuseScore.
   - **Edit ▸ Copy the score for MuseScore** (Ctrl+Shift+C): the score goes to the clipboard in MuseScore's format. In MuseScore, create a score with the same instruments, key signature and time signature, select the first measure, then Ctrl+V. Notes, rests, tuplets, slurs, articulations, trills, tremolos, dynamics and text are copied. MuseScore only accepts the format of its own version: choose it in Preferences ▸ MuseScore (4.7 by default). The clipboard also holds the score as MusicXML.
   - **Edit ▸ Export to Dorico / MuseScore / Sibelius** (Ctrl+Alt+D, Ctrl+Shift+M, Ctrl+Shift+L): the score is saved as MusicXML in Documents\PartiScan\<software> and opened directly in the software as a new score. The programs are found automatically (otherwise PartiScan asks for the .exe once; Preferences ▸ General). Dorico does not read other programs' clipboard; to bring the score into an existing Dorico project: File ▸ Import ▸ Flows…, with that same file.

### Preferences

**Edit ▸ Preferences…** (Ctrl+,):
- **Paths and apps** (first tab): MuseScore version for copying, Dorico, MuseScore and Sibelius programs, and how these exchanges work.
- **Recognition**: automatic start on opening or not, **objects to recognise** (slurs, dynamics and hairpins, text, tempos, trills, tremolos, grace notes, lyrics, cross and diamond noteheads, glissandos; all by default), confirmation of the objects at start for a separate part, and access to the **objects recognised per instrument**.
- **Keyboard shortcuts**: three layouts taken from the software, **MuseScore** (default), **Dorico** and **Sibelius**, and every shortcut can be changed. Letters A to G, the arrows and Esc stay fixed. As in Sibelius and PhotoScore, the **numeric keypad** digits set the duration and the **top-row** digits add an interval above (even on AZERTY keyboards), Shift+digit below; Ctrl+digit creates a tuplet (Ctrl+3: triplet). The **Dorico** layout follows Dorico instead: the digits (top row or keypad) set the duration (8 whole, 7 half, 6 quarter, 5 eighth, 4 sixteenth, 3 thirty-second), Alt+digit adds an interval above and Shift+Alt+digit below; = / - / 0 give sharp / flat / natural and / grace notes. **Preferences ▸ Input and shortcuts ▸ Reset to the preset's shortcuts** restores the shortcuts of the chosen layout.

  | Action | MuseScore | Dorico | Sibelius |
  |---|---|---|---|
  | Input mode | N | Shift+N | N |
  | Semibreve … demisemiquaver (numeric keypad) | 7 … 2 | 7 … 2 | 6 … 1 |
  | Interval above (second … octave) | 2 … 8 | 2 … 8 | 2 … 8 |
  | Interval below | Shift+2 … 8 | Shift+2 … 8 | Shift+2 … 8 |
  | Dot | . | . | . |
  | Rest | 0 | , | 0 |
  | Sharp / flat / natural | (toolbar) | 0 / - / = | 8 / 9 / 7 |
  | Tie | + | T | Keypad Enter |
  | Slur | S | S | S |
  | Duplet, triplet, quadruplet… | Ctrl+2, Ctrl+3, Ctrl+4… | Ctrl+2, Ctrl+3… (menu: ;) | Ctrl+2, Ctrl+3… |
  | Accent / staccato | Shift+V / Shift+S | [ / ] | / / * |
  | Tenuto / marcato | Shift+N / Shift+O | ' / — | — |
  | Voices 1 to 4 | Ctrl+Alt+1…4 | Alt+1…4 | Alt+1…4 |
- **View**: fonts of the recognised score, **Academico** for text (free font supplied with Dorico; otherwise Times New Roman) and **Bravura** for music (or Leland, Leipzig, Petaluma, Gootville); **space between two systems** and between two staves of a system (in half staff-spaces).
5. **File ▸ Save project** (Ctrl+S) creates a `.psproj` file containing the page images and the corrected score.

### Main shortcuts

| Key | Action |
|---|---|
| N (MuseScore, Sibelius) / Shift+N (Dorico) | input mode: ghost note, click to place the note |
| Ctrl+click / Shift+click / Shift+← → | multiple selection |
| Double-click | measure; text, key signature, time signature: edit |
| Enter | edit the selected text, key signature, time signature or tuplet |
| ← → | previous / next element |
| Alt+↑ ↓ | pitch ± 1 step, as in Dorico (Ctrl+Alt or Ctrl: ± 1 octave) |
| Alt+Shift+↑ ↓ | pitch ± 1 semitone (sharps going up, flats going down) |
| ↑ ↓ | next / previous note in the chord |
| Shift+↑ ↓ | staff above / below |
| 7 6 5 4 3 2 (numeric keypad) | semibreve, minim, crotchet, quaver, semiquaver, demisemiquaver (MuseScore layout; see Preferences) |
| 2 … 8 / Shift+2 … 8 (top row) | add a second … an octave above / below |
| . | augmentation dot |
| 0 | note ↔ rest |
| (depends on the layout) | sharp, flat, natural: see Preferences |
| A … G | insert a note after the selection |
| Shift+A … G | add the note to the chord |
| + (MuseScore), T (Dorico), keypad Enter (Sibelius) | tie (two identical consecutive notes) |
| < > | crescendo / diminuendo hairpin: on the selected notes, or on the first note then on the last |
| S | slur: to the next note, or from the first to the last selected note; S on a tie turns it into a slur; S on the start of a slur removes it |
| : (can be changed) | grace notes: input (input mode) or conversion of the selected note |
| Ctrl+L (Shift+L with Dorico) | lyrics |
| Ctrl+2, Ctrl+3, Ctrl+5… | duplet, triplet, quintuplet… |
| Ctrl+Alt+1…4 (MuseScore), Alt+1…4 (Dorico, Sibelius) | change voice |
| Delete | delete (a note becomes a rest; selected measures are removed) |
| Ctrl+B / Ctrl+Shift+B | add a barline after the note / remove the barline at the end of the measure (all staves) |
| Ctrl+M | multi-measure rest (1 = expand it) |
| F8 / Shift+F8 | next / previous incorrect measure |
| Space | play / stop (Windows MIDI synthesizer) |
| Ctrl+Z / Ctrl+Y | undo / redo |

The **Measures** menu (clef, key signature, time signature, repeat barlines, inserting and deleting measures, **multi-measure rest** with Ctrl+M) and **Notes ▸ Transpose** complete the keyboard.

### Crashes

If an error occurs, PartiScan writes a report in the `logs` folder (next to the `partiscan` folder): the call stack, the software versions and the last actions (clicks, keys, commands; no score content). An abrupt stop is detected and reported at the next launch. **Help ▸ Logs and crash reports…** opens the folder.

### Conversion without the interface

```
python -m partiscan score.pdf -o score.musicxml
```

## How recognition works

The engine (`partiscan/omr`) follows the classic approach of OMR software:

1. **Pre-processing** (`image.py`): PDF rendering at 300 dpi, binarisation (Otsu, or adaptive for photos), automatic deskewing.
2. **Staves** (`staves.py`): line thickness and staff spacing are measured with a histogram of vertical runs. Horizontal lines are fitted by regression, then grouped into 5-line staves and systems. The lines are then erased wherever no symbol crosses them.
3. **Symbols** (`recognize.py`), staff by staff:
   - a classifier (k nearest neighbours, `classifier.py`) recognises isolated symbols: clefs, accidentals, rests, time signatures, dots, whole notes, triplets. It is trained on the SMuFL glyphs of five fonts (Leland, Bravura, Leipzig, Gootville, Petaluma), with variations in size, thickness, rotation and noise;
   - a morphological analysis finds the rest: filled noteheads (opening with a disc), open noteheads (elliptical holes, searched on the image with lines), stems (vertical opening), beams and flags (counted at the end of the stem), barlines;
   - assembly produces chords, durations, dots, accidentals, key signature, time signature (including changes in the middle of the piece), repeat barlines and the two voices;
   - **slurs and ties** (arcs) are isolated on a thinned image (without noteheads, stems or symbols), stitched together piece by piece, then validated by a parabolic fit. An arc between two **consecutive notes of the same pitch** is a tie; any other arc is a **slur**. Arcs cut at the end of a system are joined to the next line;
   - **markings** (`expressions.py`) are recognised, **strictly limited to the terms in the dictionaries**:
     - dynamics (ppp … fff, fp, sfp, sf, sff, sffz, sfz, sz), cresc., decresc., dim.;
     - hairpins, by geometry: two lines that meet;
     - relative and gradual tempos in Italian, French, German and English;
     - playing techniques (pizz., arco, con sord., mute…);
     - free text (Solo, Tutti, a 2…);
     - fermatas.
     On a digital PDF, the text layer is used (text fonts and music fonts). On a scan, dynamics and fermatas are read by a dedicated classifier and hairpins by geometry. Words (tempos, techniques, text) are only read in digital PDFs, for lack of OCR;
   - **multi-measure rests** are recognised: "H" bar or traditional signs (breve rest, long rest), with the number of measures written above. They are expanded into as many measures, to keep the numbering, and exported to MusicXML (`<multiple-rest>`).
4. **Score** (`engine.py`, `layout.py`): splitting into measures, assigning staves to parts, simple rhythm correction, stabilising the key signature.
   - In a full score, staves are assigned to parts **based on their names**. This is what makes it possible to follow an engraver who hides empty staves, or who splits and then combines players ("Bsn. 1" and "Bsn. 2" merged as voices 1 and 2 of "Bassoon 1.2").
   - Barlines are shared by the whole system: a barline missed on one staff is restored from the others.
   - Giant time signatures written across several staves are recognised. One-line percussion staves are read.
   - The concert key signature is voted by all staves, then rewritten for each transposing instrument.
5. **Text of digital PDFs** (`text.py`): title, composer and instrument names are read from the text layer. The text is masked before music recognition.

The internal model (`model.py`) keeps the position on the page of every element, hence the link between the original and the result in the editor. The rhythm check (`timing.py`) feeds the incorrect-measure navigator.

### Measured quality

Measurements made with `tools/evaluate.py` on randomly generated scores: 1 to 3 staves, treble, bass and C clefs, key signatures up to 4 accidentals, chords, dotted rhythms, rests, five fonts.

| Test set | Barlines | Exact events (pitch + duration) |
|---|---|---|
| Engraved PDFs (15 scores never seen during development) | 100 % | 99.2 % |
| Same set degraded like a scan (rotation, blur, noise, JPEG) | 100 % | 98.5 % |
| Real part exported from Dorico (Castillane, clarinet 1, 116 measures), compared with its MusicXML export | 100 % | 100 % |
| Same clarinet, extracted from the full score (27 staves, 116 measures) | 100 % | 100 % |
| Finale full score "harmonie G" (37 pages, 24 parts, GCRevere font; percussion excluded), compared with an approximate MusicXML transcription | 213 / 213 measures | 93.6 % (pages 1-6: 65 % before this version, 91.5 % after) |

On the clarinet part:
- dynamics: 22 out of 22;
- fermatas: 4 out of 4;
- hairpins: 24 out of 28;
- slurs: 86 starts out of 94 and 87 ends out of 94 found; ties: 12 out of 16, with no false detection.

On real scans (Audiveris samples), the structure (staves, measures, key signature, time signature) and the vast majority of notes are correct. The remaining errors mostly concern ornament notes, some dotted rhythms and fingerings. The incorrect-measure navigator makes them quick to find.

### Rhythm solver (full scores)

After the simple corrections, a voice that is still wrong is checked against the **rhythmic grid of the system**: in a full score, the attacks of the staves in the same column of measures are vertically aligned, and the correct measures of at least two other staves give the "x position → time" mapping. The solver tries nearby readings of doubtful signs (rest removed or of another value, dot added or removed, one flag more or less; at most three changes) and keeps the combination that fills the measure **and** whose attacks fall on the grid. Without a reliable grid (separate part), it does not step in: there, the attempts produced more wrong corrections than good ones. On "harmonie G", pages 1 to 6: 53 → 41 incorrect measures, with no loss of accuracy elsewhere. `PS_NOSOLVER=1` turns it off (for comparisons).

### Measure repeats and subito dynamics

- **Measure repeats (⁒)**: the sign (slash between two dots) is recognised, including at the start of a staff and with the counter above ("2", "3", "(4)"), which is no longer taken for a multi-measure rest. The measure keeps the sign and receives a copy of the notes of the repeated measure (correct duration, playback, export). The two-measure sign (two slashes, straddling the barline) repeats the two previous measures. Editing: right-click on measures ▸ **Measure repeat (⁒)** (repeats the previous measure, the two previous ones, or removes the sign while keeping the notes). MusicXML export: `<measure-repeat>` plus the notes. On the test scores: 25 signs found out of 25, 1 too many.
- **Subito**: "p sub.", "sub. p", "sP" (subito piano, distinct from sfp) are recognised as a single dynamic; on export, the dynamic and "sub." are written separately (readable by all software).

### Automatic calibration (experimental, off by default)

Recognition ▸ **Automatic calibration**: after reading, each page is analysed (staff spacing, line thickness, gap between staves, density) and its rhythmic consistency is measured without relying on the time signature (within a system, a measure must last the same in every part). Above 15 % of inconsistent measures, the page is re-read with other settings (PDF rendered more or less finely, thresholds for very thin lines) and the most consistent reading is kept; the reading report says so.

Measured on the "harmonie G" full score (37 pages, 24 parts): 7 pages re-read, 3 improved according to the consistency criterion, but overall accuracy 93.6 % versus 93.5 % without calibration, for 40 % more time. Since the thresholds are expressed in staff spaces, they already adapt to tight or loose engravings; the remaining errors come from badly recognised shapes (accidentals, rests, shared staves), not from settings. Hence the option being off by default.

**Help ▸ How recognition and learning work…** explains all this in the application.

### Objects recognised per instrument

Some objects only make sense for some instruments; recognising them elsewhere only produces errors. **Recognition ▸ Objects recognised per instrument…** opens a table (one row per instrument, grouped by family; ticking a family ticks all its instruments). By default:
- **lyrics**: voice and choir only (Soprano, Mezzo-soprano, Alto, Tenor, Baritone, Bass, Voice and Choir instruments added to the dictionary);
- **tremolos**: strings and percussion only;
- **slurs**: all except percussion;
- **cross, diamond, square noteheads**: percussion only;
- **glissandos**: harp and percussion only;
- unidentified instrument: everything is recognised.

A part's instrument is the one chosen in "Score type and instruments", otherwise the one recognised from its name. For a separate part, the confirmation window at start lets you change the instrument and the objects for that reading ("Remember this choice for this instrument" box).

### Dictionaries

**Recognition ▸ Recognition dictionaries…** opens the lists, all editable:
- dynamics (signs and words);
- tempos, with their language, type and an indicative tempo;
- playing techniques;
- free text;
- instruments: names, abbreviations, key, octave and clef, for symphony orchestra and wind band.

The lists come pre-filled. Your changes are saved in `%APPDATA%\PartiScan\dictionnaires.json`.

### Restoring low-quality scans

A small neural network (U-Net, 227,000 parameters, 0.9 MB, file `partiscan/omr/restore_model.onnx`) repairs the image of poor scans before reading. It runs on the processor through ONNX Runtime, in 5 to 10 seconds per page.

It was trained on 22,000 pairs of excerpts:
- the clean excerpt, taken from an engraved score, is the image to recover;
- the same excerpt is degraded like a bad scan: low resolution, JPEG, bitonal scan, faint or broken lines, wavy lines, stains.

The network is used in two ways:
- **guided repair** (general case): it only fills the gaps between two pieces of ink (faint stem, broken barline or staff line) and removes stains. It adds nothing in empty areas, and lines are only extended along staff lines;
- **full image**: when no staff is found on a scan (lines too faint), the restored image is used as the base.

**Recognition ▸ Neural scan restoration**: "poor" quality scans only (default), all scans, or never. The page message says when the image was restored.

| Document (exact MusicXML reference) | Without network | With network |
|---|---|---|
| Clarinet, degraded scan at 300 dpi (noise, blur) | 95.4 % | 98.1 % |
| Clarinet, simulated bitonal scan at ~100 dpi | 41.1 % | 63.1 % |
| Clarinet, simulated greyscale scan at ~105 dpi (very faint lines) | 0 % (no staff found) | 79.6 % |

Retraining:

```
python tools/synth.py folder 160 77                     # clean scores
python tools/restore_data.py pairs.npz 12000 folder/*.pdf   # clean / degraded pairs
python tools/train_restore.py pairs.npz --minutes 100   # training (PyTorch) and ONNX export
python tools/restore_data.py --pdf clean.pdf scan.pdf 7 1 1  # simulated scan for measuring
```

### Large scores

For a full score, the editor only engraves the measures of the page shown in the original, to stay fast. Systems are recomputed to the width of the screen.

## Learning

PartiScan improves with use. What it learns is stored by **profile**, which combines three criteria:

- **score type**: separate part or full score;
- **engraving style**: modern or old;
- **quality**: digital PDF, or good, average or poor scan.

Quality is measured automatically on the pages (noise, regularity of lines, contrast, resolution). The style is suggested ("modern" by default) and is confirmed in **Learning ▸ Score profile…**.

Two sources of learning:

1. **Corrections made in the editor.** Only safe replacements are remembered:
   - accidental replaced;
   - rest duration corrected;
   - dynamic replaced or removed.

   **Learning ▸ Learn from the corrections of this score** adds them to the profile as examples, from the original image. An undone correction is not learned.
2. **Reference scores**: a PDF together with its exact MusicXML (**Learning ▸ Learn from a reference score**). PartiScan reads the PDF, aligns it with the MusicXML, learns the symbols and dynamics, then tunes the thresholds of the structure rules for this profile:
   - binarisation, stains;
   - noteheads, stems;
   - barlines;
   - symbol acceptance.

   A setting is only adopted if it improves the average accuracy over all the profile's reference scores, without making any of them worse.

The base model is never changed: learning is added on top.

**Files.** Each profile is a `.psprofil` file in the `%APPDATA%\PartiScan\apprentissage` folder. **Learning ▸ Manage, export, import learning…** lets you:
- export all or part of the learning to a `.pslearn` file;
- import it again on another computer (examples are added without duplicates);
- reset or delete a profile.

Example measured on a degraded scan of the clarinet part (profile "Part — modern engraving — poor"): accuracy rises from **93.5 %** to **99.2 %** after learning from its reference. The same result is found after exporting and importing the `.pslearn` file.

A setting learned from a single score may not generalise. Several references per profile give a safer setting.

From the command line (batch processing):

```
python tools/learn.py reference score.pdf score.musicxml [--style ancienne] [--tune 15]
python tools/learn.py list | export f.pslearn | import f.pslearn
```

## Current limitations

- No handwriting recognition.
- On a scan, lyrics are read by OCR (0.51.27) but still need reviewing (confused letters, missed syllables).
- Grace notes: about three in ten are not found (often a grace note touching a ledger line); cue notes (small notes without a normal note right after) remain ordinary notes.
- Full score: two players written on the same staff with different rhythms (opposite stems) are sometimes badly split into two voices.
- At most two voices per staff are detected automatically (opposite stems). The third and fourth are set by hand.
- One staff = one instrument: a piano (two staves joined by a brace) appears as two parts.
- For scans, 300 dpi in black and white or greyscale gives the best results. PDFs scanned at low resolution give poor results, even after learning: the image is enlarged automatically, but thin lines lost in scanning (stems, faint barlines) are only partly recovered. The restoration network helps mainly when lines are faint or broken; it does not recreate details too small for the resolution.

## Development

Technical documentation: [combining the PartiScan and HOMR engines](docs/ENGINES.md).

```
pip install -r requirements-dev.txt
python -m pytest tests                        # tests
python tools/synth.py folder 10 1 [--ornements]   # generates 10 test scores (PDF + ground truth)
python tools/evaluate.py folder [--scan] -v   # measures recognition quality
python tools/debug_page.py f.pdf 0 out.png    # annotated image of what the engine sees
python tools/compare.py scan.png out.png      # original | result side by side
python tools/compare_xml.py part.pdf export.musicxml [--images folder]
                                              # measure-by-measure differences + slur summary
python tools/debug_curves.py f.pdf page staff_y out.png  # arcs detected on a staff
python tools/train_classifier.py 60           # retrains the symbol classifier
python tools/train_expressions.py 50          # retrains the dynamics and fermata classifier
python tools/compare_score.py score.pdf ref.musicxml [--pages 1-6] [--sans-perc] [--fusion] [-v]
                                              # full score: differences per part (matched by name)
python tools/render_score.py f.pdf out [--pages 2-4] [--score]   # Verovio engraving of the result as PNG
python tools/train_restore.py pairs.npz --minutes 100  # scan restoration network (see above)
```

## Licence

PartiScan © 2026 Flog426369. Free software distributed under the **GNU Affero General Public License v3.0 or later** (AGPL-3.0-or-later): see [LICENSE](LICENSE). You may use, modify and redistribute it; any modified version you distribute (including as an online service) must stay under the same licence, with its source code.

Source code: https://github.com/flog426369/partiscan

### Third-party components

- **HOMR** (https://github.com/liebharc/homr), AGPL-3.0: staff reader (transformer network) and MusicXML generator, included in `partiscan/omr/homr`, with its ONNX models. See `partiscan/omr/homr/LICENSE_FAQ.md` for the origin of these models' training data.
- **PyMuPDF / MuPDF** (AGPL-3.0), **PySide6 / Qt 6** (LGPL-3.0), **Verovio** (LGPL-3.0), **OpenCV** (Apache-2.0), **ONNX Runtime** (MIT), **RapidOCR** (Apache-2.0), **NumPy** (BSD-3-Clause), SMuFL fonts (SIL OFL 1.1).
- The full list, with versions and licences, is shown in **Help ▸ About PartiScan ▸ Components** (`partiscan/third_party.py`), and the licence texts are included in the package.

### PartiScan models

PartiScan's own networks (`partiscan/omr/symbols_net.onnx`, `partiscan/omr/restore_model.onnx`) are distributed under the same licence as the code. They were trained on public-domain scores (IMSLP) and scores engraved by the author.

## Privacy

PartiScan runs entirely locally and sends no data: see [PRIVACY.md](PRIVACY.md).

## Changelog

See [CHANGELOG.md](CHANGELOG.md).
