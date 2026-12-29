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
- **help with identifying the instruments**: in symphonic and opera full scores, knowing whose staff is whose is complex (instruments that appear only on some pages, divisi, staves shared by several instruments, opera characters…). PartiScan suggests an instrument for each staff, flags the doubtful cases and makes them easy to correct;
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

So PartiScan always keeps the structure of the full score and lets HOMR read the notes, staff by staff; the two staves of a piano, a harp or an organ are also read together. The measures of both readings are matched; a line where HOMR does not find the same number of measures keeps PartiScan's reading. The dynamics, articulations and slurs read by PartiScan are kept. Finally, the musical rules (ranges, repeated patterns, accidentals, consistency between parts) are applied to the result, and measures that are still doubtful are flagged for review.

Recognition runs in **HOMR/PS** mode: HOMR reads all the notes, and PartiScan provides the structure and keeps its own reading on the lines where HOMR does not find the same number of measures.

![HOMR/PS recognition](docs/images/engines_homr_ps.png)

## In pictures

**1. Source**: page preparation (cropping, deskewing, cleaning), before / after.

![Source mode](docs/images/source.png)

**2. Recognition**: each staff read is assigned to its instrument, based on the names written on the page.

![Recognition mode, page](docs/images/reconnaissance.png)

Overview of the full score: each instrument's staves, system by system, and the anomalies to check.

![Recognition mode, overview](docs/images/vue_ensemble.png)

**3. Corrections**: the original and the recognised score together; doubtful measures are highlighted in red and listed with the kind of error (rhythm, accidentals…).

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

The work follows four modes, shown as tabs at the top of the window: **1. Source → 2. Recognition → 3. Corrections → 4. Export**.

## Installation

