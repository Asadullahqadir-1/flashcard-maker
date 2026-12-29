import sys
from datetime import date

import pytest

import cards
from cards import Card, Cards, export, make_cards, review

TODAY = date(2026, 1, 1)
NEW = {"question": "q", "answer": "a", "ease": 2.5, "days": 0, "streak": 0, "due": "2026-01-01"}


def test_made_up_and_repeated_cards_are_skipped(monkeypatch):
    fact = "Water boils at 100 degrees."
    monkeypatch.setattr(cards, "ask_json", lambda *a: Cards(items=[
        Card(question="When does water boil?", answer="100", quote=fact),
        Card(question="when does  water boil?", answer="100", quote=fact),
        Card(question="Who found it?", answer="Newton", quote="Newton found it."),
        Card(question="Known", answer="x", quote=fact)]))
    made = make_cards(f"Notes. {fact}", [{"question": "known"}], TODAY)
    assert [c["question"] for c in made] == ["When does water boil?"]


def test_gaps_grow_with_success_and_reset_after_a_miss():
    card, gaps = NEW, []
    for _ in range(4):
        card = review(card, 4, TODAY)
        gaps.append(card["days"])
    assert gaps == [1, 6, 15, 38]
    card = review(card, 1, TODAY)
    assert (card["days"], card["streak"], card["due"]) == (1, 0, "2026-01-02")
    for _ in range(20):
        card = review(card, 0, TODAY)
    assert card["ease"] == 1.3
    with pytest.raises(ValueError):
        review(NEW, 9, TODAY)


def test_export(tmp_path):
    export([NEW], tmp_path / "d.tsv")
    assert (tmp_path / "d.tsv").read_text().strip() == "q\ta"


