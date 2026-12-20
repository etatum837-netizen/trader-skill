#!/usr/bin/env python3
"""Step 5: make YOUR video in THEIR style. Your script, your footage, their format and editing DNA.

    python3 recreate.py --style revengine/<slug>/style.json --script my_script.txt \
        [--media my_clips/ or a.mp4 b.jpg ...] [--voice voiceover.mp3] [--music track.mp3] \
        --out out/my_video.mp4 [--plan-only]

The script file, one beat per line:

    HOOK: The on-screen title for the first seconds (optional)
    First thing you say.
    Second thing you say. | clips/closeup.mp4      <- pin a clip or image to this beat
    # comments are ignored
    END: Follow for part 2 (optional end card)

What it does with the style spec (style.json from draft_style.py, fixed up by the stylist):
  * timing: from your voiceover (word-exact if GROQ_API_KEY is set, else by word count),
    otherwise from the reference's words per minute
  * cuts: each beat is split into shots at the reference's average shot length, the first
    shot is held for the reference's hook length, cuts snap to the music beat when the
    reference cuts on the beat
  * picture: your clips/images in order (pinned ones where you pinned them), cropped to the
    reference frame, with its camera motion (push in, pull out, pan, shake); no media = text
    cards on the reference palette
  * transitions: hard cuts or any ffmpeg xfade the reference uses
  * look: measures your assembled footage and steers brightness, contrast, saturation and
    warmth to the reference numbers, plus vignette, grain, LUT, frame holds, bars
  * captions: burned in with the reference treatment (chunked / karaoke highlight / lines,
    font, size, colour, outline or box, position, pop-in), hook title and end card
  * sound: voice + music, music ducked under the voice, loudness-normalised to the
    reference LUFS
  * export: the reference's exact resolution, fps, codec, profile, pixel format, GOP,
    bitrate and audio spec

Writes the video, <name>.ass (the captions, editable in any editor) and <name>.plan.json.
"""

import argparse
import glob
import math
import os
import re
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ffprobe_json, mean, need, ratio, read_json, run, tc, write_json  # noqa: E402

IMAGE_EXT = ("jpg", "jpeg", "png", "webp", "bmp")
VIDEO_EXT = ("mp4", "mov", "mkv", "webm", "m4v", "avi", "gif")


# ---------------------------------------------------------------- script + timing
def parse_script(path):
    hook = end = None
    beats = []
    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.upper().startswith("HOOK:"):
                hook = line[5:].strip()
                continue
            if line.upper().startswith("END:"):
                end = line[4:].strip()
                continue
            pin = None
            if " | " in line:
                line, pin = [x.strip() for x in line.rsplit(" | ", 1)]
            beats.append({"text": line, "pin": pin})
    if not beats and not hook:
        sys.exit("the script has no lines")
    return hook, beats, end


def duration_of(path):
    return ratio(ffprobe_json(path)["format"].get("duration"), 0)


def word_times_from_voice(voice, beats, work, no_whisper):
    """Script words -> times. Whisper word timestamps when available, else spread by characters."""
    words = [w for b in beats for w in b["text"].split()]
    total = duration_of(voice)
    if not no_whisper:
        try:
            import analyze
            key = analyze.load_env_key("GROQ_API_KEY")
            tr = analyze.whisper_groq(voice, work, key) if key else None
        except Exception as e:  # noqa: BLE001
            print("whisper alignment skipped: %s" % e, file=sys.stderr)
            tr = None
        if tr and tr.get("words"):
            ww = tr["words"]
            out = []
            for j in range(len(words)):
                k = min(len(ww) - 1, int(j * len(ww) / float(len(words))))
                k2 = min(len(ww) - 1, int((j + 1) * len(ww) / float(len(words))) - 1)
                out.append((ww[k]["start"], max(ww[k2]["end"], ww[k]["start"] + 0.05)))
            return out, total, "whisper word timestamps"
    chars = [len(w) + 1 for w in words]
    lead, tail = 0.15, 0.3
    span = max(0.5, total - lead - tail)
    out, t = [], lead
    for c in chars:
        d = span * c / float(sum(chars))
        out.append((t, t + d))
        t += d
    return out, total, "spread by word length (set GROQ_API_KEY for word-exact timing)"


