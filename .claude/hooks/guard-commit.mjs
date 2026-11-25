#!/usr/bin/env node
// PreToolUse(Bash) на `git commit`. Из looks (там адаптировано из Mentorium-Platform: block-foreign-staged + block-secret-in-commit).
// 1) Команда «git add <пути> && git commit», а в индексе уже лежит чужое — оно уедет в твой коммит
//    (параллельные implementer'ы делят один индекс). 2) В добавленных строках — значение, похожее на ключ:
//    ищем форму «имя-с-key/secret/token = длинное значение», а не известные форматы.
import { readFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';

let d; try { d = JSON.parse(readFileSync(0, 'utf8')); } catch { process.exit(0); }
// Тела heredoc не вырезаем: иначе `bash <<EOF … git commit … EOF` прошёл бы мимо проверки.
const cmd = d?.tool_input?.command || '';
if (!/\bgit\s+commit\b/.test(cmd)) process.exit(0);
const cwd = d?.cwd || process.cwd();
// Без шелла: пути из команды идут отдельными аргументами. `diff --no-index` выходит с 1 при отличиях — берём stdout.
const git = (...a) => { try { return execFileSync('git', a, { cwd, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }); } catch (e) { return e.stdout?.toString() ?? ''; } };

if (/\bgit\s+add\b/.test(cmd)) {
  const staged = git('diff', '--cached', '--name-status').trim();
  if (staged) {
    console.error(`guard-commit: в индексе уже лежит то, что эта команда не добавляла — уедет в твой коммит:\n${staged.split('\n').slice(0, 20).join('\n')}\nСвоё — добавь явно в эту же команду; чужое — \`git restore --staged <путь>\`.`);
    process.exit(2);
  }
}

// Секреты: staged-дифф плюс пути из `git add` (на момент хука их ещё нет в индексе).
const paths = [...cmd.matchAll(/\bgit\s+add\s+([^&|;\n]+)/g)].flatMap((m) => m[1].trim().split(/\s+/).filter((p) => !p.startsWith('-')));
let diff = git('diff', '--cached', '-U0', '--no-color');
if (paths.length) {
  diff += git('diff', 'HEAD', '-U0', '--no-color', '--', ...paths);
  for (const f of git('ls-files', '--others', '--exclude-standard', '--', ...paths).split('\n').filter(Boolean))
    diff += git('diff', '--no-index', '-U0', '--no-color', '/dev/null', f);
}
const NAME = /[\w.-]*(api[_-]?key|secret|token|password|passwd|credential|access[_-]?key|private[_-]?key)[\w.-]*/i;
const LINE = new RegExp(String.raw`\b(${NAME.source})\b\s*[:=]\s*["']?([\w\-+/=.~]{20,})["']?`, 'i');
const FAKE = /example|placeholder|changeme|your[_-]?|dummy|sample|fake|xxxx|\.\.\.|<[^>]+>|\$\{|process\.env|import\.meta\.env|config\.|redacted/i;
let file = '';
const hits = [];
for (const l of diff.split('\n')) {
  if (l.startsWith('+++ ')) { file = l.replace(/^\+\+\+ (b\/)?/, ''); continue; }
  if (!l.startsWith('+') || /\.env\.example$/.test(file) || l.length > 4000) continue;
  if (/-----BEGIN [A-Z ]*PRIVATE KEY-----/.test(l)) { hits.push(`${file}: приватный ключ`); continue; }
  const m = LINE.exec(l);
  if (m && !FAKE.test(l) && /\d/.test(m[3] ?? '')) hits.push(`${file}: ${m[1]} = ${m[3].slice(0, 4)}…(${m[3].length} симв.)`);
}
if (hits.length) {
  console.error(`guard-commit: похоже на настоящий ключ, коммит остановлен:\n${[...new Set(hits)].slice(0, 12).join('\n')}\nНастоящий — убери из коммита, значение держи в .env (не коммитится). Пример — перепиши как EXAMPLE / \${VAR}.`);
  process.exit(2);
}
process.exit(0);
