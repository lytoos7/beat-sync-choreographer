#!/usr/bin/env python3
"""
Zero-dependency rhythmic test track generator for Beat-Sync Choreographer.
Synthesizes a 4-section musical WAV (calm intro -> snare build -> heavy kick/snare/hi-hat drop -> outro)
at any exact BPM so you can verify BPM accuracy, beat alignment, and drop detection locally or in CI.
"""

import argparse
import math
import random
import struct
import wave
from pathlib import Path


def generate_beat_wav(out_path: Path, bpm: float = 128.0, bars: int = 12, sample_rate: int = 22050, stereo: bool = False) -> dict:
    beat_dur = 60.0 / bpm
    total_beats = bars * 4
    dur = total_beats * beat_dur
    n = int(round(dur * sample_rate))
    channels = 2 if stereo else 1
    buf = bytearray(n * 2 * channels)

    rng = random.Random(int(round(bpm * 17)))
    noise = [rng.uniform(-1.0, 1.0) for _ in range(4096)]

    drop_bar = max(2, bars // 3)
    outro_bar = max(drop_bar + 2, bars - 2)
    build_bar = drop_bar - 1

    for i in range(n):
        t = i / sample_rate
        beat_pos = t / beat_dur
        beat_idx = int(beat_pos)
        bar_idx = beat_idx // 4
        beat_in_bar = beat_idx % 4
        dt = (beat_pos - beat_idx) * beat_dur

        pad_gain = 0.07 if (bar_idx < drop_bar or bar_idx >= outro_bar) else 0.13
        val = pad_gain * math.sin(2.0 * math.pi * 110.0 * t)
        val += (pad_gain * 0.55) * math.sin(2.0 * math.pi * 164.81 * t)

        if bar_idx < build_bar:
            # Calm intro pulse
            if dt < 0.06:
                val += 0.22 * math.exp(-dt * 45.0) * math.sin(2.0 * math.pi * 90.0 * dt)
        elif bar_idx == build_bar:
            # Rising 8th-note snare build
            half_dt = dt % (beat_dur / 2.0)
            if half_dt < 0.05:
                prog = (beat_pos - build_bar * 4.0) / 4.0
                ramp = 0.24 + 0.44 * max(0.0, min(1.0, prog))
                val += ramp * math.exp(-half_dt * 60.0) * noise[i & 4095]
        elif drop_bar <= bar_idx < outro_bar:
            # Heavy 4-on-the-floor kick drum (143Hz -> 48Hz pitch sweep)
            if dt < 0.14:
                freq = 48.0 + 95.0 * math.exp(-dt * 32.0)
                val += 0.68 * math.exp(-dt * 20.0) * math.sin(2.0 * math.pi * freq * dt)
            # Punchy snare on beats 2 & 4 (0-indexed 1 & 3)
            if beat_in_bar in (1, 3) and dt < 0.10:
                val += 0.45 * math.exp(-dt * 38.0) * (0.65 * noise[i & 4095] + 0.35 * math.sin(2.0 * math.pi * 195.0 * dt))
            # Off-beat hi-hat
            off_dt = dt - beat_dur / 2.0
            if 0.0 <= off_dt < 0.03:
                val += 0.18 * math.exp(-off_dt * 110.0) * noise[(i * 3) & 4095]
        else:
            # Gentle outro fade
            fade = max(0.0, 1.0 - (bar_idx - outro_bar + beat_in_bar / 4.0) / float(max(1, bars - outro_bar)))
            if dt < 0.08:
                val += 0.18 * fade * math.exp(-dt * 40.0) * math.sin(2.0 * math.pi * 80.0 * dt)

        val = max(-0.96, min(0.96, val))
        s16 = int(val * 32767)
        if stereo:
            off = i * 4
            struct.pack_into("<hh", buf, off, s16, s16)
        else:
            struct.pack_into("<h", buf, i * 2, s16)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(buf)

    return {
        "bpm": bpm,
        "bars": bars,
        "duration_s": round(dur, 3),
        "expected_drop_s": round(drop_bar * 4 * beat_dur, 4),
    }


def main():
    parser = argparse.ArgumentParser(description="Generate a synthetic multi-section rhythmic WAV track.")
    parser.add_argument("--bpm", type=float, default=128.0, help="Exact BPM (default: 128)")
    parser.add_argument("--bars", type=int, default=12, help="Number of 4/4 bars (default: 12)")
    parser.add_argument("--stereo", action="store_true", help="Write 2-channel stereo WAV")
    parser.add_argument("--out", "-o", required=True, help="Output .wav path")
    args = parser.parse_args()

    info = generate_beat_wav(Path(args.out), bpm=args.bpm, bars=args.bars, stereo=args.stereo)
    print(f"Generated {info['bpm']} BPM WAV ({info['duration_s']}s, drop @ {info['expected_drop_s']}s) -> {args.out}")


if __name__ == "__main__":
    main()
