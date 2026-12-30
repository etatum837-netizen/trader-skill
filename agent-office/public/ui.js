// The windows that open over the office. All text from agents goes in as plain text, never as HTML.
const panel = document.getElementById('panel');
const DOING = { script: 'Writing the script', look: 'Building the cast and sets', cut: 'Animating and rendering', voice: 'Recording the final voice' };
const ASKING = { script: 'Script ready, waiting for your yes', look: 'Cast and sets ready, waiting for your yes', cut: 'Video ready, waiting for your yes', voice: 'Final voice ready, waiting for your yes' };
export const stageText = j => j.status === 'working' ? DOING[j.step] : j.status === 'waiting' ? ASKING[j.step] : j.status === 'finished' ? 'Finished' : j.status === 'failed' ? 'Needs help' : 'Stopped';
const PIECES = { writer: 'Script', packager: 'Title and cover', look: 'Cast and sets', cut: 'Video' }, OWNER = { look: 'editor', cut: 'editor' };
const MADE_BY = { writer: ['writer'], packager: ['packager'], editor: ['look', 'cut'] };
export const latest = (state, channel) => [...state.jobs].reverse().find(j => j.channel === channel);
let current = null, back = null, live = null;

function el(tag, props = {}, ...kids) {
  const n = document.createElement(tag); const { data, ...rest } = props; Object.assign(n, rest); if (data) Object.assign(n.dataset, data);
  n.append(...kids.flat().filter(k => k != null && k !== false)); return n;
}
export const panelOpen = () => !panel.hidden;
export function openPanel(fn, ctx) { back = back || document.activeElement; panel.hidden = false; current = { fn, ctx }; draw(); }
export function closePanel() { panel.hidden = true; panel.replaceChildren(); current = live = null; back?.focus?.(); back = null; }
function draw() {
  live = null; const kids = current.fn(current.ctx); panel.replaceChildren(el('button', { className: 'quiet close', textContent: 'Close', onclick: closePanel }), ...kids.filter(Boolean));
  (panel.querySelector('textarea, .go') || panel.querySelector('button')).focus({ preventScroll: true }); panel.scrollTop = 0;
}
// Only the parts that asked for it are redrawn, so typing and video playback are never interrupted.
export function refreshPanel() { if (panelOpen()) live?.(); }
const go = (ctx, fn) => openPanel(fn, ctx);
const problem = () => el('p', { className: 'bad', role: 'alert' });
const when = t => new Date(t).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });

export function newVideo(ctx, tab = 'video') {
  const { channels, settings } = ctx.state, err = problem();
  const team = el('select', { id: 'f-team' }, channels.map(c => el('option', { value: c.id, textContent: c.name })));
  const tabs = el('div', { className: 'tabs' }, el('button', { textContent: 'New video', className: tab === 'video' ? 'on' : '', onclick: () => go(ctx, c => newVideo(c)) }), el('button', { textContent: 'Talk to a team', className: tab === 'talk' ? 'on' : '', onclick: () => go(ctx, c => newVideo(c, 'talk')) }));
  if (tab === 'talk') {
    const text = el('textarea', { id: 'f-text', maxLength: 500, placeholder: 'For example: make the endings funnier' });
    return [el('h2', { textContent: 'Meeting room' }), tabs, el('p', { className: 'muted', textContent: 'The whole team follows this in every video from now on.' }), el('label', { htmlFor: 'f-text', textContent: 'What should they know?' }), text, el('label', { htmlFor: 'f-team', textContent: 'Team' }), team, err,
      el('div', { className: 'row' }, el('button', { className: 'go', textContent: 'Tell the team', onclick: async () => { try { await ctx.post('/api/note', { channel: team.value, who: 'team', text: text.value }); await ctx.reload(); closePanel(); ctx.toast('The team got your note.'); } catch (e) { err.textContent = e.message; } } }))];
  }
  const idea = el('textarea', { id: 'f-idea', maxLength: 4000, placeholder: 'Describe the idea, the twist and anything it must include' });
  const len = el('select', { id: 'f-len' }, [75, 60, 100].map(s => el('option', { value: s, textContent: `About ${s} seconds` })));
  const start = el('button', { className: 'go', textContent: 'Start work' });
  start.onclick = async () => { start.disabled = true; try { await ctx.post('/api/start', { channel: team.value, idea: idea.value, seconds: Number(len.value) }); await ctx.reload(); closePanel(); ctx.toast('The team is on its way to the meeting room.'); } catch (e) { err.textContent = e.message; start.disabled = false; } };
  return [el('h2', { textContent: 'Meeting room' }), tabs, el('label', { htmlFor: 'f-idea', textContent: 'What is the video about?' }), idea,
    el('div', { className: 'two' }, el('div', {}, el('label', { htmlFor: 'f-len', textContent: 'Length' }), len), el('div', {}, el('label', { htmlFor: 'f-team', textContent: 'Team' }), team)), err,
    el('div', { className: 'row' }, start), el('p', { className: 'muted', textContent: `The team writes the script first and stops for your yes before Blender starts. Uses your Claude plan, up to $${settings.maxCostPerVideo} of usage per video.${ctx.state.blender ? '' : ' The Blender studio is not on this computer, so only the script step works here.'}` })];
}

