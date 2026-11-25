#!/usr/bin/env node
// PostToolUse(Edit|Write|MultiEdit): ловит ключи и токены в любом записанном файле (кроме самих .env).
import { readFileSync } from 'node:fs';
import { readInput, editedFile, fail } from './lib.mjs';

const f = editedFile(readInput());
if (!f) process.exit(0);
const { abs, rel } = f;
if (/(^|\/)\.env(\.[\w-]+)?$/.test(rel) && !/\.env\.example$/.test(rel)) process.exit(0);
let src; try { src = readFileSync(abs, 'utf8'); } catch { process.exit(0); }
const patterns = [
  [/sk-ant-[A-Za-z0-9_-]{20,}/, 'ключ Anthropic'],
  [/\bsk-(proj-)?[A-Za-z0-9_-]{32,}/, 'ключ OpenAI-подобный'],
  [/\bgsk_[A-Za-z0-9]{20,}/, 'ключ Groq'],
  [/\bAIza[0-9A-Za-z_-]{30,}/, 'ключ Google'],
  [/api_hash\s*[=:]\s*['"]?[0-9a-f]{32}/i, 'Telegram api_hash'],
  [/\b\d{8,10}:[A-Za-z0-9_-]{35}\b/, 'токен Telegram-бота'],
  [/"client_secret"\s*:\s*"[^"]{8,}"/, 'Google client_secret'],
  [/-----BEGIN [A-Z ]*PRIVATE KEY-----/, 'приватный ключ'],
  [/\b1[A-Za-z0-9_-]{200,}={0,2}\b/, 'похоже на строку сессии Telethon'],
];
const problems = patterns.filter(([re]) => re.test(src)).map(([, what]) => `найден ${what}`);
if (problems.length) fail('guard-secrets', rel, problems, 'Секреты только в backend/.env (не в коде, не в docs, не в плагине). Убери значение и подставь чтение из настроек.');
process.exit(0);
