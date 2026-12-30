# Agent Office

A 3D office you walk around in your browser. Each room is one video channel with four Claude agents: a script writer, a Blender animator, a title and cover maker, and a manager. You call a meeting, describe an idea, and the team makes the video in your real Blender studio. It stops for your yes at every step.

## Start it

Run it on the PC that has the Blender studio folder (the one with `_pezzo_kit` in it). You need [Node.js 20+](https://nodejs.org) and [Claude Code](https://code.claude.com/docs), signed in (run `claude` once).

- **Windows:** double-click `start.bat`
- **Mac or Linux:** run `./start.sh`

Then open http://localhost:4173. The first start installs what it needs. The office looks for `pezzostudio` in your Documents (OneDrive too). If yours is somewhere else, put its path in `studioFolder` in `channels.json`.

## Use it

| Key | What it does |
|---|---|
| W A S D, mouse | Walk and look |
| E | Use what you look at: a person, the big screen, the meeting table |
| N | New video |
| V | All videos, and the ones waiting for your answer |
| 1 2 3, then F | Hands, clipboard (notes for one person), megaphone (just for fun) |

Notes you give a person are followed in every later video.

## How a video gets made

| Step | The team makes | Then |
|---|---|---|
| 1. Script | Shot table (Time, Shot, Pezzo line, On-screen + SFX), title and cover plan | **You say yes** or ask for changes |
| 2. Look | New characters and places in Blender, as pictures | **You say yes** or ask for changes |
| 3. Video | Every shot animated and rendered at final quality, free voice, cover | **You say yes** or ask for changes |
| 4. Paid voice | Only if you press that button: one ElevenLabs take | **You say yes** |

- The manager scores every step from 0 to 100. Under 95 goes back with exact fixes. If it still falls short, it is marked **Look closely**, never passed off as a 95.
- The animator must use the studio's own kit, checks, render queue and house rules. If something is missing, it stops and tells you instead of making a simpler version.
- The office measures the finished file itself: size, frame rate, sound, and frames from the whole video.
- If you close the office or a step fails, press **Continue** on the video to pick up where it was.

Everything is saved in `jobs/<id>/`: `video.mp4`, `cover.png` and `post.txt`. Nothing is posted for you.

## Change it

Edit `channels.json`, then restart.

- **New channel:** copy the block in `channels`, give it a new `id`, `name`, `color` and `brief`. A new room appears.
- `passScore`, `maxAttempts`, `productionAttempts`: how strict the manager is, for scripts and for Blender work.
- `maxCostPerVideo`: stops a video at this much usage, in dollars. On a Claude subscription this counts against your plan's limits, not your card.

## Limits

- Rendering takes hours, like it does now, and uses the studio's one queue. Keep the PC on.
- Stop ends the agents. A Blender render that already started keeps going until it ends.
- The animator works on your PC with Claude Code's auto mode. It is told never to post, spend credits, install add-ons or touch other videos. Those are instructions, not a lock.
- The manager sees frames, not motion or sound. Watch the video yourself.

## Tests

`npm test` checks the steps with a stand-in team, so it uses no Claude usage and no Blender.
