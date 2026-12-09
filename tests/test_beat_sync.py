import csv
import io
import json
import math
import struct
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "skills/beat-sync-choreographer/scripts"
sys.path.insert(0, str(SCRIPTS_DIR))
sys.path.insert(0, str(ROOT / "examples"))

import beat_analyzer as ba
import choreograph as cli
import exporters as exp
import sync_lyrics as syncer
import generate_demo_beat as demo_gen


def _make_click_wav(path: Path, bpm: float, n_beats: int = 36, sr: int = 22050, accent_every: int = 0, drift_pct: float = 0.0) -> list[float]:
    beat_dur = 60.0 / bpm
    beat_times = []
    t_cur = 0.0
    for bi in range(n_beats):
        beat_times.append(t_cur)
        factor = 1.0 + drift_pct * math.sin(2.0 * math.pi * bi / max(8.0, n_beats))
        t_cur += beat_dur * factor
    n = int(round(t_cur * sr))
    buf = bytearray(n * 2)
    for bi, bt in enumerate(beat_times):
        start_i = int(round(bt * sr))
        click_len = int(0.032 * sr)
        is_acc = (accent_every > 0 and bi % accent_every == 0)
        amp = 0.88 if is_acc else 0.52
        freq = 1200.0 if is_acc else 800.0
        for k in range(click_len):
            idx = start_i + k
            if idx >= n:
                break
            dt = k / sr
            val = amp * math.exp(-dt * 88.0) * math.sin(2 * math.pi * freq * dt)
            struct.pack_into("<h", buf, idx * 2, int(max(-0.95, min(0.95, val)) * 32767))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(buf)
    return beat_times


def _make_acoustic_strum_wav(path: Path, bpm: float = 81.0, bars: int = 8, sr: int = 22050):
    bd = 60.0 / bpm
    dur = bars * 4 * bd
    n = int(round(dur * sr))
    buf = bytearray(n * 2)
    for i in range(n):
        t = i / sr
        eighth = t / (bd / 2.0)
        ei = int(eighth)
        dt = (eighth - ei) * (bd / 2.0)
        amp = 0.52 if ei % 2 == 0 else 0.34
        bass = 0.28 * math.exp(-dt * 9.0) * math.sin(2 * math.pi * 110.0 * dt) if (ei % 4 == 0 and dt < 0.25) else 0.0
        strum = amp * math.exp(-dt * 18.0) * (
            0.5 * math.sin(2 * math.pi * 220 * t)
            + 0.3 * math.sin(2 * math.pi * 330 * t)
            + 0.2 * math.sin(2 * math.pi * 440 * t)
        )
        struct.pack_into("<h", buf, i * 2, int(max(-0.95, min(0.95, bass + strum)) * 32767))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(buf)


