import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, mkdirSync, readFileSync, writeFileSync, existsSync, utimesSync } from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import ffmpeg from 'ffmpeg-static';
import { Studio } from '../lib/pipeline.js';
import { createServer } from '../server.js';
import { ruleCheck } from '../lib/spec.js';
import { findClaude } from '../lib/agents.js';
import { findStudio, inspect } from '../lib/blender.js';

const tmp = () => mkdtempSync(path.join(os.tmpdir(), 'office-'));
const kit = tmp(); mkdirSync(path.join(kit, '_pezzo_kit')); writeFileSync(path.join(kit, 'IN_THIS_TOWN_FORMAT.md'), 'FORMAT RULES HERE');
const config = (more = {}) => { const c = JSON.parse(readFileSync(new URL('../channels.json', import.meta.url))); Object.assign(c.settings, { studioFolder: kit }, more); return c; };
const shots = Array.from({ length: 40 }, (_, i) => ({ seconds: 1.5, shot: 's', line: i === 0 ? 'In this town cats talk' : 'and it gets worse', screen: 'pop' }));
const script = { idea: 'x', shots, cast: ['a cat'], places: ['a town'] };
const pack = { title: 'Cats talk', description: 'd', hashtags: ['#cat'], cover_text: 'TALKING CAT', cover_picture: 'p' };
const review = n => ({ checks: [1, 2, 3].map(() => ({ name: 'c', score: n, note: 'n' })), fix: 'Make it better' });
const done = (more = {}) => ({ status: 'done', minutes: 0, message: 'Built', files: ['look_1.jpg', 'look_2.jpg'], qc_passed: true, qc: 'PASS', ...more });
// Stand-in team: `over` replaces one person's answer. No Claude usage and no Blender.
function studio(over = {}, settings) {
  const calls = [];
  const s = new Studio(config(settings), { dir: tmp(), minute: 0, look: async () => ({ seconds: 60, problems: [], sheets: ['sheet_1.jpg'] }), agent: async a => {
    calls.push(a);
    if (a.who === 'editor') for (const f of ['look_1.jpg', 'look_2.jpg', 'video.mp4', 'cover.png']) writeFileSync(path.join(a.work.folder, f), 'x');
    const n = calls.filter(c => c.who === a.who).length, r = over[a.who]?.(n, a);
    return { cost: 0, data: { writer: script, packager: pack, editor: done(), reviewer: review(97) }[a.who], ...r };
  } });
  return Object.assign(s, { calls, of: who => calls.filter(c => c.who === who) });
}
const begin = async s => { const j = s.start({ channel: 'pezzo', idea: 'cats', seconds: 60 }); await j.done; return j; };
const say = async (s, j, a) => { s.decide(j.id, a); await j.done; };

