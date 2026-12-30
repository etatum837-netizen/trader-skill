// One video, start to finish: script -> pictures and packaging -> finished file. The manager reviews every piece.
import { spawn, execFile } from 'node:child_process';
import { mkdirSync, readdirSync, readFileSync, renameSync, writeFileSync, existsSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { runAgent } from './agents.js';
import { schemas, checklists, ruleCheck, wordTarget, average } from './spec.js';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..');
const RENDER = path.join(ROOT, 'render', 'render.py');
class Stopped extends Error {}

export function findPython() {
  const tries = process.env.PYTHON ? [[process.env.PYTHON]] : process.platform === 'win32' ? [['py', '-3'], ['python'], ['python3']] : [['python3'], ['python']];
  return tries.reduce((p, t) => p.then(found => found || new Promise(res =>
    execFile(t[0], [...t.slice(1), '-c', 'import PIL'], { windowsHide: true }, e => res(e ? null : t)))), Promise.resolve(null));
}

export class Studio {
  constructor(config, { dir = path.join(ROOT, 'jobs'), agent = runAgent } = {}) {
    this.config = config; this.dir = dir; this.agent = agent;
    this.jobs = []; this.notes = {}; this.children = new Map();
    mkdirSync(dir, { recursive: true });
    for (const id of readdirSync(dir).sort()) {
      const file = path.join(dir, id, 'job.json');
      if (!existsSync(file)) continue;
      try {
        const job = JSON.parse(readFileSync(file, 'utf8'));
        if (job.status === 'working') { job.status = 'stopped'; job.error = 'The office was closed while this video was being made.'; job.agents = {}; }
        this.jobs.push(job);
      } catch { console.warn(`Skipped a damaged job file: ${file}`); }
    }
    const notes = path.join(dir, 'notes.json');
    if (existsSync(notes)) try { this.notes = JSON.parse(readFileSync(notes, 'utf8')); } catch { /* start fresh */ }
  }

  channel(id) { return this.config.channels.find(c => c.id === id); }
  busy(channel) { return this.jobs.find(j => j.channel === channel && j.status === 'working'); }
  folder(job) { return path.join(this.dir, job.id); }

  save(job) {
    const file = path.join(this.folder(job), 'job.json');
    writeFileSync(file + '.tmp', JSON.stringify(job, null, 2));
    renameSync(file + '.tmp', file);
  }

  addNote(channel, who, text) {
    const key = `${channel}/${who}`;
    (this.notes[key] ||= []).push(text);
    this.notes[key] = this.notes[key].slice(-12);
    this.saveNotes();
  }
  removeNote(channel, who, index) { this.notes[`${channel}/${who}`]?.splice(index, 1); this.saveNotes(); }
  saveNotes() { writeFileSync(path.join(this.dir, 'notes.json'), JSON.stringify(this.notes, null, 2)); }

  start({ channel, idea, seconds }) {
    if (!this.channel(channel)) throw new Error('That team does not exist.');
    if (this.busy(channel)) throw new Error('This team is already making a video. Wait for it to finish, or stop it.');
    const id = new Date().toISOString().replace(/\D/g, '').slice(0, 17);
    const job = { id, channel, idea, seconds, status: 'working', stage: 'meeting', created: Date.now(), cost: 0, work: {}, reviews: {}, agents: {}, log: [] };
    mkdirSync(this.folder(job), { recursive: true });
    this.jobs.push(job); this.save(job);
    job.done = this.run(job).catch(e => {
      job.status = e instanceof Stopped ? 'stopped' : 'failed';
      job.error = e instanceof Stopped ? 'You stopped this video.' : e.message;
      job.agents = {}; this.kill(job); this.log(job, job.error);
    });
    Object.defineProperty(job, 'done', { enumerable: false });
    return job;
  }

  stop(id) { const job = this.jobs.find(j => j.id === id); if (job?.status === 'working') { job.stopping = true; this.kill(job); } }
  kill(job) { for (const c of this.children.get(job.id) || []) c.kill(); this.children.delete(job.id); }
  track(job, child) {
    if (!this.children.has(job.id)) this.children.set(job.id, new Set());
    const set = this.children.get(job.id); set.add(child); child.on('close', () => set.delete(child));
    if (job.stopping) child.kill();
  }
  log(job, text) { job.log.push({ at: Date.now(), text }); this.save(job); }
  agentState(job, who, doing, status = 'working') { job.agents[who] = { doing, status }; this.save(job); }

  async ask(job, who, { task, prompt, schema, images }) {
    if (job.stopping) throw new Stopped();
    const { settings } = this.config, left = settings.maxCostPerVideo - job.cost;
    if (left <= 0) throw new Error(`This video reached its limit of $${settings.maxCostPerVideo}. You can raise maxCostPerVideo in channels.json.`);
    const ch = this.channel(job.channel), me = ch.team[who];
    const system = `You are ${me.name}, the ${me.role.toLowerCase()} on the "${ch.name}" video team. Channel brief: ${ch.brief}\n\n${task}\n\nDo the work yourself and answer only with the requested structured output.`;
    try {
      const r = await this.agent({ who, system, prompt, schema, images, model: settings.model, cwd: this.folder(job), budget: left, onChild: c => this.track(job, c) });
      job.cost += r.cost; return r.data;
    } catch (e) { job.cost += e.cost || 0; if (job.stopping) throw new Stopped(); throw e; }
  }

  render(job, mode, data, out, onProgress) {
    const src = path.join(this.folder(job), `${mode}.json`);
    writeFileSync(src, JSON.stringify(data));
    return new Promise((resolve, reject) => {
      if (job.stopping) return reject(new Stopped());
      const [cmd, ...pre] = this.python;
      const child = spawn(cmd, [...pre, RENDER, mode, src, path.join(this.folder(job), out)], { windowsHide: true });
      this.track(job, child);
      let err = '', last = '';
      child.stdout.on('data', d => {
        for (const line of String(d).split('\n')) {
          if (line.startsWith('PROGRESS')) onProgress?.(Number(line.split(' ')[1])); else if (line.trim()) last = line.trim();
        }
      });
      child.stderr.on('data', d => { err += d; });
      child.on('error', reject);
      child.on('close', code => job.stopping ? reject(new Stopped()) : code ? reject(new Error('Drawing the video failed: ' + err.trim().slice(-400))) : resolve(last));
    });
  }

  // Make -> check -> fix, until it passes or the tries run out. Then the best try is kept and marked.
  async piece(job, who, { make, preview, show }) {
    const { passScore, maxAttempts } = this.config.settings, ch = this.channel(job.channel), name = ch.team[who].name;
    let best = null, feedback = '', previous = null;
    job.reviews[who] = [];
    for (let n = 1; n <= maxAttempts; n++) {
      this.agentState(job, who, n === 1 ? 'Working on it' : `Fixing it, try ${n}`);
      const notes = [...(this.notes[`${job.channel}/${who}`] || []), ...(this.notes[`${job.channel}/team`] || [])];
      const extra = (notes.length ? `\n\nNotes from the boss, always follow them:\n- ${notes.join('\n- ')}` : '')
        + (previous ? `\n\nYour last version:\n${JSON.stringify(previous)}\n\nThe manager sent it back. Fix this and keep what already works:\n${feedback}` : '');
      const work = await make(extra);
      previous = work;
      const problems = ruleCheck(who, work, job);
      let review;
      if (problems.length) {
        review = { score: 0, checks: [], fix: problems.join(' '), rule: true };
      } else {
        this.agentState(job, who, 'Waiting for review', 'waiting');
        const image = preview ? await preview(work) : null;
        this.agentState(job, 'reviewer', `Checking ${name}'s work`);
        const r = await this.ask(job, 'reviewer', {
          task: 'You review the team\'s work strictly and fairly. Score each check from 0 to 100. 95 or more means you would publish it today without changing anything. 85 to 94 means good, with one clear thing to fix. Below 85 means a real problem. Do not raise a score because it is a later try, and do not invent faults. The cartoon is drawn from a fixed set of simple places, characters, props and effects, so judge how well they were used and do not ask for things that are not on the list.',
          prompt: `Review this work from ${name}, the ${ch.team[who].role.toLowerCase()}.\n\nThe request: ${job.idea}\nLength: about ${job.seconds} seconds\n\nScore exactly these checks:\n- ${checklists[who].join('\n- ')}\n\nThe work:\n${show(work)}`
            + (who !== 'writer' ? `\n\nOptions the artist could choose from:\n${JSON.stringify(schemas[who].properties[who === 'editor' ? 'shots' : 'cover'])}` : '')
            + (feedback ? `\n\nThis is a new version. Last time you asked for this fix, so check whether it was done and stay consistent with that review:\n${feedback}` : '')
            + (image ? `\n\nFirst use the Read tool to look at ./${image}, which shows the real pictures.` : ''),
          schema: schemas.reviewer, images: Boolean(image),
        });
        review = { score: average(r.checks), checks: r.checks, fix: r.fix };
        this.agentState(job, 'reviewer', 'Ready for the next review', 'waiting');
      }
      review.passed = !review.rule && review.score >= passScore;
      job.reviews[who].push(review);
      if (!best || review.score > best.review.score) best = { work, review, n };
      this.log(job, review.rule ? `${name}'s try ${n} broke a rule: ${review.fix}` : `${name}'s try ${n} scored ${review.score}.`);
      if (review.passed) break;
      feedback = review.fix || review.checks.filter(c => c.score < passScore).map(c => `${c.name}: ${c.note}`).join('\n');
    }
    if (best.review.rule) throw new Error(`${name} could not follow the rules after ${maxAttempts} tries: ${best.review.fix}`);
    job.work[who] = best.work;
    if (preview) await preview(best.work);
    job.agents[who] = { doing: best.review.passed ? 'Passed review' : `Best try scored ${best.review.score}, needs your eye`, status: best.review.passed ? 'done' : 'flagged', score: best.review.score, tries: job.reviews[who].length };
    this.save(job);
  }

  async run(job) {
    this.python ||= await findPython();
    if (!this.python) throw new Error('Python with Pillow was not found. Install Python 3, then run: pip install -r requirements.txt');
    const ch = this.channel(job.channel), voice = this.config.settings.voice;
    this.log(job, `The ${ch.name} team is in the meeting room.`);
    job.stage = 'script';
    await this.piece(job, 'writer', {
      make: extra => this.ask(job, 'writer', {
        task: 'You write scripts for very short vertical videos. Spoken words only, no stage directions. Every line is one picture, so keep lines short and visual.',
        prompt: `Write the script for this video.\n\nIdea: ${job.idea}\nLength: ${job.seconds} seconds, so about ${wordTarget(job.seconds)} words in total. At most 16 words per line.\n\nIt will be drawn with these only, so keep the story inside them:\n${JSON.stringify(schemas.editor.properties.shots.items.properties)}${extra}`,
        schema: schemas.writer,
      }),
      show: w => w.lines.map((l, i) => `${i + 1}. ${l}`).join('\n'),
    });

    job.stage = 'production';
    const script = job.work.writer.lines, numbered = script.map((l, i) => `${i + 1}. ${l}`).join('\n');
    const story = shots => ({ voice, shots: shots.map((s, i) => ({ ...s, line: script[i] })) });
    const results = await Promise.allSettled([
      this.piece(job, 'editor', {
        make: extra => this.ask(job, 'editor', {
          task: 'You turn a script into pictures, one shot per line, in order. Show the event itself, not only someone talking about it. When the narrator is a character, show them doing things. Give each side character one kind and colour and never change it. Change setting, mood, camera and effects with the story, and use strong effects only at big moments. A sign or a loose prop needs room, so use at most two characters with one.',
          prompt: `The script has ${script.length} lines. Make exactly ${script.length} shots.\n\n${numbered}${extra}`,
          schema: schemas.editor,
        }),
        preview: async w => { await this.render(job, 'sheet', story(w.shots), 'sheet.jpg'); return 'sheet.jpg'; },
        show: w => w.shots.map((s, i) => `${i + 1}. "${script[i]}" -> ${JSON.stringify(s)}`).join('\n'),
      }),
      this.piece(job, 'packager', {
        make: extra => this.ask(job, 'packager', {
          task: 'You write the title and description and design the cover. The cover has 2 to 5 huge words at the top and the picture below, with one or two characters.',
          prompt: `Package this video.\n\n${numbered}\n\nThese hashtags are added for you, so pick different ones: ${ch.hashtags.join(' ')}${extra}`,
          schema: schemas.packager,
        }),
        preview: async w => { await this.render(job, 'still', w.cover, 'cover.png'); return 'cover.png'; },
        show: w => JSON.stringify(w, null, 1),
      }),
    ]);
    const broken = results.find(r => r.status === 'rejected');
    if (broken) throw broken.reason;

    job.stage = 'render'; this.log(job, 'Drawing the final video.');
    const flagged = job.agents.editor;
    job.agents.editor = { ...flagged, doing: 'Drawing the final video', status: 'working' };
    const info = JSON.parse(await this.render(job, 'video', story(job.work.editor.shots), 'video.mp4', p => { job.progress = p; }));
    job.agents.editor = flagged;
    const pack = job.work.packager;
    writeFileSync(path.join(this.folder(job), 'post.txt'), `${pack.title}\n\n${pack.description}\n\n${[...ch.hashtags, ...pack.hashtags].join(' ')}\n`);
    job.agents.reviewer = { doing: 'All reviews done', status: 'done' };
    job.needsYou = ['writer', 'editor', 'packager'].filter(w => job.agents[w].status === 'flagged');
    Object.assign(job, { status: 'finished', stage: 'done', progress: 1, seconds_real: info.seconds, voiced: info.voiced > 0, finished: Date.now() });
    this.log(job, job.needsYou.length ? 'Finished, but some pieces did not reach the pass score.' : 'Finished. Every piece passed review.');
  }

  view() {
    return {
      settings: this.config.settings, channels: this.config.channels, notes: this.notes,
      jobs: this.jobs.slice(-40).map(({ stopping, ...j }) => ({ ...j, log: j.log.slice(-30) })),
    };
  }
}
