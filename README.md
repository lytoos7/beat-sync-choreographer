<p align="center"><img src="logo.png" alt="Beat-Sync Choreographer logo" width="220"></p>

# 🎵 Beat-Sync Choreographer (`v1.1.0`)

> **Zero-dependency local DSP audio beat, drop, and energy analyzer for video creators & code-video engines.**  
> Turn rhythmic music tracks into frame-accurate timelines for **Remotion (`.ts`)**, **GSAP / HyperFrames (`.js`)**, **DaVinci Resolve (`.edl`)**, a **generic marker spreadsheet (`.csv`)**, **JSON**, and **beat-snapped lyric cues**.

Packaged in the open `SKILL.md` format for **Gemini**, **Claude**, and **Muse AI**, or runnable standalone via CLI — no `librosa`, no PyTorch, no cloud audio APIs required.

![Beat-Sync Choreographer Visual Beat Map](examples/assets/demo_beat_map.png)

---

## Why Beat-Sync Choreographer?

LLMs cannot hear exact millisecond drum hits from an audio file, and syncing cuts, zoom pulses, or lyric entrances by hand in an NLE is tedious. **Beat-Sync Choreographer** solves this locally — in under a second for short clips like the bundled 22-second demo; a full-length 3–5 minute song typically takes a few seconds, since the zero-dependency DSP runs in pure Python:

