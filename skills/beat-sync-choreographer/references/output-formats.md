# Beat-Sync Choreographer Output Formats (`v1.0.2`)

Running `choreograph.py` with `--formats json,remotion,gsap,edl,csv` generates:

## 1. `choreography.json`
Complete machine-readable timeline:
- `meta`: `bpm`, `bpm_confidence` (`0.0–1.0`), `fps`, `duration_s`, `total_frames`, `preset`, `time_signature` (`3/4`, `4/4`, `6/8`), `octave_disambiguated`, `is_silent`.
- `beats[]`: `{ index, bar, beat_in_bar, is_downbeat, time_s, frame, strength, bass_hit, energy, section }`.
- `drops[]`: `{ time_s, frame, bar, beat_index, energy_jump, pre_energy, post_energy }`.
- `sections[]`: `{ label ("calm"|"build"|"drop"|"outro"|"steady"|"silence"), start_s, end_s, start_frame, end_frame, avg_energy }`.
- `cues[]`: Ready-to-execute camera/edit events (`cut`, `zoom_pulse`, `drop_impact`) with `time_s`, `frame`, `intensity`, `zoom`, `shake_px`, `flash`.
- `energy_curve[]`: Frame-sampled normalized energy (`0.0–1.0`) at `--fps` (or 10Hz summary).

## 2. `beatMap.ts` (Remotion)
Zero-dependency TypeScript module exporting:
- `FPS`, `BPM`, `DURATION_SECONDS`, `TOTAL_FRAMES`
- `BEATS`, `DROPS`, `SECTIONS`, `CUT_FRAMES`, `CUES`
- `getBeatPulse(frame, decayFrames)`: Smooth 0→1→0 exponential pulse synced to every beat.
- `getDropImpact(frame, decayFrames)`: High-intensity impact curve on every beat drop.
- `getActiveSection(frame)`: Returns the active section label (`calm`, `build`, `drop`, `outro`).

## 3. `beatTimeline.js` (GSAP / HyperFrames)
ES module exporting `BEATS`, `DROPS`, `CUES`, and `applyBeatChoreography(tl, handlers)` so you can plug callbacks (`onCut`, `onDrop`, `onBeat`, `onZoomPulse`) directly into a GSAP master timeline at exact timestamps.

## 4. `markers.edl` (CMX 3600 EDL)
Standard non-drop-frame SMPTE `HH:MM:SS:FF` edit list with DaVinci Resolve color tags (`ResolveColorRed` for drops, `ResolveColorYellow` for downbeats/cuts, `ResolveColorBlue` for beats).

## 5. `markers.csv` (DaVinci Resolve & Premiere Pro)
Standard CSV with columns: `Marker Name`, `Description`, `In`, `Out`, `Duration`, `Marker Type`, `Color`, `Frame`, `Time_s`, `Strength`.