def word_times_from_wpm(beats, wpm, hook_pad):
    out, t = [], hook_pad
    per = 60.0 / max(60.0, wpm)
    for b in beats:
        ws = b["text"].split()
        for w in ws:
            d = per * (0.6 + 0.4 * len(w) / 5.0)
            out.append((t, t + d))
            t += d
        t += per * 0.6  # breath between beats
    return out, t + 0.2, "reference pace %d wpm" % wpm


def beat_spans(beats, wt, total):
    spans, i = [], 0
    for b in beats:
        n = len(b["text"].split())
        a = wt[i][0] if n else (spans[-1][1] if spans else 0.0)
        i += n
        spans.append([a, None])
    for k in range(len(spans)):
        spans[k][1] = spans[k + 1][0] if k + 1 < len(spans) else total
    spans[0][0] = 0.0
    return spans


def plan_cuts(spans, total, pace, end_dur):
    avg = max(0.3, pace.get("avg_shot_s") or 1.5)
    mn = max(0.2, pace.get("min_shot_s") or 0.4)
    mx = max(mn + 0.1, pace.get("max_shot_s") or avg * 2.5)
    cuts = set()
    for a, b in spans:
        cuts.add(round(a, 3))
        n = max(1, int(round((b - a) / avg)))
        while (b - a) / n > mx:
            n += 1
        for k in range(1, n):
            cuts.add(round(a + (b - a) * k / n, 3))
    hook = pace.get("hook_shot_s")
    if hook and spans and spans[0][1] - spans[0][0] > hook + mn:
        first_beat = [c for c in cuts if 0 < c < spans[0][1]]
        for c in first_beat:
            cuts.discard(c)
        cuts.add(round(hook, 3))
        rest_a, rest_b = hook, spans[0][1]
        n = max(1, int(round((rest_b - rest_a) / avg)))
        for k in range(1, n):
            cuts.add(round(rest_a + (rest_b - rest_a) * k / n, 3))
    if pace.get("cut_on_beat") and pace.get("bpm"):
        period = 60.0 / pace["bpm"]
        cuts = {round(round(c / period) * period, 3) for c in cuts}
    cuts = sorted(c for c in cuts if 0 <= c < total)
    if not cuts or cuts[0] > 0:
        cuts = [0.0] + cuts
    merged = [cuts[0]]
    for c in cuts[1:]:
        if c - merged[-1] >= mn and total - c >= mn * 0.75:
            merged.append(c)
    bounds = merged + [total]
    shots = [{"start": bounds[i], "end": bounds[i + 1]} for i in range(len(bounds) - 1)]
    if end_dur:
        shots.append({"start": total, "end": total + end_dur, "end_card": True})
    return shots


# ---------------------------------------------------------------- media
def collect_media(items):
    files = []
    for it in items or []:
        if os.path.isdir(it):
            for f in sorted(os.listdir(it)):
                if f.rsplit(".", 1)[-1].lower() in IMAGE_EXT + VIDEO_EXT:
                    files.append(os.path.join(it, f))
        elif os.path.isfile(it):
            files.append(it)
        else:
            sys.exit("media not found: %s" % it)
    return files


