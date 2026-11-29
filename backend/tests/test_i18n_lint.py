# ruff: noqa: RUF001  # Cyrillic range for the check
"""F33 literal linter: user-facing text lives in locale keys (phrases.py, phone_text.py, the
module dictionaries `_T`...), never as bare literals in modules (docs/product/i18n.md section 4)."""

import ast
import re
from pathlib import Path

NOD = Path(__file__).resolve().parent.parent / "nod"

# Whole files: the locale dictionaries themselves; mcp.py speaks the MCP protocol to external AI
# clients (English tool descriptions and JSON-RPC errors), it has no UI.
ALLOW_FILES = {"phrases.py", "phone_text.py", "mcp.py"}
# Single developer-facing strings: (file, literal start).
ALLOW_LITERALS = {("replay.py", "invalid JSON (")}  # scenario-file error for the replay CLI
# Locale dictionaries are found by SHAPE: any dict keyed exactly {"en", "ru"} (PHRASES, TEXT, the
# module `_T`, `_COPY`, `_SEND_*` ...). Everything below is the explicit exception list.
# Constants skipped by name suffix: model prompts, CSS/JS code, the SQL schema.
ALLOW_SUFFIXES = ("_PROMPT", "_SYSTEM", "_CSS", "_JS", "_SQL", "SCHEMA")
# Constants skipped by name, each with its reason.
ALLOW_NAMES = {
    "FAVICON",  # data: URI
    "CALENDAR_TARGET",  # product name "Google Calendar" on the receipt
    "_NO_MEMORY",  # tool result, read by the model
    "VOICE_LOST",  # placeholder in the agent's input, read by the model
    "_LETTERS",  # regex: Latin + Cyrillic letters
    "_LAT",  # groups.py: Cyrillic -> Latin table for matching names, not UI text
    "PHOTO_UNAVAILABLE",  # machine error message: the code goes to the glasses,
    "SPLIT_UNAVAILABLE",  # the message is for developers
}
# Calls whose arguments are not UI text.
LOG_ROOTS = {"log", "logger", "logging"}  # logs are English, no user text
SQL_METHODS = {"execute", "executemany", "executescript"}  # SQL strings
MODEL_CALLS = {"Tool", "ToolOutput"}  # tool descriptions and results are read by the model
CLI_CALLS = {"print", "_out"}  # developer CLI output (tg_login, stt_bench)
# machine error codes: call -> index of the message argument. The glasses and the phone map the
# code to their own text; the message is for developers.
MACHINE_ARGS = {"_err": 2, "error": 1}
MACHINE_KEYS = {"message"}  # {"code": ..., "message": ...}
# Directories that are not UI: the adapters talk to Telegram/Google and carry developer errors.
ALLOW_DIRS = {"agent", "adapters"}

CYR = re.compile("[А-Яа-яЁё]")
TWO_WORDS = re.compile(r"[A-Za-z]+\s+[A-Za-z]+")
TAG = re.compile(r"<[^<>]*(?:>|$)|^[^<>]*>", re.S)  # whole tags and cut-off tag edges
SQL = re.compile(r"\b(?:SELECT|FROM|WHERE|ORDER BY|JOIN|LIMIT|VALUES|AND|OR)\b")  # never UI text
SCRIPT = re.compile(r"<script[^>]*>(.*?)(?:</script>|$)", re.S)  # JS: only its quoted strings
QUOTED = re.compile(r"\"[^\"\n]*\"|'[^'\n]*'|`[^`]*`")
CODE_TUPLE = re.compile(r"[a-z]+(?:_[a-z]+)*")  # ("bad_request", "message") pairs


def is_ui_text(s: str, cyr_only: bool = False) -> bool:
    """HTML tags are markup, not text: strip them, then look at what is left."""
    s = SCRIPT.sub(lambda m: "|".join(QUOTED.findall(m[1])), s)
    s = TAG.sub(" ", s)
    if CYR.search(s):
        return True
    return not cyr_only and not SQL.search(s) and bool(TWO_WORDS.search(s))


