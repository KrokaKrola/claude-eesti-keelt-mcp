"""Smoke tests for the server itself.

Previously no test imported server.py, so an indentation typo made it
all the way to Claude Desktop and crashed it on startup.

Tests run on their own empty index: touching the real one is not allowed —
the server running in Desktop is rebuilding it at the same time.
"""
import pytest

from anki_vocab import config, index, server

TOOLS = ["vocab_check", "vocab_pool", "text_check", "word_forms", "topic_state"]


@pytest.fixture(autouse=True)
def isolated_index(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "INDEX", tmp_path / "vocab.sqlite")
    monkeypatch.setattr(server, "ensure_fresh", lambda con, **_: False)
    monkeypatch.setattr(server, "_con", None)
    monkeypatch.setattr(server, "_vocab", None)
    yield
    if server._con is not None:
        server._con.close()


def test_module_registers_every_tool():
    for name in TOOLS:
        assert callable(getattr(server, name)), f"tool {name} is not defined"


@pytest.mark.parametrize(
    "name,kwargs",
    [
        ("vocab_check", {"words": ["jõgi", "xyzzy"]}),
        ("vocab_pool", {"level": "a2"}),
        ("vocab_pool", {"topics": ["nonexistent"]}),
        ("vocab_pool", {"limit": 5}),
        ("text_check", {"sentences": ["Ma lähen koju."], "targets": ["minema"]}),
        ("word_forms", {"word": "xyzzy"}),
        ("topic_state", {"topic": "no such topic"}),
    ],
)
def test_tool_runs_and_returns_text(name, kwargs):
    """Call exactly the way the SDK does — keyword arguments only."""
    out = getattr(server, name)(**kwargs)
    assert isinstance(out, str) and out


def test_index_is_not_opened_until_a_tool_is_called():
    assert server._con is None, "opening the index on import breaks isolation"
    server.vocab_check(words=["x"])
    assert server._con is not None


def test_phrasal_verb_form_is_found_in_its_example():
    """'saan teada' stands verbatim in the example, yet the check on 01.10
    claimed the form wasn't there: the phrase was parsed as one word."""
    from anki_vocab.query import Vocab
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    check = server._form_in_example(Vocab(con))
    assert check("saan teada", "Ma saan teada homme.")
    assert check("teada saama", "Ta tuli hinda teada saama.")
    assert check("teada saada", "Ma tahan seda kiiresti teada.") is False


# --- topic_write refuses what it can't vouch for ---------------------------

SAMMAL = {
    "word": "sammal", "pos": "существительное", "ru": "мох",
    "forms": ["Sammal", "sambla", "sammalt", "samblaid"],
    "ex": [["Sammal on pehme.", "Мох мягкий."],
           ["Suur kivi oli sambla all.", "Большой камень был подо мхом."],
           ["Lapsed korjasid sammalt.", "Дети собирали мох."]],
    "sentence": ["Koer magas pehmel samblal.", "Собака спала на мягком мху."],
}
SAMMAL_EKI = [{"word": "sammal", "word_class": "noomen", "forms": {
    "SgN": ["sammal"], "SgG": ["sambla"], "SgP": ["sammalt"], "PlP": ["samblaid"]}}]
FOTOKAS_EKI = [{"word": "fotokas", "word_class": "noomen", "forms": {"SgP": ["fotokat"]}}]


@pytest.fixture
def eki(monkeypatch):
    entries = {"sammal": SAMMAL_EKI, "fotokas": FOTOKAS_EKI}
    monkeypatch.setattr(server.ekilex, "api_key", lambda: "k")
    monkeypatch.setattr(server.ekilex, "fetch", lambda word, key: entries.get(word, []))
    return entries


@pytest.fixture
def anki_calls(monkeypatch):
    from anki_vocab import write

    calls = []

    def fake(tool, args, timeout=60.0):
        calls.append(tool)
        raise write.AnkiError("test add-on")

    monkeypatch.setattr(write, "call", fake)
    return calls


def write_words(*words, **kw):
    return server.topic_write(topic="99. Test", words=list(words), **kw)


def test_correct_word_passes_the_checks(eki, anki_calls):
    assert "dry run" in write_words(SAMMAL, dry_run=True)
    write_words(SAMMAL)
    assert anki_calls


def test_unavailable_dictionary_stops_the_write(monkeypatch, anki_calls):
    monkeypatch.setattr(server.ekilex, "api_key", lambda: "k")

    def offline(word, key):
        raise server.ekilex.EkilexError("Ekilex unreachable: offline")

    monkeypatch.setattr(server.ekilex, "fetch", offline)
    out = write_words(SAMMAL)
    assert out.startswith("nothing written") and "Ekilex unreachable: offline" in out
    assert anki_calls == []