def assign_media(shots, spans, beats, media):
    cursor, idx = {}, 0
    for s in shots:
        if s.get("end_card"):
            s["media"] = None
            continue
        mid = (s["start"] + s["end"]) / 2
        b = next((k for k, (a, e) in enumerate(spans) if a <= mid < e), len(spans) - 1)
        s["beat"] = b
        pick = beats[b]["pin"] if b < len(beats) else None
        if pick and not os.path.isfile(pick):
            sys.exit("pinned media not found: %s" % pick)
        if not pick and media:
            pick = media[idx % len(media)]
            idx += 1
        s["media"] = pick
        if pick and pick.rsplit(".", 1)[-1].lower() in VIDEO_EXT:
            d = cursor.get(pick, 0.0)
            length = cursor.setdefault(pick + "#len", duration_of(pick))
            if d + (s["end"] - s["start"]) > length:
                d = 0.0
            s["offset"] = round(d, 3)
            cursor[pick] = d + (s["end"] - s["start"])


# ---------------------------------------------------------------- render
def motion_filter(style, i, W, H, L, zoom):
    style = {"alternate": ("push_in" if i % 2 == 0 else "pull_out")}.get(style, style)
    if style == "push_in":
        return "scale=w='trunc(%d*(1+%g*t/%g)/2)*2':h=-2:eval=frame,crop=%d:%d" % (W, zoom, L, W, H)
    if style == "pull_out":
        return "scale=w='trunc(%d*(1+%g*(1-t/%g))/2)*2':h=-2:eval=frame,crop=%d:%d" % (W, zoom, L, W, H)
    if style == "pan":
        return "scale=%d:-2,crop=%d:%d:x='(iw-ow)*t/%g':y='(ih-oh)/2'" % (int(W * (1 + zoom)) // 2 * 2, W, H, L)
    if style == "shake":
        return ("scale=%d:-2,crop=%d:%d:x='(iw-ow)/2+(iw-ow)/4*sin(t*37)':y='(ih-oh)/2+(ih-oh)/4*cos(t*29)'"
                % (int(W * (1 + zoom)) // 2 * 2, W, H))
    return None


def render_segment(i, s, spec, tmp, L):
    f = spec["format"]
    W, H, F = f["width"], f["height"], f["fps"]
    cover = "scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,setsar=1" % (W, H, W, H)
    mot = motion_filter(spec["motion"].get("style", "static"), i, W, H, L, spec["motion"].get("zoom", 0.08))
    m = s.get("media")
    if m and m.rsplit(".", 1)[-1].lower() in IMAGE_EXT:
        inp = ["-loop", "1", "-framerate", str(F), "-t", "%.3f" % L, "-i", m]
    elif m:
        inp = ["-stream_loop", "-1", "-ss", "%.3f" % s.get("offset", 0), "-t", "%.3f" % L, "-i", m]
    else:
        cols = spec.get("background", {}).get("colors") or ["#111111", "#333333"]
        c0, c1 = cols[i % len(cols)], cols[(i + 1) % len(cols)]
        inp = ["-f", "lavfi", "-t", "%.3f" % L, "-i",
               "gradients=s=%dx%d:c0=%s:c1=%s:r=%s:speed=0.008" % (W, H, c0, c1, F)]
    vf = ",".join(x for x in [cover, "fps=%s" % F, "setpts=PTS-STARTPTS", mot, "setsar=1", "format=yuv420p"] if x)
    out = os.path.join(tmp, "seg_%04d.mp4" % i)
    run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y"] + inp +
        ["-an", "-vf", vf, "-t", "%.3f" % L, "-r", str(F), "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
         "-pix_fmt", "yuv420p", out])
    return out


def assemble(segs, shots, spec, tmp):
    tr = spec.get("transitions", {})
    kind, td = tr.get("type", "cut"), float(tr.get("duration") or 0)
    out = os.path.join(tmp, "assembled.mp4")
    if kind == "cut" or td <= 0 or len(segs) < 2:
        lst = os.path.join(tmp, "list.txt")
        with open(lst, "w") as fh:
            fh.write("".join("file '%s'\n" % os.path.basename(p) for p in segs))
        run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst,
             "-c", "copy", out])
        return out
    inputs, chain, prev = [], [], "[0:v]"
    for p in segs:
        inputs += ["-i", p]
    for k in range(1, len(segs)):
        lab = "[x%d]" % k
        chain.append("%s[%d:v]xfade=transition=%s:duration=%g:offset=%.3f%s" % (prev, k, kind, td,
                                                                               shots[k]["start"], lab))
        prev = lab
    run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y"] + inputs +
        ["-filter_complex", ";".join(chain), "-map", prev, "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
         "-pix_fmt", "yuv420p", out])
    return out


