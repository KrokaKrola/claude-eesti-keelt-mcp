"""Synonyms whose Russian prompt doesn't say which word is asked for."""
import pytest

from anki_vocab.prompts import check_prompts, senses

LARM = ("Lärm", "шум / гам")


def new(word, ru):
    return {"word": word, "ru": ru}


def test_senses_ignore_hints_and_spelling_variants():
    assert senses("Тёмный (цвет); слепой / мрачный") == {"темный", "слепой", "мрачный"}


def test_shared_meaning_without_a_hint_is_rejected():
    """müra 'шум' was written next to lärm 'шум / гам'."""
    problems, _ = check_prompts([new("müra", "шум")], [LARM])
    assert "lärm 'шум / гам'" in problems[0] and "hint in brackets" in problems[0]
    assert "(не lärm)" in problems[0]


def test_hint_lets_the_word_through_and_points_at_the_old_card():
    problems, warnings = check_prompts([new("müra", "шум (машины, техника)")], [LARM])
    assert problems == [] and "no hint on the card of lärm" in warnings[0]


def test_no_warning_when_both_cards_have_hints():
    carded = [("lärm", "шум, гам (кричат люди)")]
    assert check_prompts([new("müra", "шум (машины, техника)")], carded) == ([], [])


def test_identical_hints_do_not_help():
    problems, _ = check_prompts(
        [new("ettekandja", "официант (в кафе)")], [("kelner", "Официант  (в кафе)")])
    assert problems


def test_synonyms_inside_one_batch_are_caught():
    problems, _ = check_prompts([new("müra", "шум"), new("lärm", "шум, гам")], [])
    assert len(problems) == 2


@pytest.mark.parametrize("carded", [[("Müra", "шум")], [("vaikus", "тишина")], [("x", "")]])
def test_own_card_and_unrelated_words_are_not_rivals(carded):
    assert check_prompts([new("müra", "шум")], carded) == ([], [])