class TestDSPAccuracyAndRegressions(unittest.TestCase):
    def test_edm_tracks_across_96_128_144_bpm(self):
        with tempfile.TemporaryDirectory() as td:
            for true_bpm in (96.0, 128.0, 144.0):
                wav_p = Path(td) / f"track_{int(true_bpm)}.wav"
                info = demo_gen.generate_beat_wav(wav_p, bpm=true_bpm, bars=12)
                res = ba.analyze_audio(wav_p, fps=30.0, preset="kinetic-edit")
                m = res["meta"]

                self.assertAlmostEqual(m["bpm"], true_bpm, delta=1.0, msg=f"BPM drift at {true_bpm}: got {m['bpm']}")
                self.assertFalse(m["octave_disambiguated"], f"True {true_bpm} BPM EDM must not be halved")
                self.assertGreaterEqual(m["bpm_confidence"], 0.70)

                beat_dur = 60.0 / true_bpm
                errs_ms = [abs(b["time_s"] - round(b["time_s"] / beat_dur) * beat_dur) * 1000.0 for b in res["beats"]]
                self.assertLess(sum(errs_ms) / len(errs_ms), 15.0)

                self.assertGreaterEqual(len(res["drops"]), 1)
                closest_drop_err = min(abs(d["time_s"] - info["expected_drop_s"]) for d in res["drops"])
                self.assertLess(closest_drop_err, 0.05)

                sec_labels = [s["label"] for s in res["sections"]]
                self.assertIn("drop", sec_labels)
                self.assertNotEqual(sec_labels[-1], "build")

    def test_97bpm_uniform_and_accented_click_downbeat_starts_at_zero_and_labels_steady(self):
        """Regression test: 97 BPM click must place downbeat 1 at t=0.0s (not 2.36s) and label 'steady', never 'drop'."""
        with tempfile.TemporaryDirectory() as td:
            for acc in (0, 4):
                p = Path(td) / f"click97_{acc}.wav"
                _make_click_wav(p, bpm=97.0, n_beats=32, accent_every=acc)
                res = ba.analyze_audio(p)
                self.assertAlmostEqual(res["meta"]["bpm"], 97.0, delta=0.5)
                self.assertEqual(len(res["beats"]), 32)
                first_db = next(b for b in res["beats"] if b["is_downbeat"])
                self.assertEqual(first_db["index"], 0)
                self.assertLess(first_db["time_s"], 0.02)
                self.assertEqual([s["label"] for s in res["sections"]], ["steady"])
                self.assertEqual(res["drops"], [])

    def test_140bpm_45beats_zero_ghost_beats_and_low_max_error(self):
        """Regression test: 140 BPM 45-beat track must detect exactly 45 beats with max error < 15ms."""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "click140.wav"
            gt = _make_click_wav(p, bpm=140.0, n_beats=45, accent_every=4)
            res = ba.analyze_audio(p)
            self.assertAlmostEqual(res["meta"]["bpm"], 140.0, delta=0.5)
            self.assertEqual(len(res["beats"]), 45)
            errs_ms = [min(abs(b["time_s"] - g) for g in gt) * 1000.0 for b in res["beats"]]
            self.assertLess(max(errs_ms), 15.0)

    def test_81bpm_acoustic_8th_note_strum_disambiguates_double_time(self):
        """Regression test: 81 BPM acoustic 8th-note strums must resolve to ~81 BPM, not ~162 BPM."""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "acoustic81.wav"
            _make_acoustic_strum_wav(p, bpm=81.0, bars=8)
            res = ba.analyze_audio(p)
            self.assertAlmostEqual(res["meta"]["bpm"], 81.0, delta=1.5)
            self.assertTrue(res["meta"]["octave_disambiguated"])

    def test_15s_silence_returns_zero_beats_and_clean_exports(self):
        """Regression test: 15s silence must return 0 beats, 0 cues, bpm=0.0, section='silence'."""
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            psil = td_p / "silent15.wav"
            with wave.open(str(psil), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(22050)
                wf.writeframes(bytes(15 * 22050 * 2))

            res = ba.analyze_audio(psil)
            self.assertTrue(res["meta"]["is_silent"])
            self.assertEqual(res["meta"]["bpm"], 0.0)
            self.assertEqual(res["meta"]["bpm_confidence"], 0.0)
            self.assertEqual(res["beats"], [])
            self.assertEqual(res["drops"], [])
            self.assertEqual(res["cues"], [])
            self.assertEqual([s["label"] for s in res["sections"]], ["silence"])

            # Verify CLI handles silence across all 5 exporters cleanly
            out_dir = td_p / "silent_out"
            subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "choreograph.py"), str(psil), "--out-dir", str(out_dir)],
                check=True, capture_output=True, text=True,
            )
            self.assertTrue((out_dir / "choreography.json").exists())
            self.assertTrue((out_dir / "beatMap.ts").exists())
            self.assertTrue((out_dir / "markers.edl").exists())

    def test_breathing_human_tempo_tracking(self):
        """Adaptive PLL should follow ±2.5% tempo breathing across 36 beats without drifting."""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "breathing120.wav"
            gt = _make_click_wav(p, bpm=120.0, n_beats=36, accent_every=4, drift_pct=0.025)
            res = ba.analyze_audio(p)
            self.assertEqual(len(res["beats"]), 36)
            errs_ms = [min(abs(b["time_s"] - g) for g in gt) * 1000.0 for b in res["beats"]]
            self.assertLess(max(errs_ms), 15.0)

    def test_3_4_waltz_meter_and_bar_aligned_cuts(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "waltz110.wav"
            _make_click_wav(p, bpm=110.0, n_beats=36, accent_every=3)
            res = ba.analyze_audio(p, beats_per_bar=3, preset="kinetic-edit")
            self.assertEqual(res["meta"]["time_signature"], "3/4")
            dbs = [b["index"] for b in res["beats"] if b["is_downbeat"]]
            self.assertEqual(dbs[:5], [0, 3, 6, 9, 12])
            cut_indices = [b["index"] for b in res["beats"] if any(c["cut"] and c["frame"] == b["frame"] for c in res["cues"])]
            self.assertEqual(cut_indices[:4], [0, 3, 6, 9])

    def test_stereo_wav_and_bpm_override(self):
        with tempfile.TemporaryDirectory() as td:
            wav_p = Path(td) / "stereo.wav"
            demo_gen.generate_beat_wav(wav_p, bpm=120.0, bars=8, stereo=True)
            res = ba.analyze_audio(wav_p, fps=24.0, bpm_override=120.0, preset="lyric-ballad")
            self.assertEqual(res["meta"]["bpm"], 120.0)
            self.assertTrue(res["meta"]["bpm_overridden"])
            self.assertEqual(res["meta"]["fps"], 24.0)
            self.assertGreaterEqual(len(res["beats"]), 30)

    def test_missing_ffmpeg_on_mp3_raises_clear_error(self):
        with tempfile.TemporaryDirectory() as td:
            fake_mp3 = Path(td) / "song.mp3"
            fake_mp3.write_bytes(b"ID3")
            with mock.patch.object(ba.shutil, "which", return_value=None):
                with self.assertRaises(RuntimeError) as ctx:
                    ba.load_audio_mono(fake_mp3)
            self.assertIn("FFmpeg", str(ctx.exception))


class TestMultiFormatExportersAndCLI(unittest.TestCase):
    def test_smpte_timecode_conversion(self):
        self.assertEqual(exp.seconds_to_smpte(0.0, fps=30), "00:00:00:00")
        self.assertEqual(exp.seconds_to_smpte(65.5, fps=30), "00:01:05:15")
        self.assertEqual(exp.seconds_to_smpte(1.25, fps=24), "00:00:01:06")

    def test_all_four_presets_generate_distinct_cue_densities(self):
        with tempfile.TemporaryDirectory() as td:
            wav_p = Path(td) / "demo.wav"
            demo_gen.generate_beat_wav(wav_p, bpm=128.0, bars=12)
            r_trailer = ba.analyze_audio(wav_p, preset="trailer-impact")
            r_doc = ba.analyze_audio(wav_p, preset="subtle-doc")
            cuts_trailer = sum(1 for c in r_trailer["cues"] if c["cut"])
            cuts_doc = sum(1 for c in r_doc["cues"] if c["cut"])
            self.assertGreater(cuts_trailer, cuts_doc)

    def test_cli_exports_all_five_formats_and_visual_plot(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            wav_p = td_p / "demo.wav"
            out_dir = td_p / "exports"
            plot_p = td_p / "beat_map.png"
            demo_gen.generate_beat_wav(wav_p, bpm=128.0, bars=12)

            cmd = [
                sys.executable, str(SCRIPTS_DIR / "choreograph.py"),
                str(wav_p), "--fps", "30", "--preset", "kinetic-edit",
                "--out-dir", str(out_dir), "--formats", "json,remotion,gsap,edl,csv",
            ]
            try:
                import PIL  # noqa: F401
                has_pil = True
                cmd.extend(["--plot", str(plot_p)])
            except ImportError:
                has_pil = False

            subprocess.run(cmd, check=True, capture_output=True, text=True)

            choreo = json.loads((out_dir / "choreography.json").read_text(encoding="utf-8"))
            self.assertEqual(choreo["version"], "1.1.1")
            self.assertGreater(len(choreo["cues"]), 15)

            ts_txt = (out_dir / "beatMap.ts").read_text(encoding="utf-8")
            self.assertIn("export const BPM =", ts_txt)
            self.assertIn("export function getBeatPulse(", ts_txt)

            js_txt = (out_dir / "beatTimeline.js").read_text(encoding="utf-8")
            self.assertIn("export function applyBeatChoreography(", js_txt)

            edl_txt = (out_dir / "markers.edl").read_text(encoding="utf-8")
            self.assertIn("FCM: NON-DROP FRAME", edl_txt)
            self.assertIn("ResolveColorRed", edl_txt)

            rows = list(csv.reader(io.StringIO((out_dir / "markers.csv").read_text(encoding="utf-8"))))
            self.assertEqual(rows[0][0], "Marker Name")
            self.assertGreater(len(rows), 10)

            if has_pil:
                self.assertTrue(plot_p.exists())
                self.assertGreater(plot_p.stat().st_size, 8000)

    def test_cli_warns_on_low_tempo_confidence(self):
        """Regression test: CLI must print an explicit WARNING & --bpm-override hint when bpm_confidence < 0.35."""
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            pad_wav = td_p / "ambient_pad.wav"
            sr = 22050
            dur = 10.0
            n = int(sr * dur)
            buf = bytearray(n * 2)
            # Smooth beatless ambient drone -> audible, non-silent, very low beat confidence
            for i in range(n):
                t = i / sr
                val = 0.25 * math.sin(2.0 * math.pi * 110.0 * t) + 0.15 * math.sin(2.0 * math.pi * 165.0 * t + 0.3 * math.sin(t))
                struct.pack_into("<h", buf, i * 2, int(val * 32767))
            with wave.open(str(pad_wav), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes(buf)

            proc = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "choreograph.py"), str(pad_wav), "--out-dir", str(td_p / "out"), "--formats", "json"],
                check=True, capture_output=True, text=True,
            )
            self.assertIn("WARNING: Low tempo confidence", proc.stdout)
            self.assertIn("--bpm-override", proc.stdout)


