---
name: beat-sync-choreographer
description: Analyzes audio tracks (.wav natively without FFmpeg; .mp3/.m4a/.mp4/.flac/.ogg via FFmpeg) using local DSP to estimate BPM (with automatic octave disambiguation for acoustic double-time tracks), track adaptive phase-locked beat frames, detect downbeats (3/4, 4/4, 6/8), gate silence cleanly, classify dynamic sections (calm, build, drop, outro, steady, silence), and export frame-accurate video choreography for Remotion (.ts), GSAP/HyperFrames (.js), DaVinci Resolve (.edl), a generic marker spreadsheet (.csv), JSON, visual beat charts (.png), and beat-snapped lyric cues. Use when syncing video cuts, lyric videos, camera zooms, or motion graphics to music beats.
---

# Beat-Sync Choreographer (Local DSP Audio-to-Timeline Compiler)

> **Paths in this file are relative to this skill's own folder** (the folder containing this `SKILL.md`). Run the commands below from inside that folder — `cd` into it first — or replace `scripts/...` with the full path to this skill folder on your machine. Do not prefix them with `skills/beat-sync-choreographer/`; that prefix only exists in the source repository layout.

Convert rhythmic music files into **frame-accurate, deterministic video choreography** locally — zero paid APIs, zero heavy ML downloads (`librosa`/`torch` not required).

## Workflow

1. **Check environment (optional):**
   ```bash
   python3 scripts/choreograph.py --doctor
   ```
2. **Analyze the audio track & export target formats:**
   ```bash
   python3 scripts/choreograph.py track.mp3 \
     --fps 30 \
     --preset kinetic-edit \
     --beats-per-bar 4 \
     --out-dir out/ \
     --formats json,remotion,gsap,edl,csv \
     --plot out/beat_map.png
   ```
   - `.wav` files run with **zero external dependencies** (pure Python stdlib).
   - `.mp3`, `.m4a`, `.aac`, `.flac`, `.ogg`, `.mp4` decode automatically via `ffmpeg`.
   - Use `--beats-per-bar 3` for waltz/ballad `3/4` meters or `6` for `6/8`.
   - Automatic octave disambiguation catches clean 8th-note double-time patterns, while dense vocal/reverb mixes can still lock to double-time with low `bpm_confidence` (`< 0.35`); when warned by the CLI, pass `--bpm-override <BPM>`.
3. **Optional — Snap lyrics or `.srt` cues to the musical grid:**
   ```bash
   python3 scripts/sync_lyrics.py \
     --beats out/choreography.json \
     --lyrics lyrics.srt \
     --snap beat \
     --out out/synced_lyrics.json \
     --out-srt out/synced_lyrics.srt
   ```
4. **Apply the exported artifacts to the user's pipeline:**
   - **Remotion:** Import `BEATS`, `DROPS`, `CUT_FRAMES`, and `getBeatPulse(frame)` from `out/beatMap.ts`.
   - **GSAP / HyperFrames:** Import `applyBeatChoreography(tl, handlers)` from `out/beatTimeline.js`.
   - **DaVinci Resolve:** Import `out/markers.edl` as an EDL; its Resolve color comments become timeline markers. Set your timeline start timecode to `00:00:00:00`, or regenerate with `--start-tc 01:00:00:00` to match Resolve's default timeline start.
   - **Premiere Pro:** Neither Premiere Pro nor Resolve imports `.csv` files as timeline markers natively — `out/markers.csv` is a spreadsheet for review/manual marker entry (or third-party marker tools), not a direct marker import. The EDL's Resolve color comments are not parsed as markers by Premiere Pro.

## Choreography Presets (`references/choreography-presets.json`)

- `kinetic-edit` (default): 4-beat verse cuts, 2-beat drop cuts, punchy zoom pulse & shake.
- `lyric-ballad`: 8-beat verse flow, 4-beat chorus emphasis, subtle zoom breathing.
- `trailer-impact`: Rapid 1-beat drop cuts, impact flash, heavy camera shake.
- `subtle-doc`: Clean 2-bar editorial cuts with zero strobing.

## Honest DSP Scope

Best suited for **rhythmic tracks** (pop, EDM, hip-hop, rock, acoustic guitar, trailer percussion). Silent files cleanly return zero beats (`section: "silence"`), flat-energy click/loop tracks label as `"steady"`, and gentle tempo breathing (±3–5%) is tracked adaptively. Extreme rubato or major mid-song tempo changes still benefit from manual NLE marker adjustments.
