// Runs one Claude agent through the Claude Code CLI, using whatever login the CLI already has.
import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import path from 'node:path';

// On Windows, npm installs a claude.cmd wrapper that mangles quotes, so find the real program behind it.
export function findClaude(env = process.env, platform = process.platform) {
  if (env.CLAUDE_PATH) return env.CLAUDE_PATH;
  if (platform !== 'win32') return 'claude';
  const dirs = (env.Path || env.PATH || '').split(';').filter(Boolean);
  if (env.USERPROFILE) dirs.push(path.join(env.USERPROFILE, '.local', 'bin'));
  for (const dir of dirs) {
    for (const file of ['claude.exe', 'node_modules/@anthropic-ai/claude-code/bin/claude.exe', 'node_modules/@anthropic-ai/claude-code/cli.js']) {
      const full = path.join(dir, file);
      if (existsSync(full)) return full;
    }
  }
  return 'claude';
}

// Two kinds of agent. Thinkers get no tools, or only file reading when they must look at pictures.
// The producer (`work`) works in the real studio folder with the normal tools and keeps one session, so it remembers the video.
export function runAgent({ system, prompt, schema, model, cwd, images = false, work = null, budget = 1, onChild, onActivity, timeout = 15 * 60_000 }) {
  const args = ['-p', '--output-format', 'stream-json', '--verbose', '--model', model, '--json-schema', JSON.stringify(schema),
    '--max-budget-usd', String(Math.max(0.05, budget).toFixed(2)), '--strict-mcp-config'];
  if (work) args.push('--append-system-prompt', system, '--permission-mode', 'auto', '--add-dir', work.folder, work.started ? '--resume' : '--session-id', work.session);
  else args.push('--system-prompt', system, '--setting-sources', '', '--no-session-persistence', '--tools', images ? 'Read' : '');
  if (images) args.push('--allowedTools', 'Read(./**)');
  let cmd = findClaude();
  if (cmd.endsWith('.js')) { args.unshift(cmd); cmd = process.execPath; }

  return new Promise((resolve, reject) => {
    const child = spawn(cmd, args, { cwd, windowsHide: true });
    onChild?.(child);
    let rest = '', tail = '', err = '', res = null;
    const timer = setTimeout(() => { child.kill(); err = 'The agent took too long and was stopped.'; }, timeout);
    child.stdout.setEncoding('utf8').on('data', d => {
      const lines = (rest + d).split('\n'); rest = lines.pop();
      for (const line of lines) {
        let m; try { m = JSON.parse(line); } catch { tail = line; continue; }
        if (m.type === 'result') res = m;
        else if (m.type === 'system' && m.subtype === 'init') onActivity?.({ started: true });
        else if (m.type === 'assistant') for (const c of m.message?.content || []) if (c.type === 'tool_use' && c.input?.description) onActivity?.({ text: String(c.input.description).slice(0, 90) });
      }
    });
    child.stderr.on('data', d => { err += d; });
    child.on('error', e => {
      clearTimeout(timer);
      reject(new Error(e.code === 'ENOENT' ? 'Claude Code was not found. Install it, run "claude" once to sign in, then try again.' : e.message));
    });
    child.on('close', () => {
      clearTimeout(timer);
      if (!res) return reject(new Error((err || tail || 'Claude gave no answer.').trim().slice(0, 400)));
      const cost = res.total_cost_usd || 0;
      if (res.is_error || !res.structured_output) {
        const e = new Error(String(res.result || res.subtype || 'Claude gave no usable answer.').slice(0, 400));
        e.cost = cost;
        return reject(e);
      }
      resolve({ data: res.structured_output, cost });
    });
    child.stdin.on('error', () => {});
    child.stdin.end(prompt);
  });
}