class TestLyricSynchronizer(unittest.TestCase):
    def test_sync_srt_and_plain_lyrics_to_beat_grid(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            wav_p = td_p / "demo.wav"
            demo_gen.generate_beat_wav(wav_p, bpm=128.0, bars=12)
            choreo = ba.analyze_audio(wav_p, fps=30.0)
            beats_json = td_p / "choreography.json"
            exp.export_json(choreo, beats_json)

            out_json = td_p / "synced_srt.json"
            out_srt = td_p / "synced.srt"
            subprocess.run(
                [
                    sys.executable, str(SCRIPTS_DIR / "sync_lyrics.py"),
                    "--beats", str(beats_json),
                    "--lyrics", str(ROOT / "examples/demo_lyrics.srt"),
                    "--snap", "beat",
                    "--out", str(out_json),
                    "--out-srt", str(out_srt),
                ],
                check=True, capture_output=True, text=True,
            )
            data = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(len(data["lines"]), 4)
            self.assertTrue(all(ln["snapped"] for ln in data["lines"]))
            self.assertTrue(out_srt.exists())

            out_plain = td_p / "synced_plain.json"
            subprocess.run(
                [
                    sys.executable, str(SCRIPTS_DIR / "sync_lyrics.py"),
                    "--beats", str(beats_json),
                    "--lyrics", str(ROOT / "examples/demo_lyrics_plain.txt"),
                    "--bars-per-line", "2",
                    "--out", str(out_plain),
                ],
                check=True, capture_output=True, text=True,
            )
            plain_data = json.loads(out_plain.read_text(encoding="utf-8"))
            self.assertEqual(len(plain_data["lines"]), 4)
            self.assertLess(plain_data["lines"][0]["start_s"], plain_data["lines"][1]["start_s"])

    def test_sync_half_beat_grid(self):
        with tempfile.TemporaryDirectory() as td:
            wav_p = Path(td) / "demo.wav"
            demo_gen.generate_beat_wav(wav_p, bpm=128.0, bars=8)
            choreo = ba.analyze_audio(wav_p, fps=30.0)
            grid = syncer.build_snap_grid(choreo["beats"], mode="half-beat")
            self.assertEqual(len(grid), len(choreo["beats"]) * 2 - 1)


def _make_float32_wav(path: Path, bpm: float = 120.0, n_beats: int = 32, sr: int = 44100, channels: int = 2):
    """Write an IEEE float (format tag 3) WAV manually — the stdlib wave module cannot write one."""
    beat_dur = 60.0 / bpm
    n = int(round(n_beats * beat_dur * sr))
    frames = bytearray()
    click_len = int(0.03 * sr)
    for i in range(n):
        t = i / sr
        pos = t % beat_dur
        val = 0.7 * math.exp(-pos * 90.0) * math.sin(2 * math.pi * 900.0 * pos) if pos < click_len / sr else 0.0
        for _ in range(channels):
            frames += struct.pack("<f", val)
    data = bytes(frames)
    block_align = channels * 4
    fmt_body = struct.pack("<HHIIHH", 3, channels, sr, sr * block_align, block_align, 32)
    riff_size = 4 + (8 + len(fmt_body)) + (8 + len(data))
    with open(path, "wb") as fh:
        fh.write(b"RIFF" + struct.pack("<I", riff_size) + b"WAVE")
        fh.write(b"fmt " + struct.pack("<I", len(fmt_body)) + fmt_body)
        fh.write(b"data" + struct.pack("<I", len(data)) + data)


class TestRealWorldAudioFormats(unittest.TestCase):
    """M4/M8 regression: production-shaped audio (float WAV, 44.1 kHz stereo), not only 22.05 kHz mono."""

    def test_float32_wav_44100_stereo_decodes_and_analyzes(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "float32.wav"
            _make_float32_wav(p, bpm=120.0, n_beats=32, sr=44100, channels=2)
            samples, sr, dur = ba.load_audio_mono(p)
            self.assertEqual(sr, 22050)
            self.assertAlmostEqual(dur, 16.0, delta=0.1)
            self.assertGreater(max(samples), 0.3)
            res = ba.analyze_audio(p)
            self.assertAlmostEqual(res["meta"]["bpm"], 120.0, delta=1.5)
            self.assertGreaterEqual(len(res["beats"]), 30)

    def test_pcm_44100_stereo_wav_analyzes(self):
        with tempfile.TemporaryDirectory() as td:
            wav_p = Path(td) / "cd_stereo.wav"
            demo_gen.generate_beat_wav(wav_p, bpm=120.0, bars=8, stereo=True, sample_rate=44100)
            res = ba.analyze_audio(wav_p, bpm_override=120.0)
            self.assertEqual(res["meta"]["bpm"], 120.0)
            self.assertGreaterEqual(len(res["beats"]), 30)

    def test_non_4_4_drop_cut_scaling_is_bar_aligned(self):
        """M3 regression: in 3/4, every preset's drop cut interval must divide or multiply the 3-beat bar."""
        beats = [
            {"index": i, "bar": i // 3 + 1, "beat_in_bar": i % 3 + 1, "time_s": i * 0.5,
             "frame": i * 15, "strength": 0.9, "bass_hit": True, "section": "drop"}
            for i in range(36)
        ]
        drops = [{"beat_index": 0, "time_s": 0.0, "frame": 0, "bar": 1}]
        for preset in ("subtle-doc", "kinetic-edit", "lyric-ballad", "trailer-impact"):
            cues = ba.build_choreography_cues(beats, drops, preset_name=preset, beats_per_bar=3)
            cut_beats = [c["frame"] // 15 for c in cues if c.get("cut") and c["action"] == "cut"]
            for a, b in zip(cut_beats, cut_beats[1:]):
                interval = b - a
                self.assertTrue(3 % interval == 0 or interval % 3 == 0,
                                f"{preset}: drop cut interval {interval} is not bar-aligned in 3/4")


class TestRobustnessRegressions(unittest.TestCase):
    def test_srt_numeric_lyric_lines_are_kept(self):
        """M6 regression: a lyric line that is only digits ('1999') must not be deleted."""
        with tempfile.TemporaryDirectory() as td:
            srt_p = Path(td) / "lyr.srt"
            srt_p.write_text(
                "1\n00:00:01,000 --> 00:00:02,000\n1999\n\n"
                "2\n00:00:03,000 --> 00:00:04,000\nParty like it's\n",
                encoding="utf-8",
            )
            mode, items = syncer.load_lyrics(srt_p)
            self.assertEqual(mode, "srt")
            self.assertEqual([i["text"] for i in items], ["1999", "Party like it's"])

    def test_sync_on_silent_track_fails_cleanly(self):
        choreo = {"meta": {"fps": 30.0, "duration_s": 5.0}, "beats": []}
        with self.assertRaises(ValueError):
            syncer.snap_lyrics_to_beats(choreo, "plain", [{"text": "hello"}])

    def test_cli_rejects_zero_fps_with_clear_error(self):
        with tempfile.TemporaryDirectory() as td:
            wav_p = Path(td) / "demo.wav"
            demo_gen.generate_beat_wav(wav_p, bpm=120.0, bars=4)
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "choreograph.py"), str(wav_p), "--fps", "0"],
                capture_output=True, text=True,
            )
            self.assertEqual(proc.returncode, 2)
            self.assertIn("--fps", proc.stderr)
            self.assertNotIn("ZeroDivisionError", proc.stderr)
            self.assertNotIn("Traceback", proc.stderr)

    def test_cli_rejects_zero_max_bpm_with_clear_error(self):
        with tempfile.TemporaryDirectory() as td:
            wav_p = Path(td) / "demo.wav"
            demo_gen.generate_beat_wav(wav_p, bpm=120.0, bars=4)
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "choreograph.py"), str(wav_p), "--max-bpm", "0"],
                capture_output=True, text=True,
            )
            self.assertEqual(proc.returncode, 2)
            self.assertIn("--max-bpm", proc.stderr)
            self.assertNotIn("Traceback", proc.stderr)

    def test_edl_start_tc_shifts_events(self):
        """F3 regression: --start-tc must shift EDL timecodes to the timeline start."""
        with tempfile.TemporaryDirectory() as td:
            wav_p = Path(td) / "demo.wav"
            demo_gen.generate_beat_wav(wav_p, bpm=128.0, bars=12)
            res = ba.analyze_audio(wav_p)
            out_p = Path(td) / "markers.edl"
            exp.export_edl(res, out_p, start_tc="01:00:00:00")
            txt = out_p.read_text(encoding="utf-8")
            self.assertIn("01:00:00:00", txt)
            with self.assertRaises(ValueError):
                exp.export_edl(res, out_p, start_tc="not-a-timecode")

    def test_gsap_routing_and_remotion_get_active_cue(self):
        """M1/M2 regression: zoom handler gated on action, drop also fires onCut, getActiveCue exists."""
        with tempfile.TemporaryDirectory() as td:
            wav_p = Path(td) / "demo.wav"
            demo_gen.generate_beat_wav(wav_p, bpm=128.0, bars=12)
            res = ba.analyze_audio(wav_p)
            js_p = Path(td) / "beatTimeline.js"
            exp.export_gsap_js(res, js_p)
            js = js_p.read_text(encoding="utf-8")
            self.assertIn('cue.action === "zoom_pulse" && typeof onZoomPulse === "function"', js)
            self.assertIn('cue.action === "drop_impact" && typeof onDrop === "function"', js)
            self.assertIn('if (cue.cut && typeof onCut === "function")', js)
            ts_p = Path(td) / "beatMap.ts"
            exp.export_remotion_ts(res, ts_p)
            self.assertIn("export function getActiveCue(", ts_p.read_text(encoding="utf-8"))


