#!/usr/bin/env python3
"""Step 1: get the video into a work folder, untouched.

    python3 fetch.py <url-or-path> --out revengine/<slug>

URLs go through yt-dlp at the best ORIGINAL quality (no re-encode, so the format
forensics see what the platform actually delivers), plus the platform's info
JSON and captions when there are any. Local files are copied byte for byte.

Writes: source.<ext>, source.json (title, uploader, platform, url, upload date,
description, tags, captions file) and captions.*.vtt when the platform has them.
"""

import argparse
import glob
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import need, run, write_json  # noqa: E402


def is_url(s):
    return s.startswith(("http://", "https://"))


def fetch_url(url, out, sub_langs):
    need("yt-dlp", "ffmpeg")
    # bv*+ba/b: best video + best audio, merged without re-encoding
    cmd = ["yt-dlp", "--no-playlist", "--no-progress",
           "-f", "bv*+ba/b", "--merge-output-format", "mp4",
           "--write-info-json", "--write-subs", "--write-auto-subs",
           "--sub-langs", sub_langs, "--sub-format", "vtt/best", "--convert-subs", "vtt",
           "-o", os.path.join(out, "source.%(ext)s"), url]
    code, _, err = run(cmd, check=False)
    vids = [f for f in glob.glob(os.path.join(out, "source.*"))
            if not f.endswith((".json", ".vtt", ".part"))]
    if code != 0 and not vids:
        sys.exit("yt-dlp could not download it:\n" + err[-1500:] +
                 "\nIf it is private, login-only or region-locked, download it yourself and pass the file path.")
    info = {}
    ij = os.path.join(out, "source.info.json")
    if os.path.exists(ij):
        with open(ij, encoding="utf-8") as fh:
            info = json.load(fh)
    caps = []
    for f in sorted(glob.glob(os.path.join(out, "source.*.vtt"))):
        lang = f.rsplit(".", 2)[-2]
        dest = os.path.join(out, "captions.%s.vtt" % lang)
        shutil.move(f, dest)
        caps.append(dest)
    return vids[0], info, caps


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", help="video URL (YouTube, TikTok, Instagram, X, Vimeo, ...) or local file")
    ap.add_argument("--out", required=True, help="work folder, e.g. revengine/my-video")
    ap.add_argument("--sub-langs", default="en.*,en,eng.*", help="caption languages for yt-dlp (default English; TikTok labels it eng-US)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    if is_url(a.source):
        path, info, caps = fetch_url(a.source, a.out, a.sub_langs)
        meta = {
            "source": a.source,
            "platform": info.get("extractor_key") or info.get("extractor"),
            "title": info.get("title"),
            "uploader": info.get("uploader") or info.get("channel"),
            "upload_date": info.get("upload_date"),
            "duration": info.get("duration"),
            "view_count": info.get("view_count"),
            "like_count": info.get("like_count"),
            "description": info.get("description"),
            "tags": info.get("tags") or [],
            "chapters": info.get("chapters") or [],
            "delivered_format": info.get("format"),
            "captions": caps,
            "note": "Platforms re-encode uploads: format forensics describe the delivered file, "
                    "not the creator's original export.",
        }
    else:
        if not os.path.isfile(a.source):
            sys.exit("not a file: %s" % a.source)
        ext = a.source.rsplit(".", 1)[-1].lower()
        path = os.path.join(a.out, "source." + ext)
        if os.path.abspath(a.source) != os.path.abspath(path):
            shutil.copyfile(a.source, path)
        caps = []
        stem = os.path.splitext(a.source)[0]
        for sub in glob.glob(stem + "*.vtt") + glob.glob(stem + "*.srt"):
            dest = os.path.join(a.out, "captions." + os.path.basename(sub)[len(os.path.basename(stem)):].lstrip("."))
            shutil.copyfile(sub, dest)
            caps.append(dest)
        meta = {"source": os.path.abspath(a.source), "platform": "local file",
                "title": os.path.basename(a.source), "captions": caps}

    meta["file"] = os.path.abspath(path)
    write_json(os.path.join(a.out, "source.json"), meta)
    print("video:    %s" % path)
    print("title:    %s" % meta.get("title"))
    print("captions: %s" % (", ".join(meta["captions"]) or "none (analyze.py will try Whisper)"))


if __name__ == "__main__":
    main()
