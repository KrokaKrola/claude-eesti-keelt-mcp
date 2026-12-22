"""Russian prompts that don't tell synonyms apart.

The RU→ET card shows only the Russian field. With 'шум / гам' on lärm and
'шум' on müra the learner can't know which one is asked for, and a correct
synonym counts as a mistake.
"""
from __future__ import annotations

import re

_BRACKETS = re.compile(r"\([^)]*\)")


def _plain(ru: str) -> str:
    return re.sub(r"\s+", " ", ru.lower().replace("ё", "е")).strip()


def senses(ru: str) -> set[str]:
    """'Шум / гам (людской)' → {'шум', 'гам'}: hints are not meanings."""
    parts = re.split(r"[,;/]", _BRACKETS.sub("", _plain(ru)))
    return {p.strip() for p in parts if p.strip()}


def has_hint(ru: str) -> bool:
    return bool(_BRACKETS.search(ru))


def check_prompts(
    words: list[dict], carded: list[tuple[str, str]]
) -> tuple[list[str], list[str]]:
    """(rejections, warnings) for new prompts against (word, ru) of the cards.

    A shared meaning is fine once a hint in brackets tells the words apart.
    The same goes for two words of one batch.
    """
    problems: list[str] = []
    warnings: list[str] = []
    for w in words:
        word, ru = w["word"].strip().lower(), w["ru"]
        others = dict.fromkeys(
            [(o.strip().lower(), o_ru) for o, o_ru in carded]
            + [(o["word"].strip().lower(), o["ru"]) for o in words]
        )
        rivals = [
            (o, o_ru) for o, o_ru in others if o != word and senses(ru) & senses(o_ru)
        ]
        if not rivals:
            continue
        listed = ", ".join(f"{o} '{o_ru}'" for o, o_ru in rivals)
        same = any(_plain(ru) == _plain(o_ru) for _, o_ru in rivals)
        if same or not has_hint(ru):
            problems.append(
                f"{word}: the prompt '{ru}' also fits {listed} — add its own "
                "hint in brackets to ru: when this word is used, or for full "
                f"synonyms '(не {rivals[0][0]})'"
            )
        elif bare := [o for o, o_ru in rivals if not has_hint(o_ru)]:
            warnings.append(
                f"{word}: shares a meaning with {listed}; no hint on the card of "
                f"{', '.join(bare)} — offer the learner to add one"
            )
    return problems, warnings