**Ready-to-use version (recommended)**: download the [latest release](https://github.com/flog426369/partiscan/releases/latest).

- **Windows 10/11 (64-bit)**: unzip `PartiScan-…-portable-win64.zip` anywhere, then run `PartiScan.exe`. On first launch Windows may show "Windows protected your PC" (unknown publisher): click "More info", then "Run anyway". PartiScan is also in the [Microsoft Store](https://apps.microsoft.com/detail/9nnv2np7919t), which updates it automatically and shows no warning.
- **macOS 13.4 or later**: open `PartiScan-…-macos-arm64.dmg` (Apple M1, M2, M3… chips) or `PartiScan-…-macos-intel.dmg` (Intel processors), then drag PartiScan into Applications. PartiScan is not signed by Apple, so the first launch is blocked: open System Settings > Privacy & Security and click "Open Anyway" next to "PartiScan was blocked".
- **Linux (x86_64, glibc 2.39 or later: Ubuntu 24.04+, Debian 13, Fedora 40+…)**: `tar -xzf PartiScan-…-linux-x86_64.tar.gz`, then run `PartiScan`. `installer-raccourci.sh` adds it to the applications menu.

**From the source code**: install **Python 3.10 or later** (on Windows, tick "Add Python to PATH"), then run **`lancer_partiscan.bat`** (Windows) or `./lancer_partiscan.sh` (macOS, Linux). On first launch the script creates a Python environment in the folder and installs the dependencies (PySide6, PyMuPDF, Verovio, OpenCV, NumPy, ONNX Runtime): allow a few minutes, with an Internet connection. Later launches are immediate.

## Usage

**The blue button**, at the top, always gives the next thing to do on the page: confirm, read, go to the next error… **F1** opens the full manual and **Ctrl+F1** lists the shortcuts.

### Home

One button per type of project: a part; a full score or multi-instrument score; a score from a screenshot; a full score rebuilt from parts (beta); a full score improved with parts (beta). You can also drop PDFs, images or a project on the window. Recent projects reopen where you left them.

- **A part** or **a screenshot** is read at once and opens in Corrections.
- **A full score** stops in Recognition on the first page to check; if nothing is doubtful, it is read straight away.

**File ▸ Save project** (Ctrl+S) keeps the page images and the corrected score in a `.psproj` file. **File ▸ Open a MusicXML file…** opens an existing score, without an original page.

### 1. Source

Add, rotate, reorder or split the pages. Each scan is optimised automatically (resolution, straightening, cropping, contrast, cleaning, restoration); every setting can be changed by hand, for the page, the selection or all pages. **Before / After** compares with the original image, which is always kept.

### 2. Recognition

For a full score, check here that each staff is linked to the right instrument **before** reading: this is the main source of errors.

- **Page** tab: the staves and systems found on the page, and on the right the instruments of the system. Tick the instruments present, drag them to move them, or right-click ▸ **Replace with a missing instrument**. **Confirm and next** goes to the next system to check.
- **Undetected instruments** tab: the printed names PartiScan is not sure of, each asked only once.
- **Overview** tab: all the instruments, system by system, to rename, reorder, merge or group on a single staff.

**Read N pages** (Ctrl+R) reads in the background: you can already correct the pages that are done. Next to the page number, **Re-read page 3 ▾** gives the other reading and checking commands, including **Re-read the whole score…**.

**With separate parts**: read alone, they are gathered measure by measure into a full score; read with the full score, they are used to correct its measures, accidentals and notes.

### 3. Corrections

The original and the recognised score are shown together: a click on a note selects it in both.

- **Measures to correct**: F8 and Shift+F8 go from one error to the next. The **Errors** tab of the Score panel lists them all, with a filter by type. On the score, a wrong measure is red, with the missing or excess value above it.
- **Reported by mistake?** The **✓** button, which appears under the measure when the mouse is over it, declares it correct.
- **Editing**: note tools on the left, palettes of the other objects on the right (clefs, key and time signatures, dynamics, text, repeats…), and all the commands of an element by right-clicking. **N** turns on insert mode: a ghost note follows the mouse, a click places it.
- **Parts out of step**: **Edit ▸ Staves** realigns the parts on the systems, on chosen notes or on the rehearsal marks, shifts measures, or splits two instruments written on one staff.
- **Playback**: Space, with a speed or fixed-tempo setting and a mixer.

### 4. Export

To **Dorico**, **MuseScore** or **Sibelius** (the program opens with the score), as **MusicXML** (`.musicxml` or `.mxl`) or **MIDI**, or to the clipboard for MuseScore. You choose the parts, the movements, and options such as splitting “Hn 1.2” into two staves or the language of the instrument names.

### Preferences

**File ▸ Preferences…** (Ctrl+,): **General** (language, opening of PDFs, performance, guided tours), **Appearance**, **Input and shortcuts**, **Score reading** (objects to recognise, automatic corrections, dictionaries, restoration of scans) and **Applications**.

### Main shortcuts

Three presets: MuseScore (default), Dorico and Sibelius. Every shortcut can be changed.

| Action | MuseScore | Dorico | Sibelius |
|---|---|---|---|
| Insert mode | N | Shift+N | N |
| Whole note … 32nd note | keypad 7 … 2 | 8 … 3 | keypad 6 … 1 |
| Dot | . | . | . |
| Rest | 0 | , | 0 |
| Sharp / flat / natural | = / - / Ctrl+Alt+N | = / - / 0 | keypad 8 / 9 / 7 |
| Tie | + | T | keypad Enter |
| Slur | S | S | S |
| Tuplets | Ctrl+2, Ctrl+3… | Ctrl+2, Ctrl+3… | Ctrl+2, Ctrl+3… |
| Accent / staccato | Shift+V / Shift+S | [ / ] | keypad / and \* |
| Up / down an octave | Ctrl+↑ ↓ | Ctrl+Alt+↑ ↓ | Ctrl+↑ ↓ |
| Voices 1 to 4 | Ctrl+Alt+1…4 | Ctrl+Alt+1…4 | Alt+1…4 |
| Lyrics | Ctrl+L | Shift+L | Ctrl+L |

| All presets | Action |
|---|---|
| ← → | previous / next element |
| Alt+↑ ↓ | up / down a step (with Shift: a semitone) |
| Alt+← → | move the whole selection back / forward |
| A … G / Shift+A … G | insert a note / add it to the chord |
| Ctrl+click, Shift+click | add to the selection / extend it |
| Double-click beside the notes | select the measure |
| Double-click or Enter on a note | insert mode from this note |
| F8 / Shift+F8 | next / previous error |
| Space / Shift+Space | play or stop / play from the start |
| Ctrl+B / Ctrl+Shift+B | add / remove a barline |
| Ctrl+M | multi-measure rest |
| Ctrl+Shift+1 … 4 | change mode |
| Ctrl+Z / Ctrl+Y | undo / redo |

### Crashes

If an error occurs, PartiScan writes a report in the `logs` folder (next to the `partiscan` folder): the call stack, the software versions and the last actions (clicks, keys, commands; no score content). An abrupt stop is detected and reported at the next launch. **Help ▸ Logs and crash reports…** opens the folder, and **Help ▸ Project page on GitHub** opens this page, where you can report the problem.

### Conversion without the interface

```
python -m partiscan score.pdf -o score.musicxml
```

## How recognition works

The engine (`partiscan/omr`) follows the classic approach of OMR software:

1. **Pre-processing** (`image.py`): PDF rendering at 300 dpi, binarisation (Otsu, or adaptive for photos), automatic deskewing.
2. **Staves** (`staves.py`): line thickness and staff spacing are measured with a histogram of vertical runs. Horizontal lines are fitted by regression, then grouped into 5-line staves and systems. The lines are then erased wherever no symbol crosses them.
3. **Symbols** (`recognize.py`), staff by staff:
   - a classifier (k nearest neighbours, `classifier.py`) recognises isolated symbols: clefs, accidentals, rests, time signatures, dots, whole notes, triplets. It is trained on the SMuFL glyphs of five fonts (Leland, Bravura, Leipzig, Gootville, Petaluma), with variations in size, thickness, rotation and noise. A symbol network (`symbol_net.py`) completes it;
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
     On a digital PDF, the text layer is used (text fonts and music fonts). On a scan, dynamics and fermatas are read by a dedicated classifier and hairpins by geometry. Words (tempos, techniques, text, instrument names, lyrics) are read by character recognition (RapidOCR);
   - **multi-measure rests** are recognised: "H" bar or traditional signs (breve rest, long rest), with the number of measures written above. They are expanded into as many measures, to keep the numbering, and exported to MusicXML (`<multiple-rest>`).
4. **Score** (`engine.py`, `layout.py`): splitting into measures, assigning staves to parts, simple rhythm correction, stabilising the key signature.
   - In a full score, staves are assigned to parts **based on their names**. This is what makes it possible to follow an engraver who hides empty staves, or who splits and then combines players ("Bsn. 1" and "Bsn. 2" merged as voices 1 and 2 of "Bassoon 1.2").
   - Barlines are shared by the whole system: a barline missed on one staff is restored from the others.
   - Giant time signatures written across several staves are recognised. One-line percussion staves are read.
   - The concert key signature is voted by all staves, then rewritten for each transposing instrument.
5. **Text of digital PDFs** (`text.py`): title, composer and instrument names are read from the text layer. The text is masked before music recognition.

The internal model (`model.py`) keeps the position on the page of every element, hence the link between the original and the result in the editor. The rhythm check (`timing.py`) feeds the error list.

### Measured quality

Measurements made with `tools/evaluate.py` on randomly generated scores: 1 to 3 staves, treble, bass and C clefs, key signatures up to 4 accidentals, chords, dotted rhythms, rests, five fonts.

| Test set | Barlines | Exact events (pitch + duration) |
|---|---|---|
| Engraved PDFs (15 scores never seen during development) | 100 % | 99.2 % |
| Same set degraded like a scan (rotation, blur, noise, JPEG) | 100 % | 98.5 % |
| Real part exported from Dorico (clarinet 1, 116 measures), compared with its MusicXML export | 100 % | 100 % |
| Same clarinet, extracted from the full score (27 staves, 116 measures) | 100 % | 100 % |
| Wind-band full score engraved with Finale (37 pages, 24 parts; percussion excluded), compared with an approximate MusicXML transcription | 213 / 213 measures | 93.6 % |

On the clarinet part:
- dynamics: 22 out of 22;
- fermatas: 4 out of 4;
- hairpins: 24 out of 28;
- slurs: 86 starts out of 94 and 87 ends out of 94 found; ties: 12 out of 16, with no false detection.

On real scans (Audiveris samples), the structure (staves, measures, key signature, time signature) and the vast majority of notes are correct. The remaining errors mostly concern ornament notes, some dotted rhythms and fingerings. The error list makes them quick to find.

### Rhythm solver (full scores)

After the simple corrections, a voice that is still wrong is checked against the **rhythmic grid of the system**: in a full score, the attacks of the staves in the same column of measures are vertically aligned, and the correct measures of at least two other staves give the "x position → time" mapping. The solver tries nearby readings of doubtful signs (rest removed or of another value, dot added or removed, one flag more or less; at most three changes) and keeps the combination that fills the measure **and** whose attacks fall on the grid. Without a reliable grid (separate part), it does not step in: there, the attempts produced more wrong corrections than good ones. On the first six pages of the wind-band full score above: 53 → 41 incorrect measures, with no loss of accuracy elsewhere.

### Measure repeats and subito dynamics

- **Measure repeats (⁒)**: the sign (slash between two dots) is recognised, including at the start of a staff and with the counter above ("2", "3", "(4)"), which is no longer taken for a multi-measure rest. The measure keeps the sign and receives a copy of the notes of the repeated measure (correct duration, playback, export). The two-measure sign (two slashes, straddling the barline) repeats the two previous measures. Editing: right-click on measures ▸ **Measure repeat (⁒)** (repeats the previous measure, the two previous ones, or removes the sign while keeping the notes). MusicXML export: `<measure-repeat>` plus the notes. On the test scores: 25 signs found out of 25, 1 too many.
- **Subito**: "p sub.", "sub. p", "sP" (subito piano, distinct from sfp) are recognised as a single dynamic; on export, the dynamic and "sub." are written separately (readable by all software).

### Objects recognised per instrument

Some objects only make sense for some instruments; recognising them elsewhere only produces errors. **Preferences ▸ Score reading ▸ Objects recognised per instrument…** opens a table (one row per instrument, grouped by family; ticking a family ticks all its instruments). By default:
- **lyrics**: voice and choir only (Soprano, Mezzo-soprano, Alto, Tenor, Baritone, Bass, Voice and Choir instruments added to the dictionary);
- **tremolos**: strings and percussion only;
- **slurs**: all except percussion;
- **cross, diamond, square noteheads**: percussion only;
- **glissandos**: harp and percussion only;
- unidentified instrument: everything is recognised.

A part's instrument is the one chosen in Recognition mode, otherwise the one recognised from its name.

### Dictionaries

**Preferences ▸ Score reading ▸ Recognition dictionaries…** opens the lists, all editable:
- dynamics (signs and words);
- tempos, with their language, type and an indicative tempo;
- playing techniques;
- free text;
- instruments: names, abbreviations, key, octave and clef, for symphony orchestra and wind band.

The lists come pre-filled. Your changes are saved in `%APPDATA%\PartiScan\dictionaries.json`.

### Restoring low-quality scans

A small neural network (U-Net, 227,000 parameters, 0.9 MB, file `partiscan/omr/restore_model.onnx`) repairs the image of poor scans before reading. It runs on the processor through ONNX Runtime, in 5 to 10 seconds per page.

It was trained on 22,000 pairs of excerpts:
- the clean excerpt, taken from an engraved score, is the image to recover;
- the same excerpt is degraded like a bad scan: low resolution, JPEG, bitonal scan, faint or broken lines, wavy lines, stains.

The network is used in two ways:
- **guided repair** (general case): it only fills the gaps between two pieces of ink (faint stem, broken barline or staff line) and removes stains. It adds nothing in empty areas, and lines are only extended along staff lines;
- **full image**: when no staff is found on a scan (lines too faint), the restored image is used as the base.

**Preferences ▸ Score reading ▸ Restoration of scans**: "poor" quality scans only (default), all scans, or never. The page message says when the image was restored.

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

**Files.** Each profile is a `.psprofile` file in the `%APPDATA%\PartiScan\learning` folder. **Learning ▸ Manage, export, import learning…** lets you:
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
- On a scan, lyrics are read by OCR but still need reviewing (confused letters, missed syllables).
- Grace notes: about three in ten are not found (often a grace note touching a ledger line); cue notes (small notes without a normal note right after) remain ordinary notes.
- Full score: two players written on the same staff with different rhythms (opposite stems) are sometimes badly split into two voices.
- At most two voices per staff are detected automatically (opposite stems). The third and fourth are set by hand.
- One staff = one instrument: a piano (two staves joined by a brace) appears as two parts in the editor; the export can join them into a single instrument.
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

- **HOMR** (https://github.com/liebharc/homr), AGPL-3.0: staff reader (transformer network) and MusicXML generator, included in `partiscan/omr/homr`, with its ONNX models (version 1.0.0, licensed under CC BY-SA 4.0, see `partiscan/omr/homr/LICENSE_WEIGHTS.md`). See `partiscan/omr/homr/LICENSE_FAQ.md` for the origin of these models' training data.
- **PyMuPDF / MuPDF** (AGPL-3.0), **PySide6 / Qt 6** (LGPL-3.0), **Verovio** (LGPL-3.0), **OpenCV** (Apache-2.0), **ONNX Runtime** (MIT), **RapidOCR** (Apache-2.0), **NumPy** (BSD-3-Clause), SMuFL fonts (SIL OFL 1.1).
- The full list, with versions and licences, is shown in **Help ▸ About PartiScan ▸ Components** (`partiscan/third_party.py`), and the licence texts are included in the package.

### PartiScan models

PartiScan's own networks (`partiscan/omr/symbols_net.onnx`, `partiscan/omr/restore_model.onnx`) are distributed under the same licence as the code. They were trained on public-domain scores (IMSLP) and scores engraved by the author.

## Privacy

PartiScan runs entirely locally and sends no data: see [PRIVACY.md](PRIVACY.md).

## Changelog

See [CHANGELOG.md](CHANGELOG.md).