def test_missing_key_stops_the_write(monkeypatch, anki_calls):
    monkeypatch.setattr(server.ekilex, "api_key", lambda: None)
    out = write_words(SAMMAL)
    assert out.startswith("nothing written") and "no Ekilex API key" in out
    assert anki_calls == []


def test_typo_in_the_sentence_stops_the_write(eki, anki_calls):
    """20.10: 'samla' and 'samlal' passed as new words and reached the deck."""
    out = write_words({**SAMMAL, "sentence": ["Koer magas pehmel samlal.", "…"]})
    assert out.startswith("nothing written") and "'samlal'" in out
    assert anki_calls == []


def test_misspelt_invariant_word_is_rejected(eki, anki_calls):
    niiet = {"word": "niiet", "pos": "союз", "ru": "так что", "forms": ["niiet"],
             "ex": [["Niiet me alustame.", "Так что начинаем."]],
             "sentence": ["Niiet asi on selge.", "Так что дело ясно."]}
    out = write_words(niiet)
    assert "niiet: likely typo" in out and anki_calls == []


def test_word_only_eki_knows_is_not_a_typo(eki):
    out = write_words({**SAMMAL, "sentence": ["Mul on uus fotokas.", "…"]}, dry_run=True)
    assert "dry run" in out


def test_name_inside_a_sentence_is_not_a_typo(eki):
    out = write_words({**SAMMAL, "sentence": ["Me vaatame Netflixi.", "…"]}, dry_run=True)
    assert "dry run" in out


def test_typo_already_on_a_card_is_still_a_typo(eki, anki_calls):
    server.vocab_check(words=["x"])  # opens the index
    server._con.execute(
        "insert into lemma (lemma, topics, forms, n_notes, n_word_notes)"
        " values ('samlal', '[]', '[]', 1, 1)"
    )
    out = write_words({**SAMMAL, "sentence": ["Koer magas pehmel samlal.", "…"]})
    assert "'samlal'" in out and anki_calls == []


# --- a word in no dictionary goes in only on the learner's word -------------

RARE = {
    "word": "krõbuskikas", "pos": "существительное", "ru": "хрустяшка",
    "forms": ["Krõbuskikas", "krõbuskika", "krõbuskikat"],
    "ex": [["See on krõbuskikas.", "Это хрустяшка."],
           ["Krõbuskika hind on kõrge.", "Цена хрустяшки высокая."],
           ["Ma ostan krõbuskikat.", "Я покупаю хрустяшку."]],
    "sentence": ["Uus krõbuskikas on kallis.", "Новая хрустяшка дорогая."],
}


def test_unlisted_word_is_returned_as_a_question(eki, anki_calls):
    out = write_words(SAMMAL, RARE)
    assert "in no dictionary: krõbuskikas." in out
    assert "ask the learner" in out and "confirmed_words" in out
    assert anki_calls == []


def test_confirmed_word_is_written_and_marked_unchecked(eki, anki_calls):
    out = write_words(RARE, confirmed_words=["Krõbuskikas"], dry_run=True)
    assert "dry run" in out and "NOT checked: krõbuskikas" in out
    write_words(RARE, confirmed_words=["krõbuskikas"])
    assert anki_calls


def test_confirmation_covers_only_the_named_word(eki, anki_calls):
    typo = {**SAMMAL, "sentence": ["Koer magas pehmel samlal.", "…"]}
    out = write_words(RARE, typo, confirmed_words=["krõbuskikas"])
    assert "in no dictionary: samlal." in out and anki_calls == []


def test_confirmation_does_not_override_eki_forms(eki, anki_calls):
    wrong = {**SAMMAL, "forms": ["Sammal", "samla", "sammalt", "samblaid"]}
    out = write_words(wrong, confirmed_words=["sammal", "samla"])
    assert "the dictionary has sambla" in out and anki_calls == []


def test_confirmation_does_not_replace_an_unavailable_dictionary(monkeypatch, anki_calls):
    monkeypatch.setattr(server.ekilex, "api_key", lambda: None)
    out = write_words(RARE, confirmed_words=["krõbuskikas"])
    assert "EKI dictionary is unavailable" in out and anki_calls == []


def test_no_question_when_every_word_is_known(eki):
    out = write_words(SAMMAL, dry_run=True)
    assert "confirmed" not in out and "NOT checked" not in out


# --- nouns EKI gives no forms for -------------------------------------------

