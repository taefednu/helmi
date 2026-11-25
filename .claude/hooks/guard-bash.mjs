#!/usr/bin/env node
// PreToolUse(Bash): блокирует разрушительные и опасные для секретов команды. Exit 2 = команда не выполняется, Claude видит причину.
import { readInput } from './lib.mjs';
const d = readInput();
const cmd = d?.tool_input?.command || '';
// Push — белым списком (решение Илиана 25.11: обычный push сам, после зелёных проверок). Чёрный список флагов
// не годится: git понимает сокращения (`--forc`, `--del`), кластеры (`-uf`), `+ref`, `:ref`, URL вместо remote.
// Закрыто по умолчанию: сегмент со словом push и git пропускается, только если это простой `git push` из белого
// списка или обычная git-команда (commit/log/…), где push — лишь слово в тексте. Кавычки и `\` снимаем до разбора
// (`"git" push`, `g\it push`). Переменные (`$G push`) хук не видит — он страховка, не граница; граница — защита
// веток на remote (см. open-questions).
const PUSH_OK = /^(-u )?(origin( [A-Za-z0-9_][\w.\/-]*(:[A-Za-z0-9_][\w.\/-]*)?)?)?$/;
const SAFE_SUB = new Set(['commit', 'log', 'show', 'tag', 'status', 'diff', 'add', 'grep']);
const isGit = (x) => x === 'git' || x.endsWith('/git');
// `\` + перевод строки — продолжение команды: склеиваем до разбора, иначе `main \⏎--force` уходит в другой сегмент.
for (const seg of cmd.replace(/\\\r?\n/g, ' ').replace(/['"\\]/g, '').split(/[;&|\n()`]/)) {
  if (!/\bpush\b/.test(seg)) continue;
  const t = seg.trim().split(/\s+/);
  if (!t.some(isGit)) continue;
  let ok = false;
  if (isGit(t[0])) {
    let i = 1, globals = 0;
    for (; i < t.length && t[i].startsWith('-'); i++) { globals++; if (t[i] === '-C' || t[i] === '-c') i++; }
    const rest = t.slice(i + 1);
    if (t[i] === 'push') ok = !globals && PUSH_OK.test(rest.join(' '));
    else ok = SAFE_SUB.has(t[i] ?? '') && !rest.some(isGit);
  }
  if (!ok) {
    console.error(`guard-bash: разрешён только git push [-u] [origin [ветка]]; force, удаление, URL, флаги и обёртки — спроси Илиана: ${cmd}`);
    process.exit(2);
  }
}
const rules = [
  [/git\s+reset\s+--hard/, 'reset --hard уничтожает работу — спроси Илиана'],
  [/git\s+clean\s+-[a-z]*f/, 'git clean -f удаляет файлы — спроси Илиана'],
  [/rm\s+-[a-z]*r[a-z]*\s+(\/|~|\.\s*$|\*|docs\b|\.claude\b)/, 'удаление корня, docs или .claude запрещено'],
  // grep/rg/sed тоже читают файл (из looks). (?<![\w.]) — перед .env не буква и не точка: пропускает
  // `grep import.meta.env src` и `rg process.env` (ложные срабатывания фазы 0), но ловит `<.env`, `{.env,}`, `(.env`.
  // (?![\w-]) не ловит config.environment.ts.
  [/\b(cat|less|more|head|tail|type|grep|rg|sed|awk|cut|od|xxd|bat|Get-Content)\s+[^|;&]*((?<![\w.])\.env(?!\.example\b)(?![\w-])|\.session\b|secrets[\/\\])/i, 'читать .env, *.session и secrets/ нельзя'],
  // find -delete / -exec под разрешением Bash(find:*) — это удаление и произвольная команда без вопроса.
  [/\bfind\b[^;&|\n]*\s-(delete|exec|execdir|ok)\b/, 'find с -delete/-exec — удаление или произвольная команда; сделай отдельной явной командой'],
  // pkill -f X находит и свою же оболочку (её строка содержит X) и убивает её (из Mentorium, block-pkill-self).
  [/(^|[;&|(\n]\s*)(sudo\s+)?pkill\s+(-\w+\s+)*-\w*f\w*\s+(?![^;&|\n]*\[)/, 'pkill -f убьёт свою оболочку — образец с классом символов (pkill -f \'[v]ite\') или kill <pid>'],
  [/git\s+add\s+[^;&|]*(\.env(?!\.example)|\.session\b|secrets[\/\\]|google_token|client_secret)/, 'секреты в git не добавляем'],
  // printenv — в любой форме; env — без аргументов (дамп всего окружения), в т.ч. `sudo env`, `/usr/bin/env`,
  // `env | grep`, `$(env)`, на новой строке. (?<![\w.-]) не ловит `cat x.env`, `process.env`; `env FOO=1 cmd` не печатает.
  [/(?<![\w.-])printenv\b|(?<![\w.-])env(?=[ \t]*($|[;&|)`<>]|-0\b))/m, 'не выводи секреты из окружения'],
  // Другие дампы окружения. Хук — страховка от ошибки агента, не граница безопасности: список по тексту команды полным не будет.
  [/\bexport\s+-p\b|\bdeclare\s+-\w*[xp]|(^|[;&|(`]\s*)set\s*($|[;&|)`<>])|\/proc\/[^\s]*\/environ/m, 'не выводи секреты из окружения'],
  [/echo\s+\$\{?[A-Z_]*(KEY|TOKEN|HASH|SECRET)/, 'не выводи секреты из окружения'],
];
for (const [re, why] of rules) if (re.test(cmd)) { console.error(`guard-bash: ${why}: ${cmd}`); process.exit(2); }
process.exit(0);