- **Zero-Dependency Local DSP (`beat_analyzer.py`):** Reads uncompressed `.wav` files natively with Python 3.10+ stdlib only (8/16/24/32-bit, mono/stereo) and decodes `.mp3`, `.m4a`, `.aac`, `.flac`, `.ogg`, and `.mp4` automatically when `ffmpeg` is on PATH.
- **High-Precision Dual-Band Onset & Adaptive Beat Tracking:** Uses a 23.2ms causal RMS window at 5.8ms hop resolution (`172.3 Hz`), automatic **octave disambiguation** (prevents acoustic 8th-note double-time traps), an **adaptive phase-locked loop (PLL)** beat tracker (tracks gentle ±3–5% human tempo breathing without ghost beats), and configurable meter (`--beats-per-bar 3|4|6`).
- **Silence Gate & Dynamic-Contrast Sectioning:** Silent files cleanly emit zero beats (`section: "silence"`), steady constant-energy tracks label as `"steady"` (zero false drops), and dynamic tracks segment into `calm`, `build`, `drop`, and `outro` with pinpoint beat-drop timestamps.
- **5 Production Exporters Out of the Box:**
  - `choreography.json` — full beat, drop, section, energy curve, and camera cue timeline.
  - `beatMap.ts` — typed **Remotion** module with `BEATS`, `DROPS`, `CUT_FRAMES`, `getBeatPulse(frame)`, and `getDropImpact(frame)`.
  - `beatTimeline.js` — **GSAP / HyperFrames** ES module with `applyBeatChoreography(tl, handlers)`.
  - `markers.edl` — standard CMX 3600 EDL with SMPTE `HH:MM:SS:FF` timecodes and Resolve color tags (importable into DaVinci Resolve; use `--start-tc 01:00:00:00` to match Resolve's default timeline start).
  - `markers.csv` — marker spreadsheet for review or manual marker entry. Neither Resolve nor Premiere Pro imports CSV files as timeline markers natively.
- **Beat-Snapped Lyric Synchronizer (`sync_lyrics.py`):** Snaps `.srt` timestamps to the nearest beat, half-beat, or downbeat — or places plain-text lyric lines on the snap grid (one line per beat by default; one line per bar with `--snap downbeat`).

---

## Installation

### 1. Zero Dependencies Required for Core CLI
Core `.wav` analysis, all 5 exporters, and `sync_lyrics.py` run on **Python 3.10+ standard library only**.

Optional extras:
```bash
pip install -r requirements.txt   # Optional: Pillow for `--plot` waveform chart export
```
*(Optional: install `ffmpeg` on your PATH to decode `.mp3`, `.m4a`, `.mp4`, `.flac`, or `.ogg` directly.)*

### Install as a Python package (optional)

```bash
pip install .            # installs the `choreograph` and `sync-lyrics` console commands
pip install ".[plot]"    # same, plus Pillow for `--plot`
```

After `pip install .`, run `choreograph --doctor` or `choreograph track.wav --out-dir out/` from any directory, without the `skills/.../scripts/` path prefix.

### 2. Install as an Agent Skill
Copy `skills/beat-sync-choreographer/` into your agent's skills directory. Every command in `SKILL.md` is written relative to that skill folder itself (`scripts/...`), so run them from inside the installed folder:
- **Gemini / Gemini CLI:** `.gemini/skills/beat-sync-choreographer/` or `~/.gemini/skills/beat-sync-choreographer/`
- **Claude Code:** `.claude/skills/beat-sync-choreographer/` or `~/.claude/skills/beat-sync-choreographer/`
- **Muse AI / Open Agent Standard:** `.agents/skills/beat-sync-choreographer/`

---

## Quick Start

### 1. Check dependencies & run tests
```bash
python3 skills/beat-sync-choreographer/scripts/choreograph.py --doctor
python3 -m unittest discover -s tests -v
```

### 2. Generate a demo 128 BPM track & analyze it
```bash
python3 examples/generate_demo_beat.py --bpm 128 --bars 12 --out out/demo_128.wav

python3 skills/beat-sync-choreographer/scripts/choreograph.py out/demo_128.wav \
  --fps 30 \
  --preset kinetic-edit \
  --beats-per-bar 4 \
  --out-dir out/exports \
  --formats json,remotion,gsap,edl,csv \
  --plot out/beat_map.png
```

### 3. Snap `.srt` or plain lyrics to the musical beat grid
```bash
python3 skills/beat-sync-choreographer/scripts/sync_lyrics.py \
  --beats out/exports/choreography.json \
  --lyrics examples/demo_lyrics.srt \
  --snap beat \
  --out out/synced_lyrics.json \
  --out-srt out/synced_lyrics.srt
```

---

## Scope & Honest Limitations

- **Full-Mix Vocal & Acoustic Octave Ambiguity:** Automatic octave disambiguation handles clean strong-weak strumming patterns well, but dense full-arrangement productions with sustained vocals, pads, or reverb can mask alternating accents and still lock to double-time (e.g., ~161 BPM instead of ~81 BPM) with a low `bpm_confidence`. When `bpm_confidence < 0.35`, the CLI prints an automatic warning with a suggested `--bpm-override` value — inspect `--plot` and lock the tempo manually when needed.
- **Designed for Rhythmic Music:** Accuracy is highest on percussive or clearly rhythmic tracks (pop, EDM, hip-hop, rock, trailer drums). Unaccompanied free-tempo rubato vocals or beatless ambient pads have weak transient peaks.
- **Tempo Breathing vs. Abrupt Tempo Changes:** The adaptive PLL beat tracker follows gradual human tempo drift (±3–5%), but songs with dramatic mid-track tempo shifts (e.g., 90 BPM jumping to 140 BPM) should be split per section or manually adjusted in your NLE.
- **MP3/MP4 Decoding Requires FFmpeg:** `.wav` runs natively with zero external tools; compressed audio/video formats decode via `ffmpeg` on PATH.

---

## Changelog & License

See [CHANGELOG.md](CHANGELOG.md). Licensed under the Lytoos commercial license in [LICENSE](LICENSE): one license covers one buyer (an individual or a single company) using the Software on that buyer's own projects, personal or commercial; redistribution and resale are prohibited. The exported choreography, timelines, markers, and videos you create with it are fully yours to monetize. Questions about licensing: contact Lytoos through the seller page where you purchased this product, or via GitHub: https://github.com/lytoos7