function reviewList(job, piece, open) {
  const list = job?.reviews[piece] || [];
  return list.map((r, i) => el('details', { open: open && i === list.length - 1 }, el('summary', {}, `Try ${i + 1}: `, el('span', { className: r.passed ? 'good' : 'warn', textContent: r.rule ? 'broke a rule' : `${r.score}${r.passed ? ', passed' : ', sent back'}` })),
    el('ul', {}, r.checks.map(c => el('li', {}, el('b', { textContent: `${c.score}  ` }), `${c.name}. `, el('span', { className: 'muted', textContent: c.note })))), r.fix && !r.passed ? el('p', { textContent: `To fix: ${r.fix}` }) : null));
}

export function showPerson(ctx, channel, who) {
  const ch = ctx.state.channels.find(c => c.id === channel), man = ch.team[who], now = el('div'), notes = el('ul', { className: 'items' }), err = problem();
  const text = el('textarea', { id: 'f-note', maxLength: 500, placeholder: 'They will follow this in every video' });
  live = () => {
    const job = latest(ctx.state, channel), a = job?.agents[who], w = job?.work[who];
    now.replaceChildren(el('p', { textContent: a ? `${a.doing}${a.score != null && !a.doing.includes(a.score) ? `, ${a.score} out of 100` : ''}` : 'Available' }),
      ...(who === 'reviewer' ? Object.keys(PIECES).filter(p => job?.reviews[p]?.length).flatMap(p => [el('h3', { textContent: `${PIECES[p]} by ${ch.team[OWNER[p] || p].name}` }), ...reviewList(job, p)]) : MADE_BY[who].flatMap(p => reviewList(job, p, true))),
      ...(who === 'writer' && w ? [el('h3', { textContent: 'Script' }), scriptTable(w)] : []),
      ...(who === 'packager' && w ? [el('h3', { textContent: w.title }), el('p', { textContent: w.description })] : []));
    const mine = ctx.state.notes[`${channel}/${who}`] || [];
    notes.replaceChildren(...mine.map((n, i) => el('li', {}, el('span', { textContent: n }), el('button', { className: 'quiet', textContent: 'Remove', onclick: async () => { await ctx.post('/api/unnote', { channel, who, index: i }); ctx.reload(); } }))));
  };
  const first = live; queueMicrotask(() => { live = first; }); first();
  return [el('h2', { textContent: man.name }), el('p', { className: 'muted', textContent: `${man.role}, ${ch.name}` }), now, who === 'reviewer' ? null : el('h3', { textContent: 'Your notes' }), who === 'reviewer' ? null : notes,
    ...(who === 'reviewer' ? [] : [el('label', { htmlFor: 'f-note', textContent: 'Add a note' }), text, err, el('div', { className: 'row' }, el('button', { className: 'go', textContent: 'Save note', onclick: async () => { try { await ctx.post('/api/note', { channel, who, text: text.value }); text.value = ''; err.textContent = ''; ctx.reload(); } catch (e) { err.textContent = e.message; } } }))])];
}

