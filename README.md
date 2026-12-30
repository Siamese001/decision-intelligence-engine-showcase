# An agent's "done" is not proof. Neither is a check you have never seen fail.

**Decision Intelligence Engine**, by Amit Ayer

I build AI agents, and the checks that decide when to believe them. This system turns meetings and documents into a record you can question: who decided what, when it changed, and the words that prove it. AI agents do the reading, writing and answering, and their work has to pass a check before it counts. What fails is thrown out, sent back or undone. When no source backs an answer, the system is built to say so instead of guessing.

The full system is private, and I use it in my own daily work. I built it with coding agents working in parallel. Since July they have landed 3,692 changes, and 28,956 automated tests now guard them. This repository is a small, readable version of its core, with made-up data.

![Five things an agent does, the check after each one, and what happens when the check fails.](docs/diagrams/agent-steps-and-checks.svg)

**One result you can rerun.** I asked the search in this repository 38 made-up questions. It was right 26 times and wrong or misleading once. A plain keyword search was right 11 times and wrong or misleading 23 times. The price is caution: 11 times my search stayed silent when it should not have, against 4. Eight questions have no answer, and there silence is right.

```sh
python3 demo/run.py    # a few seconds, no keys, no downloads, Python 3.9 or later
```

## The argument

The checks around an agent can be as wrong as the agent, and that is harder to notice. In December I reviewed my own:

- Of the 94 checks assigned to scheduled agents, 17 could not run. Ten of those were logged as passed, having looked at nothing.
- A calibration script that found no recorded scores made them from the answer key, then reported a perfect result.

Checks also fail in the other direction. Counting facts in and out is the obvious way to notice a lost one. Replayed over 957 past runs, it would have stopped 229. Tracing each fact to where it ended up stopped 12, all of them false alarms from incomplete saved files.

So I now ask of every step: "If the agent had not done it, what would look different, and who would notice?" I trust a check once I have watched it catch a mistake I planted.

## Five choices and their price

The examples are about Tarrowmist Ferries, a company that does not exist. The model replies were written by hand; the checks on them really run.

### Read the disk, not the reply

The simple design believes a tool that says "Saved!", or asks a second agent, which is only a second opinion. Here a write first states which rows it will touch, and five checks compare that promise with the file on disk.

```text
A tool saves the fact, and quietly puts the old fee back.
Refused (4 of 5 checks passed):
   NO  only the promised rows changed [...]
Undone. All 16 rows match the copy taken before the write.
```

**Cost:** a full copy before every write, a second look after it. **Bought:** a write that fails a check, or is cut off by a crash, is taken back. Code: [proof.py](src/decision_engine/graph/proof.py).

### Make the judge show its evidence

My first design gave three AI reviewers a veto each. They stopped 46 of 51 drafts that had passed every fixed check, with new objections on every rereading. Now a claim that a draft is wrong needs two exact quotes of at least three words: one from the draft, one from the source that contradicts it. An objection built on a quote that nobody said is set aside, but stays on record.

```text
The recap says:   "The new kiosk contract is signed and costs $42,000 a year"
The meeting said: "The new contract is $48,000 a year, up from $42,000"
Stopped: this is the old price. [...]
```

When in doubt, the draft stops: for example, if it names a figure the meeting never mentions, or if the judge says no without quotes. An unchanged draft gets its first verdict back, so asking again cannot turn a no into a yes.

**Cost:** some good drafts go round once more, and two real quotes can still support a wrong objection. **Bought:** objections you can check yourself. They showed me the next problem: 16 of 17 outputs failed their first read. So the writer must now first list what was said and where the draft says it. I have not counted again yet. Code: [evidence.py](src/decision_engine/judge/evidence.py), [judge.py](src/decision_engine/judge/judge.py).

### Decide in advance when an agent must stop

The usual loop lets the model say when it is finished. The one here also stops at limits the model cannot move (steps, tool calls, and time, checked between steps) and when a step finds nothing new. Every run ends with a named reason. The private system goes further and fixes the order of the steps in code: safer, but it cannot improvise. Here the model tried a change other than the approved one:

```text
step 1: save_owner(ticket office)  <- stopped here
Ended: not the change that was approved.
```

When to ask a person is a rule too. It relies on the model's own confidence, so one threshold is not enough: 80% sure of one answer and 75% of another is a close call. The agent goes ahead alone only at 65% or more, with a lead of more than 20 points. A person's answer shifts the odds next time (the demo works them out, but does not store them). The agent's own choices do not count as answers.

**Cost:** some runs stop one step short, and people get interrupted. In a 34-day log the rule settled 371 choices and left 2,355 to a person, partly because some kinds, such as plans, are always asked. **Bought:** a record of who decided what, and between which options. Code: [when_to_ask.py](src/decision_engine/human_gate/when_to_ask.py), [loop.py](src/decision_engine/agent/loop.py).