test('Blender never starts before the boss says yes, and every step waits', async () => {
  const s = studio(), j = await begin(s);
  assert.deepEqual([j.status, j.step, s.of('editor').length], ['waiting', 'script', 0], j.error);
  assert.match(s.of('writer')[0].system, /FORMAT RULES HERE/);
  await say(s, j, { ok: true }); assert.deepEqual([j.status, j.step], ['waiting', 'look'], j.error); assert.deepEqual(j.pictures, ['look_1.jpg', 'look_2.jpg']);
  await say(s, j, { ok: true }); assert.deepEqual([j.status, j.step], ['waiting', 'cut'], j.error);
  assert.equal(s.of('editor')[0].cwd, kit); assert.equal(s.of('editor')[0].work.session, s.of('editor')[1].work.session);
  await say(s, j, { ok: true }); assert.equal(j.status, 'finished'); assert.match(readFileSync(path.join(s.folder(j), 'post.txt'), 'utf8'), /#pezzostudio/);
  assert.ok(!s.of('editor').some(c => /said yes to spending/.test(c.prompt)), 'no paid voice without a yes');
});

test('the paid voice needs its own yes and only ever gets one run', async () => {
  const s = studio({ reviewer: (n, a) => ({ data: review(/finished video/.test(a.prompt) ? 60 : 97) }) }), j = await begin(s);
  await say(s, j, { ok: true }); await say(s, j, { ok: true }); await say(s, j, { ok: true, voice: true });
  assert.deepEqual([j.step, j.status], ['voice', 'waiting'], j.error); assert.equal(s.of('editor').filter(c => /said yes to spending/.test(c.prompt)).length, 1);
});

test('a change request goes back to the person, with their last version', async () => {
  const s = studio(), j = await begin(s);
  assert.throws(() => s.decide(j.id, { ok: false }), /what should change/);
  await say(s, j, { ok: false, text: 'More dragons' });
  assert.equal(j.step, 'script'); assert.match(s.of('writer')[1].prompt, /More dragons[\s\S]*Your last version/);
});

test('weak work is sent back, then the best try is flagged, not passed', async () => {
  const scores = [80, 90, 85]; let n = 0;
  const j = await begin(studio({ reviewer: (_, a) => ({ data: review(/from Iris/.test(a.prompt) ? scores[n++] : 96) }) }));
  assert.equal(n, 3); assert.equal(j.agents.writer.score, 90); assert.equal(j.agents.writer.status, 'flagged');
});

test('failed checks, an old file or a wrong size cannot pass', async () => {
  for (const [change, want] of [[{ qc_passed: false, qc: 'FAIL still' }, /FAIL still/], [{ old: true }, /old file/], [{ bad: true }, /1080x1920/]]) {
    let cut = false; const s = studio({ editor: (_, a) => { if (cut && change.old) utimesSync(path.join(a.work.folder, 'video.mp4'), 1, 1); return cut && change.qc ? { data: done(change) } : {}; } }), j = await begin(s);
    if (change.bad) s.look = async () => ({ seconds: 9, problems: ['It must be 1080x1920.'], sheets: [] });
    await say(s, j, { ok: true }); cut = true; await say(s, j, { ok: true });
    assert.equal(j.status, 'failed'); assert.match(j.error, want);
  }
});

test('a long render is waited for in the same session, and only new cost is added', async () => {
  const s = studio({ editor: (n, a) => { a.onActivity({ started: true }); return { cost: n * 2, data: n === 1 ? done({ status: 'rendering', minutes: 30 }) : done() }; } }), j = await begin(s);
  await say(s, j, { ok: true });
  assert.equal(j.status, 'waiting', j.error); assert.deepEqual(s.of('editor').map(c => c.work.started), [false, true]); assert.equal(j.cost, 4);
});

test('blocked, over the limit, or no studio here: it stops and says why, then can continue', async () => {
  let stuck = true; const s = studio({ editor: () => ({ data: done(stuck ? { status: 'blocked', message: 'Kit file missing' } : {}) }) }), j = await begin(s);
  await say(s, j, { ok: true }); assert.match(j.error, /Theo is stuck: Kit file missing/);
  stuck = false; s.resume(j.id); await j.done; assert.deepEqual([j.status, j.step], ['waiting', 'look']);
  assert.match((await begin(studio({ reviewer: () => ({ cost: 40, data: review(50) }) }))).error, /limit/);
  const none = studio({}, { studioFolder: '/nowhere' }), k = await begin(none); assert.throws(() => none.decide(k.id, { ok: true }), /not on this computer/); assert.equal(k.status, 'waiting');
});

test('stop works, a busy team refuses, and a restart keeps waiting videos', async () => {
  let free; const gate = new Promise(r => { free = r; }), s = studio(), agent = s.agent; s.agent = async a => { await gate; return agent(a); };
  const j = s.start({ channel: 'pezzo', idea: 'a', seconds: 60 });
  assert.throws(() => s.start({ channel: 'pezzo', idea: 'b', seconds: 60 }), /already/);
  assert.equal(new Studio(config(), { dir: s.dir }).jobs[0].status, 'stopped');
  s.stop(j.id); free(); await j.done; assert.equal(j.status, 'stopped');
  s.resume(j.id); await j.done; assert.equal(new Studio(config(), { dir: s.dir }).jobs[0].status, 'waiting');
});

test('notes reach the right agent', async () => {
  const s = studio(); s.addNote('pezzo', 'writer', 'More dragons'); s.addNote('pezzo', 'team', 'Be louder'); await begin(s);
  assert.match(s.of('writer')[0].prompt, /More dragons/); assert.match(s.of('packager')[0].prompt, /Be louder/); assert.doesNotMatch(s.of('packager')[0].prompt, /More dragons/);
});

test('the office measures the real file itself', async () => {
  const dir = tmp(), make = size => execFileSync(ffmpeg, ['-y', '-loglevel', 'error', '-f', 'lavfi', '-i', `testsrc=s=${size}:r=30:d=4`, '-f', 'lavfi', '-i', 'sine=d=4', '-preset', 'ultrafast', path.join(dir, 'video.mp4')]);
  make('1080x1920'); const good = await inspect(dir); assert.deepEqual(good.problems, []); assert.equal(good.seconds, 4); assert.ok(existsSync(path.join(dir, good.sheets[0])));
  make('540x960'); assert.match((await inspect(dir)).problems[0], /1080x1920/);
});

test('the server refuses other websites and private files', async t => {
  const s = studio(), port = 41873, server = createServer(s, port);
  await new Promise(r => server.listen(port, '127.0.0.1', r)); t.after(() => server.close());
  const ask = (p, { method = 'GET', headers = {}, body } = {}) => new Promise((ok, no) => { const r = http.request({ port, host: '127.0.0.1', path: p, method, headers: { host: `localhost:${port}`, ...headers } }, x => { x.resume(); x.on('end', () => ok(x.statusCode)); }); r.on('error', no); r.end(body); });
  const start = headers => ask('/api/start', { method: 'POST', headers, body: '{"channel":"pezzo","idea":"x"}' }), type = { 'content-type': 'application/json' };
  assert.equal(await start({ ...type, origin: 'http://evil.example' }), 403); assert.equal(await start({ 'content-type': 'text/plain' }), 403); assert.equal(await ask('/', { headers: { host: 'evil.example' } }), 403);
  assert.equal(await ask('/%2e%2e%2fchannels.json'), 404); assert.equal(await ask('/jobs/1/job.json'), 404); assert.equal(await ask('/'), 200);
  assert.equal(await ask('/api/start', { method: 'POST', headers: type, body: '{"channel":"pezzo","idea":" "}' }), 400); assert.equal(s.jobs.length, 0);
});

test('script rules and finding things on the computer', () => {
  const job = { seconds: 60 }; assert.deepEqual(ruleCheck('writer', script, job), []);
  assert.match(ruleCheck('writer', { ...script, shots: shots.slice(0, 12).map(s => ({ ...s, seconds: 5 })) }, job).join(), /average shot/);
  assert.equal(findClaude({}, 'linux'), 'claude'); assert.equal(findClaude({ CLAUDE_PATH: 'x' }, 'win32'), 'x');
  const home = tmp(); assert.equal(findStudio('', home), null); mkdirSync(path.join(home, 'OneDrive/Documents/pezzostudio/_pezzo_kit'), { recursive: true }); assert.ok(findStudio('', home));
});