def measure(path):
    import analyze
    fr = analyze.frame_stats(path, os.path.dirname(path), True)
    return {"brightness": mean([f.get("YAVG", 0) for f in fr]) / 255,
            "contrast": mean([f.get("YHIGH", 0) - f.get("YLOW", 0) for f in fr]) / 255,
            "saturation": mean([f.get("SATAVG", 0) for f in fr]) / 128,
            "warmth": mean([(f.get("VAVG", 128) - 128) - (f.get("UAVG", 128) - 128) for f in fr])}


def clamp(x, a, b):
    return max(a, min(b, x))


def grade_chain(spec, assembled, has_media):
    g = spec.get("grade", {})
    man = g.get("manual", {})
    b, c, s, gm, warm = man.get("brightness", 0), man.get("contrast", 1), man.get("saturation", 1), \
        man.get("gamma", 1), 0.0
    note = "manual only"
    tgt = g.get("match")
    if tgt and has_media:
        cur = measure(assembled)
        b += clamp(tgt["brightness"] - cur["brightness"], -0.25, 0.25)
        c *= clamp(tgt["contrast"] / max(0.05, cur["contrast"]), 0.7, 1.5)
        s *= clamp(tgt["saturation"] / max(0.02, cur["saturation"]), 0.3, 2.2)
        warm = clamp((tgt["warmth"] - cur["warmth"]) / 150.0, -0.35, 0.35)
        note = "matched: footage b%.2f c%.2f s%.2f w%+.0f -> reference b%.2f c%.2f s%.2f w%+.0f" % (
            cur["brightness"], cur["contrast"], cur["saturation"], cur["warmth"],
            tgt["brightness"], tgt["contrast"], tgt["saturation"], tgt["warmth"])
    fl = ["eq=brightness=%.3f:contrast=%.3f:saturation=%.3f:gamma=%.3f" % (b, c, s, gm)]
    if abs(warm) > 0.01:
        fl.append("colorbalance=rm=%.3f:bm=%.3f:rs=%.3f:bs=%.3f" % (warm, -warm, warm / 2, -warm / 2))
    if g.get("lut"):
        fl.append("lut3d=file='%s'" % g["lut"].replace("'", ""))
    if g.get("vignette"):
        fl.append("vignette=PI/5")
    if g.get("grain"):
        fl.append("noise=alls=%d:allf=t" % int(g["grain"]))
    return fl, note


# ---------------------------------------------------------------- captions
def ass_color(hexstr, alpha=0.0):
    h = (hexstr or "#FFFFFF").lstrip("#")[:6]
    r, g, b = h[0:2], h[2:4], h[4:6]
    return "&H%02X%s%s%s" % (int(round(alpha * 255)), b, g, r)


