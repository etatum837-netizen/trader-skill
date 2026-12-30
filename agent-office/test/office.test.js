import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, existsSync } from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { Studio } from '../lib/pipeline.js';
import { createServer } from '../server.js';
import { schemas, ruleCheck } from '../lib/spec.js';
import { findClaude } from '../lib/agents.js';

const config = () => { const c = JSON.parse(readFileSync(new URL('../channels.json', import.meta.url))); c.settings.voice = false; return c; };
const lines = ['In this town every cat can really talk.', 'My cat told everyone my secret today.', 'So I bought the cat a tiny phone.', 'Now it calls my mom every single night.', 'And my mom likes the cat more than me.', 'So tomorrow I am going to be a cat.'];
const shot = { setting: 'town', mood: 'day', cast: [{ kind: 'pezzo', action: 'talk', emotion: 'happy', position: 'left', color: 'red', size: 'normal' }], prop: 'phone', effect: 'none', sign: '', camera: 'push_in', badge: '', hot_words: [] };
const work = {
  writer: { idea: 'x', lines }, editor: { shots: lines.map(() => shot) },
  packager: { title: 'Cats talk', description: 'd', hashtags: ['#cat'], cover: { ...shot, text: 'TALKING CAT' } },
};
const review = n => ({ checks: [1, 2, 3].map(() => ({ name: 'c', score: n, note: 'n' })), fix: 'Make it better' });
const studio = agent => new Studio(config(), { dir: mkdtempSync(path.join(os.tmpdir(), 'office-')), agent });
// Only the first test draws a real video; the others do not need one.
const noDrawing = s => { s.render = async () => '{"seconds":1,"voiced":0}'; return s; };
const run = async s => { const j = s.start({ channel: 'pezzo', idea: 'cats', seconds: 20 }); await j.done; return j; };

test('a good video passes and leaves real files', async () => {
  const s = studio(async ({ who }) => ({ data: who === 'reviewer' ? review(97) : work[who], cost: .01 }));
  const j = await run(s);
  assert.equal(j.status, 'finished', j.error); assert.deepEqual(j.needsYou, []);
  for (const f of ['video.mp4', 'cover.png', 'post.txt']) assert.ok(existsSync(path.join(s.folder(j), f)), f);
  assert.match(readFileSync(path.join(s.folder(j), 'post.txt'), 'utf8'), /#pezzostudio/);
});

test('weak work is sent back with the fix, then the best try is flagged, not passed', async () => {
  const scores = [80, 90, 85], prompts = []; let n = 0;
  const s = studio(async ({ who, prompt }) => { if (who === 'writer') prompts.push(prompt); return { data: who === 'reviewer' ? review(/Review this work from Iris/.test(prompt) ? scores[n++] : 96) : work[who], cost: 0 }; });
  const j = await run(noDrawing(s));
  assert.equal(prompts.length, 3); assert.match(prompts[1], /Make it better/);
  assert.equal(j.agents.writer.score, 90); assert.equal(j.agents.writer.status, 'flagged'); assert.deepEqual(j.needsYou, ['writer']);
});

test('a broken rule cannot pass and stops the video after the last try', async () => {
  const j = await run(studio(async ({ who }) => ({ data: who === 'reviewer' ? review(100) : who === 'writer' ? { idea: 'x', lines: ['Too', 'short', 'to', 'use'] } : work[who], cost: 0 })));
  assert.equal(j.status, 'failed'); assert.match(j.error, /words/);
});

test('the usage limit stops a video', async () => {
  const j = await run(studio(async ({ who }) => ({ data: who === 'reviewer' ? review(50) : work[who], cost: 2 })));
  assert.equal(j.status, 'failed'); assert.match(j.error, /limit/);
});

test('stop works, a busy team refuses, and an interrupted video is marked after a restart', async () => {
  let free; const gate = new Promise(r => { free = r; });
  const s = studio(async ({ who }) => { await gate; return { data: work[who], cost: 0 }; });
  const j = s.start({ channel: 'pezzo', idea: 'a', seconds: 20 });
  assert.throws(() => s.start({ channel: 'pezzo', idea: 'b', seconds: 20 }), /already/);
  assert.equal(new Studio(config(), { dir: s.dir }).jobs[0].status, 'stopped');
  s.stop(j.id); free(); await j.done; assert.equal(j.status, 'stopped');
});

test('notes reach the right agent', async () => {
  const seen = {}; const s = studio(async ({ who, prompt }) => { seen[who] = prompt; return { data: who === 'reviewer' ? review(99) : work[who], cost: 0 }; });
  s.addNote('pezzo', 'writer', 'More dragons'); s.addNote('pezzo', 'team', 'Be louder'); await run(noDrawing(s));
  assert.match(seen.writer, /More dragons/); assert.match(seen.editor, /Be louder/); assert.doesNotMatch(seen.editor, /More dragons/);
});

test('the server refuses other websites and private files', async t => {
  const s = studio(async () => { throw new Error('should not run'); }), port = 41873, server = createServer(s, port);
  await new Promise(r => server.listen(port, '127.0.0.1', r)); t.after(() => server.close());
  const ask = (p, { method = 'GET', headers = {}, body } = {}) => new Promise((ok, no) => { const r = http.request({ port, host: '127.0.0.1', path: p, method, headers: { host: `localhost:${port}`, ...headers } }, x => { x.resume(); x.on('end', () => ok(x.statusCode)); }); r.on('error', no); r.end(body); });
  const start = headers => ask('/api/start', { method: 'POST', headers, body: '{"channel":"pezzo","idea":"x"}' }), type = { 'content-type': 'application/json' };
  assert.equal(await start({ ...type, origin: 'http://evil.example' }), 403); assert.equal(await start({ 'content-type': 'text/plain' }), 403); assert.equal(await ask('/', { headers: { host: 'evil.example' } }), 403);
  assert.equal(await ask('/%2e%2e%2fchannels.json'), 404); assert.equal(await ask('/jobs/1/job.json'), 404); assert.equal(await ask('/'), 200);
  assert.equal(await ask('/api/start', { method: 'POST', headers: type, body: '{"channel":"pezzo","idea":" "}' }), 400); assert.equal(s.jobs.length, 0);
});

test('every option an agent can pick can be drawn', () => {
  const py = readFileSync(new URL('../render/render.py', import.meta.url), 'utf8'), p = schemas.editor.properties.shots.items.properties, c = p.cast.items.properties;
  const has = (name, js) => { const list = new RegExp(`^${name} = \\[(.*)\\]`, 'm').exec(py)[1]; for (const v of js) assert.ok(list.includes(`"${v}"`), `${name}: ${v}`); };
  has('SETTINGS', p.setting.enum); has('MOODS', p.mood.enum); has('PROPS', p.prop.enum); has('EFFECTS', p.effect.enum); has('KINDS', c.kind.enum); has('ACTIONS', c.action.enum); has('EMOTIONS', c.emotion.enum);
  assert.equal(ruleCheck('editor', { shots: [] }, { work: { writer: { lines } } }).length, 1);
  assert.equal(findClaude({}, 'linux'), 'claude'); assert.equal(findClaude({ CLAUDE_PATH: 'x' }, 'win32'), 'x');
});
