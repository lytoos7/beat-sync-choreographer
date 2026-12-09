# Beat-Sync Choreographer Output Formats (`v1.1.1`)

Running `choreograph.py` with `--formats json,remotion,gsap,edl,csv` generates:

## 1. `choreography.json`
Complete machine-readable timeline:
- `meta`: `bpm`, `bpm_confidence` (`0.0–1.0`), `fps`, `duration_s`, `total_frames`, `preset`, `time_signature` (`3/4`, `4/4`, `6/8`), `octave_disambiguated`, `is_silent`.
- `beats[]`: `{ index, bar, beat_in_bar, is_downbeat, time_s, frame, strength, bass_hit, energy, section }`.
- `drops[]`: `{ time_s, frame, bar, beat_index, energy_jump, pre_energy, post_energy }`.
- `sections[]`: `{ label ("calm"|"build"|"drop"|"outro"|"steady"|"silence"), start_s, end_s, start_frame, end_frame, avg_energy }`.
- `cues[]`: Ready-to-execute camera/edit events (`cut`, `zoom_pulse`, `drop_impact`) with `time_s`, `frame`, `intensity`, `zoom_pulse`, `shake_px`, `flash`.
- `energy_curve_10hz[]`: Normalized energy (`0.0–1.0`) sampled at a fixed 10 Hz, as `{ t, e }` points (independent of `--fps`).

## 2. `beatMap.ts` (Remotion)
Zero-dependency TypeScript module exporting:
- `FPS`, `BPM`, `DURATION_SECONDS`, `TOTAL_FRAMES`
- `BEATS`, `DROPS`, `SECTIONS`, `CUT_FRAMES`, `CUES`
- `getBeatPulse(frame, decayFrames)`: Smooth 0→1→0 exponential pulse synced to every beat.
- `getDropImpact(frame, decayFrames)`: High-intensity impact curve on every beat drop.
- `getActiveSection(frame)`: Returns the active section label (`calm`, `build`, `drop`, `outro`, `steady`, `silence`).
- `getActiveCue(frame)`: Returns the last cue scheduled at or before `frame`, or `null`.

## 3. `beatTimeline.js` (GSAP / HyperFrames)
ES module exporting `BEATS`, `DROPS`, `CUES`, and `applyBeatChoreography(tl, handlers)` so you can plug callbacks (`onCut`, `onDrop`, `onBeat`, `onZoomPulse`) directly into a GSAP master timeline at exact timestamps.

## 4. `markers.edl` (CMX 3600 EDL)
Standard non-drop-frame SMPTE `HH:MM:SS:FF` edit list with DaVinci Resolve color tags (`ResolveColorRed` for drops, `ResolveColorYellow` for downbeats/cuts, `ResolveColorBlue` for beats). Events start at `00:00:00:00` by default; pass `--start-tc HH:MM:SS:FF` (e.g. `01:00:00:00`, Resolve's default timeline start) to shift them. The Resolve color comments are read as markers by DaVinci Resolve; Premiere Pro does not parse them as timeline markers.

## 5. `markers.csv` (marker spreadsheet)
Standard CSV with columns: `Marker Name`, `Description`, `In`, `Out`, `Duration`, `Marker Type`, `Color`, `Frame`, `Time_s`, `Intensity`. This is a spreadsheet for review, manual marker entry, or third-party marker tools — neither DaVinci Resolve nor Premiere Pro imports CSV files as timeline markers natively.
