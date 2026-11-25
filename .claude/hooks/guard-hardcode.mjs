#!/usr/bin/env node
// PostToolUse(Edit|Write|MultiEdit): правило «ноль хардкода» для glasses/src и backend/nod. Exit 2 = Claude видит причину и исправляет.
import { readFileSync } from 'node:fs';
import { readInput, editedFile, codeLines, fail } from './lib.mjs';

const f = editedFile(readInput());
if (!f) process.exit(0);
const { abs, rel } = f;
const isTest = /(\.test\.tsx?|\.spec\.tsx?|\/tests?\/|test_[^/]+\.py|_test\.py|conftest\.py)$/.test(rel) || /\/tests?\//.test(rel);
if (isTest) process.exit(0);
const problems = [];

if (/^glasses\/src\/.+\.tsx?$/.test(rel)) {
  const allowEnv = /^glasses\/src\/config\.ts$/.test(rel);
  const allowNet = /^glasses\/src\/api\//.test(rel);
  const allowCopy = /^glasses\/src\/(copy\.ts|mocks\/)/.test(rel);
  const allowTime = /^glasses\/src\/(lib\/clock\.ts|config\.ts|mocks\/)/.test(rel);
  for (const { n, line, skip } of codeLines(readFileSync(abs, 'utf8'), 'ts')) {
    if (skip || line.trim().startsWith('import ')) continue;
    if (!allowEnv && /import\.meta\.env/.test(line)) problems.push(`${n}: import.meta.env — читай настройки только через src/config.ts`);
    if (!allowNet && /\b(fetch\(|new\s+WebSocket\(|XMLHttpRequest)/.test(line)) problems.push(`${n}: сеть вне src/api/ — используй клиент из src/api`);
    if (!allowEnv && /['"`]https?:\/\//.test(line)) problems.push(`${n}: URL в коде — вынеси в config.ts`);
    // ${…} вырезаем: `${copy.root.title}` — это ссылка на copy.ts, а не текст (ложное срабатывание фазы 0).
    if (!allowCopy && /\b(content|itemName)\s*:\s*['"`][^'"`]*[A-Za-zА-Яа-я]{2,}/.test(line.replace(/\$\{[^}]*\}/g, ''))) problems.push(`${n}: текст экрана в коде — только через src/copy.ts`);
    if (!allowTime && /new Date\(\s*\)|Date\.now\(\)/.test(line)) problems.push(`${n}: текущее время — используй clock из src/lib/clock.ts (в mock это config.demoNow)`);
    // Строки очков (в т.ч. русские) — только copy.ts. backend не трогаем: промпты агента там на русском по замыслу (из looks).
    if (!allowCopy && /['"`][^'"`]*[А-Яа-яЁё][^'"`]*['"`]/.test(line)) problems.push(`${n}: русский текст в коде — строки очков только в src/copy.ts`);
    if (/:\s*any\b|as\s+any\b|<any>/.test(line)) problems.push(`${n}: any запрещён — задай тип`);
  }
}

if (/^backend\/nod\/.+\.py$/.test(rel)) {
  const allowEnv = /^backend\/nod\/settings\.py$/.test(rel);
  const allowPrint = /^backend\/nod\/(tg_login|google_login|cli)\.py$/.test(rel);
  for (const { n, line, skip } of codeLines(readFileSync(abs, 'utf8'), 'py')) {
    if (skip) continue;
    if (!allowEnv && /\bos\.(environ|getenv)\b/.test(line)) problems.push(`${n}: os.environ/getenv — настройки только через nod/settings.py`);
    if (!allowEnv && /['"]claude-(opus|sonnet|haiku|fable)[\w.-]*['"]/.test(line)) problems.push(`${n}: ID модели в коде — вынеси в settings.py`);
    if (!allowPrint && /^\s*print\(/.test(line)) problems.push(`${n}: print — используй logging (и без текстов переписки)`);
    if (/logger?\.\w+\(.*\b(message\.text|msg\.text|\.raw_text|transcript)\b/.test(line)) problems.push(`${n}: текст переписки в лог — логируй id и длину`);
  }
}

if (problems.length) fail('guard-hardcode', rel, problems, 'Правило CLAUDE.md «ноль хардкода». Исправь, если это не ложное срабатывание (тогда объясни в ответе).');
process.exit(0);
