# PartiScan changelog

Changes are listed from the most recent version. Overview and user guide: [README.md](README.md).

## 0.51.100 — 10 December 2026

- **Interface language**: on macOS the system language is now taken from the user's preferred interface languages (it used to follow the region setting). English remains the default for any language other than French, German or Spanish. The theme and the language are applied independently at start-up, so a theme problem can no longer leave the interface in French. The `PS_LANG` environment variable (`en`, `en_GB`, `fr`, `de`, `es`) forces a language. The language chosen at start-up and any error are written to `logs/demarrage.txt`.

## 0.51.99 — 8 December 2026 — first public release

First release published on GitHub, with ready-to-use downloads for **Windows** (portable .zip) and **Linux** (.tar.gz). A Microsoft Store version is in certification.

What this version offers:

- **Recognition in HOMR/PS mode**: PartiScan reads the page structure (systems, staves, instruments, measures) and the non-note symbols (dynamics, articulations, slurs, tremolos, percussion, text); [HOMR](https://github.com/liebharc/homr) reads the notes, staff by staff; musical rules (ranges, repeated patterns, accidentals, consistency between parts) check the result and flag doubtful measures.
- **Orchestral full scores**: hidden staves, combined players, instrument names and transpositions; separate parts can be used to correct a full score or to build one.
- **Source preparation**: cropping, deskewing, cleaning, neural-network restoration of poor scans.
- **Editor**: original page and recognised score side by side, incorrect-measure navigator, MuseScore, Dorico or Sibelius keyboard shortcuts.
- **Export**: clean MusicXML, MIDI, direct sending to Dorico, MuseScore or Sibelius, full score or by part.
- **Interface and manual** in English, French, German and Spanish.
- **Privacy**: everything runs locally, no data is sent.
