"""자료 파일이 제자리에 있고 계획서에 적힌 수만큼 들어 있는지 본다."""

from pathlib import Path

from core import tables

OVENS = {"WSED3023B", "WSED3067M", "WSEP4721S", "WSES4728F", "WCES6428F", "LSWS307ST", "WDES9428F"}


def test_cutout_specs_are_all_there():
    rows = tables.cutout_specs()
    assert len(rows) == 57
    assert {r["model"] for r in rows} <= OVENS


def test_other_specs_are_all_there():
    assert len(tables.other_specs()) == 109


def test_practice_questions_match_answers():
    questions = tables.practice_questions()
    answers = tables.practice_answers()
    assert len(questions) == len(answers) == 60
    assert [q["id"] for q in questions] == [a["id"] for a in answers]
    assert {a["verdict"] for a in answers} == {"fit", "not_fit", "needs_check"}


def test_core_does_not_open_the_exam_folder():
    core = Path(tables.__file__).resolve().parent
    for source in core.glob("*.py"):
        text = source.read_text(encoding="utf-8")
        assert "eval_answers" not in text and "eval_questions" not in text, source.name
