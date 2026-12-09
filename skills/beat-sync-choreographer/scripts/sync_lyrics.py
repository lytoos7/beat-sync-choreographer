#!/usr/bin/env python3
"""
sync_lyrics.py (v1.1.0): Snap timed .srt subtitles or plain-text lyric lines to
the nearest musical beat, half-beat, or bar downbeat from `choreography.json`.
Zero external dependencies.
"""

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


def parse_srt_time(ts: str) -> float:
    ts = ts.strip().replace(",", ".")
    h, m, s = ts.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def format_srt_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    ms_total = int(round(seconds * 1000))
    ms = ms_total % 1000
    s_total = ms_total // 1000
    s = s_total % 60
    m_total = s_total // 60
    m = m_total % 60
    h = m_total // 60
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def load_lyrics(path: Path) -> tuple[str, list[dict[str, Any]]]:
    raw = path.read_text(encoding="utf-8-sig", errors="ignore")
    if path.suffix.lower() == ".srt":
        blocks = re.split(r"\r?\n\s*\r?\n", raw.strip())
        items = []
        for blk in blocks:
            lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
            if not lines:
                continue
            tline = next((ln for ln in lines if "-->" in ln), None)
            if not tline:
                continue
            m = re.search(r"(\d{1,2}:\d{2}:\d{2}[,.]\d{1,3})\s*-->\s*(\d{1,2}:\d{2}:\d{2}[,.]\d{1,3})", tline)
            if not m:
                continue
            body = " ".join(
                re.sub(r"<[^>]+>", "", ln)
                for i, ln in enumerate(lines)
                if ln != tline and not (i == 0 and ln.isdigit())  # drop only the SRT cue index, never numeric lyrics
            ).strip()
            if body:
                items.append({"start_s": parse_srt_time(m.group(1)), "end_s": parse_srt_time(m.group(2)), "text": body})
        return "srt", items

    # Plain text: one lyric line per non-empty line
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    return "plain", [{"text": ln} for ln in lines]


def build_snap_grid(beats: list[dict[str, Any]], mode: str = "beat") -> list[dict[str, Any]]:
    if not beats:
        return []
    if mode == "downbeat":
        grid = [b for b in beats if b.get("is_downbeat")]
        return grid if grid else beats
    if mode == "half-beat":
        grid = []
        for i, b in enumerate(beats):
            grid.append({"time_s": b["time_s"], "bar": b["bar"], "beat_in_bar": b["beat_in_bar"], "section": b.get("section", "calm")})
            if i + 1 < len(beats):
                mid_t = (b["time_s"] + beats[i + 1]["time_s"]) / 2.0
                grid.append({"time_s": round(mid_t, 4), "bar": b["bar"], "beat_in_bar": b["beat_in_bar"] + 0.5, "section": b.get("section", "calm")})
        return grid
    return beats


