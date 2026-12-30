// Finds the real Blender studio on this computer and says what the producer must do there.
import { existsSync, readFileSync } from 'node:fs';
import { spawn } from 'node:child_process';
import os from 'node:os';
import path from 'node:path';
import ffmpegStatic from 'ffmpeg-static';

export function findStudio(setting, home = os.homedir()) {
  const tries = setting ? [setting] : [path.join(home, 'OneDrive', 'Documents', 'pezzostudio'), path.join(home, 'Documents', 'pezzostudio'), path.join(home, 'pezzostudio')];
  return tries.find(f => existsSync(path.join(f, '_pezzo_kit'))) || null;
}

// The writer gets the studio's own format rules when they are on this computer.
export function formatRules(folder) {
  try { return readFileSync(path.join(folder, 'IN_THIS_TOWN_FORMAT.md'), 'utf8').slice(0, 24_000); } catch { return ''; }
}

const HOUSE = folder => `You run the real Blender studio on this computer. Your working folder is ${folder}. Nothing simpler than its approved house style is acceptable.

Before you do anything in a new session, read these in full, in this folder: _pezzo_kit/README.md, _pezzo_kit/RING_STYLE.md, _pezzo_kit/SKILL_UPDATE.md, PEZZO_HOLLYWOOD_STANDARD.md, PEZZO_MASTER_PRODUCTION_STANDARD.md, IN_THIS_TOWN_FORMAT.md. Then find and read PEZZO_STYLE_LOG.md (in the Google Drive folder "Pezzo Studio" on this computer) and apply every upgrade in it. If the skill "pezzo-best-style-video" is available, load it and follow it. If a required file is missing, answer "blocked" and name it.

Rules that never bend:
- Use the real Pezzo, the shared kit, the rig and the set and cast builders. Import them, never copy or edit them, and never edit Pezzo's own files.
- Pezzo is the only returning character. Everyone else and every place is new, built for this script at full detail.
- This session owns one video. Make one new folder for it under videos/, and never touch another video's files, render, queue ticket or lock.
- Long renders go through the studio's own queue and pair render, at final quality. Never lower samples, resolution or detail to save time. Start them in the background so they survive when you stop, answer "rendering" with a sensible number of minutes, and you will be woken to check.
- Do not close other programs on this computer, install add-ons, post anything, or spend paid credits (ElevenLabs or any other). If one of these is needed, answer "blocked" and say why.
- Never say a check passed unless you ran it and saw it pass. Report problems plainly.`;

const TASKS = {
  look: () => `STEP 1, THE LOOK. The boss approved the script below. Write the production plan and the staging and camera plan, then build the new cast and the new sets. Do not animate or render shots yet.
Hand over 4 to 8 pictures named look_1.jpg, look_2.jpg and so on: a lineup of all new characters with Pezzo, a close-up of each main new face, and each set with its final light. 1080 pixels wide or more. No checks print PASS in this step, so set qc_passed to true once you have looked at every picture yourself and fixed what was wrong.`,
  cut: () => `STEP 2, THE FULL VIDEO. The boss approved the look. Now animate every shot, look at check frames of every shot and fix them, pass the kit's scene check on every shot, render the finals, scan the frames, assemble the video and pass the kit's video check.
Sound for now: the studio's free local voice and free quiet sound effects only.
Hand over video.mp4 (1080x1920, 30 fps, captions burned in) and cover.png (1080x1920, rendered from the real scene with the cover text below). Keep the 4K master in the video's own folder and say where it is. The black end card is the only allowed fail in the video check.`,
  voice: () => `STEP 3, THE FINAL VOICE. The boss watched the video and said yes to spending ElevenLabs credits on ONE take of the approved narration, for this video only. Use the studio's own existing voice script and its usual narrator voice. First look for a take already made for this video: if there is one, use it and spend nothing. Otherwise make one take, never a second. Re-time captions and mouths to it, re-render only the shots whose mouths changed, assemble and pass the video check again.
Hand over the new video.mp4 and cover.png. If the studio has no working voice script or key, answer "blocked" and leave the approved video.mp4 as it is.`,
};
export const producerSystem = HOUSE;
export const producerTask = (step, folder) => `${TASKS[step]()}\n\nThe handover folder is ${folder}. Put copies there; keep the working files in the video's own folder.`;

// The office looks at the finished file itself instead of trusting a report about it.
const ffmpeg = args => new Promise((resolve, reject) => {
  const child = spawn(process.env.FFMPEG || ffmpegStatic, ['-hide_banner', '-y', ...args], { windowsHide: true });
  let err = ''; child.stderr.on('data', d => { err += d; }); child.on('error', reject);
  child.on('close', code => resolve({ code, err }));
});
export async function inspect(folder) {
  const file = path.join(folder, 'video.mp4'), { err } = await ffmpeg(['-i', file]);
  const size = /Video:.*?(\d{3,5})x(\d{3,5})/.exec(err), fps = /([\d.]+) fps/.exec(err), d = /Duration: (\d+):(\d+):([\d.]+)/.exec(err);
  if (!size || !d) return { problems: ['video.mp4 cannot be opened.'], sheets: [] };
  const seconds = d[1] * 3600 + d[2] * 60 + Number(d[3]), problems = [];
  if (size[1] !== '1080' || size[2] !== '1920') problems.push(`video.mp4 is ${size[1]}x${size[2]}. It must be 1080x1920.`);
  if (Math.abs(Number(fps?.[1]) - 30) > 0.1) problems.push(`video.mp4 runs at ${fps?.[1]} fps. It must be 30.`);
  if (!/Audio:/.test(err)) problems.push('video.mp4 has no sound track.');
  // One frame about every 1.5 seconds, 15 to a sheet, at most 6 sheets.
  const step = Math.max(1.5, seconds / 90), made = await ffmpeg(['-i', file, '-vf', `fps=1/${step.toFixed(3)},scale=360:-2,tile=5x3:padding=6`, '-q:v', '3', path.join(folder, 'sheet_%d.jpg')]);
  if (made.code) throw new Error('Could not look at the finished video: ' + made.err.trim().slice(-300));
  const pages = Math.min(6, Math.max(1, Math.ceil(Math.round(seconds / step) / 15)));
  return { seconds, problems, sheets: Array.from({ length: pages }, (_, i) => `sheet_${i + 1}.jpg`).filter(f => existsSync(path.join(folder, f))) };
}
