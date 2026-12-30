import * as THREE from 'three';
import { build, pose, box, mat, fit, wrap, F, EYE } from './world.js';
import { openPanel, closePanel, panelOpen, newVideo, showPerson, showVideo, showVideos, refreshPanel, latest, STAGES } from './ui.js';

const $ = id => document.getElementById(id);
const post = async (url, body) => {
  const r = await fetch(url, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }), j = await r.json();
  if (!r.ok) throw new Error(j.error); return j;
};
await Promise.all([document.fonts.load('600 20px Fredoka')]).catch(() => {});
let state = await (await fetch('/api/state')).json();

const renderer = new THREE.WebGLRenderer({ canvas: $('view'), antialias: true });
renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap; renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
const scene = new THREE.Scene(); scene.background = new THREE.Color('#cfe2ee');
const cam = new THREE.PerspectiveCamera(72, 1, .05, 90); cam.rotation.order = 'YXZ'; scene.add(cam);
scene.add(new THREE.HemisphereLight('#ffffff', '#cbb8a4', 2.1));
const sun = new THREE.DirectionalLight('#fff0d8', 1.5); sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048); sun.shadow.bias = -.0006; sun.shadow.normalBias = .03;
Object.assign(sun.shadow.camera, { left: -17, right: 17, top: 17, bottom: -17, near: 1, far: 50 }); scene.add(sun, sun.target);
const world = build(scene, state.channels);
scene.traverse(o => { if (o.isMesh && o.position.y > 3.2) o.castShadow = false; });

// ---------- screens ----------
const pics = new Map();
function pic(url, done) {
  if (!pics.has(url)) { const i = new Image(); pics.set(url, i); i.onload = done; i.src = url; }
  const i = pics.get(url); return i.complete && i.naturalWidth ? i : null;
}
const DOT = { working: '#ffb020', waiting: '#6fa8ff', done: '#3ecf7a', flagged: '#ff7a5c' };
const jobOf = room => latest(state, room.c.id);
const job2text = j => !j ? 'Ready for an idea' : j.status === 'working' ? STAGES[j.stage] : j.status === 'finished' ? (j.needsYou.length ? 'Finished, needs your eye' : 'Finished, every piece passed') : j.error;

