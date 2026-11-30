"""Turn untrusted posting text into clean plain text before anything reads it.

Job postings are untrusted input that ends up in an LLM prompt, so we strip hidden
text and invisible characters and drop lines that look like instructions to an AI.
"""

from __future__ import annotations

import html
import re

from bs4 import BeautifulSoup

_INVISIBLE = re.compile("[​-‏‪-‮⁠-⁤﻿­]")
_TAG = re.compile(r"<\s*/?\s*[a-zA-Z][^>]*>")
_HIDDEN_SELECTOR = (
    "[hidden], [aria-hidden='true'], [style*='display:none'], [style*='display: none'], "
    "[style*='visibility:hidden'], [style*='font-size:0'], script, style, noscript"
)
_INJECTION = re.compile(
    r"ignore (all |any )?(the )?(previous|prior|above) (instructions|prompts?)"
    r"|disregard (all |any )?(the )?(previous|prior|above)"
    r"|you are (now )?(an? )?(ai|llm|language model|assistant|chatbot)"
    r"|as an ai( language model)?"
    r"|system prompt"
    r"|new instructions?\s*:"
    r"|<\s*/?\s*(system|assistant)\s*>"
    r"|(^|\s)assistant\s*:"
    r"|override (the )?(rules|instructions)"
    r"|(give|rate|score) (this|the) (job|candidate|posting|role|resume|applicant)[^.\n]{0,40}"
    r"(100|perfect|highest|10/10)",
    re.IGNORECASE,
)


def sanitize(raw: str | None, max_chars: int | None = None) -> tuple[str, list[str]]:
    """Return (clean_text, flags). Flags name anything suspicious that was removed."""
    flags: list[str] = []
    text = raw or ""
    if "&lt;" in text and "<" not in text:
        text = html.unescape(text)  # Greenhouse ships escaped HTML

    if _TAG.search(text):
        soup = BeautifulSoup(text, "html.parser")
        hidden = soup.select(_HIDDEN_SELECTOR)
        visible_hidden = [el for el in hidden if el.name not in ("script", "style", "noscript")]
        if visible_hidden:
            flags.append("hidden_text_removed")
        for el in hidden:
            el.decompose()
        for br in soup.find_all("br"):
            br.replace_with("\n")
        for block in soup.find_all(["p", "div", "li", "h1", "h2", "h3", "h4", "tr"]):
            block.append("\n")
        text = soup.get_text()
    else:
        text = html.unescape(text)

    if _INVISIBLE.search(text):
        flags.append("invisible_chars_removed")
        text = _INVISIBLE.sub("", text)

    kept: list[str] = []
    for line in text.replace("\r", "\n").split("\n"):
        line = " ".join(line.split())
        if not line:
            if kept and kept[-1] != "":
                kept.append("")
            continue
        if _INJECTION.search(line):
            if "instruction_like_line_removed" not in flags:
                flags.append("instruction_like_line_removed")
            continue
        kept.append(line)

    clean = "\n".join(kept).strip()
    if max_chars and len(clean) > max_chars:
        clean = clean[:max_chars].rstrip() + "…"
    return clean, flags
