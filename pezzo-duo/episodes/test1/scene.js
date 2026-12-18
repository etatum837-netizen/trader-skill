// ##################################################################################################
// #  SCENE   Pezzo + Carlton, "In this town, you kneel." Night town, giant king, hard cuts.          #
// ##################################################################################################
// serif dialogue captions, like the reference account
{ const st = document.createElement('style'); st.textContent = "@font-face{font-family:'Newsreader';font-weight:500;src:url(fonts/Newsreader-500-normal.woff2) format('woff2')} #words text{font-family:'Newsreader',serif !important;font-weight:500 !important}"; document.head.append(st); }

const stage = makeStage({ sky: '#18234a', sun: 1.25, hemi: 1.05, ground: '#3a4f80', shadow: [-30, 30, 30, -40], glow: .8 }), { scene, camera } = stage;
stage.sun.color.set('#cfe0ff'); stage.sun.position.set(-14, 30, 10);
const DURATION = 14;

// ---------------------------------------------------------------- the town at night
const stones = paint(256, 256, (c, w, h) => { c.fillStyle = '#5c5f73'; c.fillRect(0, 0, w, h); const r = rng(11); for (let y = 0; y < 8; y++) for (let x = 0; x < 6; x++) { const ox = (y % 2) * 21; c.fillStyle = ['#6c6f86', '#64677c', '#73768c', '#5f6276'][Math.floor(r() * 4)]; c.beginPath(); c.roundRect(x * 43 + ox - 20 + 3, y * 32 + 3, 37, 26, 7); c.fill(); } });
stones.wrapS = stones.wrapT = THREE.RepeatWrapping; stones.repeat.set(14, 30);
add(scene, block(60, 1, 120, { r: .02, shade: 0 }), plastic('#ffffff', { map: stones }), 0, -.5, -20).castShadow = false;
const HOUSE = [['#3b4a7a', '#7a2f3a'], ['#4d3b6e', '#2f4f6a'], ['#5a4a3a', '#7a2f3a'], ['#34506a', '#5a2f4a']];
for (let i = 0; i < 6; i++) for (const s of [-1, 1]) {
  const [col, roof] = HOUSE[(i + (s > 0 ? 1 : 0)) % 4], z = 8 - i * 11;
  const h = PROPS.house(scene, s * 10.5, z, s > 0 ? -90 : 90, col, roof);
  for (const [a, b] of [[-2.5, 6.8], [2.5, 6.8], [2.5, 2.9]]) add(h, block(1.7, 2.2, .12, { r: .02, shade: 0 }), glowing('#ffc36b', 1.9), a, b, 4.22).castShadow = false;
}
for (const bz of [6, -4]) PROPS.bunting(scene, -9, 9, 14, bz, 14);
FACES.angry = { eyes: 'dot', brow: 26, lift: -12, mouth: 'YELL' };
FACES.mad = { eyes: 'dot', brow: 22, lift: -10, mouth: 'yell' };
const sky = rng(3); for (let i = 0; i < 90; i++) add(scene, ball(.12 + sky() * .1, { shade: 0 }), glowing('#ffffff', 1.6), (sky() - .5) * 120, 22 + sky() * 50, -70 - sky() * 20).castShadow = false;
add(scene, ball(4, { shade: 0 }), glowing('#fff4d6', 1.4), 22, 52, -85).castShadow = false;
const lamp = new THREE.PointLight('#ffb35c', 60, 30, 1.6); lamp.position.set(0, 9, -2); scene.add(lamp);

// ---------------------------------------------------------------- the people
// Pezzo: black beanie, varsity jacket (black body, cream sleeves), twists, crowned P chain, light tan skin
const pezzo = makeKid({ skin: '#dcae84', shirt: '#1b1b22', pants: '#2b2d38', shoes: '#f2f2f2', sole: '#ffffff', hat: ['beanie', '#141418'], face: { brow: true } });
scene.add(pezzo.root);
for (const S of ['L', 'R']) pezzo['arm' + S].children[0].material = plastic('#efe4c6');
for (let i = 0; i < 7; i++) { const a = (-70 + i * 23) * D; if (Math.abs(a) < 40 * D) continue; add(pezzo.head, block(.16, .62, .16, { r: .07 }), '#2a1c14', Math.sin(a) * .86, .1, Math.cos(a) * .86 - .05); }
for (let i = 0; i < 5; i++) { const a = (-120 + i * 60) * D; add(pezzo.head, block(.16, .7, .16, { r: .07 }), '#2a1c14', Math.sin(a + Math.PI) * .84, .05, Math.cos(a + Math.PI) * .84); }
add(pezzo.trunk, once('chain', () => { const g = new THREE.TorusGeometry(.5, .04, 8, 40, Math.PI); g.rotateZ(Math.PI); return shaded(g, .1); }), '#ffcf3a', 0, 1.98, .52);
add(pezzo.trunk, tube(.24, .08, { seg: 24 }), glowing('#ffcf3a', 1.15), 0, 1.36, .56, 90);
for (const x of [-.12, 0, .12]) add(pezzo.trunk, once('cpt', () => shaded(new THREE.ConeGeometry(.06, .16, 4), .1)), glowing('#ffcf3a', 1.15), x, 1.66, .56);
for (let i = 0; i < 4; i++) add(pezzo.trunk, ball(.06), '#efe4c6', 0, 1.7 - i * .4, .52);

// Carlton: red hoodie, white headband, gold stud, dark skin, big grin
const carlton = makeKid({ skin: '#8a5a3c', shirt: '#d8343a', hoodie: true, pants: '#3c5a9a', shoes: '#d8343a', sole: '#ffffff', hat: ['band', '#ffffff'], hair: ['short', '#15100d'] });
scene.add(carlton.root);
add(carlton.head, ball(.07), glowing('#ffcf3a', 1.2), .78, -.12, .05);

