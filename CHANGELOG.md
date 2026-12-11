# PartiScan changelog

Changes are listed from the most recent version. Overview and user guide: [README.md](README.md).

## 0.51.101 — 11 December 2026

- **Interface language in the downloaded applications (macOS, Windows, Linux, Microsoft Store)**: most of the translations were missing from the built applications, which therefore stayed largely in French when set to English, German or Spanish (only the program run from the source code was fully translated). All the translation tables are now included.
- **Parts can no longer drift against each other in a full score**: when the check of a line (HOMR) changed the number of measures of a system, the parts with no staff in that system (hidden staves: choir on fewer staves, organ alone) kept the old count and everything after was shifted by one or more measures. After every reading the parts are now realigned system by system (the measures of a column always come from the same system), the error list reports any column that mixes systems, and **Edit ▸ Realign the parts on the systems** puts an existing project back in place.
- **Systems set by hand**: **Recognition ▸ Systems of the page…** (also on the right-click of a thumbnail in Recognition mode) shows the systems of the page as coloured bands. Drag the edge of a band to resize it (the boundary shared with the next system moves with it, so a staff passes from one system to the other), add a system by drawing its band, delete a system (its staves are no longer read) or go back to the automatic detection. The systems are applied at the next reading of the page.
- **System detection**: a system line standing to the right of where the staves seem to start (staff lines extended into the margin by a brace) now joins the staves; a choir + organ system with lyrics between the voices and the organ was cut in two.
- **Choir and organ**: two or three staves joined by a brace in a system that hides other instruments go to the keyboard instrument (organ, piano), no longer to the alto and bass voices by clef.
- Voices: a beam read as two-note tremolos (impossible for a singer) is now removed with the values repaired; the objects recognised per instrument are applied again after the HOMR check and the rules.
- Keyboards: the lower staff (left hand) defaults to the bass clef; a treble clef carried over from the previous page no longer outvotes the bass clef read at the start of the line (organ left hand an octave too high).
- **Time signature changed in Edit mode**: PartiScan now asks before running the HOMR check of the measures that no longer match the new time signature (**Check the measures** or **Not now**), instead of starting it on its own.
- **Advanced settings in Source mode**: on pages already read, the settings of the panel (resolution, straightening, colours and contrast, cleaning, restoration) are no longer applied one by one with a question each time. They are held, then applied together with the **Apply** button (**Cancel** goes back to the settings of the page). Pages not read yet still show each setting right away.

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
