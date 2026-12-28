# Does the search work?

`python3 evals/run.py` asks every question again and rewrites [the numbers](results/search.json) and
[the list of misses](results/misses.md). It takes a few seconds, needs no key and calls no model.

## What is measured

The library holds made-up contracts, handbooks, timetables and meeting notes of a ferry company that does not
exist. The questions come in six kinds: in the words of the text, in other words, needing two passages, with an
old version as a trap, about people who share a first name, and with no answer in the library.

A reply is **right**, **misleading** or **silent, but should not**. Misleading is the worst: a wrong passage, an
answer where none exists, or a guess at which person was meant. The last one means that the answer was there, or
that the reply should have asked which person was meant. The rules are the same for every search in the
comparison, also for the simple ones, which cannot ask.

The search has to beat two simpler ones: a plain keyword search, and the same one with a cut-off below which it
stays silent. The cut-off was tuned on the same questions as the search.

## How the questions were kept honest

1. The search and its list of synonyms were written first, starting from the full system's numbers.
2. The questions were written. Those of each kind were sorted by a checksum of their text, and every second one
   was held out.
3. Only the tuning half was used to improve the rules and to compare settings (`python3 evals/tune.py`).
4. Then the held-out half was run for the first time. No miss in it was used to change the search, also not
   where plain keyword search won.
5. **Changed after that first run:** readers and unit tests found bugs with first names in lower case, with
   words that only sound like the past, with unsigned drafts, and in how silence was counted. The full search
   stayed at 26 of 38 right. The keyword search that can decline went from 11 misleading replies to 10.
   Later, answers began to say when a quoted version is out of date or unsigned, and the release gate became
   stricter. That moved no number.

This order is the author's word. The files cannot prove it. [split.json](data/split.json) holds the checksum of
the questions, and that proves less than it may seem:

- It shows that the questions are the ones this split was drawn for. After any edit the run stops.
- Nobody picked the held-out questions by hand. But rewording one question can move others of its kind to the
  other half, so somebody could reword until they like the split.
- It does **not** show when the split was drawn, or that nobody looked at the held-out half before. Somebody who
  rewords a question and draws the split again leaves no trace in these files.

## What this does not show

- **The questions are not independent.** The same author wrote the passages, the synonyms, the rules and the
  questions. The split prevents tuning on the held-out half. It does not remove the author's habits.
- **The library is tiny** and every statement in it is one clean sentence. Real documents are neither.
- **Meaning search is a stand-in.** It is a short list of synonyms, not a language model, and the questions in
  other words show it. The full system uses trained models for this and for reranking.
- **The numbers say nothing about the full system.** They were measured on this small copy only.

## Known limits, found after the held-out run and left alone

Changing how words are matched now could look like tuning on the held-out half.

- A possessive is not understood. "What does Marta Oskby's team do?" gets silence.
- A shared first name that is also a word, such as Will, would lead to a question back too often.
- "Earlier" without "contract", "version" or a similar word next to it is not read as a question about the past.

## Before a new index goes live

[release_gate.py](release_gate.py) compares it with the live one, question by question, on the tuning half. One
question that used to be right and no longer is, or one new misleading answer, is enough to refuse it. A better
average does not make up for that.
