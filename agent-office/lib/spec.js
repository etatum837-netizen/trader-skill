// What each agent must hand in, and the rules a computer can check without asking an AI.
const str = (description, extra = {}) => ({ type: 'string', description, ...extra });
const obj = properties => ({ type: 'object', properties, required: Object.keys(properties), additionalProperties: false });
const list = (items, extra = {}) => ({ type: 'array', items, ...extra });

export const schemas = {
  writer: obj({
    idea: str('the story in one sentence'),
    shots: list(obj({
      seconds: { type: 'number', description: 'length of this shot, usually 1 to 2, never over 4' },
      shot: str('what we see: place and colour mood, camera angle and move, what the character DOES, then who or what REACTS'),
      line: str('Pezzo\'s spoken words during this shot, or empty when the sentence carries on from the last shot'),
      screen: str('HUD, signs, light effects and the quiet sound effects'),
    }), { minItems: 10, maxItems: 90 }),
    cast: list(str('each NEW character: name, look, outfit, colours, how they move')),
    places: list(str('each NEW place or building: look, colour mood, what fills it')),
  }),
  packager: obj({
    title: str('under 80 characters'), description: str('1 to 2 sentences, no hashtags'),
    hashtags: list(str('starts with #'), { minItems: 1, maxItems: 3 }),
    cover_text: str('2 to 5 big words'), cover_picture: str('the picture on the cover: who, expression, pose, angle, light, and where the text sits so it never covers a face'),
  }),
  producer: obj({
    status: { type: 'string', enum: ['done', 'rendering', 'blocked'], description: '"rendering" when a background render is still going, "blocked" only when you truly cannot go on without the boss' },
    minutes: { type: 'integer', minimum: 0, maximum: 120, description: 'when to wake you again if rendering, otherwise 0' },
    message: str('what you did, or what is blocking you, in one or two plain sentences'),
    files: list(str('the name of each picture you put in the handover folder')),
    qc_passed: { type: 'boolean', description: 'true only if you ran every check that applies to this step and it passed' },
    qc: str('the real lines the checks printed, or what is not checked yet'),
  }),
  reviewer: obj({
    checks: list(obj({ name: str('the check'), score: { type: 'integer', minimum: 0, maximum: 100 }, note: str('why, in one short sentence') }), { minItems: 3, maxItems: 8 }),
    fix: str('exactly what to change to pass; empty if nothing'),
  }),
};

export const checklists = {
  writer: ['Hook: the first two seconds make you want to know more', 'Story: one clear rule, it keeps getting bigger, a real problem, a clever fix and a twist', 'Funny and fresh, not a story we have all heard', 'Every event is SEEN, and the story reads with the sound off', 'Every shot has an action and a reaction, and angles, places and colour moods keep changing', 'New cast and places are distinct and buildable', 'Lines are easy to say aloud and right for the audience'],
  packager: ['Title makes you curious and is honest about the video', 'Cover will read at a glance on a phone', 'Cover picture and text work together', 'Description fits the video'],
  look: ['Characters: distinct, detailed designs with clean faces and materials, matching the script', 'Pezzo looks exactly like himself', 'Places are full and detailed, with no empty areas or random filler', 'Colours pop and the subject stands out from the background', 'No clipping, floating or broken parts'],
  cut: ['Every scripted event is shown', 'Characters stay the same from shot to shot and faces match the emotion', 'Framing: Pezzo large and readable, angles vary, nothing cut off or hidden by captions', 'Places are full, sharp and alive', 'Colour mood is strong and changes with the story', 'No clipping, floating, blank or broken frames', 'Cover is readable and matches the video'],
};

export const count = shots => shots.map(s => s.line).join(' ').split(/\s+/).filter(Boolean).length;
export const total = shots => shots.reduce((n, s) => n + s.seconds, 0);
export const wordTarget = seconds => Math.round(seconds * 2.6);
export function table(shots) {
  let t = 0;
  return shots.map(s => { const row = { time: `${t.toFixed(1)}-${(t + s.seconds).toFixed(1)}s`, ...s }; t += s.seconds; return row; });
}

// Returns a list of problems. These block a pass whatever score the manager gives.
export function ruleCheck(kind, work, job) {
  const bad = [];
  if (kind === 'writer') {
    const n = count(work.shots), want = wordTarget(job.seconds), secs = total(work.shots), avg = secs / work.shots.length;
    if (Math.abs(secs - job.seconds) > job.seconds * 0.15) bad.push(`The shots add up to ${secs.toFixed(1)} seconds. The video should be about ${job.seconds}.`);
    if (n < want * 0.75 || n > want * 1.2) bad.push(`The script has ${n} words. A ${job.seconds} second video needs about ${want}.`);
    if (avg > 2) bad.push(`The average shot is ${avg.toFixed(1)} seconds. Aim for about 1.5 by cutting more often.`);
    const long = work.shots.findIndex(s => s.seconds > 4 || s.seconds < 0.4);
    if (long >= 0) bad.push(`Shot ${long + 1} is ${work.shots[long].seconds} seconds. Keep shots between 0.4 and 4 seconds.`);
  }
  if (kind === 'packager') {
    if (work.title.length >= 100) bad.push('The title must be under 100 characters.');
    if (work.cover_text.trim().split(/\s+/).length > 6) bad.push('The cover text must be 6 words or fewer.');
  }
  return bad;
}

export const average = checks => Math.round(checks.reduce((n, c) => n + c.score, 0) / checks.length);