def snap_lyrics_to_beats(
    choreography: dict[str, Any],
    mode: str,
    lyrics: list[dict[str, Any]],
    snap: str = "beat",
    max_shift_s: float = 0.25,
    bars_per_line: int = 1,
) -> list[dict[str, Any]]:
    """Snap SRT cues within `max_shift_s` to the grid, or distribute plain lines
    across the snap grid (one line per grid point: beats by default, bars on
    `downbeat`, half-beats on `half-beat`)."""
    m = choreography["meta"]
    fps = float(m["fps"])
    dur = float(m["duration_s"])
    beats = choreography.get("beats", [])
    grid = build_snap_grid(beats, mode=snap)
    if not grid:
        raise ValueError("Choreography JSON contains no beats to snap against.")

    synced: list[dict[str, Any]] = []

    if mode == "srt":
        for idx, item in enumerate(lyrics):
            orig_st = float(item["start_s"])
            orig_en = float(item["end_s"])
            nearest = min(grid, key=lambda g: abs(g["time_s"] - orig_st))
            delta = nearest["time_s"] - orig_st
            snapped_st = nearest["time_s"] if abs(delta) <= max_shift_s else orig_st
            snapped_en = max(snapped_st + 0.35, orig_en + (delta if abs(delta) <= max_shift_s else 0.0))
            if snapped_st >= dur:  # cue starts past the end of the track: clamp into the final 0.35s
                snapped_st = max(0.0, dur - 0.35)
            end_s = min(dur, snapped_en)
            if end_s <= snapped_st:
                end_s = min(dur, snapped_st + 0.35) if snapped_st + 0.35 <= dur else round(snapped_st + 0.35, 3)
            synced.append({
                "index": idx + 1,
                "text": item["text"],
                "original_start_s": round(orig_st, 3),
                "start_s": round(snapped_st, 3),
                "end_s": round(end_s, 3),
                "start_frame": int(round(snapped_st * fps)),
                "end_frame": int(round(end_s * fps)),
                "snap_delta_ms": round((snapped_st - orig_st) * 1000.0, 1),
                "snapped": abs(delta) <= max_shift_s,
                "bar": nearest.get("bar", 1),
                "section": nearest.get("section", "calm"),
            })
        # Prevent overlaps after snapping, including two cues snapped to the same beat
        for i in range(1, len(synced)):
            prev, cur = synced[i - 1], synced[i]
            if cur["start_s"] < prev["end_s"]:
                trimmed = round(cur["start_s"] - 0.03, 3)
                if trimmed > prev["start_s"]:
                    prev["end_s"] = trimmed
                else:
                    # Same beat: give the previous cue a minimal 0.05s and push this cue after it
                    prev["end_s"] = round(prev["start_s"] + 0.05, 3)
                    cur["start_s"] = round(prev["end_s"] + 0.01, 3)
                    cur["end_s"] = round(min(dur, max(cur["end_s"], cur["start_s"] + 0.2)), 3)
                    if cur["end_s"] <= cur["start_s"]:
                        cur["end_s"] = round(min(dur, cur["start_s"] + 0.05), 3)
                    cur["start_frame"] = int(round(cur["start_s"] * fps))
                    cur["end_frame"] = int(round(cur["end_s"] * fps))
                    cur["snap_delta_ms"] = round((cur["start_s"] - cur["original_start_s"]) * 1000.0, 1)
                prev["end_s"] = round(min(dur, prev["end_s"]), 3)
                prev["end_frame"] = int(round(prev["end_s"] * fps))
    else:
        # Plain text: place successive lines on successive snap-grid points.
        # `--bars-per-line` is the step in grid points: with snap=downbeat each
        # point is one bar (1 line per N bars), with snap=beat each point is
        # one beat (1 line per N beats), and with snap=half-beat each point is
        # one half-beat. The snap mode therefore changes the spacing.
        step = max(1, int(bars_per_line))
        slots = grid[::step]
        for idx, item in enumerate(lyrics):
            if idx >= len(slots):
                print(
                    f"Warning: {len(lyrics) - idx} lyric line(s) did not fit the track's bars and were not placed "
                    f"(first unplaced: {item['text']!r}). Reduce --bars-per-line or split the lyrics.",
                    file=sys.stderr,
                )
                break
            st_s = slots[idx]["time_s"]
            next_s = slots[idx + 1]["time_s"] if idx + 1 < len(slots) else dur
            # End at the next line (minus a small gap), preferring at least
            # 0.4s, but never past the next line or the end of the track.
            en_s = min(dur, max(st_s + 0.4, next_s - 0.04 if idx + 1 < len(slots) else dur))
            if idx + 1 < len(slots):
                en_s = min(en_s, next_s)
            if en_s <= st_s:
                en_s = min(dur, st_s + 0.05)
            synced.append({
                "index": idx + 1,
                "text": item["text"],
                "start_s": round(st_s, 3),
                "end_s": round(en_s, 3),
                "start_frame": int(round(st_s * fps)),
                "end_frame": int(round(en_s * fps)),
                "bar": slots[idx].get("bar", idx + 1),
                "section": slots[idx].get("section", "calm"),
            })
    return synced


def write_srt(synced: list[dict[str, Any]], out_path: Path):
    blocks = []
    for item in synced:
        blocks.append(f"{item['index']}\n{format_srt_time(item['start_s'])} --> {format_srt_time(item['end_s'])}\n{item['text']}\n")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(blocks), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Snap .srt subtitles or plain lyric lines to musical beats.")
    parser.add_argument("--beats", required=True, help="Path to choreography.json generated by choreograph.py")
    parser.add_argument("--lyrics", required=True, help="Path to .srt subtitle file or plain .txt lyrics")
    parser.add_argument("--snap", choices=["beat", "half-beat", "downbeat"], default="beat", help="Musical grid to snap to (default: beat)")
    parser.add_argument("--max-shift", type=float, default=0.25, help="Max allowed shift in seconds for .srt cues (default: 0.25)")
    parser.add_argument("--bars-per-line", type=int, default=1, help="Plain .txt spacing step in snap-grid points: bars per line with --snap downbeat, beats per line with --snap beat, half-beats per line with --snap half-beat (default: 1)")
    parser.add_argument("--out", "-o", required=True, help="Output synced cues JSON path")
    parser.add_argument("--out-srt", help="Optional output snapped .srt path")
    args = parser.parse_args()

    beats_p = Path(args.beats)
    lyrics_p = Path(args.lyrics)
    if not beats_p.exists() or not lyrics_p.exists():
        print("Error: --beats and --lyrics files must exist.", file=sys.stderr)
        sys.exit(2)

    choreo = json.loads(beats_p.read_text(encoding="utf-8"))
    mode, lyrics = load_lyrics(lyrics_p)
    try:
        synced = snap_lyrics_to_beats(choreo, mode, lyrics, snap=args.snap, max_shift_s=args.max_shift, bars_per_line=args.bars_per_line)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(2)

    out_p = Path(args.out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps({"version": "1.1.0", "snap": args.snap, "meta": choreo["meta"], "lines": synced}, indent=2) + "\n", encoding="utf-8")

    if args.out_srt:
        write_srt(synced, Path(args.out_srt))
    print(f"Synced {len(synced)} lyric cues ({mode} -> {args.snap} grid) -> {out_p}")


if __name__ == "__main__":
    main()
