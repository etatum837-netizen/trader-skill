// The windows that open over the office. All text from agents goes in as plain text, never as HTML.
const panel = document.getElementById('panel');
export const STAGES = { meeting: 'In the meeting', script: 'Writing the script', production: 'Making pictures and cover', render: 'Drawing the final video', done: 'Finished' };
const PIECES = { writer: 'Script', editor: 'Pictures', packager: 'Title and cover' };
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
  panel.scrollTop = 0; (panel.querySelector('textarea, .go') || panel.querySelector('button')).focus();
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
  const len = el('select', { id: 'f-len' }, [20, 40, 60].map(s => el('option', { value: s, textContent: `About ${s} seconds` })));
  const start = el('button', { className: 'go', textContent: 'Start work' });
  start.onclick = async () => { start.disabled = true; try { await ctx.post('/api/start', { channel: team.value, idea: idea.value, seconds: Number(len.value) }); await ctx.reload(); closePanel(); ctx.toast('The team is on its way to the meeting room.'); } catch (e) { err.textContent = e.message; start.disabled = false; } };
  return [el('h2', { textContent: 'Meeting room' }), tabs, el('label', { htmlFor: 'f-idea', textContent: 'What is the video about?' }), idea,
    el('div', { className: 'two' }, el('div', {}, el('label', { htmlFor: 'f-len', textContent: 'Length' }), len), el('div', {}, el('label', { htmlFor: 'f-team', textContent: 'Team' }), team)), err,
    el('div', { className: 'row' }, start), el('p', { className: 'muted', textContent: `Uses your Claude plan. Each piece gets up to ${settings.maxAttempts} tries to reach ${settings.passScore}, and the video stops at $${settings.maxCostPerVideo} of usage.` })];
}

function reviewList(job, who, open) {
  const list = job?.reviews[who] || [];
  return list.map((r, i) => el('details', { open: open && i === list.length - 1 }, el('summary', {}, `Try ${i + 1}: `, el('span', { className: r.passed ? 'good' : 'warn', textContent: r.rule ? 'broke a rule' : `${r.score}${r.passed ? ', passed' : ', sent back'}` })),
    el('ul', {}, r.checks.map(c => el('li', {}, el('b', { textContent: `${c.score}  ` }), `${c.name}. `, el('span', { className: 'muted', textContent: c.note })))), r.fix && !r.passed ? el('p', { textContent: `To fix: ${r.fix}` }) : null));
}

