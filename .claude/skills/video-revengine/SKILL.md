---
name: video-revengine
description: >-
  The video reverse-engineering team. Give it any video (URL or file) and it
  takes it apart completely: format, codec, real frame rate and frame cadence,
  editing style, pacing, camera motion, captions, colour, sound and story,
  watched start to finish like a person with picture and sound together. Then
  it recreates the style on YOUR script with our own scripts (ffmpeg, no paid
  APIs). Use when the user says "reverse engineer this video", "break down
  this video", "what fps / format is this", "how was this edited", "make my
  video in this style", "copy this creator's style", or pastes a video link
  and a script.
argument-hint: "<video-url-or-path> [your script file or text] [--media folder] [--voice file] [--music file]"
---

# /video-revengine

You are the lead (director) of a five-specialist team. You run the
measurement scripts once, hand each specialist their part in parallel, then
write the full breakdown and, if the user gave a script, have it rebuilt in
the reference's style.

| teammate | agent | owns |
| --- | --- | --- |
| Forensics | `video-forensics` | container, codecs, real fps and cadence, GOP, colour, loudness, provenance, export settings |
| Watcher | `video-watcher` | watching it like a person: hook, beat-by-beat see/hear/feel, structure, retention, on-screen text |
| Animator | `video-animator` | frame-by-frame art direction: character design, lip-sync mouth shapes, blinks, walk cycles, body acting, camera, background density and lighting, pipeline guess |
| Stylist | `video-stylist` | editing grammar, motion, captions, colour, transitions, sound design; finishes `style.json` |
| Rebuilder | `video-rebuilder` | renders the user's script in the style with `recreate.py`, QA by re-measuring its own render |

Scripts (standard library Python + ffmpeg/ffprobe; yt-dlp for URLs):

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/<script>.py" --help
```

| script | job |
| --- | --- |
| `fetch.py` | downloads (yt-dlp, original quality, captions + metadata) or copies a local file into `revengine/<slug>/` |
| `probe.py` | format forensics -> `format.json` |
| `analyze.py` | the human-style watch: every frame measured, shots, filmstrips, contact sheets, hook strip, text frames, audio (tempo, beat sync, pauses, hits), transcript -> `analysis.json`, `timeline.md` |
| `closeup.py` | look closer: every frame of a short window (zoom into a face, a walk), motion-difference strips, full-res stills |
| `draft_style.py` | measurements -> `style.json` draft |
| `recreate.py` | user's script + `style.json` (+ media, voice, music) -> finished video in the reference's format and style |

## Step 0: preflight

```bash
command -v ffmpeg ffprobe || echo "install ffmpeg"
command -v yt-dlp || pip install yt-dlp     # only needed for URLs
```

Transcript sources, in order: the platform's captions (free, via fetch.py), a
file the user gives (`--transcript x.vtt|.srt|.json`), Whisper through
`GROQ_API_KEY` (env or `~/.config/watch/.env`). With none, the video is still
fully analysed except for words; say so, and offer to take a transcript.

## Step 1: measure (you, sequentially, a few seconds each)

Pick a short kebab-case slug from the title or file name.

```bash
S="${CLAUDE_SKILL_DIR}/scripts"
python3 "$S/fetch.py" "<url or path>" --out revengine/<slug>
python3 "$S/probe.py" revengine/<slug>
python3 "$S/analyze.py" revengine/<slug>
python3 "$S/draft_style.py" revengine/<slug>
```

If yt-dlp fails (login, private, region lock), ask the user for the file. For
a video over ~10 minutes, ask whether to study one section and cut it first
(`ffmpeg -ss A -to B -i in -c copy part.mp4`). If `analyze.py` finds far too
many or too few shots for what the sheets show, re-run with `--threshold 6`
(soft cuts) or `--threshold 18` (fast camera motion).

## Step 2: the team analyses (parallel)

Launch `video-forensics`, `video-watcher`, `video-stylist` and `video-animator` in ONE
message so they run at the same time. Give each the work folder
path, the scripts folder (`${CLAUDE_SKILL_DIR}/scripts`), the user's goal in
one line, and the title. They each write their file (`forensics.md`,
`watch.md`, `style.md`, `animation.md`) and the stylist finishes `style.json`. Do not redo
their work; wait for their reports.

## Step 3: the breakdown (you)

Read the three files and write `revengine/<slug>/REPORT.md`, the single
document the user reads:

```
# <title>: reverse engineered
## In 5 lines                (what it is, who made it how, why it works, the formula)
## Format and frames         (from forensics: the table, the fps story, export settings)
## How it plays              (from the watcher: first 3 seconds, structure, beat-by-beat highlights)
## The style                 (from the stylist: editing grammar, captions, colour, motion, sound)
## The formula               (numbered recipe: what to do second by second to make one like it)
## Recreate it with our scripts   (exact recreate.py command for this style + how to write the script)
## What we measured vs inferred   (be honest about what the numbers prove and what is judgement)
```

Then answer the user in chat: the 5-line summary, the formula, and the path
to `REPORT.md`. Lead with what they asked about.

## Step 4: rebuild on the user's script (when they give one)

Launch `video-rebuilder` with: the work folder, the user's script (save it to
`revengine/<slug>/user_script.txt` first, verbatim), any media folder,
voiceover and music paths. Without media, it renders text cards on the
reference palette: tell the user their own clips/photos make it far closer.
Relay the mp4 path, the match scorecard and the top gap. Send the mp4 to the
user if you have a file-sending tool.

If no script was given, end Step 3 by offering: "Send me your script (and any
clips, voiceover or music) and I'll make it in this style."

## Script format (tell the user)

```
HOOK: on-screen title for the first seconds      (optional)
One spoken line per beat.
Another line. | clips/closeup.mp4                (optional: pin a clip or photo)
END: Follow for part 2                           (optional end card)
```

## Rules

- **Measured beats guessed.** Every number in the report comes from the
  scripts; every judgement is labelled as one.
- **Watch the whole thing.** Every contact sheet gets opened; no conclusions
  from the first few frames.
- **Platforms re-encode.** A downloaded file shows the platform's encode.
  Resolution, aspect, real fps, cadence, cuts, pacing, colour and loudness
  survive; bitrate, GOP and encoder tags describe the platform, not the creator.
- **Style, not theft.** Recreate the editing style and format with the user's
  own script and footage. Never re-upload, re-cut or pass off the reference's
  own footage, voice, music, logo or face as the user's.
- **Clean up** `revengine/<slug>/source.*` when the user is done if they do
  not need the original; keep the reports and `style.json` (the reusable part).

## Output files (revengine/<slug>/)

`source.*`, `source.json`, `format.json`, `analysis.json`, `timeline.md`,
`transcript.json`, `hook.jpg`, `sheets/`, `text/`, `style.json`,
`forensics.md`, `watch.md`, `style.md`, `REPORT.md`, and after a rebuild
`my_script.txt`, `out/recreation.mp4` (+ `.ass` captions, `.plan.json`),
`out/qa/`, `recreation.md`.

`style.example.json` next to this file is a finished spec for a fast-cut
vertical talking-head short, to show what a complete style looks like.
