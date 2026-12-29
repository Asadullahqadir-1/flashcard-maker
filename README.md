# Flashcard Maker

Makes flashcards from your notes and schedules reviews so you remember them.

Runs on your own computer with a free local model. No API key, no paid service.

## Set up

Install [Ollama](https://ollama.com) and Python 3.11 or newer, then:

```
ollama create local-ai -f Modelfile
pip install -r requirements.txt
```

If your computer is slow, set the environment variable `OLLAMA_TIMEOUT` to the number of seconds to wait
for a reply. Without it, that is 300.

## Use it

```
python cards.py make example/water.txt
python cards.py make notes.txt
python cards.py add
python cards.py study
python cards.py study 20
python cards.py practise 10    # random cards before an exam, the schedule stays the same
python cards.py coming
python cards.py stats
python cards.py hard
python cards.py find water
python cards.py edit 12
python cards.py reset 12       # start one card again
python cards.py flip 12        # the same card the other way round
python cards.py delete 12
python cards.py export deck.tsv
python cards.py export sheet.md     # a sheet to print, answers at the end
python cards.py import deck.tsv
```

## How it works

1. The model writes question and answer cards, each with the sentence it came from.
2. Cards whose sentence is not in your notes are thrown away, and so are repeats.
3. Reviews follow **SM-2**, a well-known spaced repetition schedule: 1 day, 6 days, then longer.
4. The deck can be exported for Anki.

## Limits

- A true quote does not guarantee a good question. Remove weak cards with `find` and `delete`.
- For long notes, add one chapter at a time.
- The automated tests (`pytest`) use a stand-in for the model. Answer quality with a real model
  has not been measured.