def ass_time(t):
    t = max(0.0, t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    cs = int(round((s - int(s)) * 100))
    if cs == 100:
        s, cs = s + 1, 0
    return "%d:%02d:%02d.%02d" % (h, m, int(s), cs)


def esc(text):
    return text.replace("\\", "\\\\").replace("{", "(").replace("}", ")").replace("\n", "\\N")


def style_line(name, cap, W, H):
    pos = cap.get("position", "center")
    align = {"top": 8, "center": 5, "middle": 5, "lower_third": 2, "bottom": 2}.get(pos, 5)
    mv = int(H * (0.28 if pos == "lower_third" else cap.get("margin_ratio", 0.1)))
    box = cap.get("box")
    oc = ass_color(cap.get("box_color", "#000000"), 1 - cap.get("box_opacity", 0.6)) if box else \
        ass_color(cap.get("outline_color", "#000000"))
    return ("Style: %s,%s,%d,%s,%s,%s,%s,%d,0,0,0,100,100,0,0,%d,%d,%d,%d,%d,%d,%d,1" % (
        name, cap.get("font", "Inter"), int(H * cap.get("size_ratio", 0.055)), ass_color(cap.get("color")),
        ass_color(cap.get("highlight_color", "#FFE600")), oc, oc if box else ass_color("#000000", 0.5),
        -1 if cap.get("bold", True) else 0, 3 if box else 1,
        int(cap.get("outline", 5)) if not box else int(H * 0.008), int(cap.get("shadow", 0)),
        align, int(W * 0.08), int(W * 0.08), mv))


def build_ass(spec, beats, wt, hook, end, total, end_dur):
    f, cap = spec["format"], spec.get("captions", {})
    W, H = f["width"], f["height"]
    hk = dict(cap, **{k: v for k, v in spec.get("hook", {}).items() if not k.startswith("_") and v is not None})
    hk.setdefault("position", "top")
    ec = dict(cap, size_ratio=cap.get("size_ratio", 0.055) * 1.3, position="center")
    L = ["[Script Info]", "ScriptType: v4.00+", "PlayResX: %d" % W, "PlayResY: %d" % H, "WrapStyle: 0",
         "ScaledBorderAndShadow: yes", "", "[V4+ Styles]",
         "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
         "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
         "MarginL, MarginR, MarginV, Encoding",
         style_line("Cap", cap, W, H), style_line("Hook", hk, W, H), style_line("End", ec, W, H),
         "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    up = (lambda x: x.upper()) if cap.get("uppercase") else (lambda x: x)
    pop = r"{\fscx82\fscy82\t(0,90,\fscx100\fscy100)}" if cap.get("pop") else ""
    hi = ass_color(cap.get("highlight_color", "#FFE600"))
    if cap.get("enabled", True):
        mode, per = cap.get("mode", "chunks"), max(1, int(cap.get("words_per_chunk", 3)))
        i = 0
        for b in beats:
            ws = b["text"].split()
            times = wt[i:i + len(ws)]
            # never let a caption outlive the next spoken word (gapless narration otherwise stacks two lines)
            after = wt[i + len(ws)][0] if i + len(ws) < len(wt) else None
            i += len(ws)
            if not ws:
                continue
            if mode == "lines":
                L.append("Dialogue: 0,%s,%s,Cap,,0,0,0,,%s%s" % (ass_time(times[0][0]), ass_time(
                    min(times[-1][1] + 0.15, after) if after is not None else times[-1][1] + 0.15),
                                                                pop, esc(up(" ".join(ws)))))
                continue
            for c in range(0, len(ws), per):
                chunk, ct = ws[c:c + per], times[c:c + per]
                nxt = times[c + per][0] if c + per < len(times) else ct[-1][1] + 0.2
                if after is not None:
                    nxt = min(nxt, after)
                if mode == "karaoke":
                    for j in range(len(chunk)):
                        a = ct[j][0]
                        e = ct[j + 1][0] if j + 1 < len(chunk) else nxt
                        txt = " ".join(("{\\c%s}%s{\\r}" % (hi, esc(up(w)))) if k == j else esc(up(w))
                                       for k, w in enumerate(chunk))
                        L.append("Dialogue: 0,%s,%s,Cap,,0,0,0,,%s%s" % (ass_time(a), ass_time(e),
                                                                        pop if j == 0 else "", txt))
                else:
                    L.append("Dialogue: 0,%s,%s,Cap,,0,0,0,,%s%s" % (ass_time(ct[0][0]), ass_time(nxt), pop,
                                                                    esc(up(" ".join(chunk)))))
    if hook:
        L.append("Dialogue: 1,%s,%s,Hook,,0,0,0,,%s%s" % (ass_time(0), ass_time(spec.get("hook", {}).get("duration", 2.5)),
                                                         pop, esc(up(hook))))
    if end:
        L.append("Dialogue: 1,%s,%s,End,,0,0,0,,%s%s" % (ass_time(total), ass_time(total + end_dur), pop, esc(up(end))))
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--style", required=True, help="style.json (from draft_style.py, checked by the stylist)")
    ap.add_argument("--script", required=True, help="your script, one beat per line (HOOK: / END: optional)")
    ap.add_argument("--media", nargs="*", help="your clips/images (files or folders), used in order")
    ap.add_argument("--voice", help="your voiceover (timing comes from it)")
    ap.add_argument("--music", help="music bed (looped/trimmed, ducked under the voice)")
    ap.add_argument("--out", required=True, help="output video, e.g. out/my_video.mp4")
    ap.add_argument("--plan-only", action="store_true", help="print and save the shot plan, render nothing")
    ap.add_argument("--no-whisper", action="store_true", help="never send the voiceover to Whisper")
    ap.add_argument("--keep-temp", action="store_true")
    a = ap.parse_args()
    need("ffmpeg", "ffprobe")
    spec = read_json(a.style)
    f = spec["format"]
    hook, beats, end = parse_script(a.script)
    media = collect_media(a.media)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)) or ".", exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="recreate_")
    base = os.path.splitext(a.out)[0]

    if a.voice:
        wt, total, timing = word_times_from_voice(a.voice, beats, tmp, a.no_whisper)
    else:
        wt, total, timing = word_times_from_wpm(beats, spec["pacing"].get("wpm") or 160,
                                                0.6 if hook and not beats else 0.0)
    if not beats:
        total = max(total, spec.get("hook", {}).get("duration", 2.5))
    end_dur = float(spec.get("end_card", {}).get("duration") or 1.5) if end else 0.0
    spans = beat_spans(beats, wt, total) if beats else [[0.0, total]]
    shots = plan_cuts(spans, total, spec["pacing"], end_dur)
    assign_media(shots, spans, beats or [{"text": "", "pin": None}], media)
    full = total + end_dur

    plan = {"style": spec.get("name"), "reference": spec.get("reference"), "timing": timing,
            "duration": round(full, 3), "shots": shots, "hook": hook, "end": end,
            "format": "%dx%d @ %s fps" % (f["width"], f["height"], f["fps"])}
    write_json(base + ".plan.json", plan)
    print("PLAN  %s | %s | %d shots | %s | timing: %s" % (spec.get("name"), plan["format"], len(shots), tc(full), timing))
    for k, s in enumerate(shots):
        print("  %02d %s-%s %.2fs  %-28s %s" % (k + 1, tc(s["start"]), tc(s["end"]), s["end"] - s["start"],
                                               os.path.basename(s["media"]) if s.get("media") else
                                               ("END CARD" if s.get("end_card") else "text card"),
                                               (beats[s["beat"]]["text"][:50] if beats and "beat" in s else "")))
    if a.plan_only:
        print("plan saved: %s.plan.json" % base)
        return

    td = float(spec.get("transitions", {}).get("duration") or 0) \
        if spec.get("transitions", {}).get("type", "cut") != "cut" else 0.0
    segs = []
    for k, s in enumerate(shots):
        L = (s["end"] - s["start"]) + (td if k < len(shots) - 1 else 0)
        segs.append(render_segment(k, s, spec, tmp, L))
        print("  rendered shot %d/%d" % (k + 1, len(shots)), end="\r")
    print()
    assembled = assemble(segs, shots, spec, tmp)
    vfl, gnote = grade_chain(spec, assembled, bool(media))
    print("GRADE %s" % gnote)

    hold = int(spec["pacing"].get("frame_hold") or 1)
    if hold > 1:
        vfl.append("fps=%g,fps=%s" % (f["fps"] / float(hold), f["fps"]))
    bars = spec.get("layout", {}).get("bars", "none")
    if bars == "letterbox":
        bh = int(f["height"] * 0.12)
        vfl.append("drawbox=x=0:y=0:w=iw:h=%d:color=black:t=fill,drawbox=x=0:y=ih-%d:w=iw:h=%d:color=black:t=fill"
                   % (bh, bh, bh))
    ass_path = base + ".ass"
    with open(ass_path, "w", encoding="utf-8") as fh:
        fh.write(build_ass(spec, beats, wt, hook, end, total, end_dur))
    vfl.append("ass=filename='%s'" % os.path.abspath(ass_path).replace("\\", "/").replace(":", "\\:").replace("'", ""))
    vfl.append("format=%s" % f.get("pix_fmt", "yuv420p"))

    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", "-i", assembled]
    au = spec.get("audio", {})
    afc, amap = [], None
    nin = 1
    if a.voice:
        cmd += ["-i", a.voice]
        vi = nin
        nin += 1
    if a.music:
        cmd += ["-stream_loop", "-1", "-i", a.music]
        mi = nin
        nin += 1
    lufs = f.get("loudness_lufs", -14)
    fade = "afade=t=out:st=%.2f:d=1" % max(0, full - 1)
    if a.voice and a.music:
        afc.append("[%d:a]volume=%sdB,asplit=2[v1][v2]" % (vi, au.get("voice_db", 0)))
        afc.append("[%d:a]volume=%sdB,atrim=0:%.3f[m]" % (mi, au.get("music_db", -16), full))
        if au.get("duck_under_voice", True):
            afc.append("[m][v2]sidechaincompress=threshold=0.04:ratio=8:attack=20:release=350[md]")
        else:
            afc.append("[v2]anullsink;[m]anull[md]")
        afc.append("[v1][md]amix=inputs=2:duration=longest:normalize=0,%s,loudnorm=I=%s:TP=-1:LRA=11[a]"
                   % (fade, lufs))
        amap = "[a]"
    elif a.voice:
        afc.append("[%d:a]volume=%sdB,apad,loudnorm=I=%s:TP=-1:LRA=11[a]" % (vi, au.get("voice_db", 0), lufs))
        amap = "[a]"
    elif a.music:
        afc.append("[%d:a]atrim=0:%.3f,%s,loudnorm=I=%s:TP=-1:LRA=11[a]" % (mi, full, fade, lufs))
        amap = "[a]"
    else:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=%s:cl=stereo" % f.get("audio_rate", 48000)]
        amap = "%d:a" % nin
    fc = "[0:v]%s[v]" % ",".join(vfl)
    if afc:
        fc += ";" + ";".join(afc)
    cmd += ["-filter_complex", fc, "-map", "[v]", "-map", amap, "-t", "%.3f" % full]
    cmd += ["-c:v", f.get("video_codec", "libx264"), "-r", str(f["fps"]), "-g", str(f.get("gop") or int(f["fps"] * 2)),
            "-pix_fmt", f.get("pix_fmt", "yuv420p")]
    if f.get("video_codec", "libx264") == "libx264" and f.get("profile"):
        cmd += ["-profile:v", f["profile"]]
    if f.get("crf") is not None or not f.get("video_bitrate_kbps"):
        cmd += ["-crf", str(f.get("crf") or 20)]
    else:
        br = int(f["video_bitrate_kbps"])
        cmd += ["-b:v", "%dk" % br, "-maxrate", "%dk" % int(br * 1.5), "-bufsize", "%dk" % (br * 2)]
    cmd += ["-c:a", "aac", "-ar", str(f.get("audio_rate", 48000)), "-ac", str(f.get("audio_channels", 2)),
            "-b:a", "%dk" % int(f.get("audio_bitrate_kbps") or 128), "-movflags", "+faststart", a.out]
    run(cmd)
    if not a.keep_temp:
        shutil.rmtree(tmp, ignore_errors=True)
    print("DONE  %s (%s) | captions %s | plan %s.plan.json" % (a.out, tc(full), ass_path, base))


if __name__ == "__main__":
    main()
