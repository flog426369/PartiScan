# Recognition engines: how PartiScan and HOMR are combined

PartiScan uses two optical music recognition engines that do different jobs:

- **PartiScan engine** (`partiscan/omr/`): understands the page. It finds systems and staves, reads instrument names, assigns each staff to its part (also when the engraver hides empty staves), cuts measures, and recognizes everything HOMR does not: dynamics, hairpins, articulations, slurs, tremolos, percussion, text.
- **[HOMR](https://github.com/liebharc/homr)** 1.0.0 (`partiscan/omr/homr/`, AGPL-3.0, ONNX models in `partiscan/omr/homr/transformer/`): reads one staff like a sentence. Its transformer network writes the sequence of notes (pitch, duration, accidental), taking into account what it has already written. It is very good at reading a single staff, including old or damaged engravings, but HOMR is not optimized for reading orchestral full scores.

PartiScan therefore always keeps its own structure (systems, parts, measures) and uses HOMR as a staff reader. The glue code is `partiscan/omr/homr_reader.py`.

## The three engine settings

PartiScan always reads with HOMR/PS. The two other settings are for tests: they are offered in debug mode only (hold Ctrl while PartiScan starts, or set `PS_DEBUG=1`), on the Home screen and in the *Recognition* menu (`ENGINE_CHOICES` in `partiscan/gui/main_window.py`).

| Setting | Key | `homr_reader` flags | Use for |
|---|---|---|---|
| HOMR/PS (default) | `homr` | `ENABLED = True`, `ONLY = True` | old or lower-quality engravings |
| PS/HOMR | `mixte` | `ENABLED = True`, `ONLY = False` | modern engravings |
| PS only | `partiscan` | `ENABLED = False` | speed |

If the HOMR models are missing (`homr_reader.models_present()`), only *PS only* is available.

## HOMR/PS (default)

![HOMR/PS mode](images/engines_homr_ps.png)

After PartiScan has read and assembled the pages, `homr_reader.reread_bad_measures(project, pages, everything=True)` runs:

1. **Every staff line** (one staff of one system) is cropped, neighbouring staves erased, and read by HOMR (`_line_crop`, `_read_line`). One-line percussion staves and multi-measure rests are skipped.
   - The two staves of a keyboard or a harp are also read in one image (`_grand_jobs`, `grand_staff.two_lines`): when the hands alternate under a common beam, only this reading knows when each chord is played. Its measures are taken where they have the exact length and agree with the place of the chords on the page (`grand_staff.solve_measure`); a staff that is silent while the other hand plays gets hidden rests.
2. HOMR's symbols are split into measures (`_syms_to_measures`). **If HOMR finds the same number of measures as PartiScan on that line**, every measure of the line is replaced by HOMR's, correct or not. Positions on the original, lyrics and beams are carried over (`_give_positions`, `_give_lyrics`, `give_beams`), as are the dynamics, articulations and slurs that PartiScan attached to the measure.
3. **Otherwise the line keeps PartiScan's reading**, and the line is remembered as "split".
4. **System rescue** (`_take_homr_measures`): for a system where PartiScan cut the measures differently from HOMR (missed or extra barline), HOMR's barlines and notes are adopted only if *every* staff of the system has a HOMR reading with the same number of measures, each of the right length (`_homr_measure_ok`). Markings, repeats and positions are carried over. Otherwise the system is flagged as to be checked.
5. The full-score rules are re-applied to the re-read measures (`Project._after_reread_rules`), then the remaining doubtful measures appear in the error list.

## PS/HOMR

![PS/HOMR mode](images/engines_ps_homr.png)

`homr_reader.reread_bad_measures(project, pages)` (default `everything=False`):

1. PartiScan reads everything. The rhythm check (`timing.check_measure`) finds the measures that do not fill their time signature.
2. **Only the staff lines that contain such a wrong measure** are read by HOMR.
3. When HOMR finds the same number of measures on the line, a wrong measure is replaced by HOMR's **only if HOMR's measure exactly fills the time signature**. Correct PartiScan measures are never touched.
4. On those re-read lines, accidentals are also compared with HOMR's reading and adopted where relevant (`_adopt_alterations`; set `PS_HOMRALTALL=1` to check accidentals on every line, which is much slower).
5. The system rescue of step 4 above also applies. Then the full-score rules run and the remaining doubtful measures are flagged.

The diagram omits the system rescue for readability.

## Where it is called

- `Project.read_pages` (blocking reading) and `Project.homr_batch` (background reading, outside the interface thread) in `partiscan/project.py`.
- The statistics returned by `reread_bad_measures` (`remplacees`, `mesures_fausses`, `non_alignees`, `alterations`) are shown to the user as a notification after reading.

## Environment variables (debugging)

| Variable | Effect |
|---|---|
| `PS_NOHOMR=1` | disable HOMR entirely |
| `PS_NOHOMRSPLIT=1` | disable the system rescue (`_take_homr_measures`) |
| `PS_NOHOMRALT=1` | do not adopt HOMR's accidentals |
| `PS_HOMRALTALL=1` | check accidentals with HOMR on every line (PS/HOMR, slow) |
| `PS_HOMR_WORKERS`, `PS_HOMR_THREADS` | number of HOMR model instances and threads per instance |
| `PS_HOMR_CPU=1` | force HOMR on the CPU (no DirectML) |

## Regenerating the diagrams

The diagrams are drawn by a small script (SVG, rendered to PNG with `cairosvg`), kept outside the repository. Ask the maintainer if you need to change them.