function paintRoom(room) {
  const j = jobOf(room), again = () => paintRoom(room);
  room.screen.repaint((g, W, h) => {
    g.fillStyle = '#10182f'; g.fillRect(0, 0, W, h); g.textBaseline = 'alphabetic'; g.fillStyle = '#fff'; g.font = F(52);
    const x = 410; wrap(g, j ? j.work.packager?.title || j.idea : room.c.name, x, 80, W - x - 50, 56, 2);
    g.fillStyle = j?.status === 'finished' ? '#58dd92' : j?.error ? '#ff9a80' : '#ffce6a'; fit(g, job2text(j), x, 200, W - x - 40, 32);
    if (j?.status === 'working' && j.stage === 'render') { g.fillStyle = '#2a355c'; g.fillRect(x, 220, W - x - 50, 14); g.fillStyle = '#ffce6a'; g.fillRect(x, 220, (W - x - 50) * (j.progress || 0), 14); }
    Object.keys(room.people).forEach((who, i) => {
      const a = j?.agents[who], y = 300 + i * 80; g.fillStyle = DOT[a?.status] || '#8b95b5'; g.beginPath(); g.arc(x + 12, y - 11, 10, 0, 7); g.fill();
      g.fillStyle = '#fff'; fit(g, room.c.team[who].name, x + 40, y, 200, 38); g.fillStyle = '#b9c3df'; fit(g, a?.doing || 'Available', x + 200, y, W - x - 340, 28);
      if (a?.score != null) { g.fillStyle = a.status === 'done' ? '#58dd92' : '#ff9a80'; g.font = F(48); g.textAlign = 'right'; g.fillText(a.score, W - 50, y + 3); g.textAlign = 'left'; }
    });
  });
  room.video.visible = j?.status !== 'working';
  if (!room.video.visible && j.work.packager) {
    const i = pic(`/jobs/${j.id}/cover.png?final`, again);
    if (i) room.screen.repaint((g, W, h) => g.drawImage(i, 40, 30, (h - 60) * i.width / i.height, h - 60));
  }
  const show = j?.status === 'finished' ? j : [...state.jobs].reverse().find(q => q.channel === room.c.id && q.status === 'finished');
  if (show && room.playing !== show.id) {
    room.playing = show.id; const v = document.createElement('video'); v.src = `/jobs/${show.id}/video.mp4`; v.muted = v.loop = v.playsInline = true; room.el?.pause(); room.el = v;
    const t = new THREE.VideoTexture(v); t.colorSpace = THREE.SRGBColorSpace; room.video.material = new THREE.MeshBasicMaterial({ map: t, toneMapped: false });
  }
  room.white.repaint((g, W, h) => {
    g.fillStyle = '#fbfbf8'; g.fillRect(0, 0, W, h); g.textBaseline = 'alphabetic';
    const cols = { 'To do': [], Doing: [], Done: [] }, tasks = [['writer', 'Script'], ['editor', 'Pictures'], ['packager', 'Title and cover']];
    if (j) {
      for (const [who, name] of tasks) { const s = j.agents[who]?.status; cols[s === 'done' || s === 'flagged' ? 'Done' : s ? 'Doing' : 'To do'].push([room.c.team[who].name, name]); }
      cols[j.status === 'finished' ? 'Done' : j.stage === 'render' && j.status === 'working' ? 'Doing' : 'To do'].push(['Team', 'Final video']);
    }
    Object.entries(cols).forEach(([name, list], i) => {
      const x = 30 + i * W / 3; g.fillStyle = '#17203a'; g.font = F(42); g.fillText(name, x, 56);
      list.forEach(([who, what], k) => { const cx = x + (k % 2) * 165, cy = 80 + Math.floor(k / 2) * 140; g.fillStyle = ['#ffe08a', '#ffc9b0', '#b7e6c4'][i]; g.fillRect(cx, cy, 150, 126); g.fillStyle = '#17203a'; fit(g, who, cx + 12, cy + 38, 130, 28); g.font = F(23); wrap(g, what, cx + 12, cy + 72, 130, 27, 2); });
    });
  });
  for (const m of Object.values(room.people)) {
    const a = j?.agents[m.who], w = j?.work[m.who];
    m.mon.repaint((g, W, h) => {
      g.fillStyle = '#f7f8fb'; g.fillRect(0, 0, W, h); g.fillStyle = room.c.color; g.fillRect(0, 0, W, 46); g.fillStyle = '#fff'; g.textBaseline = 'middle'; fit(g, a?.doing || 'Nothing to do yet', 16, 25, W - 32, 26); g.textBaseline = 'alphabetic'; g.fillStyle = '#2b3350';
      const img = m.who === 'editor' && (w || a?.status === 'waiting') ? 'sheet.jpg' : m.who === 'packager' && (w || a?.status === 'waiting') ? 'cover.png' : null;
      const i = img && pic(`/jobs/${j.id}/${img}?${j.reviews[m.who]?.length || 0}`, again);
      if (i) { const s = Math.min(W / i.width, (h - 46) / i.height); g.drawImage(i, (W - i.width * s) / 2, 46, i.width * s, i.height * s); if (m.who === 'packager') { g.font = F(24); wrap(g, w?.title || '', 14, 90, W / 2 - 130, 28, 6); } }
      else if (m.who === 'writer' && w) { g.font = '21px system-ui'; w.lines.slice(0, 11).forEach((l, k) => fit(g, l, 18, 80 + k * 27, W - 36, 20)); }
      else if (m.who === 'reviewer' && j) Object.entries(j.reviews).flatMap(([who, r]) => r.map((q, n) => [`${room.c.team[who].name}, try ${n + 1}`, q.rule ? 'rule' : q.score, q.passed])).slice(-9).forEach(([n, s, ok], k) => { g.fillStyle = '#2b3350'; fit(g, n, 18, 84 + k * 33, 360, 25); g.fillStyle = ok ? '#1c7a44' : '#b3441e'; fit(g, s, W - 100, 84 + k * 33, 90, 27); });
    });
    const g = m.tc.getContext('2d'); g.clearRect(0, 0, 512, 176); g.fillStyle = '#17203a'; g.beginPath(); g.roundRect(4, 4, 504, 168, 26); g.fill();
    g.fillStyle = DOT[a?.status] || '#8b95b5'; g.beginPath(); g.arc(44, 58, 14, 0, 7); g.fill(); g.fillStyle = '#fff'; g.textBaseline = 'alphabetic'; fit(g, m.look.name, 76, 76, 290, 58);
    if (a?.score != null) { g.fillStyle = a.status === 'done' ? '#58dd92' : '#ff9a80'; g.font = F(62); g.fillText(a.score, 395, 80); }
    g.fillStyle = '#c3cbe2'; fit(g, a?.status === 'working' ? a.doing : m.look.role, 32, 138, 450, 38); m.tag.material.map.needsUpdate = true;
  }
}
function paintShared() {
  const list = [...state.jobs].reverse(), on = list.filter(j => j.status === 'working');
  world.meeting.screen.repaint((g, W, h) => {
    g.fillStyle = '#fbf8f0'; g.fillRect(0, 0, W, h); g.fillStyle = '#17203a'; g.font = F(60); g.fillText(on.length ? 'In production' : 'No meeting right now', 60, 110); g.font = F(38);
    if (on.length) on.slice(0, 3).forEach((j, i) => wrap(g, j.idea, 60, 190 + i * 110, W - 120, 46, 2)); else g.fillText('Walk to the table and press E', 60, 180);
  });
  const table = (g, W, h, bg, fg, rows) => {
    g.fillStyle = bg; g.fillRect(0, 0, W, h); g.fillStyle = fg; const k = W / 1500; g.font = F(60 * k); g.fillText('Videos', 50 * k, 90 * k);
    if (!list.length) { g.font = F(38 * k); g.fillText('None yet. Call a meeting to make the first one.', 50 * k, 170 * k); }
    list.slice(0, rows).forEach((j, i) => { const y = (175 + i * 70) * k; g.fillStyle = fg; fit(g, j.work.packager?.title || j.idea, 50 * k, y, W * .58, 38 * k); g.fillStyle = j.status === 'finished' ? '#4fcf88' : j.status === 'working' ? '#f0a52a' : '#ff8d74'; fit(g, j.status === 'working' ? STAGES[j.stage] : j.status === 'finished' ? 'Finished' : j.status === 'failed' ? 'Failed' : 'Stopped', W * .66, y, W * .32, 34 * k); });
  };
  world.bossBoard.repaint((g, W, h) => table(g, W, h, '#10182f', '#ffffff', 5));
  world.lobbyBoard.repaint((g, W, h) => table(g, W, h, '#fbf8f0', '#17203a', 7));
}

