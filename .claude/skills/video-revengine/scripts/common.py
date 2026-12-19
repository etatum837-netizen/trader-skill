"""Shared helpers for the video-revengine scripts. Standard library only; needs ffmpeg + ffprobe."""

import json
import os
import shutil
import subprocess
import sys


def need(*binaries):
    missing = [b for b in binaries if not shutil.which(b)]
    if missing:
        sys.exit("missing: %s. Install ffmpeg (apt install ffmpeg / brew install ffmpeg)%s."
                 % (", ".join(missing),
                    "; for URLs also pip install yt-dlp" if "yt-dlp" in missing else ""))


def run(cmd, check=True, capture=True):
    """Run a command, return (returncode, stdout, stderr) as text."""
    p = subprocess.run(cmd, stdout=subprocess.PIPE if capture else None,
                       stderr=subprocess.PIPE if capture else None)
    out = p.stdout.decode("utf-8", "replace") if capture else ""
    err = p.stderr.decode("utf-8", "replace") if capture else ""
    if check and p.returncode != 0:
        sys.exit("command failed (%d): %s\n%s" % (p.returncode, " ".join(cmd[:6]) + " ...", err[-2000:]))
    return p.returncode, out, err


def ffprobe_json(path):
    _, out, _ = run(["ffprobe", "-v", "error", "-print_format", "json",
                     "-show_format", "-show_streams", "-show_chapters", path])
    return json.loads(out)


def ratio(text, default=0.0):
    """'30000/1001' -> 29.97; '0/0' -> default."""
    try:
        if "/" in str(text):
            a, b = str(text).split("/")
            return float(a) / float(b) if float(b) else default
        return float(text)
    except (TypeError, ValueError):
        return default


def tc(seconds):
    """Seconds -> M:SS.s timecode for humans."""
    seconds = max(0.0, float(seconds))
    m, s = divmod(seconds, 60)
    return "%d:%04.1f" % (m, s)


def parse_time(text):
    """'SS', 'MM:SS' or 'HH:MM:SS(.ms)' -> seconds."""
    parts = [float(p) for p in str(text).split(":")]
    total = 0.0
    for p in parts:
        total = total * 60 + p
    return total


def write_json(path, data):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


def read_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def median(xs):
    xs = sorted(xs)
    if not xs:
        return 0.0
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0


def mean(xs):
    return sum(xs) / len(xs) if xs else 0.0


def stdev(xs):
    if len(xs) < 2:
        return 0.0
    m = mean(xs)
    return (sum((x - m) ** 2 for x in xs) / (len(xs) - 1)) ** 0.5


def find_video(workdir):
    """The downloaded/copied source inside a workdir (source.*)."""
    for f in sorted(os.listdir(workdir)):
        if f.startswith("source.") and f.rsplit(".", 1)[-1].lower() in (
                "mp4", "mov", "mkv", "webm", "m4v", "avi", "flv", "ts", "gif"):
            return os.path.join(workdir, f)
    sys.exit("no source.* video in %s: run fetch.py first" % workdir)
