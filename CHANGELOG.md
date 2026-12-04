# Changelog

All notable changes to `beat-sync-choreographer` will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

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