// ---------- people ----------
const clock = () => performance.now() / 1000;
const V = (...a) => new THREE.Vector3(...a);
const leave = m => [m.side.clone(), V(m.side.x, 0, m.room.aisle(0).z)];
function goMeet(m, i) { const s = world.meeting.seats[i]; m.path = [...leave(m), ...m.room.door, ...world.meeting.door, s.via, s.via2, s.pos].map(p => p.clone()); m.state = 'meet'; m.end = s.ry; m.until = 0; m.wait = clock() + i * .7; }
function goHome(m) {
  if (m.state === 'desk') return;
  const back = m.state === 'meet' ? (() => { const s = world.meeting.seats[Object.keys(m.room.people).indexOf(m.who)]; return [s.via2, s.via, ...[...world.meeting.door].reverse(), ...[...m.room.door].reverse()]; })() : [V(m.g.position.x, 0, m.room.aisle(0).z)];
  m.path = [...back, ...leave(m).reverse(), m.home].map(p => p.clone()); if (m.state === 'meet') m.wait = clock() + Object.keys(m.room.people).indexOf(m.who) * .7; m.state = 'desk'; m.end = m.ry;
}
function goCheck(m, other) { if (m.state === 'check' && m.target === other) return; m.path = [...(m.state === 'desk' ? leave(m) : [V(m.g.position.x, 0, m.room.aisle(0).z)]), ...leave(other).reverse()].map(p => p.clone()); m.state = 'check'; m.target = other; m.end = m.ry; }
function movePerson(m, t, dt) {
  const g = m.g; let kind;
  if (m.path.length && t > (m.wait || 0)) {          // people set off one after another, so they never walk inside each other
    const to = m.path[0], dx = to.x - g.position.x, dz = to.z - g.position.z, d = Math.hypot(dx, dz), step = 2.7 * dt;
    if (d <= step) { g.position.copy(to); m.path.shift(); } else { g.position.x += dx / d * step; g.position.z += dz / d * step; turn(g, Math.atan2(-dx, -dz), dt); }
    kind = 'walk';
  } else {
    turn(g, m.end ?? m.ry, dt); const a = jobOf(m.room)?.agents[m.who];
    kind = m.path.length && m.state === 'desk' ? 'sit' : m.state === 'check' ? 'stand' : m.state === 'desk' && a?.status === 'working' ? 'type' : 'sit';
    if (m.state === 'meet' && !m.path.length) { m.until ||= t + 6; if (t > m.until) goHome(m); }
  }
  if (m.jump > t) kind = 'jump';
  pose(g, kind, t, m.seed); m.tag.position.y = (kind === 'sit' || kind === 'type' ? 1.98 : 2.15);
}
function turn(g, to, dt) { let d = (to - g.rotation.y) % (Math.PI * 2); if (d > Math.PI) d -= Math.PI * 2; if (d < -Math.PI) d += Math.PI * 2; g.rotation.y += d * Math.min(1, dt * 9); }

