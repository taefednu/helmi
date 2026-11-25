#!/usr/bin/env node
// PreToolUse(Bash): блокирует разрушительные и опасные для секретов команды. Exit 2 = команда не выполняется, Claude видит причину.
import { readInput } from './lib.mjs';
const d = readInput();
const cmd = d?.tool_input?.command || '';
const rules = [
  // [^;&|\n]* — флаг ищем в той же команде: `git push … ; pkill -f x` не должен считаться force push.
  // `git\b.*\bpush` — допускает глобальные опции (`git -C x push`); `-\w*f` — кластеры (`-uf`); ['"]? — кавычки вокруг refspec.
  [/\bgit\b[^;&|\n]*\bpush\b[^;&|\n]*(--force|\s-\w*f|\s['"]?\+\S)/, 'force push запрещён'],
  // Обычный push разрешён (решение Илиана 25.11) — только после зелёных проверок; удаление веток на remote — нет.
  // Push по URL/пути вместо имени remote — тоже спросить: уводит код в чужой репозиторий.
  [/\bgit\b[^;&|\n]*\bpush\b[^;&|\n]*(\s--delete\b|\s-\w*d|\s['"]?:\S|--mirror|--prune|\s['"]?(https?:|git@|ssh:|file:|\.{0,2}\/))/, 'push с удалением на remote или по URL — спроси Илиана'],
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
