# Changelog

All notable changes to `beat-sync-choreographer` will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.1.1] - 2026-12-09

### Fixed
- **Demo Lyric Comment (`examples/demo_lyrics_plain.txt`):** The header comment no longer claims plain lines are "snapped automatically to 4/4 bars" — it now describes the real snap-grid behavior: one line per beat by default, per bar only with `--snap downbeat`.
- **Overflow Warning Wording (`sync_lyrics.py`):** The plain-text overflow warning in `snap_lyrics_to_beats()` now says lines "did not fit the snap grid" instead of "the track's bars", which was wrong for the default beat and half-beat grids.
- **Changelog Housekeeping (`CHANGELOG.md`):** The three separate `### Fixed` subsections under [1.1.0] are consolidated into a single `### Fixed` block (entries unchanged).

### Added
- **Regression Tests (`tests/test_beat_sync.py`):** New audit round-5 tests lock the generated `beatMap.ts` JSDoc placement (cue doc directly above `getActiveCue`, section doc directly above `getActiveSection`) and assert the `references/` and `scripts/` copies of `choreography-presets.json` stay byte-identical.

## [1.1.0] - 2026-12-09

### Fixed
- **Misplaced JSDoc in Generated `beatMap.ts` (`exporters.py`):** In `export_remotion_ts()`, the section-label JSDoc block sat directly above `getActiveCue` while `getActiveSection` had none; each JSDoc block now sits above the function it documents in the generated module.
- **Plain-Text Spacing Docs (`README.md`, `sync_lyrics.py`):** Descriptions of plain-text lyric placement no longer claim lines are distributed "across musical bars" — they now state the real grid behavior: one line per beat by default (`--snap beat`), per bar on `downbeat`, per half-beat on `half-beat`.
- **Real No-Pillow CI Verification (`ci.yml`, tests):** The stdlib-only CI job now also runs the real CLI end-to-end with `--plot` in the genuinely Pillow-free environment (exit 0, Pillow warning on stderr, no PNG written, all other exports produced), and the suite gains a matching subprocess regression test that runs wherever Pillow is truly absent — the no-Pillow `--plot` path is no longer covered by mocks alone.

