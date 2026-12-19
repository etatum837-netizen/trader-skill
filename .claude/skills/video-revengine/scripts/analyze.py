#!/usr/bin/env python3
"""Step 3: watch the video the way a person does, start to finish, picture + sound together.

    python3 analyze.py revengine/<slug> [--transcript file.vtt|.srt|.json] [--threshold 10]

A person watching does not see isolated stills. They feel each shot as a moving
thing, notice when the cut comes, hear the voice and the beat, and register where
the video speeds up or breathes. This builds that experience as evidence:

  * one decode pass reads EVERY frame: scene-cut score, brightness, contrast,
    saturation, warmth and frame-to-frame motion, so shots, flashes, fades,
    dissolves, holds and the energy curve all come from real data
  * every shot becomes a 3-frame filmstrip (start / middle / end) so you see the
    movement inside it: push-ins, pans, gestures, text animating on
  * contact sheets put the filmstrips in order, one row per shot: read them like
    a storyboard of what actually played
  * the first 3 seconds are sampled at 4 fps (the hook), plus sharp frames for
    reading on-screen text
  * the audio is decoded and measured: loudness curve, pauses, transients,
    tempo (BPM), and whether cuts land on the beat or on audio hits
  * the transcript (captions, a file you pass, or Whisper via GROQ_API_KEY) is
    timed against the shots: who says what over which picture, words per minute

Writes analysis.json (all numbers), timeline.md (the human-readable watch log,
shot by shot), sheets/*.jpg, hook.jpg, text/*.jpg and transcript.json.
"""

import argparse
import array
import glob
import json
import math
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (ffprobe_json, find_video, mean, median, need, ratio, read_json,  # noqa: E402
                    run, stdev, tc, write_json)

AUDIO_RATE = 8000
HOP = 0.02  # 20 ms analysis frames for audio


