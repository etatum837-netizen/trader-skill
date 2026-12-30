// Builds the office: rooms, furniture and people.
import * as THREE from 'three';

export const EYE = 1.6;
const H = 3.3, HALF = 2, RD = 12, RW = 13;
const mats = new Map();
export const mat = (color, o = {}) => {
  const k = color + JSON.stringify(o);
  if (!mats.has(k)) mats.set(k, new THREE.MeshStandardMaterial({ color, roughness: .85, ...o }));
  return mats.get(k);
};
const boxG = new THREE.BoxGeometry(1, 1, 1);
export function box(parent, x, y, z, w, h, d, m, shadow = true) {
  const b = new THREE.Mesh(boxG, typeof m === 'object' ? m : mat(m));
  b.position.set(x, y, z); b.scale.set(w, h, d); b.castShadow = shadow; b.receiveShadow = true;
  parent.add(b); return b;
}
const shape = (parent, geo, color, x, y, z) => {
  const m = new THREE.Mesh(geo, mat(color)); m.position.set(x, y, z); m.castShadow = m.receiveShadow = true; parent.add(m); return m;
};

// A drawing surface that can be repainted when something changes.
export function board(w, h, px, paint, glow = true) {
  const c = document.createElement('canvas'); c.width = px; c.height = Math.round(px * h / w);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
  const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), glow ? new THREE.MeshBasicMaterial({ map: t, toneMapped: false }) : new THREE.MeshStandardMaterial({ map: t, roughness: .9 }));
  m.repaint = fn => { fn(c.getContext('2d'), c.width, c.height); t.needsUpdate = true; };
  if (paint) m.repaint(paint);
  return m;
}
export const F = (px, w = 600) => `${w} ${px}px Fredoka, sans-serif`;
export function fit(g, text, x, y, max, px, w) {
  let s = String(text ?? ''); g.font = F(px, w);
  if (g.measureText(s).width > max) { while (s && g.measureText(s + '…').width > max) s = s.slice(0, -1); s += '…'; }
  g.fillText(s, x, y);
}
export function wrap(g, text, x, y, max, line, rows) {
  const words = String(text ?? '').split(/\s+/); let cur = '', n = 0;
  for (let i = 0; i < words.length; i++) {
    const next = cur ? cur + ' ' + words[i] : words[i];
    if (g.measureText(next).width > max && cur) {
      if (++n === rows) { g.fillText(cur + '…', x, y); return y + line; }
      g.fillText(cur, x, y); y += line; cur = words[i];
    } else cur = next;
  }
  if (cur) g.fillText(cur, x, y);
  return y + line;
}

const skyline = (g, w, h) => {
  const s = g.createLinearGradient(0, 0, 0, h); s.addColorStop(0, '#a9d3ee'); s.addColorStop(1, '#ffe2c4'); g.fillStyle = s; g.fillRect(0, 0, w, h);
  let seed = 5; const r = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  for (const [c, low, tall] of [['#d9a493', .35, .3], ['#b87868', .15, .32]]) for (let x = -10; x < w;) {
    const bw = 30 + r() * 46, bh = h * (low + r() * tall); g.fillStyle = c; g.fillRect(x, h - bh, bw, bh);
    g.fillStyle = '#ffe9b8'; for (let y = h - bh + 8; y < h; y += 14) for (let q = x + 6; q < x + bw - 6; q += 11) if (r() > .55) g.fillRect(q, y, 5, 7);
    x += bw + 3;
  }
};

export function person(look) {
  const g = new THREE.Group(), body = new THREE.Group(); g.add(body);
  const cap = (p, r, l, c, x, y, z) => shape(p, new THREE.CapsuleGeometry(r, l, 5, 12), c, x, y, z);
  const torso = cap(body, .19, .3, look.shirt, 0, .3, 0); torso.scale.z = .8;
  const head = new THREE.Group(); head.position.y = .82; body.add(head);
  shape(head, new THREE.SphereGeometry(.19, 24, 18), look.skin, 0, 0, 0);
  const hair = shape(head, new THREE.SphereGeometry(.205, 24, 14, 0, Math.PI * 2, 0, Math.PI * .52), look.hair, 0, .02, .02); hair.rotation.x = .3;
  for (const s of [-1, 1]) shape(head, new THREE.SphereGeometry(.024, 10, 8), '#1b1b22', s * .07, .01, -.178);
  const smile = shape(head, new THREE.TorusGeometry(.045, .009, 6, 12, Math.PI), '#1b1b22', 0, -.06, -.178); smile.rotation.z = Math.PI;
  const limb = (x, y, r, l, upper, lower, tip) => {
    const a = new THREE.Group(); a.position.set(x, y, 0); body.add(a); cap(a, r, l, upper, 0, -l / 2 - r * .4, 0);
    const b = new THREE.Group(); b.position.y = -l - r; a.add(b); cap(b, r * .92, l, lower, 0, -l / 2, 0);
    tip(b, -l - r * .6); return { a, b };
  };
  const hand = (b, y) => shape(b, new THREE.SphereGeometry(.062, 12, 10), look.skin, 0, y, 0);
  const shoe = (b, y) => { const s = shape(b, new THREE.SphereGeometry(.085, 14, 10), '#f6f3ec', 0, y + .01, -.04); s.scale.set(.9, .65, 1.5); };
  const arms = [-1, 1].map(s => limb(s * .24, .5, .055, .19, look.shirt, look.skin, hand));
  const legs = [-1, 1].map(s => limb(s * .1, .06, .08, .24, '#2c3654', '#2c3654', shoe));
  g.userData = { body, head, arms, legs };
  return g;
}