def noun(word, gen, part, plural, **extra):
    return [{"word": word, "word_class": "noomen", "forms": {
        "SgN": [word], "SgG": [gen], "SgP": [part], "PlP": [plural],
        **{code: [v] for code, v in extra.items()}}}]


BARE = {
    "kokakool": [{"word": "kokakool", "word_class": "", "forms": {}}],
    "kindad": [{"word": "kindad", "word_class": "", "forms": {}}],
    "põhjuseta": [{"word": "põhjuseta", "word_class": "", "forms": {}}],
    "kool": noun("kool", "kooli", "kooli", "koole"),
    "album": noun("album", "albumi", "albumit", "albumeid"),
    "baleriina": noun("baleriina", "baleriina", "baleriinat", "baleriinasid",
                      PlN="baleriinad", PlG="baleriinade"),
    "kinnas": noun("kinnas", "kinda", "kinnast", "kindaid", PlN="kindad", PlG="kinnaste"),
}


def card(word, *forms):
    return {**SAMMAL, "word": word, "ru": word, "forms": list(forms)}


@pytest.mark.parametrize("good", [
    card("kokakool", "Kokakool", "kokakooli", "kokakooli", "kokakoole"),
    card("koolialbum", "Koolialbum", "koolialbumi", "koolialbumit", "koolialbumeid"),
    card("kindad", "Kindad", "kinnaste", "kindaid"),
    card("baleriinad", "Baleriinad", "baleriinade", "baleriinasid"),
])
def test_right_forms_of_an_unlisted_noun_pass(eki, good):
    eki.update(BARE)
    out = write_words(good, dry_run=True)
    assert "dry run" in out and "not verified" not in out


@pytest.mark.parametrize("bad,base,right", [
    (card("kokakool", "Kokakool", "kokakoolu", "kokakooli"), "kool", "kokakooli"),
    (card("koolialbum", "Koolialbum", "koolialbumi", "koolialbumi"), "album", "koolialbumit"),
    (card("kindad", "Kindad", "kindade", "kindaid"), "kinnas", "kinnaste"),
    (card("baleriinad", "Baleriinad", "baleriinade", "baleriinaid"), "baleriina", "baleriinasid"),
])
def test_wrong_forms_of_an_unlisted_noun_are_rejected(eki, anki_calls, bad, base, right):
    eki.update(BARE)
    out = write_words(bad)
    assert f"declines like {base}: {right}" in out and anki_calls == []


def test_word_paradigm_borrows_forms_and_says_so(eki):
    eki.update(BARE)
    out = server.word_paradigm(words=["kokakool", "kindad", "põhjuseta"])
    assert "kokakool / kokakooli / kokakooli — send these 3" in out
    assert "taken from kool" in out and "taken from kinnas" in out
    assert "kindad / kinnaste" in out
    assert "põhjuseta — in EKI, but without forms" in out


def test_synonym_prompt_stops_the_write(eki, anki_calls):
    server.vocab_check(words=["x"])  # opens the index
    server._con.execute(
        "insert into entry (note_id, notetype, deck, topics, ru, headword, et_raw,"
        " examples, is_phrase, mod) values"
        " (1, 'Estonian 3 Forms', 'd', '[]', 'мох / лишайник', 'Samblik', '', '[]', 0, 0)"
    )
    out = write_words(SAMMAL)
    assert "also fits samblik 'мох / лишайник'" in out and anki_calls == []
    assert "dry run" in write_words({**SAMMAL, "ru": "мох (в лесу)"}, dry_run=True)


def test_word_paradigm_shows_what_a_compound_is_made_of(eki):
    eki.update(BARE)
    out = server.word_paradigm(words=["koolialbum", "sammal"])
    assert "made of: kool ✗ + album ✗" in out
    assert out.count("made of") == 1


def test_topic_write_without_examples(eki, monkeypatch):
    monkeypatch.setattr(server, "EXAMPLES", False)
    word = {k: v for k, v in SAMMAL.items() if k != "ex"}
    assert "dry run" in write_words(word, dry_run=True)


def test_word_paradigm_does_not_push_the_partitive_plural(eki):
    out = server.word_paradigm(words=["sammal"])
    assert "sammal / sambla / sammalt — send these 3" in out
    assert "only if in constant use: samblaid" in out


def test_topic_write_does_not_describe_examples_when_they_are_off():
    import subprocess
    import sys

    code = (
        "from anki_vocab import config; config.EXAMPLES = False\n"
        "from anki_vocab import server; print(server._EX_HINT)"
    )
    hint = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stdout
    assert "NO ex" in hint
    assert "3 pairs" not in hint
