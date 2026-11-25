#!/usr/bin/env node
// PreToolUse(Bash): блокирует разрушительные и опасные для секретов команды. Exit 2 = команда не выполняется, Claude видит причину.
import { readInput } from './lib.mjs';
const d = readInput();
const cmd = d?.tool_input?.command || '';
// Push — белым списком (решение Илиана 25.11: обычный push сам, после зелёных проверок). Чёрный список флагов
// не годится: git понимает сокращения (`--forc`, `--del`), кластеры (`-uf`), `+ref`, `:ref`, URL вместо remote.
// Подкоманду ищем по токенам сегмента, а не по тексту: `git commit -m "push -f"` — не push.
const PUSH_OK = /^(-u )?(origin( [A-Za-z0-9_][\w.\/-]*(:[A-Za-z0-9_][\w.\/-]*)?)?)?$/;
for (const seg of cmd.split(/[;&|\n()`]/)) {
  const t = seg.trim().split(/\s+/);
  let i = t.findIndex((x) => x === 'git' || x.endsWith('/git'));
  if (i < 0) continue;
  let globals = 0;
  for (i++; i < t.length && t[i].startsWith('-'); i++) { globals++; if (t[i] === '-C' || t[i] === '-c') i++; }
  if (t[i] !== 'push') continue;
  if (globals || !PUSH_OK.test(t.slice(i + 1).join(' '))) {
    console.error(`guard-bash: разрешён только git push [-u] [origin [ветка]]; force, удаление, URL и прочие флаги — спроси Илиана: ${cmd}`);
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