- **Premiere Pro Claims (`README.md`, `SKILL.md`, `pyproject.toml`, `choreograph.py`, `exporters.py`):** Removed the remaining pitch claims of Premiere Pro `.edl`/`.csv` support. Exports are now described accurately everywhere: EDL for DaVinci Resolve and a generic marker spreadsheet CSV for review/manual entry, matching the existing honest disclaimer.
- **`--plot` Without Pillow (`choreograph.py`):** Pillow availability is checked before any audio decoding — without Pillow the chart is skipped with a warning and the audio is never decoded a second time.
- **`--start-tc` Consistency (`exporters.py`, `choreograph.py`):** `markers.csv` now honors `--start-tc` exactly like `markers.edl`, and the timecode is validated up front, before analysis or any file output, so an invalid value leaves no partial artifacts.
- **Fractional-FPS SMPTE (`exporters.py`):** `seconds_to_smpte` now counts frames with the exact fps (the analyzer's `round(t * fps)`), decomposing at the nominal integer rate — at 29.97 fps, 180.0s encodes frame 5395 instead of drifting 5 frames to 5400. Integer-fps output is unchanged, and `smpte_to_seconds` is its exact inverse.
- **Plain-Text Lyric `--snap` (`sync_lyrics.py`):** Plain-text lines now step through the requested grid — bars per line on `downbeat`, beats per line on `beat`, half-beats per line on `half-beat` — instead of every mode landing on identical bar spacing. Plain-text and overlap-pushed SRT ends are clamped to the track duration and the next cue, and `snap_delta_ms` is recomputed after an overlap push.
- **License Scope & Contact (`LICENSE`, `README.md`):** One consistent scope in both files — one license covers one buyer (an individual or a single company) using the Software on that buyer's own projects, personal or commercial; redistribution/resale prohibited — and licensing questions now point to the seller page or GitHub (https://github.com/lytoos7).
- **Packaging Docs & CI (`README.md`, `ci.yml`, tests):** README documents `pip install .` and the `choreograph` / `sync-lyrics` console commands; CI gains a stdlib-only job (no Pillow, no FFmpeg) and the suite gains regression tests for the no-Pillow `--plot` path, fractional-FPS SMPTE, CSV `--start-tc`, plain-text snap spacing, and license/claim consistency.

- **License:** Replaced the MIT license with the Lytoos commercial license (`LICENSE`, `pyproject.toml`, `README.md`); exported artifacts and videos remain fully owned by the buyer.
- **Installed Skill Paths (`SKILL.md`):** Commands now use paths relative to the skill folder itself (`scripts/...`) with an explicit `cd` note, instead of repo-root paths that broke after installation.
- **EDL Start Timecode (`exporters.py`, `choreograph.py`):** New `--start-tc HH:MM:SS:FF` option shifts EDL events to match the target timeline start (e.g. Resolve's default `01:00:00:00`). Docs now state honestly that CSV files are not natively importable as timeline markers in Resolve or Premiere Pro.
- **Quick Start Without Pillow (`choreograph.py`):** The `--plot` step is wrapped in error handling — a missing Pillow now prints a friendly warning and the other exports still complete, instead of an unhandled traceback.
- **GSAP Routing (`exporters.py`):** `applyBeatChoreography` handlers are no longer an exclusive if/else chain — a `drop_impact` cue fires both `onDrop` and `onCut`, and `onZoomPulse` fires only for cues whose action is exactly `zoom_pulse`.
- **Schema Docs (`output-formats.md`):** Corrected to the real schema — cue property `zoom_pulse`, key `energy_curve_10hz` (fixed 10 Hz sampling), and CSV column `Intensity`. `getActiveCue(frame)` is now actually exported by `beatMap.ts`, as documented.
- **Non-4/4 Cut Scaling (`beat_analyzer.py`):** Preset cut intervals are scaled proportionally and snapped to bar-aligned intervals (a divisor or multiple of the beats-per-bar) for every preset, not only when the value equals 4.
- **32-bit Float WAV (`beat_analyzer.py`):** IEEE float WAV files (format tag 3, including WAVE_FORMAT_EXTENSIBLE) are decoded manually, with an FFmpeg fallback, instead of failing in the stdlib `wave` module.
- **Installable Package (`pyproject.toml`):** Added `[build-system]`, package discovery for the scripts package, and `choreograph` / `sync-lyrics` console entry points.
- **CLI & Lyric-Sync Robustness (`sync_lyrics.py`, `choreograph.py`, `beat_analyzer.py`):** Numeric lyric lines (e.g. "1999") are no longer deleted from SRT cues; plain-text lyrics honor `--snap`; overflow lyric lines print a warning instead of being silently dropped; cues starting past the track end are clamped and same-beat overlaps are resolved; silent-track sync and invalid `--fps` / `--min-bpm` / `--max-bpm` values fail with clear errors instead of tracebacks or `ZeroDivisionError`.
- **Speed Claim (`README.md`):** "Under a second" is now qualified to short demo clips; full-length songs take a few seconds in pure Python.

### Added
- **Regression Tests (`tests/test_beat_sync.py`):** 32-bit float WAV (44.1 kHz stereo) decoding and analysis, 44.1 kHz stereo PCM analysis, numeric-lyric preservation, silent-track sync error handling, `--fps 0` validation, `--start-tc` EDL shifting, and GSAP/`getActiveCue` exporter checks.

## [1.0.2] - 2026-12-04

### Added
- **Automatic Low-Confidence CLI Hint (`choreograph.py`):** Emits an explicit `WARNING` whenever `bpm_confidence < 0.35` (suggesting `--bpm-override <BPM/2>` when `BPM >= 130` to catch double-time locks on dense vocal/acoustic mixes immediately).
- **Regression Test for Low-Confidence Warning (`tests/test_beat_sync.py`):** Expanded unit test suite to 15 tests verifying the automatic CLI low-confidence hint.

### Documentation
- **Honest Full-Mix Limitation Note (`README.md`, `SKILL.md`):** Documented that octave disambiguation works best on clean rhythmic/percussive transients, whereas full-arrangement vocal/acoustic productions with heavy sustain or reverb can mask alternating accents and still require `--bpm-override` (flagged via low `bpm_confidence`).
- **Corrected v1.0.1 Test Count (`CHANGELOG.md`):** Fixed the v1.0.1 changelog test count typo (`15` -> `14`).

## [1.0.1] - 2026-12-04

### Fixed
- **High-Tempo Precision & Ghost Beat Elimination (`beat_analyzer.py`):**
  - Decoupled overlapping RMS window (`WIN_SIZE = 512`, ~23.2ms causal window) from hop step (`HOP_SIZE = 128`, ~5.8ms resolution) with smoothed autocorrelation, eliminating low-frequency bass aliasing and sub-BPM drift at high tempos (140–180 BPM).
  - Replaced open-loop beat stepping with an **adaptive phase-locked loop (PLL)** tracker with minimum inter-beat guards and silent-edge pruning, eliminating ghost beats and tracking gentle ±3–5% human tempo breathing accurately.
- **Downbeat Phase Alignment (`beat_analyzer.py`):** Fixed bin-0 onset detection (implicit silent pre-frame) so beats at `t = 0.00s` carry accurate strength, added a 12% hysteresis tie-breaker favoring beat 0 on balanced tracks, and aligned bar-based cuts to musical bar/downbeat phase rather than raw index.
- **Acoustic Double-Time Disambiguation (`beat_analyzer.py`):** Added `_disambiguate_tempo_octave()` to detect alternating strong-weak 8th-note subdivisions (e.g., 81 BPM acoustic strumming previously locking to ~162 BPM) while leaving true 140–144 BPM 4-on-the-floor tracks intact.
- **Silence Gate & Dynamic-Contrast Sectioning (`beat_analyzer.py`, `exporters.py`):**
  - Silent files (`peak RMS < -52 dBFS`) now cleanly return `bpm: 0.0`, `is_silent: true`, `0 beats`, `0 cues`, and `section: "silence"` across all 5 exporters and `--plot`.
  - Flat-dynamic tracks (uniform or accented click tracks / constant loops with bar-level energy spread `< 0.20`) now classify as `"steady"` with `0 drops` instead of mislabeling the whole track as `"drop"`.

### Added
- **Configurable Time Signatures (`--beats-per-bar`):** Supports `2/4`, `3/4` (waltz/ballad), `4/4` (default), and `6/8` downbeat grouping and bar-scaled choreography cuts.
- **Expanded Regression Test Suite (`tests/test_beat_sync.py`):** Grew from 6 to 14 quantitative unit tests covering 97 BPM uniform/accented downbeat phase, 140 BPM 45-beat exactness, 81 BPM acoustic octave disambiguation, 15s silence gating across all exporters, 3/4 waltz meter, ±2.5% breathing tempo tracking, and steady-energy classification.

## [1.0.0] - 2026-12-04

### Added
- **Zero-Dependency Local DSP Beat & Drop Analyzer (`beat_analyzer.py`):**
  - Native `.wav` PCM reader (8/16/24/32-bit, mono/stereo downmix) with automatic FFmpeg decoding for `.mp3`, `.m4a`, `.aac`, `.flac`, `.ogg`, and `.mp4`.
  - Dual-band onset strength extraction (full-band transient flux + low-pass bass/kick flux < 180 Hz) for musical beat and kick hit detection.
  - Autocorrelation BPM estimator (`--min-bpm` / `--max-bpm` + `--bpm-override` escape hatch) with confidence scoring, phase-aligned beat tracking, 4/4 bar & downbeat indexing, sliding-window RMS energy classification (`calm`, `build`, `drop`, `outro`), and automatic beat-drop peak detection.
  - Curated camera/motion choreography generator (`kinetic-edit`, `lyric-ballad`, `trailer-impact`, `subtle-doc`) in `references/choreography-presets.json`.
- **Multi-Format Production Exporters (`exporters.py`, `choreograph.py`):**
  - Unified JSON choreography map (`choreography.json`).
  - Remotion TypeScript module (`beatMap.ts`) with `FPS`, `BPM`, `BEATS`, `DROPS`, `CUT_FRAMES`, and helper functions (`getBeatPulse`, `getActiveCue`).
  - GSAP / HyperFrames JavaScript cue module (`beatTimeline.js`) with `applyBeatChoreography(tl, handlers)`.
  - Standard CMX 3600 EDL (`markers.edl`) with SMPTE timecodes and DaVinci Resolve color marker comments.
  - DaVinci Resolve & Premiere Pro Marker CSV (`markers.csv`).
  - Optional Pillow visual beat-map chart (`--plot beat_map.png`) displaying waveform, energy curve, beats, downbeats, and drops.
- **Beat-Snapped Lyric & Cue Synchronizer (`sync_lyrics.py`):** Snaps `.srt` subtitles or plain lyric lines to musical beats, half-beats, or downbeats and outputs synchronized JSON/SRT cues.
- **Synthetic Multi-Section Demo Track Generator (`examples/generate_demo_beat.py`), Visual Preview Chart, Automated Unit Tests, and GitHub Actions CI.**