def test_crash_while_saving_keeps_the_old_deck(tmp_path, monkeypatch):
    monkeypatch.setattr(cards, "DECK", tmp_path / "deck.json")
    cards.save([NEW])
    with pytest.raises(TypeError):
        cards.save([NEW, {"question": object()}])  # fails halfway through writing
    assert cards.load() == [NEW]
    monkeypatch.setattr(cards.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(OSError):
        cards.save([])
    assert cards.load() == [NEW]


def test_stats():
    learned = {**NEW, "days": 30, "streak": 4, "due": "2026-02-01"}
    learning = {**NEW, "days": 6, "streak": 2, "due": "2026-01-03"}
    assert cards.stats([NEW, learning, learned], TODAY) == {
        "cards": 3, "due today": 1, "due in the next 7 days": 1, "new": 1, "forgotten at the last review": 0, "well known (gap of 21 days or more)": 1}


def test_find_and_delete(tmp_path, monkeypatch):
    deck = [{**NEW, "question": q} for q in ("Boiling point of water?", "Capital of Pakistan?", "What is WATER made of?")]
    assert [number for number, _ in cards.find(deck, "water")] == [1, 3]
    smaller, gone = cards.delete(deck, "2")
    assert gone["question"] == "Capital of Pakistan?" and [c["question"][:4] for c in smaller] == ["Boil", "What"]
    for wrong in ("0", "4", "-1", "two"):
        with pytest.raises(ValueError, match="no card"):
            cards.delete(deck, wrong)


def test_delete_asks_first(tmp_path, monkeypatch):
    monkeypatch.setattr(cards, "DECK", tmp_path / "deck.json")
    cards.save([NEW])
    monkeypatch.setattr(sys, "argv", ["cards.py", "delete", "1"])
    monkeypatch.setattr("builtins.input", lambda _: "no")
    cards.main()
    assert cards.load() == [NEW]
    monkeypatch.setattr("builtins.input", lambda _: "Yes")
    cards.main()
    assert cards.load() == []


def test_cards_from_notes_with_curly_quotes_are_kept(monkeypatch):
    monkeypatch.setattr(cards, "ask_json", lambda *a: Cards(items=[
        Card(question="Who wrote it?", answer="Newton", quote="Newton's \"Principia\" - 1687")]))
    assert len(make_cards("Newton\u2019s \u201cPrincipia\u201d \u2013 1687", [], TODAY)) == 1


def test_a_card_can_be_written_by_hand():
    deck = cards.add([], " What is H2O? ", "Water", TODAY)
    assert deck == [{**NEW, "question": "What is H2O?", "answer": "Water"}]
    for question, answer in (("what is  h2o?", "Ice"), ("", "x"), ("New?", " ")):
        with pytest.raises(ValueError):
            cards.add(deck, question, answer, TODAY)


def test_a_short_session_starts_with_the_oldest_cards(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cards, "DECK", tmp_path / "deck.json")
    deck = [{**NEW, "question": q, "due": d} for q, d in (("new", "2026-01-01"), ("old", "2025-12-01"), ("later", "2026-02-01"))]
    monkeypatch.setattr("builtins.input", lambda text: "4")
    cards.study(deck, TODAY, 1)
    assert "2 card(s) due. Showing the 1" in capsys.readouterr().out
    assert [c["streak"] for c in deck] == [0, 1, 0]


def test_import_reads_what_export_writes(tmp_path):
    deck = [{**NEW, "question": "\u067e\u0627\u0646\u06cc?", "answer": 'say "water"\tplease'}, NEW]
    export(deck, tmp_path / "d.tsv")
    assert cards.import_cards([], tmp_path / "d.tsv", TODAY) == (deck, 0)
    (tmp_path / "anki.tsv").write_text("#separator:tab\n\nq\ta\nonly a question\nnew\tcard\textra\n", encoding="utf-8")
    bigger, skipped = cards.import_cards([NEW], tmp_path / "anki.tsv", TODAY)
    assert [c["question"] for c in bigger] == ["q", "new"] and skipped == 2


def test_hard_lists_the_cards_that_are_forgotten_most(monkeypatch, capsys):
    deck = [{**NEW, "question": q, "ease": ease} for q, ease in (("easy", 2.6), ("bad", 1.7), ("new", 2.5), ("worst", 1.3))]
    monkeypatch.setattr(cards, "load", lambda: deck)
    monkeypatch.setattr(sys, "argv", ["cards.py", "hard"])
    cards.main()
    assert [line.split() for line in capsys.readouterr().out.splitlines()] == [["4", "worst", "=>", "a"], ["2", "bad", "=>", "a"]]
    assert [number for number, _ in cards.hard(deck, 1)] == [4]


def test_coming_counts_late_cards_today_and_ignores_far_ones():
    deck = [{**NEW, "due": due} for due in ("2025-12-20", "2026-01-01", "2026-01-03", "2026-03-01")]
    assert [count for _, count in cards.coming(deck, TODAY, 4)] == [2, 0, 1, 0]


def test_a_card_can_be_corrected_without_losing_progress():
    deck = [{**NEW, "question": "a"}, {**NEW, "question": "b", "streak": 4}]
    changed = cards.edit(deck, "2", "", " better ")
    assert changed == [deck[0], {**deck[1], "answer": "better"}] and deck[1]["answer"] == "a"
    with pytest.raises(ValueError, match="already has"):
        cards.edit(deck, "2", "A", "")


def test_a_damaged_deck_is_explained_and_left_alone(tmp_path, monkeypatch):
    deck = tmp_path / "deck.json"
    monkeypatch.setattr(cards, "DECK", deck)
    deck.write_text('[\n{"question": \n]')
    with pytest.raises(ValueError, match="damaged on line 3"):
        cards.load()
    assert deck.read_text() == '[\n{"question": \n]'


def test_a_csv_file_can_be_imported(tmp_path):
    (tmp_path / "words.CSV").write_text('kitab,book\n"pani, thanda","water, cold"\n', encoding="utf-8")
    deck, skipped = cards.import_cards([], tmp_path / "words.CSV", TODAY)
    assert [(c["question"], c["answer"]) for c in deck] == [("kitab", "book"), ("pani, thanda", "water, cold")] and not skipped


def test_flip_adds_the_other_direction_once():
    deck = [{**NEW, "question": "kitab", "answer": "book", "days": 30}]
    bigger = cards.flip(deck, "1", TODAY)
    assert bigger[0] == deck[0] and (bigger[1]["question"], bigger[1]["answer"], bigger[1]["days"]) == ("book", "kitab", 0)
    with pytest.raises(ValueError, match="already in the deck"):
        cards.flip(bigger, "1", TODAY)


def test_reset_changes_only_one_card():
    old = {**NEW, "days": 40, "streak": 5, "ease": 1.3, "due": "2026-05-01"}
    deck = cards.reset([old, {**old, "question": "q2"}], "2", TODAY)
    assert deck == [old, {**NEW, "question": "q2"}]


def test_a_printed_sheet_keeps_answers_apart(tmp_path):
    export([{**NEW, "question": "Q1", "answer": "A1"}, {**NEW, "question": "Q2", "answer": "A2"}], tmp_path / "sheet.md")
    assert (tmp_path / "sheet.md").read_text() == "# Questions\n\n1. Q1\n2. Q2\n\n# Answers\n\n1. A1\n2. A2\n"


def test_stats_count_cards_you_just_forgot():
    deck = [NEW, review(NEW, 1, TODAY), review(NEW, 5, TODAY)]
    assert cards.stats(deck, TODAY)["forgotten at the last review"] == 1


def test_export_never_replaces_a_file(tmp_path):
    (tmp_path / "deck.json").write_text("my progress")
    with pytest.raises(ValueError, match="already exists"):
        export([NEW], tmp_path / "deck.json")
    assert (tmp_path / "deck.json").read_text() == "my progress"


def test_practising_changes_nothing(monkeypatch):
    deck, replies = [dict(NEW), {**NEW, "question": "q2"}], iter(["", "y", "", "maybe", "n"])
    monkeypatch.setattr("builtins.input", lambda _: next(replies))
    assert cards.practise(deck, 5) == (1, 2)
    assert deck == [NEW, {**NEW, "question": "q2"}] and cards.practise([]) == (0, 0)