export function showPerson(ctx, channel, who) {
  const ch = ctx.state.channels.find(c => c.id === channel), man = ch.team[who], now = el('div'), notes = el('ul', { className: 'items' }), err = problem();
  const text = el('textarea', { id: 'f-note', maxLength: 500, placeholder: 'They will follow this in every video' });
  live = () => {
    const job = latest(ctx.state, channel), a = job?.agents[who], w = job?.work[who];
    now.replaceChildren(el('p', { textContent: a ? `${a.doing}${a.score != null && !a.doing.includes(a.score) ? `, ${a.score} out of 100` : ''}` : 'Available' }),
      ...(who === 'reviewer' ? Object.keys(PIECES).filter(p => job?.reviews[p]?.length).flatMap(p => [el('h3', { textContent: `${PIECES[p]} by ${ch.team[p].name}` }), ...reviewList(job, p)]) : reviewList(job, who, true)),
      ...(who === 'writer' && w ? [el('h3', { textContent: 'Script' }), el('ol', { className: 'script' }, w.lines.map(l => el('li', { textContent: l })))] : []),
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
    list.replaceChildren(...jobs.map(j => el('li', {}, el('span', {}, j.work.packager?.title || j.idea.slice(0, 120), el('br'), el('small', { className: j.status === 'failed' ? 'bad' : 'muted', textContent: `${when(j.created)}, ${j.status === 'working' ? STAGES[j.stage] : j.status}` })), el('button', { className: 'quiet', textContent: 'Open', onclick: () => go(ctx, c => showVideo(c, j.id)) }))));
    if (!jobs.length) list.replaceChildren(el('p', { textContent: 'No videos yet. Start the first one.' }));
  };
  queueMicrotask(() => { live = first; }); first();
  return [el('h2', { textContent: 'All videos' }), list, el('div', { className: 'row' }, el('button', { className: 'go', textContent: 'New video', onclick: () => go(ctx, c => newVideo(c)) }))];
}

export function showVideo(ctx, id) {
  const find = () => ctx.state.jobs.find(j => j.id === id), job = find();
  if (!job) return [el('h2', { textContent: 'No video yet' }), el('p', { textContent: 'Call a meeting to start the first one.' }), el('button', { className: 'go', textContent: 'New video', onclick: () => go(ctx, c => newVideo(c)) })];
  const ch = ctx.state.channels.find(c => c.id === job.channel), url = f => `/jobs/${id}/${f}`;
  const scores = j => Object.keys(PIECES).filter(p => j.reviews[p]?.length).flatMap(p => [el('h3', {}, `${PIECES[p]} by ${ch?.team[p]?.name || p} `, j.agents[p]?.score != null ? el('span', { className: `score ${j.agents[p].status === 'done' ? 'good' : 'warn'}`, textContent: j.agents[p].score }) : null), ...reviewList(j, p)]);
  if (job.status !== 'finished') {
    const box = el('div'), first = () => {
      const j = find(); if (j.status === 'finished') return draw();
      box.replaceChildren(el('p', { className: j.error ? 'bad' : '', textContent: j.error || STAGES[j.stage] }), j.stage === 'render' && j.status === 'working' ? el('progress', { max: 1, value: j.progress || 0 }) : '', el('ul', { className: 'muted' }, j.log.map(l => el('li', { textContent: l.text }))), ...scores(j));
    };
    queueMicrotask(() => { live = first; }); first();
    return [el('h2', { textContent: job.idea.slice(0, 140) }), box, job.status === 'working' ? el('button', { className: 'quiet', textContent: 'Stop this video', onclick: async () => { await ctx.post('/api/stop', { id }); ctx.reload(); } }) : el('button', { className: 'go', textContent: 'Try again', onclick: async e => { e.target.disabled = true; try { await ctx.post('/api/start', { channel: job.channel, idea: job.idea, seconds: job.seconds }); await ctx.reload(); closePanel(); } catch (x) { ctx.toast(x.message); e.target.disabled = false; } } })];
  }
  const p = job.work.packager, tags = [...(ch?.hashtags || []), ...p.hashtags].join(' ');
  return [el('h2', { textContent: p.title }), job.needsYou.length ? el('p', { className: 'warn', textContent: `Check before posting: ${job.needsYou.map(w => PIECES[w].toLowerCase()).join(', ')} did not reach ${ctx.state.settings.passScore}. This is the best try.` }) : el('p', { className: 'good', textContent: 'Every piece passed review.' }),
    el('div', { className: 'watch' }, el('div', {}, el('video', { src: url('video.mp4'), poster: url('cover.png'), controls: true, playsInline: true })),
      el('div', {}, el('p', { textContent: p.description }), el('p', { className: 'muted', textContent: tags }), job.voiced ? null : el('p', { className: 'muted', textContent: 'No free voice was found on this computer, so this draft has captions and sound effects only.' }),
        el('div', { className: 'row' }, el('a', { className: 'go', href: url('video.mp4'), download: 'video.mp4', textContent: 'Save video', style: 'text-decoration:none' }), el('a', { className: 'quiet', href: url('cover.png'), download: 'cover.png', textContent: 'Save cover', style: 'text-decoration:none;color:inherit' }), el('button', { className: 'quiet', textContent: 'Copy post text', onclick: async e => { await navigator.clipboard.writeText(`${p.title}\n\n${p.description}\n\n${tags}`); e.target.textContent = 'Copied'; } })), ...scores(job)))];
}
