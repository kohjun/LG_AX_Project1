"""고객이 말하지 않은 것 찾기 시험. AI는 쓰지 않는다. 연습 문제의 정답 장면을 설계서 대신 쓴다."""

import pytest

from evals.score import read_exam
from maker.gaps import find_gaps, heard
from maker.shapes import Assumed

PRACTICE = {question["id"]: question for question in read_exam("washer_practice")["questions"]}


def scene(*steps: dict, hour: int = 14) -> dict:
    return {"title": "x", "start": {"hour": hour}, "expect": {"steps": list(steps)}}


def spin(rpm: int, minutes: int = 5, **more) -> dict:
    return {"do": "spin", "rpm": rpm, "minutes": minutes, **more}


RINSE = {"do": "rinse", "times": 2}
ALL_SAID = "2번 5분 3분 400 600 800 1200 7시"


def facts(*scenes: dict, words: str = ALL_SAID) -> list[tuple[str, str]]:
    return [(gap.about, gap.fact) for gap in find_gaps(scenes, [], words)]


# 끝난 뒤 ------------------------------------------------------------------


def test_night_spin_tells_how_long_wet_laundry_waits():
    question = PRACTICE["P01"]
    found = find_gaps(question["scenes"], [], question["text"] + question["answer"])
    assert [(gap.about, gap.fact) for gap in found] == [
        ("끝난 뒤", "21시에 시작하면 22:29부터 07:00까지 젖은 빨래가 8시간 31분 동안 통에 남는다"),
    ]


def test_longest_wait_of_all_scenes_is_told():
    late = scene(RINSE, spin(400), spin(1200, at="07:00"), hour=22)
    later = scene(RINSE, spin(400), spin(1200, at="07:00"), hour=2)
    assert facts(later, late) == [("끝난 뒤", "22시에 시작하면 22:29부터 07:00까지 젖은 빨래가 8시간 31분 동안 통에 남는다")]


@pytest.mark.parametrize("at, told", [("16:23", False), ("16:24", True)])
def test_two_hours_is_long(at, told):
    assert bool(facts(scene(RINSE, spin(1200, at=at)), words="2번 5분 1200")) is told


def test_waiting_before_the_first_step_is_not_wet():
    assert facts(scene(spin(1200, at="07:00"), hour=22)) == []


@pytest.mark.parametrize(
    "steps, part",
    [
        ([RINSE], "탈수를 하지 않아 물이 많이 남은 채로 14:24에 끝나"),
        ([RINSE, spin(400)], "가장 센 탈수가 400이라"),
        ([spin(600)], "가장 센 탈수가 600이라"),
        ([spin(1200), RINSE], "탈수를 하지 않아"),
        ([RINSE, spin(400), spin(800)], None),
        ([{"do": "tumble", "minutes": 3}], None),
        ([], None),
    ],
)
def test_laundry_left_wet_at_the_end(steps, part):
    found = facts(scene(*steps))
    assert (part in found[0][1] and found[0][0] == "끝난 뒤") if part else found == []


# 숨은 값 ------------------------------------------------------------------


@pytest.mark.parametrize("name", [name for name, question in PRACTICE.items() if question.get("scenes")])
def test_said_values_are_never_called_hidden(name):
    """연습 문제의 정답 장면은 고객이 말한 값으로만 되어 있으므로 숨은 값이 나오면 안 된다."""
    question = PRACTICE[name]
    found = find_gaps(question["scenes"], [], question["text"] + "\n" + question.get("answer", ""))
    assert [gap.fact for gap in found if gap.about != "끝난 뒤"] == []


@pytest.mark.parametrize("name", [name for name, question in PRACTICE.items() if question["kind"] == "모호"])
def test_without_the_answer_the_same_values_are_hidden(name):
    question = PRACTICE[name]
    assert "얼마나" in [gap.about for gap in find_gaps(question["scenes"], [], question["text"])]


def test_hidden_values_are_named_once():
    night = scene(RINSE, spin(1200, at="07:00"), hour=6)
    assert facts(night, night, words="헹굼 두 번") == [
        ("얼마나", "고객의 말에 나온 적 없는 값: 탈수 세기 1200, 탈수 시간 5분"),
        ("언제", "고객의 말에 나온 적 없는 값: 탈수 시작 7시"),
    ]


def test_same_number_with_another_meaning_is_still_hidden():
    wash = scene({"do": "wash", "temp": 40, "minutes": 40}, spin(1200))
    assert facts(wash, words="40분 빨고 1200으로 5분 탈수") == [("얼마나", "고객의 말에 나온 적 없는 값: 세탁 온도 40도")]


def test_values_the_ai_admits_are_told_once():
    told = Assumed(about="얼마나", what="탈수 세기", value="1200으로 5분", why="보통 세기")
    found = find_gaps([scene(RINSE, spin(1200))], [told], "헹굼 두 번")
    assert [gap.fact for gap in found] == ["탈수 세기: 1200으로 5분 (정한 까닭: 보통 세기)"]


@pytest.mark.parametrize(
    "words, kind, numbers",
    [
        ("한 시간 반", "minutes", {60, 90}),
        ("2시간 30분 뒤", "minutes", {120, 150}),
        ("반 시간마다", "minutes", {30}),
        ("오후 3시", "hour", {3, 15}),
        ("밤 열한 시", "hour", {11, 23}),
        ("자정에", "hour", {0}),
        ("1,200으로", "rpm", {1200}),
        ("1200RPM", "rpm", {1200}),
        ("다섯 번", "times", {5}),
        ("빨래가 6kg보다", "minutes", set()),
        ("세탁 두꺼운 네모 한참", "times", set()),
        ("37.5도", "temp", {37.5}),
    ],
)
def test_numbers_in_words(words, kind, numbers):
    assert heard(words)[kind] == numbers