def _root(node: ast.expr) -> str:
    while isinstance(node, ast.Attribute):
        node = node.value
    return node.id if isinstance(node, ast.Name) else ""


class _Finder(ast.NodeVisitor):
    def __init__(self) -> None:
        self.hits: list[tuple[int, str]] = []
        self.cyr_only = False

    def _skip_assign(self, targets: list[ast.expr]) -> bool:
        for t in targets:
            if isinstance(t, ast.Name) and (t.id in ALLOW_NAMES or t.id.endswith(ALLOW_SUFFIXES)):
                return True
        return False

    def visit_Assign(self, node: ast.Assign) -> None:
        if not self._skip_assign(node.targets):
            self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if not self._skip_assign([node.target]):
            self.generic_visit(node)

    def visit_Expr(self, node: ast.Expr) -> None:  # docstrings and bare strings
        if not isinstance(node.value, ast.Constant):
            self.generic_visit(node)

    def visit_Subscript(self, node: ast.Subscript) -> None:  # d["key"], Literal["a b"]
        self.visit(node.value)

    def visit_Dict(self, node: ast.Dict) -> None:  # keys are identifiers, values are checked
        keys = [k.value for k in node.keys if isinstance(k, ast.Constant)]
        if set(keys) == {"en", "ru"}:  # a locale dictionary by shape
            return
        for k, v in zip(node.keys, node.values, strict=True):
            if not (isinstance(k, ast.Constant) and k.value in MACHINE_KEYS):
                self.visit(v)

    def visit_Tuple(self, node: ast.Tuple) -> None:  # ("bad_request", "message")
        first = node.elts[0] if len(node.elts) == 2 else None
        if isinstance(first, ast.Constant) and CODE_TUPLE.fullmatch(str(first.value)):
            return
        self.generic_visit(node)

    def visit_Raise(self, node: ast.Raise) -> None:  # developer messages: English only
        was, self.cyr_only = self.cyr_only, True
        self.generic_visit(node)
        self.cyr_only = was

    def visit_Call(self, node: ast.Call) -> None:
        f = node.func
        if isinstance(f, ast.Attribute) and (_root(f) in LOG_ROOTS or f.attr in SQL_METHODS):
            return
        name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
        if name in MODEL_CALLS | CLI_CALLS:
            return
        self.visit(f)
        skip = MACHINE_ARGS.get(name)
        for i, a in enumerate(node.args):
            if i != skip:
                self.visit(a)
        for k in node.keywords:
            self.visit(k.value)

    def visit_Constant(self, node: ast.Constant) -> None:
        if isinstance(node.value, str) and is_ui_text(node.value, self.cyr_only):
            self.hits.append((node.lineno, node.value[:15]))


def find_literals(source: str) -> list[tuple[int, str]]:
    finder = _Finder()
    finder.visit(ast.parse(source))
    return finder.hits


def test_no_bare_ui_literals() -> None:
    bad: list[str] = []
    for p in sorted(NOD.rglob("*.py")):
        if p.name in ALLOW_FILES or ALLOW_DIRS & set(p.relative_to(NOD).parts[:-1]):
            continue
        bad += [
            f"{p.relative_to(NOD)}:{n}: {s!r}"
            for n, s in find_literals(p.read_text())
            if (p.name, s) not in ALLOW_LITERALS
        ]
    assert not bad, "bare UI text, move to a locale key:\n" + "\n".join(bad)


def test_linter_catches_html_and_cyrillic() -> None:
    assert find_literals('HTMLResponse("<p>Привет</p>")')
    assert find_literals('x = f"Sent to {a}"')
    assert find_literals('log.info("two words here")') == []
    assert find_literals('"""docstring with words"""\nx = 1') == []
    assert find_literals('_T = {"en": {"a": "two words"}, "ru": {"a": "два слова"}}') == []
    assert find_literals('_err(404, "bad_request", "wrong code")') == []