const met = new Set(state.jobs.filter(j => Date.now() - j.created > 15000 || j.status !== 'working').map(j => j.id));
function direct() {
  for (const room of world.rooms) {
    const j = jobOf(room), men = Object.values(room.people);
    if (j?.status === 'working' && !met.has(j.id)) { met.add(j.id); men.forEach(goMeet); continue; }
    const boss = room.people.reviewer, doing = j?.status === 'working' ? j.agents.reviewer?.doing || '' : '';
    if (boss.state === 'meet') continue;
    const who = doing.startsWith('Checking') && men.find(m => m !== boss && doing.includes(m.look.name));
    if (who) goCheck(boss, who); else if (boss.state === 'check') goHome(boss);
  }
}

// ---------- player ----------
const me = { pos: V(0, EYE, 6.6), yaw: 0, pitch: -.03 }, keys = new Set(); let tool = 0, aim = null, zone = '';
const hands = new THREE.Group(); cam.add(hands);
const kits = [new THREE.Group(), new THREE.Group(), new THREE.Group()]; kits.forEach(k => hands.add(k));
{
  const skin = '#b9794f', arm = (g, x) => { const a = new THREE.Mesh(new THREE.CapsuleGeometry(.045, .3, 4, 10), mat('#28365f')); a.position.set(x, -.34, -.42); a.rotation.set(-1.1, 0, x * .6); const h = new THREE.Mesh(new THREE.SphereGeometry(.055, 14, 12), mat(skin)); h.position.set(x * .86, -.235, -.6); g.add(a, h); };
  arm(kits[0], .3); arm(kits[1], .3); arm(kits[1], -.12); arm(kits[2], .3);
  const c = box(kits[1], .1, -.16, -.58, .25, .33, .012, '#c98a4b'); const p = box(kits[1], .1, -.17, -.57, .22, .28, .012, '#fffdf5'); c.rotation.x = p.rotation.x = -.35; box(kits[1], .1, -.02, -.63, .08, .03, .02, '#9aa3b5');
  const horn = new THREE.Mesh(new THREE.CylinderGeometry(.1, .03, .24, 24, 1, true), new THREE.MeshStandardMaterial({ color: '#e8503a', side: THREE.DoubleSide })); horn.rotation.x = -Math.PI / 2 - .1; horn.position.set(.24, -.12, -.68); kits[2].add(horn); box(kits[2], .24, -.17, -.58, .03, .1, .04, '#fffdf5');
  hands.traverse(o => { o.castShadow = o.receiveShadow = false; });
}
function setTool(i) { tool = i; kits.forEach((k, n) => { k.visible = n === i; }); document.querySelectorAll('[data-tool]').forEach((b, n) => { b.classList.toggle('on', n === i); b.setAttribute('aria-pressed', n === i); }); }
setTool(0);
const blocked = (x, z) => world.walls.some(([a, b, c, d]) => x > a - .28 && x < b + .28 && z > c - .28 && z < d + .28);
function movePlayer(dt) {
  if (panelOpen()) keys.clear();
  const f = (keys.has('KeyW') || keys.has('ArrowUp')) - (keys.has('KeyS') || keys.has('ArrowDown')), s = keys.has('KeyD') - keys.has('KeyA'), r = keys.has('ArrowLeft') - keys.has('ArrowRight');
  me.yaw += r * dt * 2;
  if (f || s) {
    const v = (keys.has('ShiftLeft') || keys.has('ShiftRight') ? 6.4 : 3.8) * dt / Math.hypot(f, s), sin = Math.sin(me.yaw), cos = Math.cos(me.yaw), dx = (-sin * f + cos * s) * v, dz = (-cos * f - sin * s) * v;
    if (!blocked(me.pos.x + dx, me.pos.z)) me.pos.x += dx; if (!blocked(me.pos.x, me.pos.z + dz)) me.pos.z += dz;
    hands.position.y = Math.sin(performance.now() / 90) * .008;
  }
  cam.position.copy(me.pos); cam.rotation.set(me.pitch, me.yaw, 0);
  const look = cam.getWorldDirection(V()); aim = null; let best = .8;
  for (const u of world.uses) { const d = u.pos.clone().sub(me.pos), l = d.length(); if (l > u.reach) continue; const q = d.normalize().dot(look) - l * .02; if (q > best) { best = q; aim = u; } }
  $('prompt').hidden = !aim || panelOpen(); if (aim) { const s = aim.label; if ($('prompt').dataset.s !== s) { $('prompt').dataset.s = s; $('prompt').replaceChildren(Object.assign(document.createElement('kbd'), { textContent: 'E' }), s); } }
  const z = world.zones.find(q => me.pos.x > q.x0 && me.pos.x < q.x1 && me.pos.z > q.z0 && me.pos.z < q.z1)?.name; if (z && z !== zone) $('where').textContent = zone = z;
}
const ctx = { post, get state() { return state; }, reload: pull, toast };
const show = fn => { document.exitPointerLock?.(); openPanel(fn, ctx); };
function use() {
  if (!aim) return;
  if (aim.kind === 'person') show(c => showPerson(c, aim0.room.c.id, aim0.who)); else if (aim.kind === 'screen') show(c => showVideo(c, room0.playing && jobOf(room0)?.status !== 'working' ? jobOf(room0)?.id : room0.playing || jobOf(room0)?.id));
  else if (aim.kind === 'meeting') show(c => newVideo(c)); else show(c => showVideos(c));
}
let aim0, room0;
const act = () => { aim0 = aim?.man; room0 = aim?.room; use(); };
function useTool() {
  if (tool === 1 && aim?.man) act();
  if (tool === 2) { let n = 0; for (const r of world.rooms) for (const m of Object.values(r.people)) if (m.g.position.distanceTo(V(me.pos.x, 0, me.pos.z)) < 8) { m.jump = performance.now() / 1000 + 1.2; n++; } toast(n ? 'Let\'s go, team!' : 'Nobody is close enough to hear you.'); }
}
let toastT; function toast(s) { $('toast').textContent = s; $('toast').classList.add('on'); clearTimeout(toastT); toastT = setTimeout(() => $('toast').classList.remove('on'), 4200); }

