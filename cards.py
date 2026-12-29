"""Usage: python cards.py make notes.txt     add cards from your notes
       python cards.py add                write a card yourself
       python cards.py study [20]         review the cards due today, or at most 20 of them
       python cards.py practise [10]      try random cards; when they come back does not change
       python cards.py coming             show how many cards come back each day this week
       python cards.py stats              show your progress
       python cards.py hard [10]          list the cards you forget most
       python cards.py find water         list cards with a word, and their numbers
       python cards.py edit 12            correct a card and keep its progress
       python cards.py reset 12           start a card again as if it were new
       python cards.py flip 12            add the same card the other way round, good for words
       python cards.py delete 12          remove a weak card
       python cards.py import deck.tsv    add cards from Anki or a spreadsheet (.csv works too)
       python cards.py export deck.tsv    save them for Anki (or sheet.md to print)"""
import csv
import json
import os
import random
import sys
from datetime import date, timedelta
from pathlib import Path

from pydantic import BaseModel

from llm import ask_json, run_cli

DECK = Path("deck.json")


class Card(BaseModel):
    question: str
    answer: str
    quote: str


class Cards(BaseModel):
    items: list[Card]


# Notes copied from Word have curly quotes and long dashes, while models usually type the plain ones
PLAIN = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-"})


def normal(text: str) -> str:
    return " ".join(text.translate(PLAIN).lower().split())


def make_cards(notes: str, existing: list[dict], today: date) -> list[dict]:
    reply = ask_json("Write flashcards that test the key facts in these notes. One fact per card, with a short answer. "
                     "Copy the exact sentence each card is based on as the quote.", notes, Cards)
    source, seen, new = normal(notes), {normal(c["question"]) for c in existing}, []
    for card in reply.items:
        key = normal(card.question)
        if not card.answer.strip() or not card.quote.strip() or normal(card.quote) not in source or key in seen:
            continue  # empty, made up, or already in the deck
        seen.add(key)
        new.append(new_card(card.question, card.answer, today))
    return new


def new_card(question: str, answer: str, today: date) -> dict:
    return {"question": question, "answer": answer, "ease": 2.5, "days": 0, "streak": 0, "due": today.isoformat()}


def add(deck: list[dict], question: str, answer: str, today: date) -> list[dict]:
    question, answer = question.strip(), answer.strip()
    if not question or not answer:
        raise ValueError("A card needs a question and an answer.")
    if normal(question) in {normal(c["question"]) for c in deck}:
        raise ValueError("That question is already in the deck.")
    return [*deck, new_card(question, answer, today)]


def review(card: dict, grade: int, today: date) -> dict:
    """The SM-2 schedule: each success makes the gap longer, and a miss starts it again. Grade 0 to 5."""
    if not 0 <= grade <= 5:
        raise ValueError("The grade must be from 0 to 5.")
    if grade < 3:
        streak, days = 0, 1
    else:
        streak = card["streak"] + 1
        days = {1: 1, 2: 6}.get(streak) or round(card["days"] * card["ease"])
    ease = max(1.3, card["ease"] + 0.1 - (5 - grade) * (0.08 + (5 - grade) * 0.02))
    return {**card, "streak": streak, "days": days, "ease": round(ease, 2),
            "due": (today + timedelta(days=days)).isoformat()}


