"""The video-revengine team: script units plus one real ffmpeg round trip."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from _load import ROOT, load

SCRIPTS = os.path.join(".claude", "skills", "video-revengine", "scripts")
SDIR = os.path.join(ROOT, SCRIPTS)
HAVE_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))

analyze = load(SCRIPTS, "analyze")
recreate = load(SCRIPTS, "recreate")
probe = load(SCRIPTS, "probe")


def rj(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def frames_with_scores(scores, fps=30.0):
    return [{"n": i, "t": i / fps, "score": s} for i, s in enumerate(scores)]


class Cuts(unittest.TestCase):
    def test_threshold_and_isolated_spike_are_cuts_motion_is_not(self):
        s = [0.0] * 120
        s[30] = 25.0                      # clean hard cut
        s[60] = 9.0                       # soft luma cut: lone spike under threshold
        for i in range(85, 100):          # fast camera move: sustained, never a lone spike
            s[i] = 8.0
        cuts, flashes = analyze.find_cuts(frames_with_scores(s), 10.0, 0.12)
        self.assertEqual([round(c, 2) for c in cuts], [1.0, 2.0])
        self.assertEqual(flashes, [])

    def test_two_strong_cuts_a_frame_apart_are_one_cut_and_a_flash(self):
        s = [0.0] * 60
        s[30], s[32] = 30.0, 28.0
        cuts, flashes = analyze.find_cuts(frames_with_scores(s), 10.0, 0.12)
        self.assertEqual(len(cuts), 1)
        self.assertEqual(len(flashes), 1)


class Tempo(unittest.TestCase):
    def test_finds_120_bpm_and_rejects_a_held_tone(self):
        hop = analyze.HOP
        pulse = [5.0 if i % int(0.5 / hop) == 0 else 0.0 for i in range(1500)]
        bpm, conf, _ = analyze.estimate_tempo(pulse)
        self.assertAlmostEqual(bpm, 120.0, delta=2)
        self.assertGreater(conf, 0.45)
        self.assertEqual(analyze.estimate_tempo([0.1] * 1500)[0], None)


class Captions(unittest.TestCase):
    def test_rolling_auto_captions_keep_only_new_words(self):
        tmp = tempfile.mkdtemp()
        p = os.path.join(tmp, "c.vtt")
        with open(p, "w") as fh:
            fh.write("WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nstop scrolling\n\n"
                     "00:00:01.000 --> 00:00:02.000\nstop scrolling right now\n\n"
                     "00:00:02.000 --> 00:00:03.500\n<c>this</c> changes everything\n")
        segs = analyze.parse_vtt_or_srt(p)
        self.assertEqual([s["text"] for s in segs], ["stop scrolling", "right now", "this changes everything"])
        self.assertEqual(segs[-1]["end"], 3.5)
        shutil.rmtree(tmp)

    def test_words_land_in_the_shot_they_are_spoken_in(self):
        tr = {"segments": [{"start": 0.0, "end": 2.0, "text": "one two three four"}]}
        self.assertEqual(analyze.words_in(tr, 0.0, 1.0), "one two")
        self.assertEqual(analyze.words_in(tr, 1.0, 2.0), "three four")


class Plan(unittest.TestCase):
    def test_shots_follow_reference_pacing_and_snap_to_the_beat(self):
        pace = {"avg_shot_s": 1.0, "min_shot_s": 0.4, "max_shot_s": 2.0, "hook_shot_s": 0.5,
                "cut_on_beat": True, "bpm": 120}
        shots = recreate.plan_cuts([[0.0, 3.0], [3.0, 6.0]], 6.0, pace, 1.5)
        self.assertTrue(shots[-1].get("end_card"))
        body = [s for s in shots if not s.get("end_card")]
        self.assertEqual(body[0]["start"], 0.0)
        self.assertEqual(body[-1]["end"], 6.0)
        for s in body:
            self.assertAlmostEqual((s["start"] / 0.5) % 1, 0.0, places=6)   # on the 120 BPM grid
            self.assertGreaterEqual(s["end"] - s["start"], 0.4)

    def test_ass_carries_the_caption_spec(self):
        spec = rj(os.path.join(ROOT, ".claude", "skills", "video-revengine", "style.example.json"))
        beats = [{"text": "this changes everything", "pin": None}]
        wt = [(0.0, 0.4), (0.4, 0.9), (0.9, 1.5)]
        ass = recreate.build_ass(spec, beats, wt, "HOOK LINE", "Follow", 1.5, 1.5)
        self.assertIn("PlayResX: 1080", ass)
        self.assertIn("Style: Cap,Montserrat,96,", ass)
        self.assertIn("{\\c&H0000E6FF}EVERYTHING{\\r}", ass)          # karaoke highlight, uppercase
        self.assertEqual(ass.count("Dialogue:"), 5)                    # 3 words + hook + end card
        self.assertEqual(recreate.ass_color("#FFE600"), "&H0000E6FF")

    def test_captions_never_overlap_on_gapless_speech(self):
        spec = rj(os.path.join(ROOT, ".claude", "skills", "video-revengine", "style.example.json"))
        beats = [{"text": "the mayor's hair", "pin": None}, {"text": "reaches the town", "pin": None}]
        wt = [(0.0, 0.3), (0.3, 0.6), (0.6, 0.9), (0.9, 1.2), (1.2, 1.5), (1.5, 1.8)]
        for mode in ("karaoke", "chunks", "lines"):
            spec["captions"]["mode"] = mode
            ev = [ln.split(",") for ln in recreate.build_ass(spec, beats, wt, None, None, 1.8, 0).splitlines()
                  if ln.startswith("Dialogue: 0")]
            spans = sorted((e[1], e[2]) for e in ev)
            for (a0, a1), (b0, b1) in zip(spans, spans[1:]):
                self.assertLessEqual(a1, b0, mode)

    def test_script_parsing(self):
        tmp = tempfile.mkdtemp()
        p = os.path.join(tmp, "s.txt")
        with open(p, "w") as fh:
            fh.write("HOOK: Big claim\n# note\nLine one.\nLine two. | clip.mp4\nEND: Follow\n")
        hook, beats, end = recreate.parse_script(p)
        self.assertEqual((hook, end), ("Big claim", "Follow"))
        self.assertEqual(beats, [{"text": "Line one.", "pin": None}, {"text": "Line two.", "pin": "clip.mp4"}])
        shutil.rmtree(tmp)


class Probe(unittest.TestCase):
    def test_fps_and_aspect_snap(self):
        self.assertEqual(probe.snap_fps(29.97002997), 29.97)
        self.assertEqual(probe.snap_fps(23.98), 23.976)
        self.assertEqual(probe.nearest_aspect(1080 / 1920.0), "9:16")
        self.assertEqual(probe.nearest_aspect(1080 / 1350.0), "4:5")


@unittest.skipUnless(HAVE_FFMPEG, "needs ffmpeg")
class RoundTrip(unittest.TestCase):
    """Make a 3-shot vertical clip, take it apart, rebuild a new one in its style."""

    def test_end_to_end(self):
        tmp = tempfile.mkdtemp()
        try:
            src = os.path.join(tmp, "ref.mp4")
            subprocess.run(
                ["ffmpeg", "-v", "error", "-y",
                 "-f", "lavfi", "-t", "1", "-i", "testsrc2=s=360x640:r=30",
                 "-f", "lavfi", "-t", "1", "-i", "color=c=red:s=360x640:r=30",
                 "-f", "lavfi", "-t", "1", "-i", "smptebars=s=360x640:r=30",
                 "-f", "lavfi", "-t", "3", "-i", "sine=f=330",
                 "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]", "-map", "[v]", "-map", "3:a",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", src], check=True)
            work = os.path.join(tmp, "work")
            py = [sys.executable]
            for args in (["fetch.py", src, "--out", work], ["probe.py", work],
                         ["analyze.py", work, "--no-whisper", "--text-frames", "2"], ["draft_style.py", work]):
                subprocess.run(py + [os.path.join(SDIR, args[0])] + args[1:], check=True, stdout=subprocess.DEVNULL)
            fmt = rj(os.path.join(work, "format.json"))
            an = rj(os.path.join(work, "analysis.json"))
            self.assertEqual(fmt["video"]["display_aspect"], "9:16")
            self.assertEqual(fmt["frame_rate"]["nominal"], 30)
            self.assertEqual(an["global"]["shots"], 3)
            self.assertTrue(os.path.exists(os.path.join(work, "sheets", "sheet_01.jpg")))
            self.assertTrue(os.path.exists(os.path.join(work, "hook.jpg")))
            script = os.path.join(tmp, "script.txt")
            with open(script, "w") as fh:
                fh.write("HOOK: Test\nFirst line of my script.\nSecond line.\nEND: Bye\n")
            out = os.path.join(tmp, "out", "mine.mp4")
            subprocess.run(py + [os.path.join(SDIR, "recreate.py"), "--style", os.path.join(work, "style.json"),
                                 "--script", script, "--out", out, "--no-whisper"], check=True, stdout=subprocess.DEVNULL)
            p = json.loads(subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", out],
                                          stdout=subprocess.PIPE, check=True).stdout)
            v = [s for s in p["streams"] if s["codec_type"] == "video"][0]
            self.assertEqual((v["width"], v["height"], v["r_frame_rate"]), (360, 640, "30/1"))
            self.assertTrue(any(s["codec_type"] == "audio" for s in p["streams"]))
            self.assertTrue(os.path.exists(os.path.join(tmp, "out", "mine.ass")))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
