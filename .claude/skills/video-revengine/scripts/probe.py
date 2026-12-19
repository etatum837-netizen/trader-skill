#!/usr/bin/env python3
"""Step 2: format forensics. What the file IS, down to the frame.

    python3 probe.py revengine/<slug>            (uses source.* in the folder)
    python3 probe.py path/to/video.mp4 --out revengine/<slug>

Reports container, codecs, profile/level, resolution, display aspect, rotation,
pixel format, bit depth, colour space / HDR, bitrate and bits-per-pixel, the
frame rate three ways (what the header claims, the real average from every frame
timestamp, and the UNIQUE-picture rate after dropping duplicate frames, which
exposes "animated on twos", 24p-in-30p and freeze frames), CFR vs VFR,
keyframe/GOP spacing, interlacing, baked-in letterbox bars, audio spec and
delivered loudness (LUFS), encoder tags that hint at the editing app or camera,
a platform guess, and the ffmpeg export flags that reproduce the format.

Writes format.json in the work folder and prints a summary.
"""

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (ffprobe_json, find_video, mean, median, need, ratio, run,  # noqa: E402
                    stdev, write_json)

STANDARD_FPS = [8, 10, 12, 12.5, 15, 23.976, 24, 25, 29.97, 30, 48, 50, 59.94, 60, 90, 120]
ASPECTS = [("9:16", 9 / 16), ("3:4", 3 / 4), ("4:5", 4 / 5), ("1:1", 1.0), ("4:3", 4 / 3),
           ("16:9", 16 / 9), ("1.85:1", 1.85), ("2:1", 2.0), ("2.39:1", 2.39)]


def snap_fps(f):
    if not f:
        return None
    best = min(STANDARD_FPS, key=lambda s: abs(s - f))
    return best if abs(best - f) / best < 0.02 else round(f, 3)


def nearest_aspect(r):
    name, val = min(ASPECTS, key=lambda a: abs(a[1] - r))
    return name if abs(val - r) / val < 0.03 else "%.3f:1" % r


def frame_timing(path):
    """Every video packet: timestamps + keyframe flags (no decoding, fast)."""
    _, out, _ = run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                     "-show_entries", "packet=pts_time,flags", "-of", "csv=p=0", path])
    pts, keys = [], []
    for line in out.splitlines():
        parts = line.split(",")
        if not parts or parts[0] in ("", "N/A"):
            continue
        try:
            t = float(parts[0])
        except ValueError:
            continue
        pts.append(t)
        if len(parts) > 1 and "K" in parts[1]:
            keys.append(t)
    pts.sort()
    return pts, sorted(keys)


def timing_report(pts, keys, header_fps):
    if len(pts) < 3:
        return {}
    deltas = [b - a for a, b in zip(pts, pts[1:]) if b > a]
    dur = pts[-1] - pts[0]
    avg = (len(pts) - 1) / dur if dur > 0 else 0
    med = median(deltas)
    # VFR when a meaningful share of frame intervals differs from the median by >10%
    off = sum(1 for d in deltas if abs(d - med) > 0.1 * med) / len(deltas)
    gops = [b - a for a, b in zip(keys, keys[1:])]
    gop_s = median(gops) if gops else None
    return {
        "frames": len(pts),
        "avg_fps_from_timestamps": round(avg, 3),
        "median_frame_interval_ms": round(med * 1000, 2),
        "frame_interval_jitter_ms": round(stdev(deltas) * 1000, 2),
        "variable_frame_rate": off > 0.05,
        "irregular_interval_share": round(off, 3),
        "keyframes": len(keys),
        "gop_seconds": round(gop_s, 3) if gop_s else None,
        "gop_frames": round(gop_s * (header_fps or avg)) if gop_s else None,
        "gop_regular": (stdev(gops) < 0.05 * gop_s) if gops and gop_s else None,
    }


def unique_fps(path, duration):
    """Frames left after dropping near-duplicates = the picture-change rate the viewer feels."""
    _, _, err = run(["ffmpeg", "-hide_banner", "-nostdin", "-i", path, "-an",
                     "-vf", "scale=320:-2,mpdecimate", "-fps_mode", "vfr", "-f", "null", "-"], check=False)
    m = re.findall(r"frame=\s*(\d+)", err)
    if not m or not duration:
        return None
    return round(int(m[-1]) / duration, 2)


