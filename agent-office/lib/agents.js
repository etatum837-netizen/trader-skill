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

export function runAgent({ system, prompt, schema, model, cwd, images = false, budget = 1, onChild, timeout = 6 * 60_000 }) {
  // Agents get no tools, or only file reading when they must look at a picture. The server writes all files.
  const args = ['-p', '--output-format', 'json', '--model', model, '--system-prompt', system,
    '--json-schema', JSON.stringify(schema), '--max-budget-usd', String(Math.max(0.05, budget).toFixed(2)),
    '--strict-mcp-config', '--setting-sources', '', '--no-session-persistence', '--tools', images ? 'Read' : ''];
  if (images) args.push('--allowedTools', 'Read(./**)');
  let cmd = findClaude();
  if (cmd.endsWith('.js')) { args.unshift(cmd); cmd = process.execPath; }

  return new Promise((resolve, reject) => {
    const child = spawn(cmd, args, { cwd, windowsHide: true });
    onChild?.(child);
    let out = '', err = '';
    const timer = setTimeout(() => { child.kill(); err = 'The agent took too long and was stopped.'; }, timeout);
    child.stdout.on('data', d => { out += d; });
    child.stderr.on('data', d => { err += d; });
    child.on('error', e => {
      clearTimeout(timer);
      reject(new Error(e.code === 'ENOENT' ? 'Claude Code was not found. Install it, run "claude" once to sign in, then try again.' : e.message));
    });
    child.on('close', () => {
      clearTimeout(timer);
      let res;
      try { res = JSON.parse(out); } catch { return reject(new Error((err || out || 'Claude gave no answer.').trim().slice(0, 400))); }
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
