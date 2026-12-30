// One video, start to finish. The team makes each step, the manager reviews it, then it waits for the boss's yes.
import { randomUUID } from 'node:crypto';
import { mkdirSync, readdirSync, readFileSync, renameSync, writeFileSync, existsSync, statSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { runAgent } from './agents.js';
import { schemas, checklists, ruleCheck, wordTarget, average, table } from './spec.js';
import { findStudio, formatRules, producerSystem, producerTask, inspect } from './blender.js';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..');
export const PICTURE = /^(look|sheet)_\d+\.(jpg|png)$/;
class Stopped extends Error {}

export class Studio {
  constructor(config, { dir = path.join(ROOT, 'jobs'), agent = runAgent, look = inspect, minute = 60_000 } = {}) {
    Object.assign(this, { config, dir, agent, look, minute, jobs: [], notes: {}, children: new Map() });
    mkdirSync(dir, { recursive: true });
    for (const id of readdirSync(dir).sort()) {
      const file = path.join(dir, id, 'job.json');
      if (!existsSync(file)) continue;
      try {
        const job = JSON.parse(readFileSync(file, 'utf8'));
        if (!job.step) continue; // made by the old 2D version
        if (job.status === 'working') { job.status = 'stopped'; job.error = 'The office was closed during this step. Press Continue to go on.'; job.agents = {}; }
        this.jobs.push(job);
      } catch { console.warn(`Skipped a damaged job file: ${file}`); }
    }
    const notes = path.join(dir, 'notes.json');
    if (existsSync(notes)) try { this.notes = JSON.parse(readFileSync(notes, 'utf8')); } catch { /* start fresh */ }
  }

  get blender() { return findStudio(this.config.settings.studioFolder); }
  channel(id) { return this.config.channels.find(c => c.id === id); }
  busy(channel) { return this.jobs.find(j => j.channel === channel && (j.status === 'working' || j.status === 'waiting')); }
  folder(job) { return path.join(this.dir, job.id); }
  job(id) { const j = this.jobs.find(x => x.id === id); if (!j) throw new Error('That video does not exist.'); return j; }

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
    if (this.busy(channel)) throw new Error('This team already has a video going. Finish it, or stop it first.');
    const id = new Date().toISOString().replace(/\D/g, '').slice(0, 17);
    const job = { id, channel, idea, seconds, step: 'script', status: 'working', created: Date.now(), cost: 0, work: {}, reviews: {}, agents: {}, asks: {}, approved: {}, log: [] };
    mkdirSync(this.folder(job), { recursive: true });
    this.jobs.push(job);
    return this.go(job, 'script');
  }

  // The boss's answer at a stop: yes moves on, a change request repeats the step.
  decide(id, { ok, text = '', voice = false }) {
    const job = this.job(id);
    if (job.status !== 'waiting') throw new Error('This video is not waiting for an answer.');
    if (!ok) {
      if (!text) throw new Error('Please write what should change.');
      (job.asks[job.step] ||= []).push(text); this.log(job, `You asked for a change: ${text}`);
      job.since = Date.now(); return this.go(job, job.step);
    }
    const next = { script: 'look', look: 'cut', cut: voice ? 'voice' : null, voice: null }[job.step];
    if ((next === 'look' || next === 'cut') && !this.blender) throw new Error('Your Blender studio folder is not on this computer. Open the office on the PC that has it, or set studioFolder in channels.json.');
    job.approved[job.step] = Date.now();
    this.log(job, { script: 'You approved the script.', look: 'You approved the look.', cut: voice ? 'You approved the video and one paid voice take.' : 'You approved the video.', voice: 'You approved the final voice.' }[job.step]);
    if (next) { job.since = Date.now(); return this.go(job, next); }
    const ch = this.channel(job.channel), p = job.work.packager;
    writeFileSync(path.join(this.folder(job), 'post.txt'), `${p.title}\n\n${p.description}\n\n${[...ch.hashtags, ...p.hashtags].join(' ')}\n`);
    job.status = 'finished'; job.finished = Date.now(); this.log(job, 'Finished.');
    return job;
  }

  resume(id) {
    const job = this.job(id);
    if (!['stopped', 'failed'].includes(job.status)) throw new Error('This video does not need restarting.');
    if (this.busy(job.channel)) throw new Error('This team already has a video going. Finish it, or stop it first.');
    return this.go(job, job.step);
  }

  go(job, step) {
    Object.assign(job, { step, status: 'working', error: null, agents: {} }); delete job.stopping; this.save(job);
    const done = (step === 'script' ? this.script(job) : this.produce(job, step)).then(() => {
      if (job.stopping) throw new Stopped();
      job.status = 'waiting'; this.log(job, 'Waiting for your answer.');
    }).catch(e => {
      const stopped = e instanceof Stopped || job.stopping;
      job.status = stopped ? 'stopped' : 'failed'; job.agents = {}; this.kill(job);
      job.error = stopped ? `You stopped this video.${step === 'script' ? '' : ' A Blender render that already started keeps going until it ends.'}` : e.message;
      this.log(job, job.error);
    });
    Object.defineProperty(job, 'done', { value: done, enumerable: false, configurable: true, writable: true });
    return job;
  }

  stop(id) {
    const job = this.job(id);
    if (job.status === 'waiting') { job.status = 'stopped'; job.error = 'You put this video aside.'; this.log(job, job.error); }
    if (job.status === 'working') { job.stopping = true; job.wake?.(); this.kill(job); }
  }
  kill(job) { for (const c of this.children.get(job.id) || []) c.kill(); this.children.delete(job.id); }
  track(job, child) {
    if (!this.children.has(job.id)) this.children.set(job.id, new Set());
    const set = this.children.get(job.id); set.add(child); child.on('close', () => set.delete(child));
    if (job.stopping) child.kill();
  }
  log(job, text) { job.log.push({ at: Date.now(), text }); this.save(job); }
  agentState(job, who, doing, status = 'working') { job.agents[who] = { ...job.agents[who], doing, status }; this.save(job); }
  notesFor(job, who) {
    const notes = [...(this.notes[`${job.channel}/${who}`] || []), ...(this.notes[`${job.channel}/team`] || [])];
    return notes.length ? `\n\nNotes from the boss, always follow them:\n- ${notes.join('\n- ')}` : '';
  }
  asksFor(job) { const a = job.asks[job.step]; return a?.length ? `\n\nThe boss looked at this step and asked for these changes. They come before everything else, newest last:\n- ${a.join('\n- ')}` : ''; }

  async ask(job, who, { task, prompt, schema, images, producer }) {
    if (job.stopping) throw new Stopped();
    const { settings } = this.config, left = settings.maxCostPerVideo - job.cost;
    if (left <= 0) throw new Error(`This video reached its limit of $${settings.maxCostPerVideo}. Raise maxCostPerVideo in channels.json, restart, then press Continue.`);
    const ch = this.channel(job.channel), me = ch.team[who];
    const system = `You are ${me.name}, the ${me.role.toLowerCase()} on the "${ch.name}" video team. Channel brief: ${ch.brief}\n\n${task}\n\nDo the work yourself and finish with the requested structured output.`;
    const session = producer && (job.session ||= { id: randomUUID(), started: false, cost: 0 });
    // A resumed session reports its running total, so only the new part is added.
    const spent = c => { job.cost += session ? Math.max(0, c - session.cost) : c; if (session) session.cost = Math.max(session.cost, c); };
    try {
      const r = await this.agent({
        who, system, prompt, schema, images, model: settings.model, budget: left, onChild: c => this.track(job, c),
        cwd: producer ? this.blender : this.folder(job),
        ...(session && { work: { folder: this.folder(job), session: session.id, started: session.started }, timeout: 4 * 60 * 60_000,
          onActivity: a => { if (a.started) { session.started = true; this.save(job); } if (a.text) this.agentState(job, who, a.text); } }),
      });
      spent(r.cost); return r.data;
    } catch (e) { spent(e.cost || 0); if (job.stopping) throw new Stopped(); throw e; }
  }

  // Make -> check -> fix, until it passes or the tries run out. Then the last or best try is kept and marked.
  async piece(job, who, { key = who, tries, make, check, show, keepLast = false }) {
    const { passScore } = this.config.settings, ch = this.channel(job.channel), name = ch.team[who].name;
    let best = null, feedback = '', previous = null;
    job.reviews[key] = [];
    for (let n = 1; n <= tries; n++) {
      this.agentState(job, who, n === 1 ? 'Working on it' : `Fixing it, try ${n}`);
      const work = await make({ previous, feedback }); previous = work;
      const { problems = [], images = [] } = check ? await check(work) : { problems: ruleCheck(who, work, job) };
      let review;
      if (problems.length) review = { score: 0, checks: [], fix: problems.join(' '), rule: true };
      else {
        this.agentState(job, who, 'Waiting for review', 'waiting');
        this.agentState(job, 'reviewer', `Checking ${name}'s work`);
        const r = await this.ask(job, 'reviewer', {
          task: 'You review the team\'s work strictly and fairly, against the best animated shorts on the internet. Score each check from 0 to 100. 95 or more means you would publish it today without changing anything. 85 to 94 means good, with one clear thing to fix. Below 85 means a real problem. Do not raise a score because it is a later try, and do not invent faults.',
          prompt: `Review this work from ${name}, the ${ch.team[who].role.toLowerCase()}.\n\nThe request: ${job.idea}\nLength: about ${job.seconds} seconds${this.asksFor(job)}\n\nScore exactly these checks:\n- ${checklists[key].join('\n- ')}\n\nThe work:\n${show(work)}`
            + (feedback ? `\n\nThis is a new version. Last time you asked for this fix, so check whether it was done and stay consistent with that review:\n${feedback}` : '')
            + (images.length ? `\n\nFirst use the Read tool to look at every one of these pictures: ${images.map(f => `./${f}`).join(', ')}. ${key === 'cut' ? 'The sheets are frames from the finished video in order, left to right, top to bottom. You cannot judge motion or sound from them, so do not score those.' : ''}` : ''),
          schema: schemas.reviewer, images: images.length > 0,
        });
        review = { score: average(r.checks), checks: r.checks, fix: r.fix };
        this.agentState(job, 'reviewer', 'Ready for the next review', 'waiting');
      }
      review.passed = !review.rule && review.score >= passScore;
      job.reviews[key].push(review);
      if (!best || keepLast || review.score > best.review.score) best = { work, review };
      this.log(job, review.rule ? `${name}'s try ${n} broke a rule: ${review.fix}` : `${name}'s try ${n} scored ${review.score}.`);
      if (review.passed) break;
      feedback = review.fix || review.checks.filter(c => c.score < passScore).map(c => `${c.name}: ${c.note}`).join('\n');
    }
    if (best.review.rule) throw new Error(`${name} could not follow the rules after ${tries} tries: ${best.review.fix}`);
    job.work[key] = best.work;
    job.agents[who] = { doing: best.review.passed ? 'Passed review' : `Scored ${best.review.score}, needs your eye`, status: best.review.passed ? 'done' : 'flagged', score: best.review.score };
    this.save(job);
  }

  async script(job) {
    const ch = this.channel(job.channel), tries = this.config.settings.maxAttempts, rules = this.blender && formatRules(this.blender);
    const again = ({ previous, feedback }, kept) => (previous || kept ? `\n\nYour last version:\n${JSON.stringify(previous || kept)}` : '') + (feedback ? `\n\nThe manager sent it back. Fix this and keep what already works:\n${feedback}` : '');
    const before = job.asks.script?.length ? { ...job.work } : {};
    await this.piece(job, 'writer', {
      tries, show: w => JSON.stringify({ ...w, shots: table(w.shots) }, null, 1),
      make: t => this.ask(job, 'writer', {
        task: `You write shot-by-shot script tables for 3D animated vertical shorts built in Blender in an enhanced blocky toy style. Work like a film writer and storyboard artist in one: show everything, tell little.
- About 1.5 seconds per shot, one idea per shot. Open on one wide of 2.5 to 3 seconds. Use bursts of very short shots only for a reveal or panic.
- Every shot has a DO and a REACT, a planned camera angle with a reason, and a slow or designed camera move. No two shots in a row share an angle.
- Every place has its own strong colour mood, and the mood changes when the story turns. Power is seen as light: beams, streaks, glow, embers.
- The town rule is visible in the world within 5 seconds, on a sign or board. Numbers in the story appear on glowing game panels.
- The hero is large in frame and his expression changes inside the shot. The background crowd always reacts to the story.
- Escalate every few seconds, hit a low point, win with a small clever idea, and end on a twist that flows back into the first shot.
- One spoken sentence can run over several shots: put the words that are heard in each shot in that shot.
- Invent new side characters and new places for every story.${rules ? `\n\nThe studio's own format rules:\n${rules}` : ''}`,
        prompt: `Write the script table for this video.\n\nIdea: ${job.idea}\nLength: ${job.seconds} seconds, so about ${wordTarget(job.seconds)} spoken words in total.${this.notesFor(job, 'writer')}${this.asksFor(job)}${again(t, before.writer)}`,
        schema: schemas.writer,
      }),
    });
    const words = job.work.writer.shots.map(s => s.line).filter(Boolean).join(' ');
    await this.piece(job, 'packager', {
      tries, show: w => JSON.stringify(w, null, 1),
      make: t => this.ask(job, 'packager', {
        task: 'You write the title and description and design the cover. The cover is rendered in 3D from the real scene: one huge emotion, one clear object, 2 to 5 huge words.',
        prompt: `Package this video.\n\nNarration: ${words}\n\nCast: ${job.work.writer.cast.join(' | ')}\n\nThese hashtags are added for you, so pick different ones: ${ch.hashtags.join(' ')}${this.notesFor(job, 'packager')}${this.asksFor(job)}${again(t, before.packager)}`,
        schema: schemas.packager,
      }),
    });
    job.agents.reviewer = { doing: 'Reviews done', status: 'done' };
  }

  async produce(job, step) {
    if (!this.blender) throw new Error('Your Blender studio folder is not on this computer. Open the office on the PC that has it, or set studioFolder in channels.json.');
    const dir = this.folder(job), key = step === 'look' ? 'look' : 'cut', since = job.since;
    // Paid voice gets exactly one run, so a low score can never trigger a second paid take.
    const tries = step === 'voice' ? 1 : this.config.settings.productionAttempts, has = f => existsSync(path.join(dir, f));
    const brief = `The approved script table:\n${JSON.stringify({ ...job.work.writer, shots: table(job.work.writer.shots) }, null, 1)}\n\nThe cover: ${JSON.stringify(job.work.packager)}`;
    await this.piece(job, 'editor', {
      key, tries, keepLast: true,
      show: w => `${w.message}\nChecks: ${w.qc}\n\n${brief}`,
      make: async ({ feedback }) => {
        let prompt = `${producerTask(step, dir)}\n\n${brief}${this.notesFor(job, 'editor')}${this.asksFor(job)}${feedback ? `\n\nThis was sent back. Fix exactly this and keep what already works:\n${feedback}` : ''}`;
        for (;;) {
          const r = await this.ask(job, 'editor', { producer: true, task: producerSystem(this.blender), prompt, schema: schemas.producer });
          if (r.status === 'blocked') throw new Error(`${this.channel(job.channel).team.editor.name} is stuck: ${r.message}`);
          this.log(job, r.message);
          if (r.status === 'done') return r;
          const minutes = Math.max(5, r.minutes); this.agentState(job, 'editor', `Blender is rendering, checking again in ${minutes} min`);
          await new Promise(res => { const t = setTimeout(res, minutes * this.minute); Object.defineProperty(job, 'wake', { value: () => { clearTimeout(t); res(); }, enumerable: false, configurable: true }); });
          if (job.stopping) throw new Stopped();
          prompt = 'You asked to be woken. Check the render, deal with anything that went wrong, and carry on with the same step until it is done.';
        }
      },
      check: async w => {
        const problems = w.qc_passed ? [] : [`The checks did not pass: ${w.qc}`];
        if (step === 'look') {
          const images = w.files.map(f => path.basename(f)).filter(f => PICTURE.test(f) && has(f));
          if (images.length < 2) problems.push('Put at least two pictures named look_1.jpg, look_2.jpg in the handover folder and list them.');
          job.pictures = images; return { problems, images };
        }
        for (const f of ['video.mp4', 'cover.png']) if (!has(f)) problems.push(`${f} is missing from the handover folder.`);
        if (!has('video.mp4')) return { problems };
        if (statSync(path.join(dir, 'video.mp4')).mtimeMs < since) problems.push('video.mp4 is still the old file.');
        const seen = await this.look(dir); problems.push(...seen.problems); job.real = seen.seconds; job.sheets = seen.sheets; job.version = Date.now();
        return { problems, images: [...seen.sheets, 'cover.png'] };
      },
    });
    job.agents.reviewer = { doing: 'Reviews done', status: 'done' };
  }

  view() {
    return {
      settings: this.config.settings, blender: Boolean(this.blender), channels: this.config.channels, notes: this.notes,
      jobs: this.jobs.slice(-40).map(({ stopping, session, ...j }) => ({ ...j, log: j.log.slice(-30) })),
    };
  }
}
