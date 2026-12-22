"""The list of covered grammar survives between chats."""
import pytest

from anki_vocab import grammar, server


@pytest.fixture(autouse=True)
def grammar_file(tmp_path, monkeypatch):
    path = tmp_path / "covered-grammar.md"
    monkeypatch.setattr(grammar, "GRAMMAR_FILE", path)
    return path


def test_empty_list_keeps_the_base_level():
    assert "nothing listed" in server.grammar_covered()


def test_added_topic_is_there_next_time(grammar_file):
    server.grammar_covered(add=["безличная форма (-takse)"])
    assert "- безличная форма (-takse)" in server.grammar_covered()
    assert grammar_file.read_text(encoding="utf-8").startswith(grammar.TITLE)


def test_same_topic_is_not_added_twice():
    grammar.add(["Кондиционал"])
    assert grammar.add([" кондиционал ", "", "tud-форма", "tud-форма"]) == ["tud-форма"]
    assert grammar.covered() == ["Кондиционал", "tud-форма"]


def test_hand_edits_are_kept(grammar_file):
    grammar_file.write_text("# Моё\n\nзаметка\n* пассив", encoding="utf-8")
    grammar.add(["кондиционал"])
    assert grammar_file.read_text(encoding="utf-8") == "# Моё\n\nзаметка\n* пассив\n- кондиционал\n"
