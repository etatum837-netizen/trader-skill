#!/usr/bin/env python3
"""Look closer: frame-by-frame strips and full-resolution stills of any moment.

    python3 closeup.py revengine/<slug> --start 12.4 --end 13.6 [--fps 24] [--crop x,y,w,h] [--width 360] [--name mouth]
    python3 closeup.py revengine/<slug> --stills 3.2,18.5,40 [--width 1080]

For the details a person notices only when they look hard: how a mouth shapes
each word (lip-sync), a walk or run cycle, a blink, an arm swing, a camera ease,
squash and stretch, how many drawings per second the animation really has, how
dense a background is.

  * strip mode: every frame (or --fps N) of a short window, tiled in order with
    the timestamp and frame number on each cell. --crop zooms into a region
    (fractions 0-1 or pixels), e.g. the face: --crop 0.25,0.1,0.5,0.35
  * stills mode: full-resolution single frames (backgrounds, props, textures)
  * --diff adds a strip of frame-to-frame differences: white = what moved,
    so you can see which body parts animate and which hold

Writes into <work>/closeups/ and prints the image paths to open.
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ffprobe_json, find_video, need, ratio, run  # noqa: E402


def crop_filter(spec, w, h):
    vals = [float(v) for v in spec.split(",")]
    if len(vals) != 4:
        sys.exit("--crop needs x,y,w,h")
    if all(v <= 1.0 for v in vals):
        vals = [vals[0] * w, vals[1] * h, vals[2] * w, vals[3] * h]
    x, y, cw, ch = [int(v) // 2 * 2 for v in vals]
    return "crop=%d:%d:%d:%d" % (cw, ch, x, y)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("work", help="work folder (holds source.*) or a video file")
    ap.add_argument("--start", type=float, help="window start, seconds")
    ap.add_argument("--end", type=float, help="window end, seconds (keep windows short: 0.5-3 s)")
    ap.add_argument("--fps", type=float, help="sample rate in the window (default: every frame)")
    ap.add_argument("--crop", help="region x,y,w,h as fractions (0-1) or pixels")
    ap.add_argument("--width", type=int, default=0, help="cell width px (default 360 strips, native stills)")
    ap.add_argument("--cols", type=int, default=6)
    ap.add_argument("--stills", help="comma-separated timestamps for full-res single frames")
    ap.add_argument("--diff", action="store_true", help="also write a motion-difference strip")
    ap.add_argument("--name", default="", help="label for the output files")
    a = ap.parse_args()
    need("ffmpeg", "ffprobe")
    path = find_video(a.work) if os.path.isdir(a.work) else a.work
    base = a.work if os.path.isdir(a.work) else os.path.dirname(os.path.abspath(path))
    out = os.path.join(base, "closeups")
    os.makedirs(out, exist_ok=True)
    v = [s for s in ffprobe_json(path)["streams"] if s.get("codec_type") == "video"][0]
    W, H = int(v["width"]), int(v["height"])
    fps_native = ratio(v.get("avg_frame_rate")) or 30
    crop = crop_filter(a.crop, W, H) if a.crop else None
    tag = ("_" + a.name) if a.name else ""
    written = []

    if a.stills:
        for t in [float(x) for x in a.stills.split(",") if x.strip()]:
            dest = os.path.join(out, "still%s_%06.2f.png" % (tag, t))
            vf = ",".join(x for x in [crop, "scale=%d:-2" % a.width if a.width else None] if x) or "null"
            run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", "-ss", "%.3f" % t, "-i", path,
                 "-frames:v", "1", "-vf", vf, dest])
            written.append(dest)

    if a.start is not None and a.end is not None:
        if a.end <= a.start:
            sys.exit("--end must be after --start")
        n = int(round((a.end - a.start) * (a.fps or fps_native)))
        if n > 96:
            sys.exit("window holds %d frames; keep it under 96 (shorter window or lower --fps)" % n)
        width = a.width or 360
        rows = max(1, -(-n // a.cols))
        label = ("drawtext=text='%{pts\\:hms\\:" + "%.3f" % a.start + "} f%{n}':x=4:y=4:fontsize=" + str(max(11, width // 16)) +
                 ":fontcolor=white:box=1:boxcolor=black@0.6:boxborderw=3")
        chain = [x for x in [("fps=%g" % a.fps) if a.fps else None, crop, "scale=%d:-2" % width] if x]
        stem = os.path.join(out, "strip%s_%06.2f-%06.2f" % (tag, a.start, a.end))
        run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", "-ss", "%.3f" % a.start, "-i", path,
             "-t", "%.3f" % (a.end - a.start), "-an",
             "-vf", ",".join(chain + [label, "tile=%dx%d:padding=4:margin=4:color=white" % (a.cols, rows)]),
             "-frames:v", "1", stem + ".jpg"])
        written.append(stem + ".jpg")
        if a.diff:
            run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", "-ss", "%.3f" % a.start, "-i", path,
                 "-t", "%.3f" % (a.end - a.start), "-an",
                 "-vf", ",".join(chain + ["format=gray", "tblend=all_mode=difference", "eq=contrast=4",
                                          "tile=%dx%d:padding=4:margin=4:color=white" % (a.cols, rows)]),
                 "-frames:v", "1", stem + "_diff.jpg"])
            written.append(stem + "_diff.jpg")
        print("%d frames from %.2fs to %.2fs (%s fps native)" % (n, a.start, a.end, fps_native))
    if not written:
        sys.exit("give --start/--end for a strip, or --stills for frames")
    for w in written:
        print(w)


if __name__ == "__main__":
    main()