# ---------------------------------------------------------------- picture pass
def frame_stats(path, out_dir, long_video):
    """Per-frame cut score + signalstats from one low-res decode."""
    stats = os.path.join(out_dir, "frames.stats.txt")
    vf = ("fps=10," if long_video else "") + "scale=256:-2,scdet=threshold=100,signalstats," \
        "metadata=mode=print:file=" + stats.replace("\\", "/").replace(":", "\\:")
    run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-i", path, "-an", "-vf", vf, "-f", "null", "-"])
    frames, cur = [], None
    with open(stats, encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("frame:"):
                m = re.search(r"frame:(\d+)\s+pts:\S+\s+pts_time:(\S+)", line)
                cur = {"n": int(m.group(1)), "t": float(m.group(2))}
                frames.append(cur)
            elif "=" in line and cur is not None:
                k, v = line.strip().split("=", 1)
                k = k.split(".")[-1]
                try:
                    cur[k] = float(v)
                except ValueError:
                    pass
    os.remove(stats)
    return frames


def find_cuts(frames, threshold, min_shot):
    """Hard cuts from scdet scores.

    A frame is a cut when its score clears the threshold, or when it is an isolated
    spike (a local max several times above its neighbours): scdet only sees luma, so
    a flat colour cutting to a pattern can score under 10 while still being a clean
    cut, and fast camera motion scores high but never as a lone spike.
    Two strong cuts closer than min_shot are a flash frame; a weak one next to a
    strong one is the same cut seen twice, so the stronger wins.
    """
    sc = [f.get("score", 0.0) for f in frames]
    cands = []
    for i in range(1, len(frames)):
        s = sc[i]
        if s <= 0:
            continue
        nb = sc[max(1, i - 6):i] + sc[i + 1:i + 7]
        nb_med = median(nb) if nb else 0.0
        spike = s >= max(threshold * 0.35, 3.0) and s >= 4 * max(nb_med, 0.75) and s >= max(nb or [0])
        if s >= threshold or spike:
            cands.append((frames[i]["t"], s))
    cuts, flashes = [], []
    for t, s in cands:
        if cuts and t - cuts[-1][0] < min_shot:
            pt, ps = cuts[-1]
            if min(s, ps) >= threshold:
                flashes.append(round(pt, 3))
            if s > ps:
                cuts[-1] = (t, s)
            continue
        cuts.append((t, s))
    return [t for t, _ in cuts], flashes


def gradual_events(frames, cuts):
    """Fades through black/white and dissolve-like runs (sustained medium change, no hard cut)."""
    events, run_start, low = [], None, None
    for f in frames:
        y = f.get("YAVG", 128)
        if y < 18 and low is None:
            low = f["t"]
        elif y >= 18 and low is not None:
            if f["t"] - low >= 0.08:
                events.append({"type": "fade/dip to black", "start": round(low, 2), "end": round(f["t"], 2)})
            low = None
    for f in frames:
        s = f.get("score", 0)
        if 2.5 <= s < 10:
            run_start = run_start if run_start is not None else f["t"]
        else:
            if run_start is not None and f["t"] - run_start >= 0.25 and \
                    not any(run_start - 0.1 <= c <= f["t"] + 0.1 for c in cuts):
                events.append({"type": "dissolve or whip/fast camera move", "start": round(run_start, 2),
                               "end": round(f["t"], 2)})
            run_start = None
    whites = [f["t"] for f in frames if f.get("YAVG", 0) > 235]
    if whites:
        events.append({"type": "white flash frames", "times": [round(t, 2) for t in whites[:20]]})
    return events


def motion_label(ydif):
    if ydif < 0.6:
        return "still"
    if ydif < 2.5:
        return "gentle"
    if ydif < 6:
        return "moving"
    if ydif < 12:
        return "fast"
    return "chaotic"


def build_shots(frames, cuts, duration):
    bounds = [0.0] + cuts + [duration]
    shots = []
    for i in range(len(bounds) - 1):
        a, b = bounds[i], bounds[i + 1]
        if b - a <= 0:
            continue
        fs = [f for f in frames if a <= f["t"] < b] or [min(frames, key=lambda f: abs(f["t"] - a))]
        inner = fs[1:] or fs
        yd = [f.get("YDIF", 0) for f in inner]
        half = len(yd) // 2
        first, second = mean(yd[:half]) if half else mean(yd), mean(yd[half:]) if half else mean(yd)
        warm = mean([(f.get("VAVG", 128) - 128) - (f.get("UAVG", 128) - 128) for f in fs])
        head, tail = fs[:5], fs[-5:]
        drift = sum(abs(mean([f.get(k, 0) for f in tail]) - mean([f.get(k, 0) for f in head]))
                    for k in ("YAVG", "UAVG", "VAVG")) + abs(mean([f.get("SATAVG", 0) for f in tail]) -
                                                         mean([f.get("SATAVG", 0) for f in head])) / 2
        shot = {
            "id": "S%02d" % (len(shots) + 1), "start": round(a, 3), "end": round(b, 3),
            "duration": round(b - a, 3),
            "motion": round(mean(yd), 2), "motion_label": motion_label(mean(yd)),
            "motion_trend": ("builds" if second > first * 1.6 + 0.3 else
                             "settles" if first > second * 1.6 + 0.3 else "even"),
            "brightness": round(mean([f.get("YAVG", 0) for f in fs]) / 255, 3),
            "contrast": round(mean([f.get("YHIGH", 0) - f.get("YLOW", 0) for f in fs]) / 255, 3),
            "saturation": round(mean([f.get("SATAVG", 0) for f in fs]) / 128, 3),
            "warmth": round(warm, 1),
            "drift": round(drift, 1),
            "check": ("picture changes a lot inside this shot: a long camera move, a dissolve or a soft cut "
                      "the detector missed. Zoom in on it." if drift > 25 and b - a > 3 else None),
            "frame_indices": [fs[0]["n"], fs[len(fs) // 2]["n"], fs[-1]["n"]],
            "frame_times": [fs[0]["t"], fs[len(fs) // 2]["t"], fs[-1]["t"]],
        }
        # step inside a few frames so we do not sit on a cut boundary
        if len(fs) > 6:
            k = max(1, min(4, len(fs) // 8))
            shot["frame_indices"][0], shot["frame_times"][0] = fs[k]["n"], fs[k]["t"]
            shot["frame_indices"][2], shot["frame_times"][2] = fs[-1 - k]["n"], fs[-1 - k]["t"]
        shots.append(shot)
    return shots


# ---------------------------------------------------------------- images
def cell_width(w, h):
    return 240 if h > w * 1.2 else (300 if abs(h - w) < 0.2 * w else 400)


def extract_frames(path, frame_ns, width, dest, label=True, long_video=False):
    """One decode pass that saves the listed frame numbers (in order) as JPEGs."""
    os.makedirs(dest, exist_ok=True)
    wanted = sorted(set(frame_ns))
    expr = "+".join("eq(n,%d)" % n for n in wanted)
    chain = ("fps=10," if long_video else "") + "select='%s',scale=%d:-2" % (expr, width)
    if label:
        chain += (",drawtext=text='%{pts\\:hms}':x=6:y=6:fontsize=" + str(max(12, width // 14)) +
                  ":fontcolor=white:box=1:boxcolor=black@0.6:boxborderw=4")
    script = os.path.join(dest, "select.filter")
    with open(script, "w") as fh:
        fh.write(chain)
    run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", "-i", path, "-an",
         "-filter_script:v", script, "-fps_mode", "passthrough", "-q:v", "3",
         os.path.join(dest, "f_%05d.jpg")])
    os.remove(script)
    files = sorted(glob.glob(os.path.join(dest, "f_*.jpg")))
    return dict(zip(wanted, files))


def make_sheets(shots, frame_files, out_dir, rows):
    """Contact sheets: one row per shot, 3 columns (start, middle, end)."""
    sheet_dir = os.path.join(out_dir, "sheets")
    shutil.rmtree(sheet_dir, ignore_errors=True)
    os.makedirs(sheet_dir)
    tmp = os.path.join(out_dir, ".tile")
    sheets = []
    for si in range(0, len(shots), rows):
        group = shots[si:si + rows]
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        k = 0
        for s in group:
            for n in s["frame_indices"]:
                k += 1
                shutil.copyfile(frame_files[n], os.path.join(tmp, "%05d.jpg" % k))
        name = os.path.join(sheet_dir, "sheet_%02d.jpg" % (len(sheets) + 1))
        run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", "-i", os.path.join(tmp, "%05d.jpg"),
             "-vf", "tile=3x%d:padding=6:margin=6:color=white" % len(group), "-frames:v", "1", "-q:v", "3", name])
        for r, s in enumerate(group, 1):
            s["sheet"] = os.path.relpath(name, out_dir)
            s["sheet_row"] = r
        sheets.append(os.path.relpath(name, out_dir))
    shutil.rmtree(tmp, ignore_errors=True)
    return sheets


def hook_strip(path, out_dir, cw, seconds=3.0, fps=4):
    dest = os.path.join(out_dir, "hook.jpg")
    cols = 6 if cw <= 240 else 4
    n = int(seconds * fps)
    rws = int(math.ceil(n / float(cols)))
    run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", "-t", str(seconds), "-i", path, "-an",
         "-vf", "fps=%d,scale=%d:-2,drawtext=text='%%{pts\\:hms}':x=6:y=6:fontsize=%d:fontcolor=white:"
                "box=1:boxcolor=black@0.6:boxborderw=4,tile=%dx%d:padding=6:margin=6:color=white"
                % (fps, cw, max(12, cw // 14), cols, rws),
         "-frames:v", "1", "-q:v", "3", dest], check=False)
    return "hook.jpg" if os.path.exists(dest) else None


# ---------------------------------------------------------------- audio
def decode_audio(path):
    p = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-i", path, "-vn",
                        "-ac", "1", "-ar", str(AUDIO_RATE), "-f", "s16le", "-"], stdout=subprocess.PIPE,
                       stderr=subprocess.DEVNULL)
    samples = array.array("h")
    samples.frombytes(p.stdout[: len(p.stdout) // 2 * 2])
    if sys.byteorder == "big":
        samples.byteswap()
    return samples


def energy_envelope(samples):
    hop = int(AUDIO_RATE * HOP)
    env = []
    for i in range(0, len(samples) - hop + 1, hop):
        chunk = samples[i:i + hop]
        rms = math.sqrt(sum(x * x for x in chunk) / float(hop)) / 32768.0
        env.append(20 * math.log10(rms) if rms > 1e-5 else -100.0)
    return env


def onset_curve(env_db):
    """Half-wave rectified rise in smoothed log energy: where new sounds start."""
    sm = [mean(env_db[max(0, i - 1):i + 2]) for i in range(len(env_db))]
    return [max(0.0, sm[i] - sm[i - 1]) if i else 0.0 for i in range(len(sm))]


def estimate_tempo(onsets):
    """Autocorrelation of the onset curve over 60-200 BPM. Returns (bpm, confidence, phase_s)."""
    n = len(onsets)
    # need real attacks (energy jumps over 1 dB), not codec noise on a held tone
    if n < 200 or sum(1 for o in onsets if o > 1.0) < 4:
        return None, 0.0, 0.0
    m = mean(onsets)
    x = [o - m for o in onsets]
    r0 = sum(v * v for v in x) / n or 1e-9
    best, best_lag = -1e9, None
    lo, hi = int(60.0 / 200 / HOP), int(60.0 / 60 / HOP)
    for lag in range(lo, hi + 1):
        s = sum(x[i] * x[i + lag] for i in range(0, n - lag)) / (n - lag)
        if s > best:
            best, best_lag = s, lag
    conf = max(0.0, best / r0)  # normalised autocorrelation: ~1 = metronome, <0.15 = no pulse
    bpm = 60.0 / (best_lag * HOP)
    while bpm < 80:
        bpm *= 2
    while bpm > 170:
        bpm /= 2
    period = int(round(60.0 / bpm / HOP))
    phase = max(range(period), key=lambda p: sum(onsets[p::period]))
    return round(bpm, 1), round(conf, 2), phase * HOP


def audio_report(samples, cuts, duration):
    if not samples:
        return {"present": False}
    env = energy_envelope(samples)
    peak = max(env)
    onsets = onset_curve(env)
    bpm, conf, phase = estimate_tempo(onsets)
    silent = [e < peak - 35 for e in env]
    pauses, start = [], None
    for i, s in enumerate(silent + [False]):
        if s and start is None:
            start = i
        elif not s and start is not None:
            if (i - start) * HOP >= 0.25:
                pauses.append([round(start * HOP, 2), round(i * HOP, 2)])
            start = None
    om, osd = mean(onsets), stdev(onsets)
    hits = [i * HOP for i, o in enumerate(onsets) if o > om + 3 * osd and o > 3]
    hits_merged = []
    for h in hits:
        if not hits_merged or h - hits_merged[-1] > 0.12:
            hits_merged.append(h)

    def near(t, pts, tol):
        return any(abs(t - p) <= tol for p in pts)

    beat_align = None
    if bpm and conf >= 0.2 and cuts:
        period = 60.0 / bpm
        grid = [phase + k * period for k in range(int(duration / period) + 2)]
        on = sum(1 for c in cuts if near(c, grid, 0.07))
        beat_align = {"cuts_on_beat_share": round(on / float(len(cuts)), 2),
                      "chance_level": round(min(1.0, 0.14 / period), 2)}
    secs = max(1, int(math.ceil(duration)))
    per_sec = []
    for s in range(secs):
        seg = env[int(s / HOP):int((s + 1) / HOP)]
        per_sec.append(round(max(seg), 1) if seg else -100.0)
    return {
        "present": True,
        "peak_dbfs": round(peak, 1),
        "silence_share": round(sum(silent) / float(len(silent)), 3),
        "pauses_over_250ms": pauses[:200],
        "pause_count": len(pauses),
        "tempo_bpm": bpm, "tempo_confidence": conf,
        "tempo_note": ("strong steady pulse: music with a clear beat" if conf >= 0.45 else
                       "some pulse: music under voice, or rhythmic speech" if conf >= 0.2 else
                       "no reliable beat: speech-led, ambient, or free-time music"),
        "beat_alignment": beat_align,
        "audio_hits": [round(h, 2) for h in hits_merged[:200]],
        "cuts_on_audio_hits_share": round(sum(1 for c in cuts if near(c, hits_merged, 0.1)) / float(len(cuts)), 2)
        if cuts else None,
        "loudness_per_second_db": per_sec,
    }


# ---------------------------------------------------------------- transcript
def parse_vtt_or_srt(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    blocks = re.split(r"\n\s*\n", text.replace("\r", ""))
    segs = []
    tre = re.compile(r"(\d+:)?(\d{1,2}):(\d{2})[.,](\d{3})\s*-->\s*(\d+:)?(\d{1,2}):(\d{2})[.,](\d{3})")

    def secs(h, m, s, ms):
        return (int(h[:-1]) if h else 0) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0

    for b in blocks:
        lines = [ln for ln in b.split("\n") if ln.strip()]
        for i, ln in enumerate(lines):
            m = tre.search(ln)
            if m:
                g = m.groups()
                body = " ".join(lines[i + 1:])
                body = re.sub(r"<[^>]+>", "", body)
                body = re.sub(r"\s+", " ", body).strip()
                if body:
                    segs.append({"start": secs(*g[:4]), "end": secs(*g[4:]), "text": body})
                break
    # YouTube auto-captions roll: each cue repeats the previous line. Keep only the new words.
    clean, prev = [], ""
    for s in segs:
        t = s["text"]
        if prev and t.startswith(prev):
            t = t[len(prev):].strip()
        elif prev and prev in t:
            t = t.split(prev, 1)[1].strip()
        if t and (not clean or t != clean[-1]["text"]):
            clean.append({"start": round(s["start"], 2), "end": round(s["end"], 2), "text": t})
        prev = s["text"]
    return clean


def load_env_key(name):
    if os.environ.get(name):
        return os.environ[name]
    for f in (os.path.expanduser("~/.config/watch/.env"), ".env"):
        if os.path.exists(f):
            with open(f) as fh:
                for line in fh:
                    if line.strip().startswith(name + "="):
                        return line.split("=", 1)[1].strip().strip("'\"")
    return None


def whisper_groq(path, out_dir, key):
    audio = os.path.join(out_dir, "speech.mp3")
    run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", "-i", path, "-vn", "-ac", "1",
         "-ar", "16000", "-b:a", "48k", audio])
    if os.path.getsize(audio) > 24 * 1024 * 1024:
        print("audio too long for one Whisper upload (25 MB); skipping transcript", file=sys.stderr)
        return None
    boundary = uuid.uuid4().hex
    parts = []
    for k, v in (("model", "whisper-large-v3-turbo"), ("response_format", "verbose_json"),
                 ("timestamp_granularities[]", "segment"), ("timestamp_granularities[]", "word")):
        parts.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n" % (boundary, k, v)).encode())
    with open(audio, "rb") as fh:
        data = fh.read()
    parts.append(("--%s\r\nContent-Disposition: form-data; name=\"file\"; filename=\"speech.mp3\"\r\n"
                  "Content-Type: audio/mpeg\r\n\r\n" % boundary).encode() + data + b"\r\n")
    parts.append(("--%s--\r\n" % boundary).encode())
    req = urllib.request.Request("https://api.groq.com/openai/v1/audio/transcriptions", data=b"".join(parts),
                                 headers={"Authorization": "Bearer " + key,
                                          "Content-Type": "multipart/form-data; boundary=" + boundary,
                                          "User-Agent": "video-revengine/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            res = json.loads(r.read().decode("utf-8"))
    except Exception as e:  # noqa: BLE001
        print("Whisper (Groq) failed: %s" % e, file=sys.stderr)
        return None
    finally:
        os.remove(audio)
    segs = [{"start": round(s["start"], 2), "end": round(s["end"], 2), "text": s["text"].strip()}
            for s in res.get("segments", [])]
    words = [{"start": round(w["start"], 2), "end": round(w["end"], 2), "word": w["word"].strip()}
             for w in res.get("words", [])]
    return {"source": "whisper (groq)", "language": res.get("language"), "segments": segs, "words": words}


def get_transcript(path, work, given, no_whisper):
    if given:
        if given.endswith(".json"):
            t = read_json(given)
            return t if "segments" in t else {"source": given, "segments": t}
        return {"source": given, "segments": parse_vtt_or_srt(given)}
    caps = sorted(glob.glob(os.path.join(work, "captions.*")))
    if caps:
        pref = [c for c in caps if ".en" in c and "orig" not in c] or caps
        return {"source": os.path.basename(pref[0]), "segments": parse_vtt_or_srt(pref[0])}
    key = None if no_whisper else load_env_key("GROQ_API_KEY")
    if key:
        t = whisper_groq(path, work, key)
        if t:
            return t
    return {"source": "none", "segments": [],
            "note": "No captions and no GROQ_API_KEY: pass --transcript, or set GROQ_API_KEY for Whisper."}


def speech_report(tr, duration):
    segs = tr.get("segments") or []
    if not segs:
        return {"has_speech_transcript": False}
    words = sum(len(s["text"].split()) for s in segs)
    spoken = sum(max(0.0, s["end"] - s["start"]) for s in segs)
    return {"has_speech_transcript": True, "words": words,
            "wpm_over_whole_video": round(words / (duration / 60.0), 1) if duration else None,
            "wpm_while_talking": round(words / (spoken / 60.0), 1) if spoken else None,
            "first_word_at": segs[0]["start"], "first_line": segs[0]["text"],
            "last_line": segs[-1]["text"], "speech_coverage": round(min(1.0, spoken / duration), 2) if duration else None}


def words_in(tr, a, b):
    if tr.get("words"):
        return " ".join(w["word"] for w in tr["words"] if a <= (w["start"] + w["end"]) / 2 < b)
    out = []
    for s in tr.get("segments", []):
        if s["end"] <= a or s["start"] >= b:
            continue
        ws = s["text"].split()
        span = max(1e-3, s["end"] - s["start"])
        for i, w in enumerate(ws):
            t = s["start"] + span * (i + 0.5) / len(ws)
            if a <= t < b:
                out.append(w)
    return " ".join(out)


# ---------------------------------------------------------------- colour
def palette(image_paths, k=6):
    counts = {}
    for p in image_paths:
        proc = subprocess.run(["ffmpeg", "-v", "error", "-i", p, "-vf", "scale=24:24", "-f", "rawvideo",
                               "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
        b = proc.stdout
        for i in range(0, len(b) - 2, 3):
            key = (b[i] // 32, b[i + 1] // 32, b[i + 2] // 32)
            counts[key] = counts.get(key, 0) + 1
    total = float(sum(counts.values()) or 1)
    top = sorted(counts.items(), key=lambda kv: -kv[1])[:k]
    return [{"hex": "#%02x%02x%02x" % tuple(c * 32 + 16 for c in key), "share": round(n / total, 3)}
            for key, n in top]


def grade_words(bright, contrast, sat, warm):
    w = []
    w.append("bright/airy" if bright > 0.55 else "dark/moody" if bright < 0.33 else "mid-key")
    w.append("punchy high contrast" if contrast > 0.72 else "flat/low contrast (log or faded look)"
             if contrast < 0.45 else "normal contrast")
    w.append("vivid saturated" if sat > 0.45 else "muted/desaturated" if sat < 0.18 else "natural saturation")
    w.append("warm (orange/yellow)" if warm > 6 else "cool (teal/blue)" if warm < -6 else "neutral white balance")
    return ", ".join(w)


# ---------------------------------------------------------------- report
def pacing_curve(cuts, duration, windows=10):
    if duration <= 0:
        return []
    size = duration / windows
    return [round(sum(1 for c in cuts if i * size <= c < (i + 1) * size) / (size / 60.0), 1) for i in range(windows)]


def shape_of(curve):
    if not curve or max(curve) == 0:
        return "no cuts"
    a, b = mean(curve[:3]), mean(curve[-3:])
    if a > b * 1.5:
        return "front-loaded: fastest cutting in the opening, then it relaxes"
    if b > a * 1.5:
        return "accelerating: cutting speeds up toward the end"
    return "steady rhythm from start to end"


def buckets(durs):
    edges = [(0, 0.5), (0.5, 1), (1, 2), (2, 4), (4, 8), (8, 1e9)]
    names = ["<0.5s", "0.5-1s", "1-2s", "2-4s", "4-8s", "8s+"]
    return {n: sum(1 for d in durs if lo <= d < hi) for n, (lo, hi) in zip(names, edges)}


def write_timeline(path, a):
    L = []
    g = a["global"]
    L.append("# Watch log: %s\n" % (a.get("title") or os.path.basename(a["file"])))
    L.append("Read this top to bottom with the contact sheets open, the way you would watch it: "
             "each row of a sheet is one shot, left to right = start, middle, end of that shot. "
             "Compare the three frames to see the motion inside the shot.\n")
    L.append("## At a glance\n")
    L.append("- Length %s, %d shots, %.1f cuts/min, average shot %.2fs (median %.2fs, shortest %.2fs, longest %.2fs)"
             % (tc(a["duration"]), g["shots"], g["cuts_per_minute"], g["avg_shot_s"], g["median_shot_s"],
                g["min_shot_s"], g["max_shot_s"]))
    L.append("- Shot lengths: %s" % ", ".join("%s: %d" % kv for kv in g["shot_length_buckets"].items()))
    L.append("- Pacing (cuts/min in 10 equal slices): %s -> %s" % (g["pacing_curve"], g["pacing_shape"]))
    L.append("- Motion mix: %s" % ", ".join("%s %d" % kv for kv in g["motion_mix"].items()))
    L.append("- Look: %s (brightness %.2f, contrast %.2f, saturation %.2f, warmth %+.1f)"
             % (g["grade"], g["brightness"], g["contrast"], g["saturation"], g["warmth"]))
    L.append("- Palette: %s" % ", ".join("%s (%d%%)" % (p["hex"], p["share"] * 100) for p in g["palette"]))
    au = a["audio"]
    if au.get("present"):
        L.append("- Sound: peak %s dBFS, %d%% near-silence, %d pauses >250ms, tempo %s BPM (confidence %s: %s)"
                 % (au["peak_dbfs"], au["silence_share"] * 100, au["pause_count"], au["tempo_bpm"],
                    au["tempo_confidence"], au["tempo_note"]))
        if au.get("beat_alignment"):
            ba = au["beat_alignment"]
            L.append("- Cuts on the beat: %d%% (chance would be ~%d%%)" % (ba["cuts_on_beat_share"] * 100,
                                                                          ba["chance_level"] * 100))
        if au.get("cuts_on_audio_hits_share") is not None:
            L.append("- Cuts that land on an audio hit (whoosh/impact/beat drop): %d%%"
                     % (au["cuts_on_audio_hits_share"] * 100))
    else:
        L.append("- Sound: no audio track")
    sp = a["speech"]
    if sp.get("has_speech_transcript"):
        L.append("- Speech: %d words, %s wpm while talking, first word at %ss, %d%% of runtime has speech"
                 % (sp["words"], sp["wpm_while_talking"], sp["first_word_at"], (sp["speech_coverage"] or 0) * 100))
        L.append("- Opening line: \"%s\"" % sp["first_line"])
    else:
        L.append("- Speech: no transcript (%s)" % a["transcript_source"])
    if a["events"]:
        L.append("- Transitions other than hard cuts: %s" % "; ".join(
            "%s %s" % (e["type"], ("%s-%s" % (e["start"], e["end"])) if "start" in e else e.get("times"))
            for e in a["events"][:12]))
    if a["flash_cuts"]:
        L.append("- Flash/blip cuts (two cuts < min shot apart): %s" % a["flash_cuts"][:20])
    L.append("\n## Images to look at, in this order\n")
    if a.get("hook_strip"):
        L.append("1. `%s`: the first 3 seconds at 4 fps (the hook)" % a["hook_strip"])
    for i, s in enumerate(a["sheets"], 2):
        L.append("%d. `%s`" % (i, s))
    if a.get("text_frames"):
        L.append("%d. sharp frames for reading on-screen text: %s" % (len(a["sheets"]) + 2,
                                                                       ", ".join("`%s`" % t for t in a["text_frames"])))
    L.append("\n## Shot by shot\n")
    L.append("| shot | time | len | sheet/row | motion | light | words heard during the shot |")
    L.append("|---|---|---|---|---|---|---|")
    for s in a["shots"]:
        L.append("| %s | %s-%s | %.2fs | %s r%s | %s (%s) | b%.2f c%.2f s%.2f w%+.0f | %s |" % (
            s["id"], tc(s["start"]), tc(s["end"]), s["duration"], os.path.basename(s.get("sheet", "")),
            s.get("sheet_row", ""), s["motion_label"], s["motion_trend"], s["brightness"], s["contrast"],
            s["saturation"], s["warmth"], (s.get("said") or "").replace("|", "/")[:160]))
    checks = [s for s in a["shots"] if s.get("check")]
    if checks:
        L.append("\n## Look closer\n")
        for s in checks:
            L.append("- %s (%s-%s): %s `ffmpeg -ss %.2f -t %.2f -i <source> -vf fps=2,scale=320:-2,tile=8x%d "
                     "-frames:v 1 zoom_%s.jpg`" % (s["id"], tc(s["start"]), tc(s["end"]), s["check"], s["start"],
                                                   s["duration"], max(1, int(s["duration"] * 2 / 8 + 0.999)), s["id"]))
    L.append("\n## Your job now\n")
    L.append("Open every image above in order. For each shot write what a viewer SEES (subject, framing, "
             "camera move, on-screen text and how it animates), HEARS (line, music, sfx) and FEELS (why "
             "this shot is here). Then describe the whole: hook, structure, turning points, payoff, CTA.")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L) + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("work", help="work folder from fetch.py (holds source.*)")
    ap.add_argument("--transcript", help="your own transcript: .vtt, .srt or whisper-style .json")
    ap.add_argument("--threshold", type=float, default=10.0, help="cut sensitivity, scdet score 0-100 (default 10; "
                    "lower finds softer cuts, higher ignores fast motion)")
    ap.add_argument("--min-shot", type=float, default=0.12, help="cuts closer than this are a flash (default 0.12s)")
    ap.add_argument("--rows", type=int, default=0, help="shots per contact sheet (default 3 vertical / 4 other)")
    ap.add_argument("--max-shots", type=int, default=120, help="cap on shots drawn into sheets (all are measured)")
    ap.add_argument("--text-frames", type=int, default=6, help="sharp 720px frames for reading text (default 6)")
    ap.add_argument("--no-whisper", action="store_true", help="never send audio to Whisper")
    a = ap.parse_args()
    need("ffmpeg", "ffprobe")
    work = a.work
    path = find_video(work)
    meta = read_json(os.path.join(work, "source.json")) if os.path.exists(os.path.join(work, "source.json")) else {}
    info = ffprobe_json(path)
    v = [s for s in info["streams"] if s.get("codec_type") == "video"][0]
    duration = ratio(info["format"].get("duration"), 0) or ratio(v.get("duration"), 0)
    w, h = int(v["width"]), int(v["height"])
    if any(abs(int(sd.get("rotation", 0))) in (90, 270) for sd in v.get("side_data_list") or []):
        w, h = h, w
    long_video = duration > 20 * 60

    print("watching %s (%s) ..." % (os.path.basename(path), tc(duration)))
    frames = frame_stats(path, work, long_video)
    if not frames:
        sys.exit("could not decode any frames")
    cuts, flashes = find_cuts(frames, a.threshold, a.min_shot)
    edge = max(a.min_shot, 0.2)
    cuts = [c for c in cuts if edge <= c <= duration - edge]  # poster frame at 0:00, trailing blips
    shots = build_shots(frames, cuts, duration)
    events = gradual_events(frames, cuts)

    print("  %d shots; reading the sound ..." % len(shots))
    au = audio_report(decode_audio(path), cuts, duration)
    print("  transcript ...")
    tr = get_transcript(path, work, a.transcript, a.no_whisper)
    write_json(os.path.join(work, "transcript.json"), tr)
    for s in shots:
        s["said"] = words_in(tr, s["start"], s["end"])
        if au.get("present"):
            sec = au["loudness_per_second_db"][int(s["start"]):int(math.ceil(s["end"])) or 1]
            s["loudness_db"] = max(sec) if sec else None

    print("  drawing filmstrips ...")
    cw = cell_width(w, h)
    drawn = shots if len(shots) <= a.max_shots else \
        [shots[int(i * len(shots) / float(a.max_shots))] for i in range(a.max_shots)]
    fdir = os.path.join(work, ".frames")
    shutil.rmtree(fdir, ignore_errors=True)
    files = extract_frames(path, [n for s in drawn for n in s["frame_indices"]], cw, fdir, long_video=long_video)
    rows = a.rows or (3 if h > w * 1.2 else 4)
    sheets = make_sheets(drawn, files, work, rows)
    pal = palette([os.path.join(work, s) for s in sheets])
    shutil.rmtree(fdir, ignore_errors=True)
    hook = hook_strip(path, work, cw, seconds=min(3.0, duration))

    tdir = os.path.join(work, "text")
    shutil.rmtree(tdir, ignore_errors=True)
    text_frames = []
    if a.text_frames > 0:
        pick = [shots[int(i * len(shots) / float(min(a.text_frames, len(shots))))]
                for i in range(min(a.text_frames, len(shots)))]
        tf = extract_frames(path, [s["frame_indices"][1] for s in pick], 720, tdir, label=True, long_video=long_video)
        for s in pick:
            dst = os.path.join(tdir, "%s.jpg" % s["id"])
            if s["frame_indices"][1] in tf and os.path.exists(tf[s["frame_indices"][1]]):
                os.replace(tf[s["frame_indices"][1]], dst)
                text_frames.append(os.path.relpath(dst, work))
        for leftover in glob.glob(os.path.join(tdir, "f_*.jpg")):
            os.remove(leftover)

    durs = [s["duration"] for s in shots]
    mix = {}
    for s in shots:
        mix[s["motion_label"]] = mix.get(s["motion_label"], 0) + 1
    tw = sum(durs) or 1
    wavg = lambda k: sum(s[k] * s["duration"] for s in shots) / tw  # noqa: E731
    curve = pacing_curve(cuts, duration)
    g = {
        "shots": len(shots), "cuts": len(cuts),
        "cuts_per_minute": round(len(cuts) / (duration / 60.0), 1) if duration else 0,
        "avg_shot_s": round(mean(durs), 2), "median_shot_s": round(median(durs), 2),
        "min_shot_s": round(min(durs), 2), "max_shot_s": round(max(durs), 2),
        "shot_length_buckets": buckets(durs), "pacing_curve": curve, "pacing_shape": shape_of(curve),
        "motion_mix": mix, "brightness": round(wavg("brightness"), 3), "contrast": round(wavg("contrast"), 3),
        "saturation": round(wavg("saturation"), 3), "warmth": round(wavg("warmth"), 1), "palette": pal,
    }
    g["grade"] = grade_words(g["brightness"], g["contrast"], g["saturation"], g["warmth"])
    out = {
        "file": os.path.abspath(path), "title": meta.get("title"), "duration": round(duration, 3),
        "width": w, "height": h, "cut_threshold": a.threshold,
        "global": g, "audio": au, "speech": speech_report(tr, duration),
        "transcript_source": tr.get("source"), "events": events, "flash_cuts": flashes,
        "shots": shots, "sheets": sheets, "hook_strip": hook, "text_frames": text_frames,
    }
    write_json(os.path.join(work, "analysis.json"), out)
    write_timeline(os.path.join(work, "timeline.md"), out)
    print("  %d shots | %.1f cuts/min | avg shot %.2fs | %s | tempo %s BPM | transcript: %s"
          % (g["shots"], g["cuts_per_minute"], g["avg_shot_s"], g["grade"], au.get("tempo_bpm"), tr.get("source")))
    print("wrote %s/analysis.json, timeline.md, %d sheets, hook.jpg, %d text frames"
          % (work, len(sheets), len(text_frames)))


if __name__ == "__main__":
    main()
