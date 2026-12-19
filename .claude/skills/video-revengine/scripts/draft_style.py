#!/usr/bin/env python3
"""Step 4: turn the measurements into a style spec (style.json) that recreate.py renders.

    python3 draft_style.py revengine/<slug>            -> revengine/<slug>/style.json

Everything that can be MEASURED is filled from format.json and analysis.json:
frame size, fps, codec, GOP, bitrate, loudness, shot lengths, pacing, beat,
transitions, grade targets, palette. Everything that has to be SEEN (caption
font, size, colour, position, animation, hook text treatment, motion style,
end card) gets a sensible default plus a "_look" note telling the stylist what
to check on the frames and overwrite. Never ship a draft without that pass.
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import read_json, write_json  # noqa: E402


def draft(fmt, an, name):
    v, fr, au = fmt["video"], fmt["frame_rate"], fmt.get("audio") or {}
    g, aud, sp = an["global"], an["audio"], an["speech"]
    w, h = [int(x) for x in v["display_size"].split("x")]
    fps = fr.get("nominal") or 30
    events = [e["type"] for e in an.get("events", [])]
    trans = "cut"
    if any("dissolve" in e for e in events):
        trans = "fade"
    if any("black" in e for e in events):
        trans = "fadeblack"
    if any("white" in e for e in events) or an.get("flash_cuts"):
        trans = "fadewhite"
    mm = g.get("motion_mix", {})
    moving = sum(mm.get(k, 0) for k in ("moving", "fast", "chaotic"))
    motion = "push_in" if moving < sum(mm.values()) / 2.0 else "static"
    loud = (au.get("loudness") or {}).get("integrated_lufs")
    durs = sorted(s["duration"] for s in an["shots"])
    first = an["shots"][0]["duration"] if an["shots"] else 1.5
    return {
        "name": name,
        "reference": an.get("title") or os.path.basename(an["file"]),
        "format": {
            "width": w, "height": h, "fps": fps,
            "video_codec": "libx264", "profile": (v.get("profile") or "high").lower()
            if (v.get("profile") or "").lower() in ("high", "main", "baseline") else "high",
            "pix_fmt": v.get("pix_fmt") or "yuv420p",
            "gop": fr.get("gop_frames") or int(round(fps * 2)),
            "video_bitrate_kbps": v.get("bitrate_kbps"), "crf": None,
            "audio_rate": au.get("sample_rate") or 48000, "audio_bitrate_kbps": au.get("bitrate_kbps") or 128,
            "audio_channels": 2, "loudness_lufs": round(loud) if loud is not None else -14,
            "unique_picture_fps": fr.get("unique_picture_fps"),
            "_look": "From probe.py. If unique_picture_fps is far under fps, the reference holds frames "
                     "(on twos, stills); set pacing.frame_hold to match.",
        },
        "pacing": {
            "avg_shot_s": g["avg_shot_s"], "median_shot_s": g["median_shot_s"],
            "min_shot_s": max(0.25, round(durs[int(len(durs) * 0.1)] if durs else 0.5, 2)),
            "max_shot_s": round(durs[int(len(durs) * 0.9)] if durs else 4, 2),
            "hook_shot_s": round(min(first, 3.0), 2),
            "wpm": (sp.get("wpm_while_talking") or 160) if sp.get("has_speech_transcript") else 160,
            "cut_on_beat": bool(aud.get("beat_alignment") and aud["beat_alignment"]["cuts_on_beat_share"] >=
                                aud["beat_alignment"]["chance_level"] + 0.25),
            "bpm": aud.get("tempo_bpm"),
            "pacing_shape": g["pacing_shape"], "frame_hold": 1,
        },
        "transitions": {"type": trans, "duration": 0.2 if trans != "cut" else 0,
                        "_look": "Any ffmpeg xfade name works (fade, fadeblack, fadewhite, slideleft, wipeleft, "
                                 "circleopen, zoomin, smoothleft ...). Confirm on the sheets."},
        "motion": {"style": motion, "zoom": 0.08,
                   "_look": "static | push_in | pull_out | alternate | pan | shake. Compare start/middle/end "
                            "frames of each sheet row: growing subject = push_in."},
        "grade": {
            "match": {"brightness": g["brightness"], "contrast": g["contrast"], "saturation": g["saturation"],
                      "warmth": g["warmth"]},
            "manual": {"brightness": 0.0, "contrast": 1.0, "saturation": 1.0, "gamma": 1.0},
            "vignette": False, "grain": 0, "lut": None, "words": g["grade"],
            "_look": "match = reference averages; recreate.py measures your footage and steers it there.",
        },
        "palette": [p["hex"] for p in g["palette"]],
        "captions": {
            "enabled": True, "mode": "chunks", "words_per_chunk": 3, "font": "Inter", "bold": True,
            "uppercase": False, "size_ratio": 0.055, "color": "#FFFFFF", "highlight_color": "#FFE600",
            "outline_color": "#000000", "outline": 5, "shadow": 0, "box": False, "box_color": "#000000",
            "box_opacity": 0.6, "position": "center", "margin_ratio": 0.12, "pop": True,
            "_look": "Read text/*.jpg: font family (Inter, Montserrat, Bebas, serif?), weight, case, "
                     "words on screen at once, colour, highlight on the spoken word (mode karaoke), "
                     "outline vs box, vertical position (top | center | lower_third | bottom), pop-in or not.",
        },
        "hook": {"text": None, "duration": round(min(3.0, max(1.5, first)), 2), "position": "top",
                 "size_ratio": 0.065, "color": "#FFFFFF", "box": True, "box_color": "#000000",
                 "_look": "Is there a title/hook line on screen in the first seconds (hook.jpg)? Write its "
                          "treatment here; the text itself comes from the user's script (HOOK: line)."},
        "end_card": {"text": None, "duration": 1.5,
                     "_look": "Does it end on a CTA card (follow / part 2 / link)? Text comes from the script (END: line)."},
        "audio": {"music_db": -16 if aud.get("tempo_confidence", 0) >= 0.2 else -22, "duck_under_voice": True,
                  "voice_db": 0},
        "background": {"colors": [p["hex"] for p in g["palette"][:2]] or ["#111111", "#333333"]},
        "layout": {"bars": (fmt.get("bars") or {}).get("bars", "none"), "bars_color": "#000000"},
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("work", help="work folder holding format.json and analysis.json")
    ap.add_argument("--name", help="style name (default: folder name)")
    ap.add_argument("--force", action="store_true", help="overwrite an existing style.json")
    a = ap.parse_args()
    for f in ("format.json", "analysis.json"):
        if not os.path.exists(os.path.join(a.work, f)):
            sys.exit("missing %s: run probe.py and analyze.py first" % f)
    dest = os.path.join(a.work, "style.json")
    if os.path.exists(dest) and not a.force:
        sys.exit("%s exists (the stylist may have edited it). Use --force to overwrite." % dest)
    spec = draft(read_json(os.path.join(a.work, "format.json")), read_json(os.path.join(a.work, "analysis.json")),
                 a.name or os.path.basename(os.path.abspath(a.work)))
    write_json(dest, spec)
    print("wrote %s: %sx%s @ %s fps, avg shot %ss, transition %s, motion %s, grade: %s" % (
        dest, spec["format"]["width"], spec["format"]["height"], spec["format"]["fps"],
        spec["pacing"]["avg_shot_s"], spec["transitions"]["type"], spec["motion"]["style"], spec["grade"]["words"]))
    print("Now LOOK at the frames and fix every \"_look\" field before rendering.")


if __name__ == "__main__":
    main()
