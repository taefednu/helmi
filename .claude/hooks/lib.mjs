// Общие утилиты хуков Nod. Хуки пишем на Node, чтобы работали и на Windows, и на macOS/Linux.
import { readFileSync, existsSync } from 'node:fs';
import { relative } from 'node:path';

export function readInput() {
  try { return JSON.parse(readFileSync(0, 'utf8')); } catch { return null; }
}

export function root() {
  return process.env.CLAUDE_PROJECT_DIR || process.cwd();
}

/** Путь файла из PostToolUse(Edit|Write|MultiEdit) относительно корня, со слешами `/`. */
export function editedFile(data) {
  const file = data?.tool_input?.file_path || data?.tool_input?.path;
  if (!file || !existsSync(file)) return null;
  return { abs: file, rel: relative(root(), file).replaceAll('\\', '/') };
}

/** Строки кода без комментариев (грубо: // и # и строки-комментарии блоков). */
export function codeLines(src, lang) {
  return src.split('\n').map((line, i) => {
    const t = line.trim();
    const isComment = lang === 'py'
      ? t.startsWith('#')
      : t.startsWith('//') || t.startsWith('*') || t.startsWith('/*');
    return { n: i + 1, line, skip: isComment || t === '' };
  });
}

export function fail(hook, rel, problems, rule) {
  console.error(`${hook}: ${rel}\n` + problems.slice(0, 15).map((p) => '  - ' + p).join('\n') +
    (problems.length > 15 ? `\n  …и ещё ${problems.length - 15}` : '') + `\n${rule}`);
  process.exit(2);
}
