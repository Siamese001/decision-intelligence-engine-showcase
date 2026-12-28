"""Held-out questions stay out of tuning, the saved results are real, and the counting is right."""

from __future__ import annotations

import json
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

from decision_engine.search.library import load_library
from decision_engine.search.settings import Settings
from evals import questions as question_file
from evals import run as evaluation
from evals import tune
from evals.measure import (
    DID_NOT_ASK,
    GUESSED,
    RIGHT,
    SHOULD_BE_SILENT,
    TOO_SILENT,
    WRONG_PASSAGE,
    compare,
    ndcg,
    points,
    reciprocal_rank,
    run,
    summary,
)
from evals.questions import DATA, HELD_OUT, TUNING, Question, SplitBroken, draw_split, load_questions

ROOT = Path(__file__).resolve().parents[1]


def question(name="q", expect="answer", grades=None, traps=()) -> Question:
    grades = {"right": 3, "useful": 1} if grades is None and expect == "answer" else grades or {}
    return Question(name, "a kind", f"text of {name}", expect, grades, frozenset(traps))


def result(asked: Question, ranked=(), given=None, asks_back=False):
    return run(lambda text: (list(ranked), given, asks_back), [asked])[0]


def test_the_split_is_the_one_that_was_drawn_and_covers_every_question_once():
    content = (DATA / "questions.json").read_bytes()
    split = json.loads((DATA / "split.json").read_text(encoding="utf-8"))
    assert split == draw_split(content)
    every_id = sorted(row["id"] for row in json.loads(content)["questions"])
    assert sorted(split[TUNING] + split[HELD_OUT]) == every_id and len(every_id) >= 40


def test_both_parts_have_every_kind_of_question():
    kinds = [{q.kind for q in load_questions(part)} for part in (TUNING, HELD_OUT)]
    assert kinds[0] == kinds[1] and len(kinds[0]) == 6


def test_a_changed_question_voids_the_split(tmp_path):
    for name in ("questions.json", "split.json"):
        (tmp_path / name).write_bytes((DATA / name).read_bytes())
    path = tmp_path / "questions.json"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("Marta Oskby lead?", "Marta Oskby run?"), encoding="utf-8")
    with pytest.raises(SplitBroken):
        load_questions(TUNING, tmp_path)


def test_rewording_one_question_can_move_others():
    """evals/README.md says so, because the split would otherwise look safer than it is."""
    content = json.loads((DATA / "questions.json").read_bytes())
    before = draw_split(json.dumps(content).encode())
    moved = set()
    for row in content["questions"]:
        original, row["question"] = row["question"], row["question"] + " Please."
        after = draw_split(json.dumps(content).encode())
        moved |= (set(before[TUNING]) ^ set(after[TUNING])) - {row["id"]}
        row["question"] = original
    assert moved


def test_every_passage_named_by_a_question_exists():
    known = {passage.passage_id for passage in load_library(DATA / "library.json").passages}
    for asked in load_questions(TUNING) + load_questions(HELD_OUT):
        assert set(asked.grades) | asked.traps <= known, asked.question_id
        assert bool(asked.answers) == (asked.expect == "answer"), asked.question_id


def test_tuning_never_loads_a_held_out_question(monkeypatch, capsys):
    """Runs the real command and records which parts it asks for."""
    loaded = []
    real = question_file.load_questions
    monkeypatch.setattr(question_file, "load_questions", lambda part: loaded.append(part) or real(part))
    monkeypatch.setattr(sys, "path", list(sys.path))
    runpy.run_path(str(ROOT / "evals" / "tune.py"), run_name="__main__")
    assert loaded == [TUNING]
    assert "38 tuning questions" in capsys.readouterr().out


def test_the_settings_in_use_are_the_ones_tuning_picks():
    chosen, scored = tune.best_settings(load_library(DATA / "library.json"), load_questions(TUNING))
    assert chosen == Settings() and scored[chosen] == max(scored.values())