def interlace(path):
    _, _, err = run(["ffmpeg", "-hide_banner", "-nostdin", "-i", path, "-an", "-vf", "idet",
                     "-frames:v", "300", "-f", "null", "-"], check=False)
    m = re.findall(r"Multi frame detection:\s*TFF:\s*(\d+)\s*BFF:\s*(\d+)\s*Progressive:\s*(\d+)", err)
    if not m:
        return None
    tff, bff, prog = map(int, m[-1])
    return "interlaced (%s)" % ("TFF" if tff >= bff else "BFF") if (tff + bff) > prog else "progressive"


def letterbox(path, w, h):
    _, _, err = run(["ffmpeg", "-hide_banner", "-nostdin", "-i", path, "-an",
                     "-vf", "fps=1,cropdetect=limit=24:round=2:reset=0", "-f", "null", "-"], check=False)
    m = re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", err)
    if not m:
        return None
    cw, ch, cx, cy = map(int, m[-1])
    if cw >= w - 4 and ch >= h - 4:
        return {"bars": "none"}
    return {"bars": "letterbox" if ch < h - 4 else "pillarbox", "active_area": "%dx%d" % (cw, ch),
            "offset": "%d,%d" % (cx, cy), "active_aspect": nearest_aspect(cw / float(ch))}


def loudness(path):
    _, _, err = run(["ffmpeg", "-hide_banner", "-nostdin", "-i", path, "-vn",
                     "-af", "ebur128=peak=true", "-f", "null", "-"], check=False)
    tail = err[err.rfind("Summary:"):] if "Summary:" in err else ""
    get = lambda pat: (float(re.search(pat, tail).group(1)) if re.search(pat, tail) else None)  # noqa: E731
    return {"integrated_lufs": get(r"I:\s*(-?[\d.]+) LUFS"), "range_lu": get(r"LRA:\s*(-?[\d.]+) LU"),
            "true_peak_dbfs": get(r"Peak:\s*(-?[\d.]+) dBFS")}


def platform_guess(aspect, duration):
    d = duration or 0
    if aspect in ("9:16",):
        if d <= 60:
            return "vertical short: TikTok / Reels / YouTube Shorts"
        return "vertical long: TikTok (up to 10 min) or Reels (up to 3 min)"
    if aspect in ("4:5", "3:4"):
        return "Instagram / Facebook feed"
    if aspect == "1:1":
        return "square feed post (Instagram, LinkedIn, X)"
    if aspect in ("16:9", "1.85:1", "2:1", "2.39:1"):
        return "horizontal: YouTube / web" + (" (cinematic crop)" if aspect != "16:9" else "")
    return "unusual aspect"


def export_flags(v, a, fps, gop_frames, out_w, out_h):
    flags = ["-c:v", "libx264" if v.get("codec_name") in ("h264", None) else
             {"hevc": "libx265", "vp9": "libvpx-vp9", "av1": "libaom-av1"}.get(v.get("codec_name"), "libx264")]
    prof = (v.get("profile") or "").lower()
    if flags[1] == "libx264" and prof in ("high", "main", "baseline"):
        flags += ["-profile:v", prof]
    flags += ["-pix_fmt", v.get("pix_fmt") or "yuv420p", "-r", str(snap_fps(fps) or 30),
              "-s", "%dx%d" % (out_w, out_h)]
    if gop_frames:
        flags += ["-g", str(gop_frames)]
    br = ratio(v.get("bit_rate"), 0)
    flags += (["-b:v", "%dk" % (br / 1000), "-maxrate", "%dk" % (br * 1.5 / 1000),
               "-bufsize", "%dk" % (br * 2 / 1000)] if br else ["-crf", "20"])
    if a:
        flags += ["-c:a", "aac" if a.get("codec_name") in ("aac", None) else a["codec_name"],
                  "-ar", str(a.get("sample_rate") or 48000), "-ac", str(a.get("channels") or 2)]
        if ratio(a.get("bit_rate"), 0):
            flags += ["-b:a", "%dk" % (ratio(a["bit_rate"]) / 1000)]
    flags += ["-movflags", "+faststart"]
    return flags


