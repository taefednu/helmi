"""F33 language helpers. The code lives in nod/agent/lang.py: the linter exempts that directory
for model-prompt text and detector word lists."""

from nod.agent.lang import LangCtx, detect_lang, input_lang, lang_rules, reader_langs_default

__all__ = ["LangCtx", "detect_lang", "input_lang", "lang_rules", "reader_langs_default"]
