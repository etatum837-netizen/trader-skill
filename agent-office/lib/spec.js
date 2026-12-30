// What each agent must hand in, and the rules a computer can check without asking an AI.
const str = (description, extra = {}) => ({ type: 'string', description, ...extra });
const pick = (values, description) => ({ type: 'string', enum: values, description });
const obj = properties => ({ type: 'object', properties, required: Object.keys(properties), additionalProperties: false });
const list = (items, extra = {}) => ({ type: 'array', items, ...extra });

const SETTINGS = ['town', 'school', 'castle', 'forest', 'beach', 'cave', 'bedroom', 'arena', 'sky', 'shop'];
const MOODS = ['day', 'golden', 'night', 'storm', 'magic', 'danger'];
const KINDS = ['pezzo', 'boy', 'girl', 'man', 'woman', 'king', 'wizard', 'robot', 'dragon', 'dog', 'monster'];
const ACTIONS = ['idle', 'talk', 'walk', 'run', 'jump', 'cheer', 'point', 'hold', 'scared', 'fall', 'fly', 'grow'];
const EMOTIONS = ['happy', 'shocked', 'sad', 'angry', 'scared', 'smug'];
const COLORS = ['red', 'blue', 'green', 'yellow', 'purple', 'orange', 'pink', 'white', 'black', 'brown', 'teal', 'gray'];
const PROPS = ['none', 'sword', 'ring', 'crown', 'coin', 'book', 'key', 'potion', 'chest', 'trophy', 'phone', 'burger', 'gem', 'hammer', 'bomb', 'egg', 'hat'];
const EFFECTS = ['none', 'sparkles', 'rays', 'lightning', 'smoke', 'fire', 'confetti', 'speed', 'coins', 'hearts', 'explosion', 'portal'];
const CAMERAS = ['push_in', 'pull_out', 'pan', 'crash_zoom', 'shake'];

const picture = {
  setting: pick(SETTINGS, 'where it happens'),
  mood: pick(MOODS, 'light and colour'),
  cast: list(obj({
    kind: pick(KINDS), action: pick(ACTIONS), emotion: pick(EMOTIONS),
    position: pick(['left', 'center', 'right']), color: pick(COLORS, 'clothes or body colour, keep it the same for the same character'),
    size: pick(['small', 'normal', 'giant']),
  }), { minItems: 0, maxItems: 3 }),
  prop: pick(PROPS, 'one object; it is held if someone has the action "hold", otherwise it stands in the scene'),
  effect: pick(EFFECTS),
  sign: str('1 or 2 words on a wooden sign, or empty', { maxLength: 14 }),
};

export const schemas = {
  writer: obj({
    idea: str('the story in one sentence'),
    lines: list(str('one short spoken sentence; each line is one shot'), { minItems: 4, maxItems: 30 }),
  }),
  editor: obj({
    shots: list(obj({
      ...picture, camera: pick(CAMERAS),
      badge: str('a small game badge at the top such as "LVL 3 - WINGS", or empty', { maxLength: 26 }),
      hot_words: list(str('a word from this line to colour yellow'), { maxItems: 2 }),
    }), { minItems: 4, maxItems: 30 }),
  }),
  packager: obj({
    title: str('under 80 characters'), description: str('1 to 2 sentences, no hashtags'),
    hashtags: list(str('starts with #'), { minItems: 1, maxItems: 3 }),
    cover: obj({ ...picture, text: str('2 to 5 big words') }),
  }),
  reviewer: obj({
    checks: list(obj({ name: str('the check'), score: { type: 'integer', minimum: 0, maximum: 100 }, note: str('why, in one short sentence') }), { minItems: 3, maxItems: 6 }),
    fix: str('exactly what to change to pass; empty if nothing'),
  }),
};

export const checklists = {
  writer: ['Hook: the first line makes you want to know more', 'Story: one clear rule, it builds up, and it ends with a real twist or payoff', 'Funny and fresh: not a story we have all heard', 'Easy to say aloud and right for the audience', 'Fits the brief and the request'],
  editor: ['Every picture shows what its line says', 'Each character stays the same kind and colour throughout', 'Variety: settings, moods, sizes, cameras and effects change with the story', 'Emotions and actions match the moment', 'Nothing important is hidden or confusing'],
  packager: ['Title makes you curious and is honest about the video', 'Cover is readable at a glance on a phone', 'Cover picture and text work together', 'Description fits the video'],
};

export const wordTarget = seconds => Math.round(seconds * 2.5);
const count = lines => lines.join(' ').split(/\s+/).filter(Boolean).length;

// Returns a list of problems. These block a pass whatever score the manager gives.
export function ruleCheck(kind, work, job) {
  const bad = [];
  if (kind === 'writer') {
    const n = count(work.lines), want = wordTarget(job.seconds);
    if (n < want * 0.75 || n > want * 1.25) bad.push(`The script has ${n} words. A ${job.seconds} second video needs about ${want}.`);
    const long = work.lines.findIndex(l => count([l]) > 16);
    if (long >= 0) bad.push(`Line ${long + 1} is too long for one shot. Keep every line to 16 words or fewer.`);
  }
  if (kind === 'editor' && work.shots.length !== job.work.writer.lines.length) {
    bad.push(`There are ${work.shots.length} shots but the script has ${job.work.writer.lines.length} lines. Make exactly one shot per line.`);
  }
  if (kind === 'packager') {
    if (work.title.length >= 100) bad.push('The title must be under 100 characters.');
    if (work.cover.text.trim().split(/\s+/).length > 6) bad.push('The cover text must be 6 words or fewer.');
  }
  return bad;
}

export const average = checks => Math.round(checks.reduce((n, c) => n + c.score, 0) / checks.length);
