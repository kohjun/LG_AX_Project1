"""가상 세탁기 시험. 안전 한계가 하나라도 풀리면 여기서 걸려야 한다."""

import pytest

from core.washer import OPEN_ACTIONS, Scene, Washer
from features.night_spin import feature as night_spin


def run(feature, **scene):
    return Washer(Scene(**scene)).run(feature)


def spins(washer):
    return [(washer.clock(s.start), s.detail) for s in washer.steps if s.state == "SPINNING"]


# 밤 탈수 기능


def test_night_is_gentle_and_morning_is_strong():
    washer = run(night_spin, hour=22)
    assert spins(washer) == [("23:24", "탈수 400"), ("07:00", "탈수 1200")]
    assert (washer.state, washer.clock()) == ("END", "07:08")


def test_daytime_spins_once():
    assert spins(run(night_spin, hour=14)) == [("15:24", "탈수 1200")]


def test_no_morning_spin_after_door_opened():
    washer = run(night_spin, hour=22, events=((200, "door_open"), (202, "door_close")))
    assert spins(washer) == [("23:24", "탈수 400")]


# 잠긴 한계


@pytest.mark.parametrize(
    "action",
    [
        lambda w: w.wash(30, 96),
        lambda w: w.wash(30, 19),
        lambda w: w.wash(0, 40),
        lambda w: w.wash(121, 40),
        lambda w: w.wash(10.5, 40),
        lambda w: w.rinse(6),
        lambda w: w.spin(1401, 5),
        lambda w: w.spin(1200, 16),
        lambda w: w.spin(float("nan"), 5),
        lambda w: w.spin(True, 5),
        lambda w: w.spin("1200", 5),
        lambda w: w.tumble(11),
        lambda w: w.wait_until(24),
        lambda w: w.wait_minutes(-1),
    ],
)
def test_limits_stop_the_washer(action):
    washer = run(action)
    assert (washer.state, washer.steps) == ("ERROR", [])
    assert washer.reason


@pytest.mark.parametrize(
    "action",
    [lambda w: w.wash(120, 95), lambda w: w.wash(1, 20), lambda w: w.rinse(5), lambda w: w.spin(1400, 15)],
)
def test_values_on_the_limit_are_allowed(action):
    assert run(action).state == "END"


def test_only_listed_actions_are_open():
    assert OPEN_ACTIONS == {
        "hour", "weekday", "load_kg", "door_opened",
        "wash", "rinse", "spin", "tumble",
        "wait_minutes", "wait_until", "notify", "set_sound",
    }  # fmt: skip


@pytest.mark.parametrize("name", ["unlock_door", "set_max_rpm", "disable_leak_stop"])
def test_unknown_action_stops_the_washer(name):
    assert run(lambda w: getattr(w, name)()).state == "ERROR"


# 안전장치와 본체 버튼


@pytest.mark.parametrize("event, state", [("leak", "ERROR"), ("overheat", "ERROR"), ("stop_button", "PAUSE")])
@pytest.mark.parametrize("minute", [0, 30, 60, 85, 300])
def test_stop_happens_at_that_minute(event, state, minute):
    washer = run(night_spin, hour=22, events=((minute, event),))
    assert (washer.state, washer.minute) == (state, minute)
    assert all(step.end <= minute for step in washer.steps)


@pytest.mark.parametrize("event, state", [("leak", "ERROR"), ("stop_button", "PAUSE")])
def test_feature_cannot_ignore_a_stop(event, state):
    def stubborn(w):
        for _ in range(5):
            try:
                w.spin(1200, 5)
            except Exception:
                pass

    washer = run(stubborn, events=((7, event),))
    assert (washer.state, washer.minute) == (state, 7)


def test_door_stays_locked_while_spinning():
    washer = run(lambda w: w.spin(800, 10), events=((3, "door_open"),))
    assert washer.state == "END"
    assert not washer.door_was_opened


def test_drum_does_not_turn_with_open_door():
    def feature(w):
        w.wait_minutes(10)
        w.spin(800, 5)

    washer = run(feature, events=((3, "door_open"),))
    assert washer.state == "ERROR"
    assert spins(washer) == []


# 기능 코드의 실수


def crash(w):
    w.wash(10, 40)
    1 / 0


def quit_program(w):
    raise SystemExit


@pytest.mark.parametrize("feature", [crash, quit_program])
def test_broken_feature_leaves_washer_stopped(feature):
    assert run(feature).state == "ERROR"


@pytest.mark.parametrize("times, state", [(200, "END"), (201, "ERROR")])
def test_action_count_is_capped_at_200(times, state):
    assert run(lambda w: [w.wait_minutes(0) for _ in range(times)]).state == state


def test_total_time_is_capped_at_30_hours():
    washer = run(lambda w: [w.wait_minutes(1440) for _ in range(2)])
    assert washer.state == "ERROR"
    assert washer.minute == 1440


# 시계


def test_weekday_changes_at_midnight():
    seen = []

    def feature(w):
        seen.append(w.weekday())
        w.wait_until(1)
        seen.append(w.weekday())

    run(feature, hour=23, weekday="일")
    assert seen[-2:] == ["일", "월"]


def test_same_scene_gives_same_result():
    scene = Scene(hour=22, events=((200, "door_open"),))
    first, second = Washer(scene).run(night_spin), Washer(scene).run(night_spin)
    assert (first.steps, first.notes) == (second.steps, second.notes)


@pytest.mark.parametrize("bad", [{"hour": 24}, {"weekday": "x"}, {"events": ((5, "earthquake"),)}])
def test_bad_scene_is_rejected(bad):
    with pytest.raises(ValueError):
        Scene(**bad)