### Keep the old fact, and prefer no answer to a guess

An outdated document reads exactly like the current one. On 30 trap questions, 21 answers from the private system cited a replaced version. Overwriting is the easy fix, but it loses the answer to "since when?" So an old value is closed, dated and kept, and a question without a current source gets a reason instead of an answer.

| 38 made-up questions, kept aside while tuning | Right | Wrong or misleading | Silent, but should not have been |
| --- | --- | --- | --- |
| This search | 26 | 1 | 11 |
| Keyword search that may also decline, the fairest comparison | 14 | 10 | 14 |
| Plain keyword search | 11 | 23 | 4 |

**Cost:** unanswered questions, among them all 6 worded differently from the source. Search by meaning is only a synonym list here; the private system uses trained models. **Bought:** the middle column. The test is small and by the same author as the search. I have not repeated the trap questions since the redesign. Code: [versions.py](src/decision_engine/graph/versions.py), [search.py](src/decision_engine/search/search.py).

### Grade the benchmark too

In December my search score rose from 0.844 to 0.906, where 1 is a perfect ranking. The search had not changed. A rebuild had given records new ids, the grades had stayed on the old ones, and right answers lost points. I had repaired the ruler.

The private system now compares each merge a benchmark covers with the version before it and with a fixed reference, which only a person can move. The gate in this repository is simpler: it refuses a new index if one test question gets worse, whatever the average says.

**Cost:** scoring after merges, and good changes that wait. **Bought:** a slow slide of small drops shows up as a failure. Code: [release_gate.py](evals/release_gate.py).

## The same rule for the agents that wrote the code

Letting each coding agent merge its own work is faster, but nobody can read 3,363 Python modules line by line. So every merge now has to earn its place. The rules grew along the way, and not every earlier merge met them:

```mermaid
flowchart TB
    A["Agent works in<br/>its own folder"] --> B["Leases files,<br/>joins one queue"]
    B --> C["Trial merge<br/>in memory"]
    C --> D{"Up to 24 checks,<br/>by risk"}
    D -->|pass| E["Main"]
    D -->|fail| A
    E --> F["Scored again"]
    F -->|worse| G["Queue on hold"]
```

**Cost:** waiting. **Bought:** branches that clash go back before they land. Try it: [merge_order.py](examples/merge_order.py), which also looks for an order that sends few branches back; the private queue goes by priority, then arrival.

## More results from the private system

| Measured | Result | Sample |
| --- | --- | --- |
| Search ranking | 0.9073, against 0.8815 for keywords alone. No gain on the 33 tuning questions | 17 held-out questions, before the grades were corrected |
| Automatic search grades against human ones | 0.855 agreement beyond chance (kappa), 95% range 0.718 to 0.952 | 60 passages |
| Correct lines my own clean-up code had changed | 511, then 0 after the fix | 5 drafts |

Every number on this page is in [docs/results.json](docs/results.json) with its sample and limits. The search test and its misses are in [evals](evals/README.md).

## The nine pipelines

| Pipeline | What it does | What makes it hard |
| --- | --- | --- |
| Meeting to checked record | Speech to transcript, recap, facts | Repair may fix format, never content |
| Fact storage and history | Stores linked facts, proposes fixes | A shared first name needs a question, not a guess |
| Search and cited answers | Joins keyword, meaning and link search | Index and facts must switch together |
| Live meeting helper | Suggests a line when a stored fact backs it | "Not yet" must never come out as "yes" ([try it](examples/live_helper.py)) |
| Agents and the human gate | Runs agents within limits | Noticing one that goes in circles ([try it](examples/bounded_agent.py)) |
| Judging and learning | Judges drafts, turns corrections into tests | The judge changes its mind |
| Many coding agents, one main branch | Isolation, leases, one queue | Good changes can clash |
| Documents to cited facts | Reads PDF, Word, slides, sheets, email | Telling a new version from a new document |
| Access, tracing, cost, local models | Refuses reads by default, caps spending | Local models compete for memory |

## What is in this repository

- **Trimmed from the private code:** four of the five write checks, the rule for asking a person, learning from answers, the judge's evidence rule, parts of search.
- **Given back to the private system:** writing this version showed me weak spots in the private one. Its fifth write check only counted rows per table and would have missed the quiet edit shown above. It now compares the rows themselves, except in listed cases such as repair jobs that rewrite whole tables. Its live helper could turn "has yet to be signed" into "is signed". Now a dropped word holds the line back unless it is known to be harmless. The helper here only repeats stored statements word for word.
- **Rewritten, much smaller:** undo, fact versions, the agent loop, the live helper, the merge order.
- **Made up:** the company, its people and all demo figures. The model replies were written by hand, not recorded.
- **Left out:** speech, document intake, access control, tracing, review screens and all private data.

The tests run with `python3 -m pytest` and need pytest and git 2.39 or later. The merge order example needs that git too. I make no claim about business results.
