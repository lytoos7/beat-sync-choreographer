#!/usr/bin/env python3
"""
beat_analyzer.py (v1.0.2): Zero-dependency local DSP audio analyzer for
BPM estimation, octave disambiguation, adaptive phase-locked beat tracking,
downbeat alignment (3/4, 4/4, 6/8), silence gating, dynamic-contrast sectioning,
beat-drop detection, and camera choreography generation.

Supports .wav natively via Python stdlib (8/16/24/32-bit PCM, mono/stereo),
and .mp3/.m4a/.aac/.flac/.ogg/.mp4 via FFmpeg PCM pipe.
"""

from array import array
import json
import math
import shutil
import struct
import subprocess
import wave
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent
PRESETS_PATH = _SCRIPTS_DIR.parent / "references" / "choreography-presets.json"
_BUNDLED_PRESETS_PATH = _SCRIPTS_DIR / "choreography-presets.json"
ANALYSIS_SR = 22050
WIN_SIZE = 512  # ~23.2ms overlapping RMS window (eliminates low-frequency bass/pad aliasing)
HOP_SIZE = 128  # ~5.805ms hop at 22050Hz (172.27 envelope frames/sec) for high-tempo precision
SILENCE_RMS_THRESHOLD = 0.0025  # ~ -52 dBFS


def load_presets(path: Path = PRESETS_PATH) -> dict[str, dict[str, Any]]:
    if not path.exists() and _BUNDLED_PRESETS_PATH.exists():
        path = _BUNDLED_PRESETS_PATH
    data = json.loads(path.read_text(encoding="utf-8"))
    return data["presets"]


def _downsample_linear(samples: list[float], src_sr: int, dst_sr: int) -> list[float]:
    if src_sr == dst_sr or not samples:
        return samples
    ratio = src_sr / float(dst_sr)
    n_out = max(1, int(round(len(samples) / ratio)))
    out = [0.0] * n_out
    last_idx = len(samples) - 1
    for i in range(n_out):
        pos = i * ratio
        i0 = int(pos)
        if i0 >= last_idx:
            out[i] = samples[last_idx]
        else:
            frac = pos - i0
            out[i] = samples[i0] * (1.0 - frac) + samples[i0 + 1] * frac
    return out


