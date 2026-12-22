"""Grammar the learner has already covered in the course.

A plain list in covered-grammar.md, outside git: the learner edits it by
hand, Claude reads and extends it through the server. The skill can't hold
it — a chat can't change an installed skill, so the news would be forgotten.
"""
from __future__ import annotations

import re

from .config import GRAMMAR_FILE

TITLE = "# Пройденная грамматика"
_ITEM = re.compile(r"^\s*[-*]\s+(.+?)\s*$")


def covered() -> list[str]:
    try:
        text = GRAMMAR_FILE.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    return [m.group(1) for line in text.splitlines() if (m := _ITEM.match(line))]


def add(topics: list[str]) -> list[str]:
    """Append new topics, leaving the learner's own text as is."""
    known = {t.casefold() for t in covered()}
    fresh = []
    for topic in (" ".join(t.split()) for t in topics):
        if topic and topic.casefold() not in known:
            known.add(topic.casefold())
            fresh.append(topic)
    if fresh:
        old = GRAMMAR_FILE.read_text(encoding="utf-8") if GRAMMAR_FILE.exists() else ""
        head = old.rstrip("\n") or f"{TITLE}\n"
        GRAMMAR_FILE.write_text(
            head + "\n" + "".join(f"- {t}\n" for t in fresh), encoding="utf-8"
        )
    return fresh
