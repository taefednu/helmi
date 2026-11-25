#!/usr/bin/env node
// Stop: если менялись glasses/src или backend — быстрые проверки. Ошибки → Claude продолжает и чинит. Один раз за цикл, таймаут не блокирует.
import { existsSync } from 'node:fs';
import { execSync } from 'node:child_process';
import { readInput, root } from './lib.mjs';

const d = readInput() || {};
if (d.stop_hook_active) process.exit(0);
const cwd = root();
let changed = '';
try { changed = execSync('git status --porcelain -- glasses/src backend', { cwd, encoding: 'utf8' }); } catch { process.exit(0); }
if (!changed.trim()) process.exit(0);

const checks = [];
if (/glasses\/src/.test(changed) && existsSync(`${cwd}/glasses/package.json`))
  checks.push(['typecheck glasses', 'pnpm -C glasses exec tsc --noEmit --incremental']);
if (/backend\//.test(changed) && existsSync(`${cwd}/backend/pyproject.toml`))
  checks.push(['ruff backend', 'uv run --directory backend ruff check --quiet .']);

const errors = [];
for (const [name, cmd] of checks) {
  try { execSync(cmd, { cwd, stdio: 'pipe', timeout: 20000 }); }
  catch (e) {
    if (e.killed) continue; // таймаут — не блокируем
    const out = (e.stdout?.toString() || '') + (e.stderr?.toString() || '');
    errors.push(`${name} упал:\n` + out.split('\n').slice(0, 25).join('\n'));
  }
}
if (errors.length) { console.error(errors.join('\n\n')); process.exit(2); }
process.exit(0);