const typing = e => /INPUT|TEXTAREA|SELECT/.test(e.target.tagName);
addEventListener('keydown', e => {
  if (e.code === 'Escape' && panelOpen()) return closePanel();
  if (typing(e) || panelOpen() || !$('welcome').hidden || e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.code === 'KeyE') { act(); e.preventDefault(); } else if (e.code === 'KeyF') useTool(); else if (/^Digit[123]$/.test(e.code)) setTool(e.code[5] - 1);
  else if (e.code === 'KeyN') { show(c => newVideo(c)); e.preventDefault(); } else if (e.code === 'KeyV') show(c => showVideos(c)); else keys.add(e.code);
});
addEventListener('keyup', e => keys.delete(e.code)); addEventListener('blur', () => keys.clear());
const lock = () => { try { $('view').requestPointerLock()?.catch?.(() => {}); } catch { /* dragging still works */ } };
let drag = false;
$('view').addEventListener('pointerdown', () => { if (document.pointerLockElement) return useTool(); drag = true; lock(); }); addEventListener('pointerup', () => { drag = false; });
addEventListener('pointermove', e => { if (panelOpen() || !(document.pointerLockElement || drag)) return; me.yaw -= e.movementX * .0023; me.pitch = Math.max(-1.3, Math.min(1.3, me.pitch - e.movementY * .0023)); });
$('enter').onclick = () => { $('welcome').hidden = true; lock(); };
document.querySelectorAll('[data-tool]').forEach((b, i) => { b.onclick = () => { setTool(i); b.blur(); }; });
$('b-new').onclick = () => { $('welcome').hidden = true; show(c => newVideo(c)); }; $('b-videos').onclick = () => { $('welcome').hidden = true; show(c => showVideos(c)); };

