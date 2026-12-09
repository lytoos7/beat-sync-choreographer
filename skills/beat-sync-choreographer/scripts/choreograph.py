#!/usr/bin/env python3
"""
choreograph.py (v1.1.0): Main CLI for Beat-Sync Choreographer.
Analyzes audio (.wav natively; .mp3/.m4a/.mp4/.flac/.ogg via FFmpeg) and exports
frame-accurate choreography for JSON, Remotion (.ts), GSAP (.js), CMX 3600 EDL
(DaVinci Resolve), a generic marker spreadsheet CSV, and an optional visual
waveform PNG chart.
"""

import argparse
import shutil
import sys
import time
from pathlib import Path

try:
    from beat_analyzer import ANALYSIS_SR, analyze_audio, load_audio_mono, load_presets
    from exporters import (
        export_csv,
        export_edl,
        export_gsap_js,
        export_json,
        export_remotion_ts,
        export_waveform_plot,
        smpte_to_seconds,
    )
except ImportError:  # installed as the `beat_sync_choreographer` package
    from .beat_analyzer import ANALYSIS_SR, analyze_audio, load_audio_mono, load_presets
    from .exporters import (
        export_csv,
        export_edl,
        export_gsap_js,
        export_json,
        export_remotion_ts,
        export_waveform_plot,
        smpte_to_seconds,
    )

SUPPORTED_FORMATS = {"json", "remotion", "gsap", "edl", "csv"}


def pillow_available() -> bool:
    """Return True when Pillow is importable (checked without decoding audio)."""
    import importlib.util

    return importlib.util.find_spec("PIL") is not None


def try_export_plot(audio_path: Path, analysis: dict, plot_path: Path) -> bool:
    """Export the --plot chart, or warn and return False without decoding.

    Pillow availability is checked BEFORE any audio decoding, so users
    without Pillow never pay a second full decode for a chart that cannot
    be rendered.
    """
    if not pillow_available():
        print(
            "Warning: skipped --plot chart: Pillow (`pip install Pillow`) is required for `--plot` chart export.",
            file=sys.stderr,
        )
        return False
    samples, _, _ = load_audio_mono(audio_path, target_sr=ANALYSIS_SR)
    export_waveform_plot(samples, analysis, plot_path)
    return True


def run_doctor() -> dict:
    try:
        import PIL
        pil_ver = PIL.__version__
    except ImportError:
        pil_ver = None

    ffmpeg = shutil.which("ffmpeg")
    return {
        "version": "1.1.0",
        "python": sys.version.split()[0],
        "pillow": pil_ver or "missing (optional: `pip install Pillow` for `--plot` beat-map PNG)",
        "ffmpeg": ffmpeg or "missing (optional: required for .mp3/.m4a/.mp4; .wav works natively without FFmpeg)",
        "ready_for_wav_and_all_exporters": True,
        "ready_for_mp3_mp4": ffmpeg is not None,
        "ready_for_visual_plot": pil_ver is not None,
    }


