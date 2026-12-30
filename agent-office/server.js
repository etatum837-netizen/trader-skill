import http from 'node:http';
import { createReadStream, readFileSync, statSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { Studio, PICTURE } from './lib/pipeline.js';

const ROOT = path.dirname(fileURLToPath(import.meta.url));
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.mp4': 'video/mp4', '.png': 'image/png', '.jpg': 'image/jpeg', '.txt': 'text/plain', '.woff2': 'font/woff2' };
const isPublic = f => PICTURE.test(f) || ['video.mp4', 'cover.png', 'post.txt'].includes(f);

export function createServer(studio, port) {
  const hosts = new Set([`localhost:${port}`, `127.0.0.1:${port}`]);
  const json = (res, code, body) => { res.writeHead(code, { 'content-type': 'application/json', 'cache-control': 'no-store' }); res.end(JSON.stringify(body)); };

  function file(req, res, full) {
    let size;
    try { const s = statSync(full); if (!s.isFile()) throw 0; size = s.size; } catch { res.writeHead(404); return res.end('Not found'); }
    const head = { 'content-type': TYPES[path.extname(full)] || 'application/octet-stream', 'accept-ranges': 'bytes', 'cache-control': 'no-cache' };
    const m = /^bytes=(\d+)-(\d*)$/.exec(req.headers.range || '');
    if (m && Number(m[1]) < size) {
      const from = Number(m[1]), to = Math.min(m[2] ? Number(m[2]) : size - 1, size - 1);
      if (to >= from) {
        res.writeHead(206, { ...head, 'content-range': `bytes ${from}-${to}/${size}`, 'content-length': to - from + 1 });
        return createReadStream(full, { start: from, end: to }).pipe(res);
      }
    }
    res.writeHead(200, { ...head, 'content-length': size });
    createReadStream(full).pipe(res);
  }

  async function body(req) {
    let s = '';
    for await (const c of req) { s += c; if (s.length > 20_000) throw new Error('That is too long.'); }
    return JSON.parse(s || '{}');
  }

  async function post(url, b) {
    const text = (v, max, what) => { v = String(v || '').trim(); if (!v) throw new Error(`Please write ${what}.`); return v.slice(0, max); };
    if (url === '/api/start') {
      const seconds = [60, 75, 100].includes(b.seconds) ? b.seconds : 75;
      return { id: studio.start({ channel: b.channel, idea: text(b.idea, 4000, 'what the video is about'), seconds }).id };
    }
    if (url === '/api/decide') { studio.decide(b.id, { ok: b.ok === true, voice: b.voice === true, text: String(b.text || '').trim().slice(0, 4000) }); return {}; }
    if (url === '/api/resume') { studio.resume(b.id); return {}; }
    if (url === '/api/stop') { studio.stop(b.id); return {}; }
    if (url === '/api/note' || url === '/api/unnote') {
      const ch = studio.channel(b.channel);
      if (!ch || !(b.who === 'team' || Object.hasOwn(ch.team, b.who))) throw new Error('That person does not work here.');
      if (url === '/api/note') studio.addNote(ch.id, b.who, text(b.text, 500, 'a note')); else studio.removeNote(ch.id, b.who, Number(b.index));
      return {};
    }
    throw new Error('Unknown request.');
  }

  return http.createServer(async (req, res) => {
    // Only this computer's own page may talk to the office. This blocks other websites from starting paid work.
    if (!hosts.has(req.headers.host)) { res.writeHead(403); return res.end('Forbidden'); }
    try {
      const url = decodeURIComponent(new URL(req.url, 'http://x').pathname);
      if (req.method === 'POST') {
        const origin = req.headers.origin;
        if ((origin && !hosts.has(origin.replace(/^http:\/\//, ''))) || !/^application\/json/.test(req.headers['content-type'] || '')) return json(res, 403, { error: 'Forbidden' });
        return json(res, 200, await post(url, await body(req)));
      }
      if (url === '/api/state') return json(res, 200, studio.view());
      const job = /^\/jobs\/(\d+)\/([\w.]+)$/.exec(url);
      if (job) return isPublic(job[2]) ? file(req, res, path.join(studio.dir, job[1], job[2])) : json(res, 404, {});
      const [base, rel] = url.startsWith('/three/') ? [path.join(ROOT, 'node_modules/three/build'), url.slice(7)]
        : url.startsWith('/fonts/') ? [path.join(ROOT, 'node_modules/@fontsource/fredoka/files'), url.slice(7)]
          : [path.join(ROOT, 'public'), url === '/' ? 'index.html' : url.slice(1)];
      const full = path.resolve(base, rel);
      if (!full.startsWith(base + path.sep)) { res.writeHead(404); return res.end(); }
      file(req, res, full);
    } catch (e) { json(res, 400, { error: e.message }); }
  });
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const port = Number(process.env.PORT) || 4173;
  const config = JSON.parse(readFileSync(path.join(ROOT, 'channels.json'), 'utf8'));
  const studio = new Studio(config);
  const server = createServer(studio, port);
  server.on('error', e => { console.error(e.code === 'EADDRINUSE' ? `Port ${port} is busy. The office may already be open at http://localhost:${port}` : e.message); process.exit(1); });
  server.listen(port, '127.0.0.1', () => console.log(`\n  Your office is open: http://localhost:${port}\n  Press Ctrl+C here to close it.\n`));
  for (const s of ['SIGINT', 'SIGTERM']) process.on(s, () => { for (const j of studio.jobs) studio.kill(j); process.exit(0); });
}