export function showVideos(ctx) {
  const list = el('ul', { className: 'items' });
  const first = live = () => {
    const jobs = [...ctx.state.jobs].reverse();
    list.replaceChildren(...jobs.map(j => el('li', {}, el('span', {}, j.work.packager?.title || j.idea.slice(0, 120), el('br'), el('small', { className: j.status === 'failed' ? 'bad' : 'muted', textContent: `${when(j.created)}, ${stageText(j)}` })), el('button', { className: 'quiet', textContent: 'Open', onclick: () => go(ctx, c => showVideo(c, j.id)) }))));
    if (!jobs.length) list.replaceChildren(el('p', { textContent: 'No videos yet. Start the first one.' }));
  };
  queueMicrotask(() => { live = first; }); first();
  return [el('h2', { textContent: 'All videos' }), list, el('div', { className: 'row' }, el('button', { className: 'go', textContent: 'New video', onclick: () => go(ctx, c => newVideo(c)) }))];
}

function scriptTable(w) {
  let t = 0; const cell = (...k) => el('td', {}, ...k);
  return el('div', {}, el('div', { className: 'scroll' }, el('table', {}, el('thead', {}, el('tr', {}, ['Time', 'Shot', 'Pezzo line', 'On-screen + SFX'].map(h => el('th', { textContent: h })))),
    el('tbody', {}, w.shots.map(s => { const from = t; t += s.seconds; return el('tr', {}, cell(`${from.toFixed(1)}-${t.toFixed(1)}`), cell(s.shot), cell(el('b', { textContent: s.line })), cell(s.screen)); })))),
  ...[['New characters', w.cast], ['New places', w.places]].map(([name, items]) => el('details', {}, el('summary', { textContent: name }), el('ul', {}, items.map(c => el('li', { textContent: c }))))));
}

// The stops where nothing goes on without the boss.
function decision(ctx, job) {
  const text = el('textarea', { id: 'f-change', maxLength: 4000, placeholder: 'What should change?' }), err = problem(), buttons = [];
  const answer = (label, body, main) => {
    const b = el('button', { className: main ? 'go' : 'quiet', textContent: label });
    b.onclick = async () => { buttons.forEach(x => { x.disabled = true; }); try { await ctx.post('/api/decide', { id: job.id, ...body() }); await ctx.reload(); draw(); } catch (e) { err.textContent = e.message; buttons.forEach(x => { x.disabled = false; }); } };
    buttons.push(b); return b;
  };
  const yes = { script: 'Yes, start building in Blender', look: 'Yes, animate and render it', cut: 'Yes, finish with this voice', voice: 'Yes, it is finished' }[job.step];
  return el('div', { className: 'decide' }, el('h3', { textContent: 'Your call' }), el('div', { className: 'row' }, answer(yes, () => ({ ok: true }), true), job.step === 'cut' ? answer('Yes, and make the paid ElevenLabs voice', () => ({ ok: true, voice: true })) : null),
    job.step === 'cut' ? el('p', { className: 'muted', textContent: 'The paid voice spends ElevenLabs credits on one take. This video has a free voice for now.' }) : null,
    el('label', { htmlFor: 'f-change', textContent: 'Or ask for changes' }), text, err, el('div', { className: 'row' }, answer('Send back', () => ({ ok: false, text: text.value }))));
}