def test_the_saved_results_are_what_the_code_gives_today():
    measured = evaluation.measure_all()
    assert (evaluation.RESULTS / "search.json").read_text(encoding="utf-8") == evaluation.as_json(measured)
    misses = (evaluation.RESULTS / "misses.md").read_text(encoding="utf-8")
    assert misses == evaluation.as_list_of_misses(measured)
    for part in (TUNING, HELD_OUT):
        for miss in (r for r in measured[part][evaluation.FULL] if r.outcome != RIGHT):
            assert miss.question.text in misses


@pytest.mark.parametrize(
    "expect, given, asks_back, outcome",
    [
        ("answer", "right", False, RIGHT),
        ("answer", "useful", False, WRONG_PASSAGE),
        ("answer", None, False, TOO_SILENT),
        ("answer", None, True, TOO_SILENT),
        ("silence", None, False, RIGHT),
        ("silence", "right", False, SHOULD_BE_SILENT),
        ("ask which person", None, True, RIGHT),
        ("ask which person", None, False, DID_NOT_ASK),
        ("ask which person", "right", False, GUESSED),
    ],
)
def test_a_reply_is_judged_by_what_a_careful_colleague_would_do(expect, given, asks_back, outcome):
    assert result(question(expect=expect), given=given, asks_back=asks_back).outcome == outcome


def test_silence_never_counts_as_misleading_whatever_the_question():
    """The keyword searches cannot ask who is meant. Calling their silence misleading would flatter ours."""
    silent = [result(question(expect=expect)) for expect in ("answer", "ask which person", "silence")]
    numbers = summary(silent)
    assert (numbers["right"], numbers["misleading"], numbers["too_silent"]) == (1, 0, 2)
    assert points(silent) == 1


def test_the_list_of_misses_says_what_the_baseline_really_did():
    asked = [question("one"), question("two"), question("three")]
    ours = [result(q) for q in asked]
    plain = [result(asked[0]), result(asked[1], given="useful"), result(asked[2], given="right")]
    by_system = {evaluation.FULL: ours, evaluation.PLAIN: plain}
    text = evaluation.as_list_of_misses({HELD_OUT: by_system, TUNING: by_system})
    last_cells = [line.split(" | ")[-1] for line in text.splitlines() if line.startswith("| text of")]
    assert last_cells[:3] == [f"{TOO_SILENT} |", f"{WRONG_PASSAGE} (`useful`) |", f"{RIGHT} (`right`) |"]


def test_ranking_scores_match_a_calculation_by_hand():
    best = result(question(), ["right", "useful"])
    swapped = result(question(), ["useful", "right"])
    assert (ndcg(best), reciprocal_rank(best)) == (1.0, 1.0)
    # Grades 3 and 1 are worth 7 and 1, and second place counts 0.6309 of first place.
    assert ndcg(swapped) == pytest.approx((1 + 7 * 0.6309) / (7 + 0.6309), abs=1e-4)
    assert reciprocal_rank(swapped) == 0.5
    assert reciprocal_rank(result(question(), ["other"])) == ndcg(result(question(), ["other"])) == 0


def test_a_misleading_reply_costs_a_point_and_silence_does_not():
    right, wrong, silent = (result(question(), given=given) for given in ("right", "useful", None))
    assert [points([one]) for one in (right, wrong, silent)] == [1, -1, 0]


def test_comparing_counts_only_the_questions_that_differ():
    good, bad = result(question(), given="right"), result(question(), given="useful")
    compared = compare([good, good, good, good, bad], [bad, bad, bad, good, good])
    # Three against one: a coin gives something this lopsided 10 times in 16.
    assert compared == {"only_full_search_right": 3, "only_baseline_right": 1, "chance": 0.625}


def test_measuring_nothing_is_an_error():
    with pytest.raises(ValueError, match="nothing was measured"):
        summary([])


def test_the_command_needs_only_python_itself():
    """-S leaves out installed packages. It rewrites the results, which another test proves to be the same."""
    before = (evaluation.RESULTS / "search.json").read_bytes()
    command = [sys.executable, "-S", str(ROOT / "evals" / "run.py")]
    done = subprocess.run(command, capture_output=True, text=True, check=True, timeout=120)
    assert "held-out questions: 38" in done.stdout
    assert (evaluation.RESULTS / "search.json").read_bytes() == before
