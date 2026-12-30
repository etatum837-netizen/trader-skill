# Agent Office

A 3D office you walk around in your browser. Each room is one video channel with four Claude agents: a script writer, an editor, a title and cover maker, and a manager. You call a meeting, describe an idea, and the team makes a finished vertical video.

## Start it

You need [Node.js 20+](https://nodejs.org), [Python 3](https://www.python.org) and [Claude Code](https://code.claude.com/docs), signed in (run `claude` once).

- **Windows:** double-click `start.bat`
- **Mac or Linux:** run `./start.sh`

Then open http://localhost:4173. The first start installs what it needs.

## Use it

| Key | What it does |
|---|---|
| W A S D, mouse | Walk and look |
| E | Use what you look at: a person, the big screen, the meeting table |
| N | New video |
| V | All videos |
| 1 2 3, then F | Hands, clipboard (notes for one person), megaphone (just for fun) |

Notes you give a person are followed in every later video.

## How a video gets made

1. The writer writes the script. The manager scores it from 0 to 100.
2. The editor plans one picture per line while the cover maker does the title, description and cover. The manager looks at the real pictures.
3. Anything under 95 goes back with exact fixes, up to 3 tries.
4. If a piece still does not pass, the best try is used and marked **needs your eye**. It is never passed off as a 95.
5. The video is drawn on your computer.

Everything is saved in `jobs/<id>/`: `video.mp4`, `cover.png` and `post.txt`. Nothing is posted for you.

## Change it

Edit `channels.json`, then restart.

- **New channel:** copy the block in `channels`, give it a new `id`, `name`, `color` and `brief`. A new room appears.
- `passScore`, `maxAttempts`: how strict the manager is.
- `maxCostPerVideo`: stops a video at this much usage, in dollars. On a Claude subscription this counts against your plan's limits, not your card.
- `voice`: `false` for no voice.

## Limits

- The drawing style is simple 2D with a fixed set of places, characters, props and effects (`render/render.py`). It is not the Blender look.
- The voice is the free one built into your computer, meant for drafts.
- The score is one AI judging another. Watch the video before you post it.

## Tests

`npm test` checks the pipeline with stand-in agents, so it uses no Claude usage.