def main():
    presets = sorted(load_presets().keys())
    parser = argparse.ArgumentParser(description="Analyze music audio and export frame-accurate video beat choreography.")
    parser.add_argument("audio", nargs="?", help="Path to audio/video file (.wav natively; .mp3/.m4a/.mp4/.flac/.ogg via FFmpeg)")
    parser.add_argument("--out-dir", "-o", default="out", help="Output directory for exported files (default: out/)")
    parser.add_argument("--formats", default="json,remotion,gsap,edl,csv",
                        help="Comma-separated formats to export: json,remotion,gsap,edl,csv (default: all)")
    parser.add_argument("--fps", type=float, default=30.0, help="Target video framerate (default: 30)")
    parser.add_argument("--preset", choices=presets, default="kinetic-edit", help="Choreography preset (default: kinetic-edit)")
    parser.add_argument("--beats-per-bar", type=int, choices=[2, 3, 4, 6], default=4,
                        help="Beats per musical bar for downbeat grouping: 3 (3/4 waltz), 4 (4/4 default), 6 (6/8)")
    parser.add_argument("--min-bpm", type=float, default=65.0, help="Minimum BPM search bound (default: 65)")
    parser.add_argument("--max-bpm", type=float, default=180.0, help="Maximum BPM search bound (default: 180)")
    parser.add_argument("--bpm-override", type=float, default=None, help="Lock tempo explicitly (overrides auto BPM estimation)")
    parser.add_argument("--start-tc", default="00:00:00:00", metavar="HH:MM:SS:FF",
                        help="Timeline start timecode added to EDL and CSV marker timecodes (default: 00:00:00:00; use 01:00:00:00 for default DaVinci Resolve timelines)")
    parser.add_argument("--plot", metavar="OUT_PNG", help="Export visual waveform + beats + drops chart PNG (requires Pillow)")
    parser.add_argument("--doctor", action="store_true", help="Check local dependencies (Python, Pillow, FFmpeg)")
    args = parser.parse_args()

    if args.doctor:
        info = run_doctor()
        print("# Beat-Sync Choreographer Doctor")
        for k, v in info.items():
            print(f"- **{k}**: {v}")
        return

    if not args.audio:
        parser.error("Provide an audio file path (or run --doctor).")

    if args.fps <= 0:
        parser.error(f"--fps must be greater than 0 (got {args.fps}).")
    if args.min_bpm <= 0:
        parser.error(f"--min-bpm must be greater than 0 (got {args.min_bpm}).")
    if args.max_bpm <= 0:
        parser.error(f"--max-bpm must be greater than 0 (got {args.max_bpm}).")
    if args.min_bpm >= args.max_bpm:
        parser.error(f"--min-bpm ({args.min_bpm}) must be lower than --max-bpm ({args.max_bpm}).")
    if args.bpm_override is not None and args.bpm_override <= 0:
        parser.error(f"--bpm-override must be greater than 0 (got {args.bpm_override}).")

    req_formats = [f.strip().lower() for f in args.formats.split(",") if f.strip()]
    unknown = [f for f in req_formats if f not in SUPPORTED_FORMATS]
    if unknown:
        parser.error(f"Unsupported format(s): {unknown}. Valid: {sorted(SUPPORTED_FORMATS)}")

    # Validate --start-tc up front, before analysis or writing any file, so an
    # invalid timecode never leaves partial artifacts behind.
    try:
        smpte_to_seconds(args.start_tc, fps=args.fps)
    except ValueError as exc:
        parser.error(str(exc))

    audio_path = Path(args.audio)
    t0 = time.time()
    try:
        analysis = analyze_audio(
            audio_path,
            fps=args.fps,
            preset=args.preset,
            min_bpm=args.min_bpm,
            max_bpm=args.max_bpm,
            bpm_override=args.bpm_override,
            beats_per_bar=args.beats_per_bar,
        )
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(2)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    exported: list[str] = []

    if "json" in req_formats:
        p = out_dir / "choreography.json"
        export_json(analysis, p)
        exported.append(str(p))
    if "remotion" in req_formats:
        p = out_dir / "beatMap.ts"
        export_remotion_ts(analysis, p)
        exported.append(str(p))
    if "gsap" in req_formats:
        p = out_dir / "beatTimeline.js"
        export_gsap_js(analysis, p)
        exported.append(str(p))
    if "edl" in req_formats:
        p = out_dir / "markers.edl"
        export_edl(analysis, p, start_tc=args.start_tc)
        exported.append(str(p))
    if "csv" in req_formats:
        p = out_dir / "markers.csv"
        export_csv(analysis, p, start_tc=args.start_tc)
        exported.append(str(p))

    if args.plot:
        plot_p = Path(args.plot)
        try:
            if try_export_plot(audio_path, analysis, plot_p):
                exported.append(str(plot_p))
        except (RuntimeError, ValueError, FileNotFoundError) as exc:
            print(f"Warning: skipped --plot chart: {exc}", file=sys.stderr)

    m = analysis["meta"]
    print(f"# Beat-Sync Choreographer v{analysis['version']} — {m['source_file']}")
    if m.get("is_silent"):
        print(f"Status: SILENCE DETECTED ({m['duration_s']}s) | Beats: 0 | Drops: 0 | Cues: 0")
    else:
        oct_note = " [octave-disambiguated]" if m.get("octave_disambiguated") else ""
        print(f"BPM: {m['bpm']}{oct_note} (conf: {m['bpm_confidence']:.2f}) | Meter: {m['time_signature']} | "
              f"Duration: {m['duration_s']}s ({m['total_frames']} frames @ {m['fps']}fps) | "
              f"Beats: {len(analysis['beats'])} | Drops: {len(analysis['drops'])} | Cues: {len(analysis['cues'])}")
        if (not m.get("bpm_overridden")) and float(m.get("bpm_confidence", 0.0)) < 0.35:
            if float(m["bpm"]) >= 130.0:
                half_hint = round(float(m["bpm"]) / 2.0, 1)
                print(
                    f"WARNING: Low tempo confidence ({m['bpm_confidence']:.2f}). On dense vocal/acoustic mixes, "
                    f"double-time lock can occur — inspect `--plot` or try `--bpm-override {half_hint}`."
                )
            else:
                print(
                    f"WARNING: Low tempo confidence ({m['bpm_confidence']:.2f}). Track may have weak percussion "
                    f"or free tempo — inspect `--plot` or pass `--bpm-override <BPM>`."
                )
    sec_summary = [f"{s['label']}({s['start_s']}s-{s['end_s']}s)" for s in analysis["sections"]]
    print(f"Sections: {sec_summary}")
    if analysis["drops"]:
        print("Detected Drops: " + ", ".join(f"{d['time_s']:.2f}s (frame {d['frame']}, bar {d['bar']})" for d in analysis["drops"]))
    print(f"Exported ({time.time() - t0:.2f}s):")
    for ep in exported:
        print(f" - {ep}")


if __name__ == "__main__":
    main()