class TestAuditRound2Regressions(unittest.TestCase):
    def _synthetic_choreo(self, beat_dur=0.5, n_beats=32, fps=30.0):
        beats = [
            {"time_s": i * beat_dur, "bar": i // 4 + 1, "beat_in_bar": i % 4 + 1,
             "is_downbeat": i % 4 == 0, "section": "calm"}
            for i in range(n_beats)
        ]
        return {"meta": {"fps": fps, "duration_s": n_beats * beat_dur}, "beats": beats}

    def test_smpte_fractional_fps_matches_analyzer_frame(self):
        """M2 regression (empirical): at 29.97 fps, t=180.0s is frame 5395
        (round(180 * 29.97), as the analyzer computes), and the SMPTE
        timecode must encode exactly that frame — not frame 5400 @30fps."""
        for fps, t_s in ((29.97, 180.0), (23.976, 180.0), (59.94, 180.0), (29.97, 61.25)):
            tc = exp.seconds_to_smpte(t_s, fps=fps)
            self.assertEqual(exp.smpte_frame_count(tc, fps=fps), int(round(t_s * fps)),
                             f"{tc} @ {fps} must encode frame {int(round(t_s * fps))}")
            self.assertAlmostEqual(exp.smpte_to_seconds(tc, fps=fps), int(round(t_s * fps)) / fps, places=6)
        self.assertEqual(exp.smpte_frame_count(exp.seconds_to_smpte(180.0, fps=29.97), fps=29.97), 5395)
        # Integer-fps behaviour is unchanged.
        self.assertEqual(exp.seconds_to_smpte(65.5, fps=30), "00:01:05:15")
        self.assertEqual(exp.seconds_to_smpte(1.25, fps=24), "00:00:01:06")

    def test_csv_honors_start_tc_and_in_matches_frame(self):
        """M1 regression: markers.csv must shift with --start-tc like the EDL,
        and (with no offset) its In timecode must encode the cue's Frame."""
        analysis = {
            "meta": {"fps": 29.97, "duration_s": 200.0, "source_file": "song.wav"},
            "cues": [{"time_s": 180.0, "frame": 5395, "action": "cut", "cut": True,
                      "note": "n", "intensity": 0.5}],
            "version": "1.1.1",
        }
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            plain_p, shifted_p = td_p / "plain.csv", td_p / "shifted.csv"
            exp.export_csv(analysis, plain_p)
            exp.export_csv(analysis, shifted_p, start_tc="01:00:00:00")
            plain = list(csv.reader(io.StringIO(plain_p.read_text(encoding="utf-8"))))[1]
            shifted = list(csv.reader(io.StringIO(shifted_p.read_text(encoding="utf-8"))))[1]
            self.assertEqual(exp.smpte_frame_count(plain[2], fps=29.97), 5395)
            self.assertTrue(shifted[2].startswith("01:"), shifted[2])
            self.assertEqual(exp.smpte_frame_count(shifted[2], fps=29.97),
                             5395 + exp.smpte_frame_count("01:00:00:00", fps=29.97))
            with self.assertRaises(ValueError):
                exp.export_csv(analysis, plain_p, start_tc="bogus")

    def test_cli_invalid_start_tc_writes_no_artifacts(self):
        """M1 regression: an invalid --start-tc fails before any file is written."""
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            wav_p = td_p / "demo.wav"
            demo_gen.generate_beat_wav(wav_p, bpm=120.0, bars=4)
            out_dir = td_p / "out"
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "choreograph.py"), str(wav_p),
                 "--out-dir", str(out_dir), "--start-tc", "99:99:99:99"],
                capture_output=True, text=True,
            )
            self.assertEqual(proc.returncode, 2)
            self.assertNotIn("Traceback", proc.stderr)
            self.assertFalse(out_dir.exists() and any(out_dir.iterdir()))

    def test_plot_without_pillow_skips_audio_decode(self):
        """F4/M5 regression: without Pillow, --plot warns and returns False
        WITHOUT decoding the audio a second time."""
        import choreograph as cli_mod
        with mock.patch.object(cli_mod, "pillow_available", return_value=False), \
                mock.patch.object(cli_mod, "load_audio_mono") as decode:
            self.assertFalse(cli_mod.try_export_plot(Path("x.wav"), {}, Path("plot.png")))
            decode.assert_not_called()
        with mock.patch.object(cli_mod, "pillow_available", return_value=True), \
                mock.patch.object(cli_mod, "load_audio_mono", return_value=([0.0], 22050, 1.0)) as decode, \
                mock.patch.object(cli_mod, "export_waveform_plot") as plot:
            self.assertTrue(cli_mod.try_export_plot(Path("x.wav"), {}, Path("plot.png")))
            decode.assert_called_once()
            plot.assert_called_once()

    def test_plot_without_pillow_real_subprocess(self):
        """M5 follow-up: in an interpreter that genuinely lacks Pillow (the
        CI `test-no-pillow` job), the real CLI subprocess must still exit 0,
        warn about Pillow on stderr, skip the PNG, and write the other
        exports. Skipped wherever Pillow is installed, where the mocked
        test above covers the branch instead."""
        import importlib.util

        if importlib.util.find_spec("PIL") is not None:
            self.skipTest("Pillow is installed here; the no-Pillow subprocess "
                          "path is exercised by the CI test-no-pillow job")
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            wav_p = td_p / "demo.wav"
            out_dir = td_p / "exports"
            plot_p = td_p / "beat_map.png"
            demo_gen.generate_beat_wav(wav_p, bpm=128.0, bars=12)

            proc = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "choreograph.py"),
                 str(wav_p), "--fps", "30", "--preset", "kinetic-edit",
                 "--out-dir", str(out_dir),
                 "--formats", "json,remotion,gsap,edl,csv",
                 "--plot", str(plot_p)],
                capture_output=True, text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("Pillow", proc.stderr)
            self.assertNotIn("Traceback", proc.stderr)
            self.assertFalse(plot_p.exists())
            self.assertTrue((out_dir / "choreography.json").exists())

    def test_plain_text_snap_modes_change_spacing(self):
        """M3 regression: plain-text --snap must change line placement —
        downbeat spaces lines by bars, beat by beats, half-beat by half-beats."""
        choreo = self._synthetic_choreo()
        lines = [{"text": f"L{i}"} for i in range(4)]
        starts = {}
        for snap in ("downbeat", "beat", "half-beat"):
            out = syncer.snap_lyrics_to_beats(choreo, "plain", lines, snap=snap, bars_per_line=1)
            starts[snap] = [ln["start_s"] for ln in out]
        self.assertEqual(starts["downbeat"], [0.0, 2.0, 4.0, 6.0])
        self.assertEqual(starts["beat"], [0.0, 0.5, 1.0, 1.5])
        self.assertEqual(starts["half-beat"], [0.0, 0.25, 0.5, 0.75])
        self.assertNotEqual(starts["downbeat"], starts["beat"])
        self.assertNotEqual(starts["beat"], starts["half-beat"])

    def test_plain_text_ends_clamped_and_non_overlapping(self):
        """M3 regression: plain-text ends never pass the next line or duration."""
        choreo = self._synthetic_choreo(beat_dur=0.2, n_beats=40)
        out = syncer.snap_lyrics_to_beats(
            choreo, "plain", [{"text": f"L{i}"} for i in range(6)], snap="half-beat", bars_per_line=1)
        dur = choreo["meta"]["duration_s"]
        for i, ln in enumerate(out):
            self.assertLessEqual(ln["end_s"], dur)
            self.assertGreater(ln["end_s"], ln["start_s"])
            if i + 1 < len(out):
                self.assertLessEqual(ln["end_s"], out[i + 1]["start_s"])

    def test_srt_overlap_push_clamps_end_and_updates_delta(self):
        """M3 regression: pushing an overlapped SRT cue forward clamps its end
        to the duration and recomputes snap_delta_ms for the new start."""
        choreo = self._synthetic_choreo()
        dur = choreo["meta"]["duration_s"]
        lyrics = [
            {"start_s": 1.0, "end_s": dur - 0.1, "text": "a"},
            {"start_s": 1.05, "end_s": dur - 0.05, "text": "b"},
        ]
        out = syncer.snap_lyrics_to_beats(choreo, "srt", lyrics, snap="beat", max_shift_s=0.25)
        pushed = out[1]
        self.assertGreater(pushed["start_s"], out[0]["start_s"])
        self.assertLessEqual(pushed["end_s"], dur)
        self.assertAlmostEqual(pushed["snap_delta_ms"],
                               round((pushed["start_s"] - pushed["original_start_s"]) * 1000.0, 1))

    def test_no_premiere_pitch_claims_remain(self):
        """F3 regression: pitch copy must not claim Premiere Pro EDL/CSV support;
        the honest disclaimer (CSV is not natively importable) stays."""
        banned = [
            "Premiere Pro (`.edl`", "Premiere Pro (.edl", "Resolve/Premiere",
            "Premiere Pro compatible", "Premiere Pro Marker CSV",
            "DaVinci Resolve & Premiere Pro (", "DaVinci Resolve / Premiere Pro",
        ]
        for rel in ("README.md", "pyproject.toml",
                    "skills/beat-sync-choreographer/SKILL.md",
                    "skills/beat-sync-choreographer/scripts/choreograph.py",
                    "skills/beat-sync-choreographer/scripts/exporters.py"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            for phrase in banned:
                self.assertNotIn(phrase, text, f"{rel} still claims: {phrase}")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("Neither Resolve nor Premiere Pro imports CSV", readme)
        self.assertIn("pip install .", readme)

    def test_license_scope_and_contact_are_consistent(self):
        """M4 regression: LICENSE and README share one per-buyer scope and a
        real contact channel."""
        license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for text in (license_text, readme):
            self.assertIn("one buyer (an individual or a single company)", text)
            self.assertIn("https://github.com/lytoos7", text)
        self.assertNotIn("one project, personal or commercial", license_text)
        self.assertNotIn("contact Lytoos.", license_text)


class TestAuditRound5Regressions(unittest.TestCase):
    def test_remotion_jsdoc_blocks_sit_above_their_functions(self):
        """R5 regression: in generated beatMap.ts, the cue JSDoc block must
        sit directly above getActiveCue and the section JSDoc block directly
        above getActiveSection (round 3 fixed a swapped placement; lock it)."""
        with tempfile.TemporaryDirectory() as td:
            wav_p = Path(td) / "demo.wav"
            demo_gen.generate_beat_wav(wav_p, bpm=128.0, bars=12)
            res = ba.analyze_audio(wav_p)
            ts_p = Path(td) / "beatMap.ts"
            exp.export_remotion_ts(res, ts_p)
            lines = ts_p.read_text(encoding="utf-8").splitlines()

        def jsdoc_above(func_prefix):
            idx = next(i for i, ln in enumerate(lines) if ln.startswith(func_prefix))
            # The doc block must end on the line directly above the function.
            self.assertEqual(lines[idx - 1].strip(), "*/",
                             f"no JSDoc block directly above {func_prefix}")
            start = idx - 1
            while not lines[start].lstrip().startswith("/**"):
                start -= 1
                self.assertGreaterEqual(start, 0)
            return "\n".join(lines[start:idx])

        cue_doc = jsdoc_above("export function getActiveCue(")
        self.assertIn("choreography cue", cue_doc)
        self.assertNotIn("section label", cue_doc)
        section_doc = jsdoc_above("export function getActiveSection(")
        self.assertIn("section label", section_doc)
        self.assertNotIn("choreography cue", section_doc)

    def test_choreography_presets_copies_are_byte_identical(self):
        """R5 regression: the references/ and scripts/ copies of
        choreography-presets.json must stay byte-identical."""
        skill_dir = ROOT / "skills/beat-sync-choreographer"
        ref = (skill_dir / "references/choreography-presets.json").read_bytes()
        scr = (skill_dir / "scripts/choreography-presets.json").read_bytes()
        self.assertEqual(ref, scr)


if __name__ == "__main__":
    unittest.main()