def _load_wav_float_mono(path: Path, target_sr: int = ANALYSIS_SR) -> tuple[list[float], int, float]:
    """Decode a WAV file the stdlib `wave` module rejects (e.g. IEEE float, format tag 3).

    Parses the RIFF chunks manually and decodes 32/64-bit IEEE float samples
    (including WAVE_FORMAT_EXTENSIBLE files whose SubFormat is float).
    """
    raw_file = path.read_bytes()
    if len(raw_file) < 44 or raw_file[0:4] != b"RIFF" or raw_file[8:12] != b"WAVE":
        raise ValueError(f"Unsupported or corrupt WAV file '{path}': not a RIFF/WAVE file.")
    fmt: tuple[int, int, int, int] | None = None
    data: bytes | None = None
    off = 12
    while off + 8 <= len(raw_file):
        chunk_id = raw_file[off:off + 4]
        chunk_size = struct.unpack_from("<I", raw_file, off + 4)[0]
        body = raw_file[off + 8:off + 8 + chunk_size]
        if chunk_id == b"fmt " and len(body) >= 16:
            tag, channels, src_sr, _br, _ba, bits = struct.unpack_from("<HHIIHH", body, 0)
            if tag == 0xFFFE and len(body) >= 40:  # WAVE_FORMAT_EXTENSIBLE: real tag is in SubFormat GUID
                tag = struct.unpack_from("<H", body, 24)[0]
            fmt = (tag, channels, src_sr, bits)
        elif chunk_id == b"data":
            data = body
        off += 8 + chunk_size + (chunk_size % 2)
    if fmt is None or data is None:
        raise ValueError(f"Unsupported or corrupt WAV file '{path}': missing fmt/data chunk.")
    tag, n_channels, src_sr, bits = fmt
    if tag != 3:
        raise ValueError(f"Unsupported WAV audio format tag {tag} in '{path}' (only PCM via `wave` or IEEE float).")
    if src_sr <= 0 or n_channels <= 0:
        raise ValueError(f"Unsupported or corrupt WAV file '{path}': bad sample rate/channel count.")
    if bits == 32:
        arr = array("f")
    elif bits == 64:
        arr = array("d")
    else:
        raise ValueError(f"Unsupported IEEE float WAV bit depth: {bits}-bit.")
    item = arr.itemsize
    n_vals = (len(data) // item // n_channels) * n_channels
    arr.frombytes(data[:n_vals * item])
    if n_channels == 1:
        mono = [float(v) for v in arr]
    else:
        mono = [sum(arr[i:i + n_channels]) / n_channels for i in range(0, len(arr) - n_channels + 1, n_channels)]
    if not mono:
        raise ValueError(f"WAV file '{path}' contains zero audio frames.")
    duration_s = (len(arr) / n_channels) / float(src_sr)
    if src_sr != target_sr:
        mono = _downsample_linear(mono, src_sr, target_sr)
    return mono, target_sr, duration_s


def _decode_via_ffmpeg(path: Path, target_sr: int) -> tuple[list[float], int, float]:
    """Decode any audio file to mono float samples through FFmpeg's PCM pipe."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError(
            f"FFmpeg is required to decode '{path.suffix}' files. "
            "Install FFmpeg on PATH or convert your audio to uncompressed .wav."
        )
    proc = subprocess.run(
        [ffmpeg, "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(target_sr), "-f", "s16le", "pipe:1"],
        capture_output=True,
    )
    if proc.returncode != 0 or not proc.stdout:
        err = proc.stderr.decode("utf-8", errors="ignore").strip()
        raise RuntimeError(f"FFmpeg failed to decode '{path}': {err or 'empty output'}")
    arr = array("h")
    arr.frombytes(proc.stdout[: (len(proc.stdout) // 2) * 2])
    if not arr:
        raise ValueError(f"No audio samples decoded from '{path}'.")
    inv = 1.0 / 32768.0
    mono = [v * inv for v in arr]
    return mono, target_sr, len(mono) / float(target_sr)


def load_wav_mono(path: Path, target_sr: int = ANALYSIS_SR) -> tuple[list[float], int, float]:
    """Read uncompressed PCM WAV natively using Python stdlib only."""
    try:
        with wave.open(str(path), "rb") as wf:
            n_channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            src_sr = wf.getframerate()
            n_frames = wf.getnframes()
            raw = wf.readframes(n_frames)
    except wave.Error as exc:
        # IEEE float WAVs (format tag 3, common DAW/NLE export) are rejected by
        # the stdlib wave module: decode them manually, then via FFmpeg.
        try:
            return _load_wav_float_mono(path, target_sr=target_sr)
        except ValueError:
            pass
        try:
            return _decode_via_ffmpeg(path, target_sr)
        except RuntimeError:
            raise ValueError(f"Unsupported or corrupt WAV file '{path}': {exc}") from exc

    if n_frames == 0 or src_sr <= 0:
        raise ValueError(f"WAV file '{path}' contains zero audio frames.")

    duration_s = n_frames / float(src_sr)
    mono: list[float]

    if sampwidth == 2:
        arr = array("h")
        arr.frombytes(raw)
        if n_channels == 1:
            inv = 1.0 / 32768.0
            mono = [s * inv for s in arr]
        else:
            inv = 1.0 / (32768.0 * n_channels)
            mono = [sum(arr[i:i + n_channels]) * inv for i in range(0, len(arr) - n_channels + 1, n_channels)]
    elif sampwidth == 1:
        inv = 1.0 / (128.0 * n_channels)
        mono = [sum((b - 128) for b in raw[i:i + n_channels]) * inv for i in range(0, len(raw) - n_channels + 1, n_channels)]
    elif sampwidth == 3:
        inv = 1.0 / (8388608.0 * n_channels)
        stride = 3 * n_channels
        mono = []
        for i in range(0, len(raw) - stride + 1, stride):
            acc = 0.0
            for c in range(n_channels):
                off = i + c * 3
                val = raw[off] | (raw[off + 1] << 8) | (raw[off + 2] << 16)
                if val & 0x800000:
                    val -= 0x1000000
                acc += val
            mono.append(acc * inv)
    elif sampwidth == 4:
        arr32 = array("i")
        arr32.frombytes(raw)
        inv = 1.0 / (2147483648.0 * n_channels)
        if n_channels == 1:
            mono = [s * inv for s in arr32]
        else:
            mono = [sum(arr32[i:i + n_channels]) * inv for i in range(0, len(arr32) - n_channels + 1, n_channels)]
    else:
        raise ValueError(f"Unsupported WAV sample width: {sampwidth * 8}-bit.")

    if src_sr != target_sr:
        mono = _downsample_linear(mono, src_sr, target_sr)
    return mono, target_sr, duration_s


def load_audio_mono(path: Path, target_sr: int = ANALYSIS_SR) -> tuple[list[float], int, float]:
    """Load mono float samples (-1.0..1.0). Reads .wav natively; uses FFmpeg for compressed formats."""
    if not path.exists():
        raise FileNotFoundError(f"Audio file not found: {path}")

    if path.suffix.lower() == ".wav":
        return load_wav_mono(path, target_sr=target_sr)

    return _decode_via_ffmpeg(path, target_sr)


def compute_dual_band_envelopes(
    samples: list[float],
    sr: int = ANALYSIS_SR,
    hop: int = HOP_SIZE,
    win_size: int = WIN_SIZE,
) -> dict[str, Any]:
    """
    Compute full-band RMS, low-pass bass (<180Hz) RMS, and positive onset strength
    using an overlapping 23.2ms window (WIN_SIZE=512) at 5.8ms resolution (HOP_SIZE=128).
    Decoupling window size from hop size eliminates low-frequency aliasing while
    preserving crisp sub-6ms beat timing precision.
    """
    n = len(samples)
    if n < hop:
        return {
            "onset": [0.0], "onset_smooth": [0.0], "energy": [0.0],
            "bass_flux": [0.0], "rms_full": [0.0], "peak_rms": 0.0,
            "active_duration_s": 0.0, "is_silent": True, "env_fps": sr / float(hop),
        }

    # First-order low-pass filter at 180Hz to isolate kick/sub-bass energy
    dt = 1.0 / float(sr)
    rc = 1.0 / (2.0 * math.pi * 180.0)
    lp_alpha = dt / (rc + dt)

    # Accumulate squared-energy prefix sums in hop-sized blocks for fast O(N) overlapping RMS
    n_hops = n // hop
    win_hops = max(1, win_size // hop)  # 4 hops = 512 samples
    blk_f = [0.0] * (n_hops + 1)
    blk_b = [0.0] * (n_hops + 1)
    blk_h = [0.0] * (n_hops + 1)

    lp_state = 0.0
    acc_f = 0.0
    acc_b = 0.0
    acc_h = 0.0
    for h_idx in range(n_hops):
        start = h_idx * hop
        end = start + hop
        sf = 0.0
        sb = 0.0
        sh = 0.0
        for s in samples[start:end]:
            lp_state += lp_alpha * (s - lp_state)
            hi = s - lp_state
            sf += s * s
            sb += lp_state * lp_state
            sh += hi * hi
        acc_f += sf
        acc_b += sb
        acc_h += sh
        blk_f[h_idx + 1] = acc_f
        blk_b[h_idx + 1] = acc_b
        blk_h[h_idx + 1] = acc_h

    rms_full = [0.0] * n_hops
    rms_bass = [0.0] * n_hops
    rms_high = [0.0] * n_hops

    for i in range(n_hops):
        j_start = max(0, i - win_hops + 1)
        j_end = i + 1
        denom = float((j_end - j_start) * hop)
        rms_full[i] = math.sqrt(max(0.0, blk_f[j_end] - blk_f[j_start]) / denom)
        rms_bass[i] = math.sqrt(max(0.0, blk_b[j_end] - blk_b[j_start]) / denom)
        rms_high[i] = math.sqrt(max(0.0, blk_h[j_end] - blk_h[j_start]) / denom)

    # Positive log-compressed flux starting from implicit silent pre-frame (prev=0.0)
    def pos_flux(env: list[float]) -> list[float]:
        out = [0.0] * len(env)
        prev = 0.0
        for i, v in enumerate(env):
            cur = math.log1p(12.0 * v)
            diff = cur - prev
            out[i] = diff if diff > 0.0 else 0.0
            prev = cur
        return out

    flux_bass = pos_flux(rms_bass)
    flux_high = pos_flux(rms_high)
    flux_full = pos_flux(rms_full)

    raw_onset = [0.46 * flux_bass[i] + 0.36 * flux_high[i] + 0.18 * flux_full[i] for i in range(n_hops)]

    # Adaptive local moving average subtraction (~350ms window)
    win = max(5, int(round(0.35 * (sr / hop))))
    prefix = [0.0] * (n_hops + 1)
    for i, v in enumerate(raw_onset):
        prefix[i + 1] = prefix[i] + v

    onset = [0.0] * n_hops
    for i in range(n_hops):
        lo = max(0, i - win)
        hi = min(n_hops, i + win + 1)
        mean = (prefix[hi] - prefix[lo]) / float(hi - lo)
        val = raw_onset[i] - mean * 0.85
        onset[i] = val if val > 0.0 else 0.0

    peak_rms = max(rms_full) if rms_full else 0.0
    env_fps = sr / float(hop)
    active_hops = sum(1 for v in rms_full if v >= SILENCE_RMS_THRESHOLD)
    active_duration_s = active_hops / env_fps
    is_silent = (peak_rms < SILENCE_RMS_THRESHOLD) or (active_duration_s < 0.5)

    max_o = max(onset) if onset else 1.0
    if max_o > 1e-9:
        onset = [v / max_o for v in onset]

    # Mild 5-bin Gaussian-like smoothing on onset for lag autocorrelation (handles fractional BPM periods cleanly)
    onset_smooth = [0.0] * n_hops
    for i in range(n_hops):
        v = 0.40 * onset[i]
        if i - 1 >= 0:
            v += 0.22 * onset[i - 1]
        if i + 1 < n_hops:
            v += 0.22 * onset[i + 1]
        if i - 2 >= 0:
            v += 0.08 * onset[i - 2]
        if i + 2 < n_hops:
            v += 0.08 * onset[i + 2]
        onset_smooth[i] = v

    max_r = peak_rms if peak_rms > 1e-9 else 1.0
    norm_energy = [v / max_r for v in rms_full] if peak_rms > 1e-9 else [0.0] * n_hops

    max_b = max(flux_bass) if flux_bass else 1.0
    norm_bass_flux = [v / max_b for v in flux_bass] if max_b > 1e-9 else [0.0] * n_hops

    return {
        "onset": onset,
        "onset_smooth": onset_smooth,
        "energy": norm_energy,
        "bass_flux": norm_bass_flux,
        "rms_full": rms_full,
        "peak_rms": peak_rms,
        "active_duration_s": active_duration_s,
        "is_silent": is_silent,
        "env_fps": env_fps,
    }


def _autocorr_at_lag(seq: list[float], lag: int, stride: int = 1) -> float:
    n = len(seq)
    if lag <= 0 or lag >= n:
        return 0.0
    limit = n - lag
    s = 0.0
    count = 0
    for i in range(0, limit, stride):
        s += seq[i] * seq[i + lag]
        count += 1
    return s / float(max(1, count))


def _disambiguate_tempo_octave(
    onset: list[float],
    bass_flux: list[float],
    energy: list[float],
    env_fps: float,
    cand_bpm: float,
    min_bpm: float,
    scores: dict[int, float],
) -> tuple[float, bool]:
    """
    Detect double-time lock (e.g., 81 BPM acoustic 8th-note strums detected as 162 BPM)
    by testing whether alternating even/odd subdivisions form a consistent strong-weak
    metrical pattern, while leaving true 140-144 BPM 4-on-the-floor tracks untouched.
    Returns (resolved_bpm, was_octave_corrected).
    """
    half_bpm = cand_bpm / 2.0
    if cand_bpm < 130.0 or half_bpm < min_bpm:
        return cand_bpm, False

    period_env = (60.0 / cand_bpm) * env_fps
    n = len(onset)
    if period_env < 4.0 or n < int(period_env * 8):
        return cand_bpm, False

    # Find best phase for fast candidate grid
    n_phases = max(24, int(round(period_env)))
    best_phase = 0.0
    best_sc = -1.0
    for p_idx in range(n_phases):
        ph = (p_idx / float(n_phases)) * period_env
        pos = ph
        sc = 0.0
        while pos < n:
            idx = int(round(pos))
            if 0 <= idx < n:
                lo = max(0, idx - 1)
                hi = min(n, idx + 2)
                sc += max(onset[lo:hi])
            pos += period_env
        if sc > best_sc:
            best_sc = sc
            best_phase = ph

    # Sample onset & bass strength across 4-step metrical positions (0, 1, 2, 3) on fast grid
    mod_onset = [[], [], [], []]
    mod_bass = [[], [], [], []]
    pos = best_phase
    step = 0
    snap = max(1, int(round(0.025 * env_fps)))
    while pos < n:
        c = int(round(pos))
        lo = max(0, c - snap)
        hi = min(n, c + snap + 1)
        if lo < hi:
            o_pk = max(onset[lo:hi])
            b_pk = max(bass_flux[lo:hi])
            mod_onset[step % 4].append(o_pk)
            mod_bass[step % 4].append(b_pk)
        step += 1
        pos += period_env

    if any(len(lst) < 3 for lst in mod_onset):
        return cand_bpm, False

    m_o = [sum(lst) / len(lst) for lst in mod_onset]
    m_b = [sum(lst) / len(lst) for lst in mod_bass]

    # True 8th-note double-time pattern has BOTH even positions (0, 2) stronger than BOTH odd (1, 3),
    # or vice-versa — distinguishing it from a 4/4 bar accent [LOUD, med, med, med] where beat 0 != beat 2!
    even_beats_stronger = min(m_o[0], m_o[2]) > max(m_o[1], m_o[3]) * 1.12
    odd_beats_stronger = min(m_o[1], m_o[3]) > max(m_o[0], m_o[2]) * 1.12
    even_bass_stronger = min(m_b[0], m_b[2]) > max(m_b[1], m_b[3]) * 1.25
    odd_bass_stronger = min(m_b[1], m_b[3]) > max(m_b[0], m_b[2]) * 1.25

    strong_alternation = even_beats_stronger or odd_beats_stronger or even_bass_stronger or odd_bass_stronger

    # Also check onset autocorrelation support at 2x lag (half-time period)
    fast_lag = int(round(period_env))
    half_lag = int(round(period_env * 2.0))
    ac_fast = scores.get(fast_lag, _autocorr_at_lag(onset, fast_lag))
    ac_half = scores.get(half_lag, _autocorr_at_lag(onset, half_lag))

    # For acoustic/ballad tracks above 148 BPM, strong alternation + solid 2x-lag autocorrelation -> halve tempo!
    if strong_alternation and ac_half >= ac_fast * 0.88:
        return round(half_bpm, 2), True

    # Extra guard: very high tempo (>= 152 BPM) where bass periodicity at 2x lag strongly beats 1x lag
    if cand_bpm >= 152.0:
        b_fast = _autocorr_at_lag(bass_flux, fast_lag, stride=2)
        b_half = _autocorr_at_lag(bass_flux, half_lag, stride=2)
        if b_half > b_fast * 1.18 and ac_half >= ac_fast * 0.82:
            return round(half_bpm, 2), True

    return cand_bpm, False


def estimate_bpm(
    onset: list[float],
    bass_flux: list[float],
    energy: list[float],
    env_fps: float,
    min_bpm: float = 65.0,
    max_bpm: float = 180.0,
) -> tuple[float, float, bool]:
    """
    Estimate tempo (BPM), confidence (0..1), and whether octave disambiguation fired.
    Uses lag autocorrelation with sub-frame parabolic interpolation and octave disambiguation.
    """
    if min_bpm <= 0 or max_bpm <= 0:
        raise ValueError(f"BPM bounds must be positive (got min_bpm={min_bpm}, max_bpm={max_bpm}).")
    if min_bpm >= max_bpm:
        raise ValueError(f"min_bpm ({min_bpm}) must be lower than max_bpm ({max_bpm}).")
    n = len(onset)
    if n < 30:
        return 120.0, 0.0, False

    min_lag = max(8, int(round(env_fps * 60.0 / max_bpm)))
    max_lag = min(n // 2, int(round(env_fps * 60.0 / min_bpm)))
    if max_lag <= min_lag:
        return 120.0, 0.0, False

    # Keep autocorrelation fast even on 3-5 minute tracks via light stride when n > 12000
    stride = 1 if n <= 12000 else max(2, n // 10000)

    scores: dict[int, float] = {}
    for lag in range(min_lag, max_lag + 1):
        scores[lag] = _autocorr_at_lag(onset, lag, stride=stride)

    weighted: dict[int, float] = {}
    for lag, sc in scores.items():
        bpm = 60.0 * env_fps / float(lag)
        log_dist = math.log2(bpm / 116.0)
        prior = math.exp(-0.5 * (log_dist / 0.58) ** 2)
        harm = scores.get(lag * 2, 0.0) * 0.24
        weighted[lag] = (sc + harm) * (0.74 + 0.26 * prior)

    best_lag = max(weighted, key=lambda k: weighted[k])
    best_val = weighted[best_lag]
    avg_val = sum(weighted.values()) / float(max(1, len(weighted)))

    # Refine at full stride=1 around best_lag for crisp parabolic interpolation
    local_scores = {}
    for l_cand in range(max(min_lag, best_lag - 2), min(max_lag, best_lag + 2) + 1):
        local_scores[l_cand] = _autocorr_at_lag(onset, l_cand, stride=1)
    best_lag = max(local_scores, key=lambda k: local_scores[k])

    refined_lag = float(best_lag)
    if (best_lag - 1) in local_scores and (best_lag + 1) in local_scores:
        y0, y1, y2 = local_scores[best_lag - 1], local_scores[best_lag], local_scores[best_lag + 1]
        denom = (y0 - 2.0 * y1 + y2)
        if abs(denom) > 1e-12:
            delta = 0.5 * (y0 - y2) / denom
            if -0.6 <= delta <= 0.6:
                refined_lag = best_lag + delta

    raw_bpm = round(60.0 * env_fps / refined_lag, 2)
    final_bpm, octave_fixed = _disambiguate_tempo_octave(
        onset, bass_flux, energy, env_fps, raw_bpm, min_bpm=min_bpm, scores=scores
    )

    ratio = best_val / max(1e-9, avg_val)
    confidence = max(0.0, min(1.0, (ratio - 1.0) / 3.5))
    return final_bpm, round(confidence, 3), octave_fixed


def track_beats(
    onset: list[float],
    bass_flux: list[float],
    energy: list[float],
    rms_full: list[float],
    env_fps: float,
    bpm: float,
    duration_s: float,
    fps: float = 30.0,
    beats_per_bar: int = 4,
) -> list[dict[str, Any]]:
    """
    Adaptive phase-locked beat tracker:
    - Finds optimal global phase offset in [0, period_env) including t=0.00s.
    - Tracks beats forward with gentle phase-lock correction (tolerates ±3.5% tempo
      breathing & prevents cumulative drift or ghost beats at high tempos like 140 BPM).
    - Prunes ghost beats in silent lead-in/lead-out stretches.
    - Aligns bar downbeats with a 12% hysteresis tie-breaker toward beat 0.
    """
    period_env = (60.0 / bpm) * env_fps
    n = len(onset)
    if period_env < 4.0 or n < 8:
        return []

    # 1. Global phase search in [0, period_env)
    n_phases = max(32, int(round(period_env * 2)))
    best_phase = 0.0
    best_phase_score = -1.0
    phase_kernel = max(1, int(round(0.014 * env_fps)))  # ±14ms kernel

    for p_idx in range(n_phases):
        phase = (p_idx / float(n_phases)) * period_env
        pos = phase
        sc = 0.0
        while pos < n:
            idx = int(round(pos))
            if 0 <= idx < n:
                lo = max(0, idx - phase_kernel)
                hi = min(n, idx + phase_kernel + 1)
                sc += max(onset[lo:hi])
            pos += period_env
        # Slight tie-breaker favoring earlier start phase near t=0 when scores tie
        if sc > best_phase_score + 1e-6:
            best_phase_score = sc
            best_phase = phase

    # If best_phase sits within 25ms of period_env, wrap to 0.0 so a beat at t=0.000s is never missed!
    if (period_env - best_phase) <= 0.025 * env_fps and onset[0] > 0.15:
        best_phase = 0.0

    # 2. Adaptive phase-locked tracking forward
    snap_rad = max(2, int(round(min(0.042, 0.18 * (60.0 / bpm)) * env_fps)))
    min_ibi = 0.72 * period_env
    cur_period = period_env
    min_period = period_env * 0.94
    max_period = period_env * 1.06

    raw_beats: list[dict[str, Any]] = []
    pos = best_phase
    last_beat_idx = -10**9

    while pos < n:
        c_idx = int(round(pos))
        if c_idx >= n:
            break
        lo = max(0, c_idx - snap_rad)
        hi = min(n - 1, c_idx + snap_rad)
        best_i = c_idx
        best_o = -1.0
        for j in range(lo, hi + 1):
            dist_pen = 1.0 - 0.18 * (abs(j - c_idx) / float(snap_rad + 1))
            val = onset[j] * dist_pen
            if val > best_o:
                best_o = val
                best_i = j

        # Guard against double-triggering on the same beat
        if (best_i - last_beat_idx) < min_ibi:
            pos += cur_period
            continue

        # Check local audio activity (prevent ghost beats in dead silence lead-in/out)
        r_lo = max(0, best_i - 3)
        r_hi = min(n, best_i + 12)
        local_rms = max(rms_full[r_lo:r_hi]) if r_hi > r_lo else 0.0
        t_s = best_i / env_fps

        if t_s <= duration_s + 1e-4 and (local_rms >= SILENCE_RMS_THRESHOLD or onset[best_i] >= 0.06):
            e_lo = max(0, best_i - 2)
            e_hi = min(n, best_i + 14)
            loc_e = sum(energy[e_lo:e_hi]) / float(max(1, e_hi - e_lo))
            b_lo = max(0, best_i - 2)
            b_hi = min(n, best_i + 3)
            bass_val = max(bass_flux[b_lo:b_hi])

            raw_beats.append({
                "time_s": round(t_s, 4),
                "frame": int(round(t_s * fps)),
                "strength": round(onset[best_i], 3),
                "bass_strength": round(bass_val, 3),
                "bass_hit": bass_val >= 0.28,
                "energy": round(loc_e, 3),
            })

            # Gentle PLL phase & tempo correction when beat transient is clear
            if onset[best_i] >= 0.12:
                if last_beat_idx >= 0:
                    obs_ibi = float(best_i - last_beat_idx)
                    if min_period <= obs_ibi <= max_period:
                        cur_period = cur_period * 0.75 + obs_ibi * 0.25
                pos = (best_i * 0.70 + pos * 0.30) + cur_period
            else:
                pos += cur_period

            last_beat_idx = best_i
        else:
            pos += cur_period

    # 3. Downbeat alignment with 12% hysteresis tie-breaker favoring beat 0!
    bpb = max(2, int(beats_per_bar))
    if len(raw_beats) >= bpb:
        mod_sums = [0.0] * bpb
        mod_cnts = [0] * bpb
        for idx, b in enumerate(raw_beats):
            m = idx % bpb
            mod_sums[m] += b["bass_strength"] * 1.25 + b["strength"] + b["energy"] * 0.35
            mod_cnts[m] += 1
        mod_avgs = [mod_sums[m] / float(max(1, mod_cnts[m])) for m in range(bpb)]
        best_mod = max(range(bpb), key=lambda m: mod_avgs[m])
        # Only shift downbeat away from beat 0 when another phase clearly dominates (>12% stronger)
        downbeat_mod = best_mod if (mod_avgs[best_mod] > mod_avgs[0] * 1.12) else 0
    else:
        downbeat_mod = 0

    for idx, b in enumerate(raw_beats):
        shifted = idx - downbeat_mod
        beat_in_bar = (shifted % bpb) + 1
        bar = (shifted // bpb) + 1 if shifted >= 0 else 0
        b["index"] = idx
        b["bar"] = bar
        b["beat_in_bar"] = beat_in_bar
        b["is_downbeat"] = (beat_in_bar == 1)

    return raw_beats


def detect_sections_and_drops(
    beats: list[dict[str, Any]],
    energy: list[float],
    env_fps: float,
    duration_s: float,
    fps: float = 30.0,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Segment track into energy phases (calm, build, drop, outro, or steady for flat-dynamic tracks)
    and pinpoint beat drops only when genuine dynamic contrast exists.
    """
    if not beats or not energy:
        return [], []

    beat_e = [b["energy"] for b in beats]
    max_e = max(beat_e) if beat_e else 1.0
    rel_e = [e / max_e for e in beat_e] if max_e > 1e-6 else [0.0] * len(beat_e)

    # Dynamic contrast check on 4-beat bar-smoothed energy:
    # flat metronomes (even with beat-1 accents) have zero bar-to-bar contrast -> "steady"!
    n_b = len(rel_e)
    bar_e = []
    for i in range(n_b):
        lo = max(0, i - 1)
        hi = min(n_b, i + 3)
        bar_e.append(sum(rel_e[lo:hi]) / float(hi - lo))
    sorted_bar = sorted(bar_e)
    p15 = sorted_bar[int(0.15 * (n_b - 1))]
    p90 = sorted_bar[int(0.90 * (n_b - 1))]
    dynamic_spread = p90 - p15

    if dynamic_spread < 0.20:
        for b in beats:
            b["section"] = "steady"
        avg_all = sum(beat_e) / float(max(1, n_b))
        return [{
            "label": "steady",
            "start_s": 0.0,
            "end_s": round(duration_s, 3),
            "start_frame": 0,
            "end_frame": int(round(duration_s * fps)),
            "avg_energy": round(avg_all, 3),
        }], []

    labels: list[str] = []
    for i in range(n_b):
        lo = max(0, i - 1)
        hi = min(n_b, i + 3)
        avg_w = sum(rel_e[lo:hi]) / float(hi - lo)
        if avg_w >= 0.62:
            labels.append("drop")
        elif i >= int(n_b * 0.80) and avg_w < 0.48:
            labels.append("outro")
        else:
            fwd_lo = min(n_b, i + 1)
            fwd_hi = min(n_b, i + 6)
            fwd_slice = rel_e[fwd_lo:fwd_hi]
            fwd_max = max(fwd_slice) if fwd_slice else 0.0
            fwd_avg = sum(fwd_slice) / float(len(fwd_slice)) if fwd_slice else 0.0
            if fwd_max >= 0.68 and fwd_avg > avg_w + 0.06 and avg_w >= 0.22:
                labels.append("build")
            elif i >= int(n_b * 0.72) and avg_w < 0.52 and fwd_max < 0.55:
                labels.append("outro")
            else:
                labels.append("calm")

    for i in range(1, n_b - 1):
        if labels[i - 1] == labels[i + 1] and labels[i] != labels[i - 1]:
            labels[i] = labels[i - 1]

    for i, b in enumerate(beats):
        b["section"] = labels[i]

    sections: list[dict[str, Any]] = []
    cur_label = labels[0]
    cur_start_i = 0
    for i in range(1, n_b + 1):
        if i == n_b or labels[i] != cur_label:
            st_s = 0.0 if cur_start_i == 0 else beats[cur_start_i]["time_s"]
            en_s = duration_s if i == n_b else beats[i]["time_s"]
            avg_en = sum(beat_e[cur_start_i:i]) / float(max(1, i - cur_start_i))
            sections.append({
                "label": cur_label,
                "start_s": round(st_s, 3),
                "end_s": round(en_s, 3),
                "start_frame": int(round(st_s * fps)),
                "end_frame": int(round(en_s * fps)),
                "avg_energy": round(avg_en, 3),
            })
            if i < n_b:
                cur_label = labels[i]
                cur_start_i = i

    drops: list[dict[str, Any]] = []
    min_drop_spacing_s = 4.0
    for i in range(2, n_b - 1):
        pre_lo = max(0, i - 4)
        post_hi = min(n_b, i + 4)
        pre_e = sum(rel_e[pre_lo:i]) / float(max(1, i - pre_lo))
        post_e = sum(rel_e[i:post_hi]) / float(max(1, post_hi - i))
        jump = post_e - pre_e

        if jump >= 0.28 and post_e >= 0.65 and rel_e[i] >= 0.58:
            is_local_best = True
            for j in range(max(2, i - 2), min(n_b - 1, i + 3)):
                if j == i:
                    continue
                pj_pre = sum(rel_e[max(0, j - 4):j]) / float(max(1, j - max(0, j - 4)))
                pj_post = sum(rel_e[j:min(n_b, j + 4)]) / float(max(1, min(n_b, j + 4) - j))
                if (pj_post - pj_pre) > jump + 1e-4:
                    is_local_best = False
                    break
            if is_local_best:
                t_s = beats[i]["time_s"]
                if not drops or (t_s - drops[-1]["time_s"]) >= min_drop_spacing_s:
                    drops.append({
                        "time_s": round(t_s, 4),
                        "frame": beats[i]["frame"],
                        "bar": beats[i]["bar"],
                        "beat_index": i,
                        "energy_jump": round(jump, 3),
                        "pre_energy": round(pre_e, 3),
                        "post_energy": round(post_e, 3),
                    })

    return sections, drops


def build_choreography_cues(
    beats: list[dict[str, Any]],
    drops: list[dict[str, Any]],
    preset_name: str = "kinetic-edit",
    beats_per_bar: int = 4,
) -> list[dict[str, Any]]:
    """Compile musical beats & drops into concrete camera/editing cues aligned to bar downbeats."""
    presets = load_presets()
    if preset_name not in presets:
        raise ValueError(f"Unknown preset '{preset_name}'. Available: {sorted(presets.keys())}")
    p = presets[preset_name]
    drop_indices = {d["beat_index"] for d in drops}
    bpb = max(2, int(beats_per_bar))

    # Scale bar-based presets proportionally for non-4/4 meters (e.g. 3/4 waltz),
    # then snap to a bar-aligned interval (a divisor or a multiple of beats_per_bar)
    # so cuts always land on downbeats in any meter, for every preset value.
    def _scale_cut(value: int) -> int:
        if bpb == 4:
            return max(1, int(value))
        scaled = value * bpb / 4.0
        candidates = {d for d in range(1, bpb + 1) if bpb % d == 0}
        candidates |= {bpb * k for k in range(1, 9)}
        return max(1, min(candidates, key=lambda c: (abs(c - scaled), -c)))

    base_cut = _scale_cut(int(p["cut_every_beats"]))
    drop_cut = _scale_cut(int(p["drop_cut_every_beats"]))

    cues: list[dict[str, Any]] = []
    for b in beats:
        idx = b["index"]
        in_drop = (b.get("section") == "drop")
        is_drop_hit = idx in drop_indices
        cut_interval = drop_cut if in_drop else base_cut
        # Align cuts to musical bar/downbeat phase rather than raw 0-based index
        bar_beat_pos = (max(0, b["bar"] - 1) * bpb) + (b["beat_in_bar"] - 1)
        is_scheduled_cut = (b["bar"] >= 1) and (bar_beat_pos % max(1, cut_interval) == 0)

        if is_drop_hit:
            cues.append({
                "time_s": b["time_s"],
                "frame": b["frame"],
                "action": "drop_impact",
                "cut": True,
                "zoom_pulse": float(p["drop_zoom_pulse"]),
                "shake_px": float(p["drop_camera_shake"]),
                "flash": bool(p["flash_on_drop"]),
                "intensity": 1.0,
                "note": f"DROP IMPACT (Bar {b['bar']})",
            })
        elif is_scheduled_cut:
            cues.append({
                "time_s": b["time_s"],
                "frame": b["frame"],
                "action": "cut",
                "cut": True,
                "zoom_pulse": float(p["drop_zoom_pulse"] * 0.65 if in_drop else p["beat_zoom_pulse"]),
                "shake_px": float(p["drop_camera_shake"] * 0.35 if in_drop else 0.0),
                "flash": False,
                "intensity": round(max(0.45, b["strength"]), 3),
                "note": f"Cut on Bar {b['bar']} Beat {b['beat_in_bar']} ({b.get('section', 'calm')})",
            })
        elif b["strength"] >= 0.25 or b["bass_hit"]:
            cues.append({
                "time_s": b["time_s"],
                "frame": b["frame"],
                "action": "zoom_pulse",
                "cut": False,
                "zoom_pulse": round(float(p["beat_zoom_pulse"]) * (1.25 if in_drop else 0.85), 4),
                "shake_px": 0.0,
                "flash": False,
                "intensity": round(b["strength"], 3),
                "note": f"Beat pulse (Bar {b['bar']} Beat {b['beat_in_bar']})",
            })
    return cues


def analyze_audio(
    audio_path: Path,
    fps: float = 30.0,
    preset: str = "kinetic-edit",
    min_bpm: float = 65.0,
    max_bpm: float = 180.0,
    bpm_override: float | None = None,
    beats_per_bar: int = 4,
) -> dict[str, Any]:
    """Full end-to-end DSP beat, drop, section, and choreography analysis."""
    if fps <= 0:
        raise ValueError(f"fps must be positive (got {fps}).")
    if min_bpm <= 0 or max_bpm <= 0:
        raise ValueError(f"BPM bounds must be positive (got min_bpm={min_bpm}, max_bpm={max_bpm}).")
    if min_bpm >= max_bpm:
        raise ValueError(f"min_bpm ({min_bpm}) must be lower than max_bpm ({max_bpm}).")
    if bpm_override is not None and bpm_override <= 0:
        raise ValueError(f"bpm_override must be positive (got {bpm_override}).")
    samples, sr, duration_s = load_audio_mono(audio_path, target_sr=ANALYSIS_SR)
    envs = compute_dual_band_envelopes(samples, sr=sr, hop=HOP_SIZE)
    total_frames = int(round(duration_s * fps))
    bpb = max(2, int(beats_per_bar))
    time_sig = "6/8" if bpb == 6 else f"{bpb}/4"

    # Sample energy curve cleanly at 10 Hz
    sample_hz = 10.0
    n_curve = max(1, int(round(duration_s * sample_hz)))
    env_e = envs["energy"]
    env_fps = envs["env_fps"]
    energy_curve = []
    for k in range(n_curve):
        t_k = k / sample_hz
        ei = min(len(env_e) - 1, max(0, int(round(t_k * env_fps))))
        energy_curve.append({"t": round(t_k, 2), "e": round(env_e[ei], 3)})

    # Silence gate: never fabricate fake beats on silent/near-silent files!
    if envs["is_silent"]:
        return {
            "version": "1.0.2",
            "meta": {
                "source_file": audio_path.name,
                "duration_s": round(duration_s, 3),
                "fps": fps,
                "total_frames": total_frames,
                "bpm": 0.0,
                "estimated_bpm": 0.0,
                "bpm_overridden": False,
                "octave_disambiguated": False,
                "bpm_confidence": 0.0,
                "is_silent": True,
                "time_signature": time_sig,
                "beats_per_bar": bpb,
                "preset": preset,
            },
            "beats": [],
            "drops": [],
            "sections": [{
                "label": "silence",
                "start_s": 0.0,
                "end_s": round(duration_s, 3),
                "start_frame": 0,
                "end_frame": total_frames,
                "avg_energy": 0.0,
            }],
            "cues": [],
            "energy_curve_10hz": energy_curve,
        }

    est_bpm, confidence, octave_fixed = estimate_bpm(
        envs["onset_smooth"], envs["bass_flux"], envs["energy"], envs["env_fps"], min_bpm=min_bpm, max_bpm=max_bpm
    )
    final_bpm = round(float(bpm_override), 2) if (bpm_override and bpm_override > 0) else est_bpm
    if bpm_override and bpm_override > 0:
        confidence = 1.0
        octave_fixed = False

    beats = track_beats(
        envs["onset"], envs["bass_flux"], envs["energy"], envs["rms_full"],
        env_fps=envs["env_fps"], bpm=final_bpm, duration_s=duration_s, fps=fps,
        beats_per_bar=bpb,
    )
    sections, drops = detect_sections_and_drops(beats, envs["energy"], envs["env_fps"], duration_s, fps=fps)
    cues = build_choreography_cues(beats, drops, preset_name=preset, beats_per_bar=bpb)

    return {
        "version": "1.0.2",
        "meta": {
            "source_file": audio_path.name,
            "duration_s": round(duration_s, 3),
            "fps": fps,
            "total_frames": total_frames,
            "bpm": final_bpm,
            "estimated_bpm": est_bpm,
            "bpm_overridden": bool(bpm_override and bpm_override > 0),
            "octave_disambiguated": octave_fixed,
            "bpm_confidence": confidence,
            "is_silent": False,
            "time_signature": time_sig,
            "beats_per_bar": bpb,
            "preset": preset,
        },
        "beats": beats,
        "drops": drops,
        "sections": sections,
        "cues": cues,
        "energy_curve_10hz": energy_curve,
    }
