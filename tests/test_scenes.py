"""시험 실행기 시험. 맞는 기능은 통과시키고, 틀린 기능은 까닭과 함께 잡아야 한다."""

import json
from pathlib import Path

import pytest

from core.checker import Rejected
from core.scenes import read_scene, run_scenes

NIGHT_SPIN = (Path(__file__).parent.parent / "features/night_spin.py").read_text(encoding="utf-8")
NIGHT = {
    "title": "밤 10시",
    "start": {"hour": 22},
    "expect": {
        "steps": [
            {"do": "wash", "temp": 40, "minutes": 60},
            {"do": "rinse", "times": 2},
            {"do": "spin", "rpm": 400, "minutes": 5},
            {"do": "spin", "rpm": 1200, "minutes": 8, "at": "07:00"},
        ],
        "notices": ["07:08"],
    },
}
SHORT = {"steps": [{"do": "rinse", "times": 2}, {"do": "spin", "rpm": 800, "minutes": 5}]}


def problems(body: str, expect: dict, **start) -> tuple[str, ...]:
    source = "def feature(w):\n" + "".join(f"    {line}\n" for line in body.splitlines())
    (result,) = run_scenes(source, [{"title": "시험", "start": start, "expect": expect}])
    return result.problems


def test_right_feature_passes():
    (result,) = run_scenes(NIGHT_SPIN, [NIGHT])
    assert result.ok and result.title == "밤 10시" and result.washer.state == "END"


@pytest.mark.parametrize(
    "old, new, reason",
    [
        ("spin(400, 5)", "spin(500, 5)", "3번째 일이 '탈수 400 5분'이어야 하는데 '탈수 500 5분'"),
        ("wait_until(7)", "wait_until(8)", "07:00에 시작해야 하는데 08:00에 시작함"),
        ("wash(60, 40)", "wash(50, 40)", "'세탁 40도 60분'이어야 하는데 '세탁 40도 50분'"),
        ('washer.notify("탈수까지 끝났어요")', "pass", "알림이 07:08이어야 하는데 없음"),
        ("    washer.rinse(2)\n", "    washer.rinse(2)\n    washer.wait_minutes(1)\n", "23:24에 시작해야 하는데 23:25"),
    ],
)
def test_wrong_feature_is_caught_with_the_reason(old, new, reason):
    assert old in NIGHT_SPIN
    (result,) = run_scenes(NIGHT_SPIN.replace(old, new), [NIGHT])
    assert reason in " / ".join(result.problems)


def test_same_work_written_another_way_is_accepted():
    assert not problems("w.rinse(1)\nw.rinse(1)\nw.spin(800, 2)\nw.spin(800.0, 3)", SHORT)


def test_same_work_with_a_pause_between_is_different():
    assert problems("w.rinse(1)\nw.wait_minutes(5)\nw.rinse(1)\nw.spin(800, 5)", SHORT)


@pytest.mark.parametrize(
    "body, reason",
    [
        ("w.rinse(2)", "'탈수 800 5분'을 하지 않음"),
        ("w.rinse(2)\nw.spin(800, 5)\nw.rinse(1)", "시키지 않은 일 '헹굼 1번'"),
        ("w.spin(800, 5)\nw.rinse(2)", "1번째 일이"),
        ("w.rinse(2)\nw.spin(800 * 2, 5)", "END로 끝나야 하는데 ERROR: 회전수 1600"),
    ],
)
def test_missing_extra_swapped_and_stopped(body, reason):
    assert reason in " / ".join(problems(body, SHORT))


@pytest.mark.parametrize("body, sound, ok", [("w.set_sound(False)", False, True), ("w.set_sound(True)", False, False), ("pass", True, False)])
def test_sound(body, sound, ok):
    assert (problems(body, {"sound": sound}) == ()) is ok


@pytest.mark.parametrize("wait, ok", [(29, False), (30, True), (35, True), (36, False)])
def test_time_window(wait, ok):
    expect = {"steps": [{"do": "tumble", "minutes": 3, "at": ["23:30", "23:35"]}]}
    assert (problems(f"w.wait_minutes({wait})\nw.tumble(3)", expect, hour=23) == ()) is ok


@pytest.mark.parametrize("minutes, ok", [(21, False), (22, True), (23, True), (24, False)])
def test_value_range(minutes, ok):
    expect = {"steps": [{"do": "wash", "temp": 40, "minutes": [22, 23]}]}
    found = problems(f"w.wash({minutes}, 40)", expect)
    assert (found == ()) is ok and (ok or "'세탁 40도 22~23분'이어야" in found[0])


def test_time_window_over_midnight():
    expect = {"steps": [{"do": "tumble", "minutes": 3, "at": ["23:55", "00:05"]}], "notices": ["00:03"]}
    assert not problems("w.wait_minutes(60)\nw.tumble(3)\nw.notify('끝')", expect, hour=23)


def test_one_day_late_is_wrong():
    expect = {"steps": [{"do": "tumble", "minutes": 3, "at": "23:00"}]}
    assert "하루 뒤" in problems("w.wait_minutes(1440)\nw.tumble(3)", expect, hour=23)[0]


def test_emergency_stop_can_be_expected():
    assert not problems("w.rinse(2)", {"state": "ERROR"}, events=[[5, "leak"]])


def test_message_text_cannot_fake_a_sound_or_a_stop():
    assert problems("w.notify('소리 끔')", {"sound": False})


@pytest.mark.parametrize(
    "scene",
    [
        {"title": "가", "expect": {}},
        {"title": "가", "expect": {"step": []}},
        {"title": "가", "expects": {}, "expect": {"sound": True}},
        {"title": "가", "expect": {"steps": [{"do": "spin", "rpm": 800}]}},
        {"title": "가", "expect": {"steps": [{"do": "dry", "minutes": 8}]}},
        {"title": "가", "expect": {"steps": [{"do": "rinse", "times": 1, "minute": 3}]}},
        {"title": "가", "expect": {"notices": ["7시"]}},
        {"title": "가", "expect": {"steps": [{"do": "rinse", "times": [3, 1]}]}},
        {"title": "가", "expect": {"notices": [["07:00", "07:01", "07:02"]]}},
        {"title": "가", "start": {"hour": 25}, "expect": {"sound": True}},
    ],
)
def test_badly_written_scene_is_an_error(scene):
    with pytest.raises(ValueError):
        read_scene(scene)


def test_unchecked_code_never_runs():
    with pytest.raises(Rejected):
        run_scenes("def feature(w):\n    w.unlock_door()", [NIGHT])


def test_scenes_do_not_affect_each_other():
    first = [r.problems for r in run_scenes(NIGHT_SPIN, [NIGHT, NIGHT])]
    assert first == [(), ()] and json.loads(json.dumps(NIGHT)) == NIGHT
