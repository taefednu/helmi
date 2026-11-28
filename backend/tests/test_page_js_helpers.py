"""The shared page helpers go()/reload() (BASE_JS) must not be shadowed by a page script.

A local `const go = button` once made «Create agent» throw `go is not a function` after the
agent was already created (29.11 review P0)."""

import re
from pathlib import Path

import nod

_SRC = Path(nod.__file__).parent
_DECL = re.compile(r"\b(?:const|let|var|function)\s+(?:go|reload)\b")


def test_no_page_script_redeclares_go_or_reload() -> None:
    hits: list[str] = []
    for f in sorted(_SRC.glob("*.py")):
        for n, line in enumerate(f.read_text().splitlines(), 1):
            if _DECL.search(line) and not (f.name == "phone_pages.py" and "window.helmi" in line):
                hits.append(f"{f.name}:{n}: {line.strip()}")
    assert hits == []