// the king: a giant, three times their size
const king = makeKid({ skin: '#f0c49a', shirt: '#9e1f2e', collar: '#ffd667', pants: '#3a1c2a', shoes: '#2a1520', sole: '#ffd667', hair: ['short', '#6b4a2a'], face: { brow: true } });
scene.add(king.root); king.root.scale.setScalar(3.3);
const crown = group(king.head, 0, .62, 0); add(crown, tube(.8, .42, { seg: 24 }), glowing('#ffcf3a', 1.05), 0, .1, 0);
for (let i = 0; i < 8; i++) { const a = i / 8 * TAU; add(crown, once('spk', () => shaded(new THREE.ConeGeometry(.14, .42, 4), .1)), glowing('#ffcf3a', 1.05), Math.sin(a) * .78, .5, Math.cos(a) * .78); }
add(crown, ball(.12), glowing('#ff2a4a', 1.6), 0, .12, .82);
add(king.trunk, block(2.6, 3.6, .2, { r: .1 }), '#6e1220', 0, .4, -.62);
add(king.trunk, block(2.3, .4, 1.15, { r: .15 }), '#f4ecd8', 0, 1.95, 0);

// ---------------------------------------------------------------- motion
const walk = (ph, calm = 1) => { const s = Math.sin(ph); return { legL: [22 * s, 2, 10 + 22 * Math.max(0, Math.cos(ph))], legR: [-22 * s, 2, 10 + 22 * Math.max(0, -Math.cos(ph))], armL: calm ? [-12, 4, 40] : [-20 * s, 8, 20], armR: calm ? [-12, 4, 40] : [20 * s, 8, 20], lean: 3, twist: 4 * s, head: [0, 0, 0] }; };
const duoZ = (t) => lerp(-6, 2.5, t / DURATION);
const KZ = -34;
const cuts = [0, 2.6, 4.6, 6.6, 8.4, 10.6];
const shotOf = (t) => { let i = 0; while (i < cuts.length - 1 && t >= cuts[i + 1]) i++; return i; };

// ---------------------------------------------------------------- words
const W1 = [
  caption('In this town,', { t0: .3, t1: 2.6, y: 330, size: 82 }),
  caption('you KNEEL.', { t0: 1.2, t1: 2.6, y: 440, size: 120 }),
  caption('PEZZO!', { t0: 2.8, t1: 3.7, y: 1250, size: 170 }),
  caption('KNEEL.', { t0: 3.7, t1: 4.6, y: 1250, size: 170 }),
  caption('Bro.', { t0: 4.8, t1: 5.6, y: 1560, size: 110 }),
  caption('keep walking.', { t0: 5.6, t1: 6.6, y: 1560, size: 96 }),
  caption('Already am.', { t0: 6.9, t1: 8.4, y: 1560, size: 100 }),
  caption('GUARDS!', { t0: 8.7, t1: 10.6, y: 1300, size: 170 }),
  caption("Tell 'em to bring", { t0: 11.0, t1: 14, y: 1380, size: 78 }),
  caption('a BIGGER crown.', { t0: 11.9, t1: 14, y: 1480, size: 104 }),
  caption('PART 1', { t0: 13.1, t1: 14, y: 260, size: 70 }),
];

function renderAt(t) {
  const sh = shotOf(t), z = duoZ(t), ph = t * 5.2;
  pose(pezzo, { ...walk(ph, 1), x: -1.6, z, face: sh === 3 ? (t > 7.6 ? 'smile' : 'focus') : 'focus', head: [0, sh === 5 ? 6 : 0, 0] });
  const cFace = sh === 2 ? (t < 5.6 ? 'sideeye' : 'grin') : sh === 5 ? 'grin' : 'smile';
  pose(carlton, { ...walk(ph + 1.3, 0), x: 1.6, z: z + .3, face: cFace, head: sh === 5 ? [0, t > 11 ? -70 : 0, 0] : sh === 2 ? [0, -18, 0] : [0, 0, 0] });
  const kp = sh === 1 || sh === 4 ? POSES.point(t) : POSES.stand(t);
  pose(king, { ...kp, x: 0, z: KZ, face: sh === 4 ? 'angry' : sh === 1 ? 'mad' : sh === 5 ? 'shock' : 'focus' });

  const shake = sh === 4 ? .35 * wobble(t - 8.6, 30, 3) : 0;
  if (sh === 0) { camera.fov = 52; camera.position.set(0, 3.2 + .3 * t, 17 - .6 * t); camera.lookAt(0, 9, KZ / 2); }
  else if (sh === 1) { camera.fov = 62; camera.position.set(1.5, 1.2, z - 2); camera.lookAt(0, 15, KZ); }
  else if (sh === 2) { camera.fov = 40; camera.position.set(1.0 + .1 * (t - 4.6), 5.0, z + 6.6); camera.lookAt(1.6, 4.9, z + .3); }
  else if (sh === 3) { camera.fov = 40; camera.position.set(-1.0, 5.0, z + 6.6 - .25 * (t - 6.6)); camera.lookAt(-1.6, 4.9, z); }
  else if (sh === 4) { camera.fov = 48; camera.position.set(shake, 6 + shake, KZ + 16); camera.lookAt(0, 15 + shake * 2, KZ); }
  else { camera.fov = 50; camera.position.set(0, 4.2, z + 11 - .3 * (t - 10.6)); camera.lookAt(0, 6, z - 10); }
  camera.updateProjectionMatrix();
  stage.render();
  for (const w of W1) w(t);
}
