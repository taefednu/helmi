#!/usr/bin/env node
// PostToolUse(Edit|Write|MultiEdit): главный инвариант Nod — запись во внешний мир только из executor после approve.
import { readFileSync } from 'node:fs';
import { readInput, editedFile, codeLines, fail } from './lib.mjs';

const f = editedFile(readInput());
if (!f) process.exit(0);
const { abs, rel } = f;
if (!/^backend\/.+\.py$/.test(rel) || /\/tests?\//.test(rel) || /test_[^/]+\.py$/.test(rel)) process.exit(0);

const writeCalls = /\b(send_message|send_file|forward_messages|edit_message|delete_messages|send_read_acknowledge)\s*\(|\.events\(\)\s*\.\s*(insert|update|delete|patch)\s*\(/;
const allowWrite = /^backend\/nod\/(executor\.py|adapters\/)/.test(rel);
const isAgent = /^backend\/nod\/agent\//.test(rel);
const problems = [];

for (const { n, line, skip } of codeLines(readFileSync(abs, 'utf8'), 'py')) {
  if (skip) continue;
  if (!allowWrite && writeCalls.test(line)) problems.push(`${n}: запись во внешний мир вне executor/adapters`);
  if (isAgent && /\b(executor|execute_card|TelegramPort|CalendarPort)\b/.test(line) && !/read|Read/.test(line))
    problems.push(`${n}: агент обращается к исполнителю или портам записи — агент только предлагает (propose_*)`);
}
if (problems.length) fail('guard-invariants', rel, problems, 'Инвариант CLAUDE.md: агент ничего не отправляет сам; запись — только backend/nod/executor.py для карточки approved.');
process.exit(0);