// pose: sit | type | stand | walk | jump
export function pose(g, kind, t, seed = 0) {
  const { body, head, arms, legs } = g.userData, sit = kind === 'sit' || kind === 'type';
  body.position.y = sit ? .56 : .72; let hop = 0;
  head.rotation.set(Math.sin(t * .9 + seed) * .05, Math.sin(t * .5 + seed * 2) * .25, 0);
  legs.forEach((l, i) => {
    const s = Math.sin(t * 9) * (i ? 1 : -1);
    l.a.rotation.x = sit ? 1.45 : kind === 'walk' ? s * .6 : 0; l.b.rotation.x = sit ? -1.4 : kind === 'walk' ? Math.min(0, -s * .5 - .2) : 0;
  });
  arms.forEach((a, i) => {
    const s = i ? 1 : -1;
    if (kind === 'type') { a.a.rotation.set(.75, 0, 0); a.b.rotation.x = .75 + Math.sin(t * 13 + i * 2 + seed) * .12; head.rotation.y *= .3; }
    else if (kind === 'walk') { a.a.rotation.set(-Math.sin(t * 9) * s * .55, 0, s * .1); a.b.rotation.x = .35; }
    else if (kind === 'jump') { a.a.rotation.set(0, 0, s * 2.6); a.b.rotation.x = 0; hop = Math.abs(Math.sin(t * 9)) * .22; }
    else { a.a.rotation.set(sit ? .5 : .05, 0, s * .12); a.b.rotation.x = sit ? .9 : .15; }
  });
  body.position.y += hop + Math.sin(t * 2 + seed) * .006;
}