export function showVideo(ctx, id) {
  const find = () => ctx.state.jobs.find(j => j.id === id), job = find();
  if (!job) return [el('h2', { textContent: 'No video yet' }), el('p', { textContent: 'Call a meeting to start the first one.' }), el('button', { className: 'go', textContent: 'New video', onclick: () => go(ctx, c => newVideo(c)) })];
  const ch = ctx.state.channels.find(c => c.id === job.channel), url = f => `/jobs/${id}/${f}?${job.version || 0}`, p = job.work.packager, shape = j => `${j.status}/${j.step}`, was = shape(job);
  const scores = j => Object.keys(PIECES).filter(k => j.reviews[k]?.length).flatMap(k => { const r = j.reviews[k].at(-1); return [el('h3', {}, `${PIECES[k]} by ${ch?.team[OWNER[k] || k]?.name || k} `, el('span', { className: `score ${r.passed ? 'good' : 'warn'}`, textContent: r.rule ? '' : r.score })), ...reviewList(j, k)]; });
  const status = el('div'), first = () => {
    const j = find(); if (shape(j) !== was) return draw();
    status.replaceChildren(el('p', { className: j.error ? 'bad' : j.status === 'finished' ? 'good' : '', textContent: j.error || stageText(j) }), j.status === 'working' && j.agents.editor ? el('p', { className: 'muted', textContent: j.agents.editor.doing }) : '');
  };
  queueMicrotask(() => { live = first; }); first();
  const busy = async (e, path, body, close) => { e.target.disabled = true; try { await ctx.post(path, body); await ctx.reload(); if (close) closePanel(); else draw(); } catch (x) { ctx.toast(x.message); e.target.disabled = false; } };
  const idle = job.status === 'waiting' || job.status === 'finished', ready = idle && (job.step === 'cut' || job.step === 'voice'), tags = p ? [...(ch?.hashtags || []), ...p.hashtags].join(' ') : '';
  const low = idle ? Object.keys(PIECES).filter(k => job.reviews[k]?.length && !job.reviews[k].at(-1).passed) : [];
  return [el('h2', { textContent: p?.title || job.idea.slice(0, 140) }), status,
    low.length ? el('p', { className: 'warn', textContent: `Look closely: ${low.map(k => PIECES[k].toLowerCase()).join(', ')} did not reach ${ctx.state.settings.passScore}.` }) : null,
    ready ? el('div', { className: 'watch' }, el('div', {}, el('video', { src: url('video.mp4'), poster: url('cover.png'), controls: true, playsInline: true })),
      el('div', {}, el('p', { textContent: p.description }), el('p', { className: 'muted', textContent: tags }), el('div', { className: 'row' }, el('a', { className: 'go', href: url('video.mp4'), download: 'video.mp4', textContent: 'Save video', style: 'text-decoration:none' }), el('a', { className: 'quiet', href: url('cover.png'), download: 'cover.png', textContent: 'Save cover', style: 'text-decoration:none;color:inherit' }), el('button', { className: 'quiet', textContent: 'Copy post text', onclick: async e => { await navigator.clipboard.writeText(`${p.title}\n\n${p.description}\n\n${tags}`); e.target.textContent = 'Copied'; } })))) : null,
    job.step === 'look' && job.status === 'waiting' ? el('div', { className: 'pictures' }, job.pictures.map(f => el('a', { href: `/jobs/${id}/${f}`, target: '_blank' }, el('img', { src: `/jobs/${id}/${f}?${job.log.length}`, alt: f })))) : null,
    job.step === 'script' && p && job.status === 'waiting' ? el('p', {}, el('b', { textContent: `Cover: ${p.cover_text}. ` }), p.cover_picture) : null,
    job.work.writer && (job.step !== 'script' || job.status === 'waiting') ? el('details', { open: job.step === 'script' }, el('summary', { textContent: 'Script table' }), scriptTable(job.work.writer)) : null,
    job.status === 'waiting' ? decision(ctx, job) : null,
    el('div', { className: 'row' }, ['stopped', 'failed'].includes(job.status) ? el('button', { className: 'go', textContent: 'Continue', onclick: e => busy(e, '/api/resume', { id }) }) : null,
      ['working', 'waiting'].includes(job.status) ? el('button', { className: 'quiet', textContent: job.status === 'working' ? 'Stop this video' : 'Put this video aside', onclick: e => busy(e, '/api/stop', { id }, true) }) : null),
    el('details', {}, el('summary', { textContent: 'Reviews and history' }), ...scores(job), el('ul', { className: 'muted' }, job.log.map(l => el('li', { textContent: `${when(l.at)}: ${l.text}` }))))];
}
