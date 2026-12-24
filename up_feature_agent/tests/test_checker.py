"""안전 검사기 시험. 나쁜 코드는 정해 둔 줄과 이유로 막고, 좋은 코드는 막지 않아야 한다."""

from pathlib import Path

import pytest

from core import checker
from core.checker import Rejected, check, load
from core.limits import Limit
from core.washer import LIMITS, OPEN_ACTIONS, Scene, Washer
from tests.bad_code import BAD
from tests.good_code import GOOD

FEATURES = sorted((Path(__file__).parent.parent / "features").glob("[!_]*.py"))


@pytest.mark.parametrize("name, source, line, reason", BAD, ids=[case[0] for case in BAD])
def test_bad_code_is_blocked_for_the_right_reason(name, source, line, reason):
    problems = check(source).problems
    assert any(p.line == line and reason in p.message for p in problems), problems
    with pytest.raises(Rejected):
        load(source)


@pytest.mark.parametrize("hour", [2, 14, 22])
@pytest.mark.parametrize("name", GOOD)
def test_good_code_passes_and_runs(name, hour):
    assert check(GOOD[name]).problems == ()
    assert Washer(Scene(hour=hour, load_kg=7)).run(load(GOOD[name])).state == "END"


@pytest.mark.parametrize("path", FEATURES, ids=lambda path: path.name)
def test_every_feature_in_the_folder_passes(path):
    assert check(path.read_text(encoding="utf-8")).problems == ()


def test_all_problems_are_reported_at_once():
    source = "def feature(w):\n    w.spin(1800, 8)\n    w.unlock_door()\n    w.wash(30, 99)"
    assert [p.line for p in check(source).problems] == [2, 3, 4]


def test_computed_value_passes_checker_but_washer_stops_it():
    """글만 읽어서는 계산 결과를 알 수 없다. 그래서 세탁기가 한 번 더 막는다."""
    source = "def feature(w):\n    rpm = 900\n    w.spin(rpm * 2, 8)"
    assert check(source).ok
    washer = Washer().run(load(source))
    assert (washer.state, washer.steps) == ("ERROR", [])


def test_loaded_code_sees_nothing_but_range():
    names = load(GOOD["밤 탈수 (AI)"]).__globals__
    assert set(names) == {"__builtins__", "feature"}
    assert names["__builtins__"] == {"range": range}


@pytest.mark.parametrize("action", sorted(LIMITS))
def test_checker_and_washer_share_the_same_limits(action):
    assert action in OPEN_ACTIONS
    middle = {name: limit.low for name, limit in LIMITS[action].items()}
    for name, limit in LIMITS[action].items():
        for value, allowed in [(limit.low, True), (limit.high, True), (limit.low - 1, False), (limit.high + 1, False)]:
            arguments = ", ".join(f"{k}={v}" for k, v in {**middle, name: value}.items())
            source = f"def feature(w):\n    w.{action}({arguments})"
            assert check(source).ok is allowed, source


# 여러 가전을 함께 쓰는 기능


class FakeAircon:
    """에어컨은 아직 없다. 검사기가 세탁기 전용이 아님을 확인하는 시험용 손잡이."""

    _limits = {"set_temp": {"temp": Limit("희망 온도", 18, 30)}}

    def room_temp(self) -> float: ...

    def set_temp(self, temp: int) -> None: ...


BOTH = ("washer", "aircon")


@pytest.fixture
def aircon(monkeypatch):
    monkeypatch.setitem(checker.APPLIANCES, "aircon", FakeAircon)


def test_one_feature_can_use_two_appliances(aircon):
    source = """
def feature(washer, aircon):
    washer.spin(800, 5)
    if aircon.room_temp() + 1 > 28:
        aircon.set_temp(26)
        washer.notify(f"{aircon.room_temp():.1f}도라서 에어컨을 켰어요")
"""
    assert check(source, BOTH).problems == ()
    load(source, BOTH)


@pytest.mark.parametrize(
    "line, reason",
    [
        ("aircon.spin(800, 5)", "spin"),
        ("washer.set_temp(26)", "set_temp"),
        ("aircon.set_temp(40)", "18~30"),
        ("washer.notify(aircon)", "가전 자체"),
        ("aircon = washer", "이름"),
    ],
)
def test_appliances_do_not_mix(aircon, line, reason):
    problems = check(f"def feature(washer, aircon):\n    {line}", BOTH).problems
    assert any(p.line == 2 and reason in p.message for p in problems), problems


@pytest.mark.parametrize("given", ["washer", "a, b, c", "a, a", "washer, *rest"])
def test_feature_must_take_exactly_the_listed_appliances(aircon, given):
    assert not check(f"def feature({given}):\n    pass", BOTH).ok


def test_unknown_appliance_is_an_error():
    with pytest.raises(KeyError):
        check("def feature(w):\n    pass", ["toaster"])