// ---------- keep in step with the server ----------
let last = '';
async function pull() {
  try {
    const text = await (await fetch('/api/state')).text(); if (text === last) return;
    const old = state; state = JSON.parse(text); last = text;
    for (const j of state.jobs) { const was = old.jobs.find(q => q.id === j.id)?.status; if (was === 'working' && j.status !== 'working') toast(j.status === 'finished' ? 'Your video is finished. Press V to watch it.' : j.error); }
    world.rooms.forEach(paintRoom); paintShared(); direct(); refreshPanel();
  } catch { last = ''; toast('The office lost its connection. Is the server still running?'); }
}
await pull(); setInterval(pull, 1200);
const size = () => { renderer.setSize(innerWidth, innerHeight, false); cam.aspect = innerWidth / innerHeight; cam.updateProjectionMatrix(); }; addEventListener('resize', size); size();
let before = performance.now();
renderer.setAnimationLoop(now => {
  const dt = Math.min(.05, (now - before) / 1000), t = now / 1000; before = now; movePlayer(dt);
  for (const r of world.rooms) {
    for (const m of Object.values(r.people)) movePerson(m, t, dt);
    if (r.el) { const near = Math.abs(me.pos.z - r.aisle(0).z) < 9 && !panelOpen(); if (near && r.video.visible && r.el.paused) r.el.play().catch(() => {}); if (!near && !r.el.paused) r.el.pause(); }
  }
  sun.position.set(me.pos.x + 5, 16, me.pos.z + 7); sun.target.position.set(me.pos.x, 0, me.pos.z); renderer.render(scene, cam);
});
window.office = { me, world, setTool, act, get state() { return state; } };