def load() -> list[dict]:
    if not DECK.exists():
        return []
    try:
        return json.loads(DECK.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ValueError(f"{DECK} is damaged on line {e.lineno}. Correct that line, or go back to a copy of the file.") from None


def save(deck: list[dict]) -> None:
    # Write a new file, then swap it in, so a crash halfway cannot destroy the deck.
    new = DECK.with_suffix(".tmp")
    new.write_text(json.dumps(deck, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(new, DECK)


def stats(deck: list[dict], today: date) -> dict[str, int]:
    now, week = today.isoformat(), (today + timedelta(days=7)).isoformat()
    return {
        "cards": len(deck),
        "due today": sum(c["due"] <= now for c in deck),
        "due in the next 7 days": sum(now < c["due"] <= week for c in deck),
        "new": sum(c["days"] == 0 for c in deck),
        "forgotten at the last review": sum(c["days"] > 0 and c["streak"] == 0 for c in deck),
        "well known (gap of 21 days or more)": sum(c["days"] >= 21 for c in deck),
    }


def coming(deck: list[dict], today: date, days: int = 7) -> list[tuple[date, int]]:
    """How many cards are due on each of the next days. Late cards count for today."""
    due = [max(date.fromisoformat(card["due"]), today) for card in deck]
    return [(day, due.count(day)) for day in (today + timedelta(days=n) for n in range(days))]


def import_cards(deck: list[dict], path, today: date) -> tuple[list[dict], int]:
    """Add rows of question and answer, separated by tabs, or by commas in a .csv file.
    Returns the new deck and how many rows were skipped."""
    skipped = 0
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.reader(f, delimiter="," if str(path).lower().endswith(".csv") else "\t"):
            if not row or row[0].startswith("#"):  # Anki starts its files with lines such as #separator:tab
                continue
            try:
                deck = add(deck, row[0], row[1] if len(row) > 1 else "", today)
            except ValueError:
                skipped += 1  # empty, or already in the deck
    return deck, skipped


def export(deck: list[dict], path) -> None:
    if Path(path).exists():
        raise ValueError(f"{path} already exists. Choose another name.")
    with open(path, "w", newline="", encoding="utf-8") as f:
        if str(path).lower().endswith(".md"):  # questions first, so the answers can be folded away
            f.write("# Questions\n\n" + "".join(f"{n}. {c['question']}\n" for n, c in enumerate(deck, 1)))
            f.write("\n# Answers\n\n" + "".join(f"{n}. {c['answer']}\n" for n, c in enumerate(deck, 1)))
            return
        csv.writer(f, delimiter="\t").writerows((c["question"], c["answer"]) for c in deck)


def find(deck: list[dict], words: str) -> list[tuple[int, dict]]:
    return [(number, card) for number, card in enumerate(deck, 1)
            if normal(words) in normal(f"{card['question']} {card['answer']}")]


def hard(deck: list[dict], most: int = 10) -> list[tuple[int, dict]]:
    """The cards you forget most, hardest first. A card becomes easier (above 2.5) or harder (below) with every review."""
    chosen = [(number, card) for number, card in enumerate(deck, 1) if card["ease"] < 2.5]
    return sorted(chosen, key=lambda item: item[1]["ease"])[:most]


def edit(deck: list[dict], number: str, question: str, answer: str) -> list[dict]:
    """Change the words of one card. An empty text keeps the old one."""
    others, old = delete(deck, number)
    question, answer = question.strip() or old["question"], answer.strip() or old["answer"]
    if normal(question) in {normal(c["question"]) for c in others}:
        raise ValueError("Another card already has that question.")
    at = int(number) - 1
    return [*deck[:at], {**old, "question": question, "answer": answer}, *deck[at + 1:]]


def reset(deck: list[dict], number: str, today: date) -> list[dict]:
    card, at = delete(deck, number)[1], int(number) - 1
    return [*deck[:at], new_card(card["question"], card["answer"], today), *deck[at + 1:]]


def flip(deck: list[dict], number: str, today: date) -> list[dict]:
    """Knowing "kitab" means "book" is not the same as finding the word "kitab" yourself."""
    card = delete(deck, number)[1]
    return add(deck, card["answer"], card["question"], today)


def delete(deck: list[dict], number: str) -> tuple[list[dict], dict]:
    """Return the deck without that card, and the card itself."""
    if not number.isdecimal() or not 1 <= int(number) <= len(deck):
        raise ValueError(f"There is no card {number}. Use 'find' to see the numbers.")
    at = int(number) - 1
    return deck[:at] + deck[at + 1:], deck[at]


def study(deck: list[dict], today: date, most: int | None = None) -> None:
    due = sorted((i for i, c in enumerate(deck) if c["due"] <= today.isoformat()), key=lambda i: deck[i]["due"])
    print(f"{len(due)} card(s) due." + (f" Showing the {most} that have waited longest." if most and most < len(due) else ""))
    due = due[:most]
    for i in due:
        input(f"\n{deck[i]['question']}\n(press Enter for the answer) ")
        print(deck[i]["answer"])
        grade = ""
        while grade not in ("1", "3", "4", "5"):
            grade = input("1 = forgot, 3 = hard, 4 = good, 5 = easy: ").strip()
        deck[i] = review(deck[i], int(grade), today)
        save(deck)  # after every card, so stopping early loses nothing


def practise(deck: list[dict], most: int = 10) -> tuple[int, int]:
    """Random cards, for the evening before an exam. Returns how many you knew, and how many were shown.
    Nothing is saved, because reviewing early would make the schedule believe you remember better than you do."""
    chosen, known = random.sample(deck, min(most, len(deck))), 0
    for card in chosen:
        input(f"\n{card['question']}\n(press Enter for the answer) ")
        print(card["answer"])
        reply = ""
        while reply not in ("y", "n"):
            reply = input("Did you know it? y or n: ").strip().lower()
        known += reply == "y"
    return known, len(chosen)


def main():
    deck, today = load(), date.today()
    match sys.argv[1:]:
        case ["make", path]:
            new = make_cards(Path(path).read_text(encoding="utf-8"), deck, today)
            save(deck + new)
            print(f"Added {len(new)} card(s).")
        case ["add"]:
            save(add(deck, input("Question: "), input("Answer: "), today))
            print("Added 1 card.")
        case ["study"]:
            study(deck, today)
        case ["study", most] if most.isdecimal() and int(most) > 0:
            study(deck, today, int(most))
        case ["practise" | "practice", *most] if not most or len(most) == 1 and most[0].isdecimal() and int(most[0]) > 0:
            known, shown = practise(deck, *map(int, most))
            print(f"\nYou knew {known} of {shown}.")
        case ["coming"]:
            for day, count in coming(deck, today):
                print(f"{day:%a} {day.isoformat()}  {count:4}")
        case ["stats"]:
            for name, count in stats(deck, today).items():
                print(f"{count:5}  {name}")
        case ["hard", *most] if not most or len(most) == 1 and most[0].isdecimal() and int(most[0]) > 0:
            found = hard(deck, *map(int, most))
            for number, card in found:
                print(f"{number:5}  {card['question']}  =>  {card['answer']}")
            if not found:
                print("No hard cards yet. Study some first.")
        case ["find", *words] if words:
            for number, card in find(deck, " ".join(words)):
                print(f"{number:5}  {card['question']}  =>  {card['answer']}")
        case ["edit", number]:
            old = delete(deck, number)[1]
            print(f"Question: {old['question']}\nAnswer: {old['answer']}\nPress Enter to keep a text as it is.")
            save(edit(deck, number, input("New question: "), input("New answer: ")))
            print("Saved.")
        case ["reset", number]:
            save(reset(deck, number, today))
            print("This card is new again and due today.")
        case ["flip", number]:
            bigger = flip(deck, number, today)
            save(bigger)
            print(f"Added: {bigger[-1]['question']}  =>  {bigger[-1]['answer']}")
        case ["delete", number]:
            smaller, card = delete(deck, number)
            if input(f"Delete \"{card['question']}\"? Type yes: ").strip().lower() == "yes":
                save(smaller)
                print("Deleted. The cards after it moved up by one number.")
        case ["import", path]:
            bigger, skipped = import_cards(deck, path, today)
            save(bigger)
            print(f"Added {len(bigger) - len(deck)} card(s), skipped {skipped}.")
        case ["export", path]:
            export(deck, path)
            print(f"Saved {len(deck)} card(s) to {path}.")
        case _:
            sys.exit(__doc__)


if __name__ == "__main__":
    run_cli(main)