def rotation(v):
    for sd in v.get("side_data_list") or []:
        if "rotation" in sd:
            return int(sd["rotation"])
    return int((v.get("tags") or {}).get("rotate", 0) or 0)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("target", help="work folder from fetch.py, or a video file")
    ap.add_argument("--out", help="work folder for format.json (default: the target folder)")
    ap.add_argument("--fast", action="store_true", help="skip the decode passes (unique fps, idet, bars, LUFS)")
    a = ap.parse_args()
    need("ffmpeg", "ffprobe")
    path = find_video(a.target) if os.path.isdir(a.target) else a.target
    out_dir = a.out or (a.target if os.path.isdir(a.target) else os.path.dirname(os.path.abspath(path)))

    info = ffprobe_json(path)
    fmt = info.get("format", {})
    vs = [s for s in info["streams"] if s.get("codec_type") == "video"
          and not (s.get("disposition") or {}).get("attached_pic")]
    aus = [s for s in info["streams"] if s.get("codec_type") == "audio"]
    subs = [s for s in info["streams"] if s.get("codec_type") == "subtitle"]
    if not vs:
        sys.exit("no video stream in %s" % path)
    v, au = vs[0], (aus[0] if aus else None)
    duration = ratio(fmt.get("duration"), 0) or ratio(v.get("duration"), 0)

    w, h = int(v["width"]), int(v["height"])
    rot = rotation(v)
    dw, dh = (h, w) if abs(rot) in (90, 270) else (w, h)
    sar = ratio((v.get("sample_aspect_ratio") or "1:1").replace(":", "/"), 1.0) or 1.0
    disp_ratio = dw * sar / float(dh)
    aspect = nearest_aspect(disp_ratio)

    header_fps = ratio(v.get("r_frame_rate"))
    avg_fps = ratio(v.get("avg_frame_rate"))
    pts, keys = frame_timing(path)
    timing = timing_report(pts, keys, header_fps)
    real_fps = timing.get("avg_fps_from_timestamps") or avg_fps or header_fps

    uniq = None if a.fast else unique_fps(path, duration)
    cadence = None
    if uniq and real_fps:
        share = uniq / real_fps
        if share < 0.15:
            cadence = "mostly still images / freeze frames (slideshow or static talking graphic)"
        elif share < 0.6:
            cadence = ("picture changes ~%s times a second inside a %s fps file: animated on twos/threes, "
                       "a low-fps stylised look, or long holds" % (snap_fps(uniq) or uniq, snap_fps(real_fps)))
        elif share < 0.9:
            cadence = ("%s%% unique frames: some holds or duplicated frames (e.g. 24p content in a 30p "
                       "export, or freeze-frame beats)" % int(share * 100))
        else:
            cadence = "every frame is a new picture (true %s fps motion)" % snap_fps(real_fps)

    br_v = ratio(v.get("bit_rate"), 0) or (ratio(fmt.get("bit_rate"), 0) - (ratio(au.get("bit_rate"), 0) if au else 0))
    bpp = br_v / (w * h * real_fps) if br_v and real_fps else None
    tags = dict(fmt.get("tags") or {})
    tags.update({"video_" + k: val for k, val in (v.get("tags") or {}).items()})
    hints = []
    blob = " ".join("%s=%s" % kv for kv in tags.items()).lower()
    for needle, what in (("capcut", "CapCut"), ("com.apple", "Apple device / Photos / Final Cut"),
                         ("iphone", "iPhone camera"), ("lavf", "an ffmpeg-based tool (many apps and platforms)"),
                         ("premiere", "Adobe Premiere"), ("davinci", "DaVinci Resolve"), ("android", "Android device"),
                         ("isom", None), ("handbrake", "HandBrake"), ("vn", None), ("tiktok", "TikTok"),
                         ("google", "Google / YouTube pipeline")):
        if needle in blob and what and what not in hints:
            hints.append(what)

    transfer = v.get("color_transfer") or ""
    out = {
        "file": os.path.abspath(path),
        "container": {"format": fmt.get("format_name"), "long_name": fmt.get("format_long_name"),
                      "size_mb": round(ratio(fmt.get("size"), 0) / 1e6, 2), "duration_s": round(duration, 3),
                      "overall_bitrate_kbps": round(ratio(fmt.get("bit_rate"), 0) / 1000),
                      "streams": len(info["streams"]), "chapters": len(info.get("chapters") or []),
                      "subtitle_tracks": [s.get("codec_name") for s in subs]},
        "video": {
            "codec": v.get("codec_name"), "codec_long": v.get("codec_long_name"),
            "profile": v.get("profile"), "level": v.get("level"),
            "coded_size": "%dx%d" % (w, h), "display_size": "%dx%d" % (dw, dh), "rotation": rot,
            "sample_aspect_ratio": v.get("sample_aspect_ratio"), "display_aspect": aspect,
            "orientation": "vertical" if dh > dw else ("square" if dh == dw else "horizontal"),
            "pix_fmt": v.get("pix_fmt"), "bit_depth": v.get("bits_per_raw_sample"),
            "color_range": v.get("color_range"), "color_space": v.get("color_space"),
            "color_transfer": transfer, "color_primaries": v.get("color_primaries"),
            "hdr": transfer in ("smpte2084", "arib-std-b67"),
            "bitrate_kbps": round(br_v / 1000) if br_v else None,
            "bits_per_pixel": round(bpp, 4) if bpp else None,
            "b_frames": v.get("has_b_frames"), "field_order": v.get("field_order"),
        },
        "frame_rate": {
            "header_r_frame_rate": v.get("r_frame_rate"), "header_avg_frame_rate": v.get("avg_frame_rate"),
            "real_fps": round(real_fps, 3) if real_fps else None, "nominal": snap_fps(real_fps),
            "unique_picture_fps": uniq, "cadence": cadence, **timing,
        },
        "scan": None if a.fast else interlace(path),
        "bars": None if a.fast else letterbox(path, w, h),
        "audio": None if not au else {
            "codec": au.get("codec_name"), "profile": au.get("profile"),
            "sample_rate": int(au.get("sample_rate") or 0), "channels": au.get("channels"),
            "layout": au.get("channel_layout"),
            "bitrate_kbps": round(ratio(au.get("bit_rate"), 0) / 1000) or None,
            "loudness": None if a.fast else loudness(path),
            "extra_audio_tracks": len(aus) - 1,
        },
        "tags": tags,
        "made_with_hints": hints,
        "platform_guess": platform_guess(aspect, duration),
    }
    out["export_ffmpeg_flags"] = export_flags(v, au, real_fps, timing.get("gop_frames"), dw, dh)
    dest = os.path.join(out_dir, "format.json")
    write_json(dest, out)

    fr, vv = out["frame_rate"], out["video"]
    print("FORMAT  %s | %.1fs | %s MB | %s kbps" % (out["container"]["format"], duration,
                                                    out["container"]["size_mb"], out["container"]["overall_bitrate_kbps"]))
    print("VIDEO   %s %s | %s (%s, %s) | %s | %s bpp | HDR %s" % (
        vv["codec"], vv["profile"] or "", vv["display_size"], aspect, vv["orientation"], vv["pix_fmt"],
        vv["bits_per_pixel"], vv["hdr"]))
    print("FPS     header %s | real %s | unique pictures %s/s | %s | GOP %ss" % (
        fr["header_r_frame_rate"], fr["real_fps"], fr["unique_picture_fps"],
        "VFR" if fr.get("variable_frame_rate") else "CFR", fr.get("gop_seconds")))
    if cadence:
        print("        %s" % cadence)
    if out["audio"]:
        au_ = out["audio"]
        print("AUDIO   %s %s Hz %sch %s kbps | %s" % (au_["codec"], au_["sample_rate"], au_["channels"],
                                                    au_["bitrate_kbps"], au_["loudness"]))
    print("SCAN    %s | bars %s" % (out["scan"], out["bars"]))
    print("HINTS   %s | %s" % (", ".join(hints) or "no app fingerprint in tags", out["platform_guess"]))
    print("EXPORT  ffmpeg -i in ... %s out.mp4" % " ".join(out["export_ffmpeg_flags"]))
    print("wrote   %s" % dest)


if __name__ == "__main__":
    main()