export function build(scene, channels, bossName = 'Your office') {
  const walls = [], uses = [], rooms = [], zones = [];
  const solid = (x0, x1, z0, z1) => walls.push([Math.min(x0, x1), Math.max(x0, x1), Math.min(z0, z1), Math.max(z0, z1)]);
  const cream = '#e9e4d8', navy = '#17203a', wood = '#d8ab78';
  const wallX = (x0, x1, z, c = cream, h = H) => { box(scene, (x0 + x1) / 2, h / 2, z, Math.abs(x1 - x0), h, .16, c); solid(x0, x1, z - .08, z + .08); };
  const wallZ = (x, z0, z1, c = cream, h = H) => { box(scene, x, h / 2, (z0 + z1) / 2, .16, h, Math.abs(z1 - z0), c); solid(x - .08, x + .08, z0, z1); };
  const floor = (x0, x1, z0, z1, c) => { box(scene, (x0 + x1) / 2, -.05, (z0 + z1) / 2, Math.abs(x1 - x0), .1, Math.abs(z1 - z0), c, false); };
  const ceiling = (x0, x1, z0, z1) => {
    box(scene, (x0 + x1) / 2, H + .05, (z0 + z1) / 2, Math.abs(x1 - x0), .1, Math.abs(z1 - z0), mat('#f7f4ec', { emissive: '#f3ecdf', emissiveIntensity: .38 }), false);
    const nx = Math.max(1, Math.round(Math.abs(x1 - x0) / 4.5)), nz = Math.max(1, Math.round(Math.abs(z1 - z0) / 4));
    for (let i = 0; i < nx; i++) for (let j = 0; j < nz; j++) box(scene, x0 + (x1 - x0) * (i + .5) / nx, H - .02, z0 + (z1 - z0) * (j + .5) / nz, 1.9, .05, .35, mat('#ffffff', { emissive: '#fff6e0', emissiveIntensity: .9 }), false);
  };
  const place = (m, x, y, z, ry) => { m.position.set(x, y, z); m.rotation.y = ry; scene.add(m); return m; };
  const title = (text, sub, color, w, px = 1024) => board(w, .52, px, (g, W, h) => {
    g.fillStyle = navy; g.fillRect(0, 0, W, h); g.textBaseline = 'middle'; g.fillStyle = color; g.beginPath(); g.roundRect(h * .25, h * .22, h * .56, h * .56, h * .12); g.fill();
    g.fillStyle = '#fff'; fit(g, text, h * 1.05, h * .53, W * .6, h * .56); const x = h * 1.3 + Math.min(g.measureText(text).width, W * .6);
    g.fillStyle = '#c9d0e4'; fit(g, sub, x, h * .56, W - x - 20, h * .3);
  });
  const plant = (x, z) => {
    shape(scene, new THREE.CylinderGeometry(.24, .18, .42, 16), '#f3efe6', x, .21, z);
    for (let i = 0; i < 9; i++) { const l = shape(scene, new THREE.ConeGeometry(.07, .85, 5), i % 2 ? '#3f8f58' : '#2f7a4a', x + Math.sin(i * 2.4) * .14, .78, z + Math.cos(i * 2.4) * .14); l.rotation.set(Math.cos(i * 2.4) * .4, 0, -Math.sin(i * 2.4) * .4); }
    solid(x - .2, x + .2, z - .2, z + .2);
  };
  const windowWall = (x, y, z, ry, w, h = 1.9) => {
    place(board(w, h, 1024, skyline), x, y, z, ry);
    const f = new THREE.Group(); f.position.set(x, y, z); f.rotation.y = ry; scene.add(f);
    for (let i = 0; i <= 4; i++) box(f, -w / 2 + w * i / 4, 0, .03, .07, h, .06, navy, false);
    for (const s of [-1, 1]) box(f, 0, s * h / 2, .03, w, .08, .08, navy, false);
  };
  const chair = (x, z, ry, c = '#2a3350') => {
    const g = new THREE.Group(); g.position.set(x, 0, z); g.rotation.y = ry; scene.add(g);
    box(g, 0, .46, 0, .5, .09, .5, c); box(g, 0, .85, .25, .46, .6, .08, c); shape(g, new THREE.CylinderGeometry(.04, .04, .36, 8), '#555c70', 0, .24, 0);
    for (let i = 0; i < 2; i++) { const b = box(g, 0, .05, 0, .55, .05, .07, '#555c70'); b.rotation.y = i * Math.PI / 2; }
  };

  // rooms: the first right-hand slot is the meeting room
  const slots = channels.map((c, i) => ({ c, slot: i === 0 ? 0 : i + 1 }));
  const rows = Math.ceil((channels.length + 1) / 2), end = -rows * RD;
  const at = slot => { const side = slot % 2 ? 1 : -1, z0 = -Math.floor(slot / 2) * RD; return { side, z0, x: u => side * (HALF + u), z: v => z0 - v }; };

  function shell(p, name, sub, color, floorColor, accent) {
    const { side, x, z } = p, face = side > 0 ? -Math.PI / 2 : Math.PI / 2;
    floor(x(0), x(RW), z(0), z(RD), floorColor); ceiling(Math.min(x(0), x(RW)), Math.max(x(0), x(RW)), z(RD), z(0));
    wallZ(x(RW), z(0), z(RD), accent); wallX(x(0), x(RW), z(.04)); wallX(x(0), x(RW), z(RD - .04));
    for (const [a, b] of [[0, 4.9], [7.1, RD]]) {               // glass front with a door gap
      box(scene, x(0), .45, z((a + b) / 2), .14, .9, b - a, cream); box(scene, x(0), .93, z((a + b) / 2), .2, .07, b - a, color);
      const gl = box(scene, x(0), 1.8, z((a + b) / 2), .03, 1.7, b - a, mat('#cfe6f2', { transparent: true, opacity: .16, roughness: .1 }), false); gl.receiveShadow = false;
      for (let i = 0; i <= 2; i++) box(scene, x(0), 1.8, z(a + (b - a) * i / 2), .12, 1.75, .1, navy);
      solid(x(0) - .1, x(0) + .1, z(a), z(b));
    }
    box(scene, x(0), 2.97, z(RD / 2), .16, .66, RD, navy);
    place(title(name, sub, color, 6), x(0) - side * .1, 2.97, z(RD / 2), face);
    windowWall(x(RW / 2), 1.85, z(RD - .15), 0, 9);
    zones.push({ name, x0: Math.min(x(0), x(RW)), x1: Math.max(x(0), x(RW)), z0: z(RD), z1: z(0) });
    plant(x(RW - .7), z(.8)); plant(x(RW - .7), z(RD - .8));
    return face;
  }

  for (const { c, slot } of slots) {
    const p = at(slot), { side, x, z } = p, face = shell(p, c.name, c.tagline, c.color, '#54465a', c.color);
    const ring = shape(scene, new THREE.CylinderGeometry(1.35, 1.35, .02, 48), c.color, x(6.5), .01, z(6)); ring.castShadow = false;
    const mid = shape(scene, new THREE.CylinderGeometry(1.15, 1.15, .03, 48), '#f5ead6', x(6.5), .01, z(6)); mid.castShadow = false;
    const room = { c, p, people: {}, inside: z0 => z0 };
    room.screen = place(board(5.4, 2.4, 1400), x(RW - .14), 1.75, z(6), face); box(scene, x(RW - .1), 1.75, z(6), .05, 2.55, 5.55, navy);
    room.video = place(new THREE.Mesh(new THREE.PlaneGeometry(1.24, 2.2), new THREE.MeshBasicMaterial({ color: '#0b1020', toneMapped: false })), x(RW - .18), 1.75, z(6) - side * 1.98, face);
    room.white = place(board(4.4, 1.5, 1100, null, false), x(6.5), 1.8, z(.16), Math.PI); box(scene, x(6.5), 1.8, z(.13), 4.55, 1.65, .04, '#aeb4c2', false);
    uses.push({ kind: 'screen', room, pos: new THREE.Vector3(x(RW - 1), 1.6, z(6)), label: 'Watch on the big screen', reach: 5 });
    const spots = { writer: [8.6, 2.9], packager: [4, 2.9], editor: [8.6, 9.1], reviewer: [4, 9.1] };
    for (const [who, [u, v]] of Object.entries(spots)) {
      const look = c.team[who], dx = x(u + .85), dz = z(v), ry = side > 0 ? -Math.PI / 2 : Math.PI / 2;
      box(scene, dx, .72, dz, .85, .06, 1.7, wood); for (const s of [-1, 1]) box(scene, dx, .35, dz + s * .8, .8, .7, .06, navy);
      box(scene, x(u + 1.32), .75, dz, .06, 1.0, 1.75, c.color); solid(x(u + .4), x(u + 1.35), dz - .86, dz + .86);
      box(scene, x(u + 1.08), 1.13, dz, .05, .56, .92, navy); box(scene, x(u + 1.1), .8, dz, .1, .2, .1, navy); box(scene, x(u + .72), .765, dz, .2, .03, .5, '#f1ede2');
      const mon = place(board(.86, .5, 640), x(u + 1.05), 1.13, dz, face);
      chair(x(u), dz, ry); solid(x(u) - .2, x(u) + .2, dz - .2, dz + .2);
      const g = person(look); g.position.set(x(u), 0, dz); g.rotation.y = ry; scene.add(g);
      const tag = new THREE.Sprite(new THREE.SpriteMaterial({ map: null, depthWrite: false, toneMapped: false })); const tc = document.createElement('canvas'); tc.width = 512; tc.height = 176;
      tag.material.map = new THREE.CanvasTexture(tc); tag.material.map.colorSpace = THREE.SRGBColorSpace; tag.scale.set(1.25, .43, 1); g.add(tag);
      const man = { who, look, g, tag, tc, mon, room, home: new THREE.Vector3(x(u), 0, dz), side: new THREE.Vector3(x(u), 0, z(v + (v < 6 ? .95 : -.95))), ry, path: [], state: 'desk', seed: u + v };
      room.people[who] = man;
      uses.push({ kind: 'person', man, get pos() { return new THREE.Vector3(g.position.x, 1.1, g.position.z); }, label: `Check on ${look.name}`, reach: 2.8 });
    }
    room.door = [new THREE.Vector3(x(1), 0, z(6)), new THREE.Vector3(0, 0, z(6))]; room.aisle = u => new THREE.Vector3(x(u), 0, z(6));
    rooms.push(room);
  }

  // meeting room
  const m = at(1); shell(m, 'Meeting room', 'Open to every team', '#2f6fd0', '#3f5170', '#2d5f96');
  box(scene, m.x(6.8), .74, m.z(6), 5.4, .08, 1.7, wood); for (const s of [-1, 1]) box(scene, m.x(6.8 + s * 1.9), .36, m.z(6), .3, .7, 1, navy); solid(m.x(4.1), m.x(9.5), m.z(5.1), m.z(6.9));
  const seats = [];
  for (const u of [5.3, 8.1]) for (const s of [-1, 1]) { chair(m.x(u), m.z(6 + s * 1.3), s > 0 ? 0 : Math.PI); seats.push({ pos: new THREE.Vector3(m.x(u), 0, m.z(6 + s * 1.3)), ry: s > 0 ? 0 : Math.PI, via: new THREE.Vector3(m.x(2.6), 0, m.z(6 + s * 1.9)), via2: new THREE.Vector3(m.x(u), 0, m.z(6 + s * 1.9)) }); }
  const meetScreen = place(board(4.6, 2.2, 1000), m.x(RW - .14), 1.75, m.z(6), -Math.PI / 2);
  uses.push({ kind: 'meeting', pos: new THREE.Vector3(m.x(5), .9, m.z(6)), label: 'Call a meeting', reach: 4.2 });
  const meeting = { door: [new THREE.Vector3(0, 0, m.z(6)), new THREE.Vector3(m.x(1.2), 0, m.z(6))], seats, screen: meetScreen };

  // corridor, lobby, your office
  floor(-HALF, HALF, end, 0, '#dcb488'); ceiling(-HALF, HALF, end, 0);
  if (channels.length % 2 === 0) wallZ(HALF, end + RD, end);
  floor(-8, 8, 0, 9, '#dcb488'); ceiling(-8, 8, 0, 9);
  wallX(-8, -HALF, .08); wallX(HALF, 8, .08); wallZ(-8, 0, 9); wallZ(8, 0, 9); wallX(-8, 8, 9);
  zones.push({ name: 'Lobby', x0: -8, x1: 8, z0: 0, z1: 9 }, { name: 'Corridor', x0: -HALF, x1: HALF, z0: end, z1: 0 });
  for (const [r, c] of [[2, '#2f9b78'], [1.65, '#f5ead6'], [.95, '#e8503a']]) { const d = shape(scene, new THREE.CylinderGeometry(r, r, .02 + (2 - r) * .01, 56), c, 0, .01, 4.6); d.castShadow = false; }
  place(title('Video office', channels.map(c => c.name).join(', '), '#e8503a', 5.4), -4.95, 2.55, .2, 0);
  box(scene, 5, .55, 2.2, 3.2, 1.1, .6, wood); box(scene, 5, 1.12, 2.2, 3.4, .06, .8, '#fffaf0'); solid(3.3, 6.7, 1.8, 2.6); plant(-7.2, 1); plant(7.2, 8.2); plant(-7.2, 8.2);
  const lobbyBoard = place(board(3.4, 1.5, 900), -4.95, 1.4, .2, 0);
  windowWall(0, 1.8, 8.88, Math.PI, 11);

  const oz = end, depth = 10;
  floor(-8, 8, oz - depth, oz, '#8a5636'); ceiling(-8, 8, oz - depth, oz);
  wallX(-8, -1.2, oz - .02, '#2a355c'); wallX(1.2, 8, oz - .02, '#2a355c'); wallZ(-8, oz - depth, oz, '#2a355c'); wallZ(8, oz - depth, oz, '#2a355c'); wallX(-8, 8, oz - depth, '#2a355c');
  box(scene, 0, 2.97, oz + .02, 4, .66, .2, navy); place(title(bossName, '', '#ffce3c', 3.4, 800), 0, 2.97, oz + .14, 0);
  box(scene, 0, .01, oz - 5, 8, .03, 5.4, '#b3262b', false); windowWall(0, 1.85, oz - depth + .12, 0, 12);
  box(scene, 0, .76, oz - 6.6, 3, .1, 1.1, '#6b3f26'); for (const s of [-1, 1]) box(scene, s * 1.3, .38, oz - 6.6, .3, .74, 1, '#6b3f26'); solid(-1.5, 1.5, oz - 7.2, oz - 6);
  chair(0, oz - 7.7, 0, '#8e1f26'); for (const s of [-1, 1]) chair(s * .9, oz - 4.9, 0, '#8e1f26'); plant(-7.2, oz - 9); plant(7.2, oz - 9);
  const bossBoard = place(board(6.6, 2.4, 1500), -7.88, 1.75, oz - 4.6, Math.PI / 2);
  uses.push({ kind: 'boss', pos: new THREE.Vector3(0, .9, oz - 6), label: 'See all videos', reach: 3.4 }, { kind: 'boss', pos: new THREE.Vector3(-7, 1.6, oz - 4.6), label: 'See all videos', reach: 3.4 });
  zones.push({ name: bossName, x0: -8, x1: 8, z0: oz - depth, z1: oz });
  return { walls, uses, rooms, zones, meeting, bossBoard, lobbyBoard };
}
