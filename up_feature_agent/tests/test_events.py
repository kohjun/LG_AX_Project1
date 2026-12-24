"""사용 기록 시험. 한 번 돌린 가상 세탁기에서 기록이 맞게 뽑히는지 본다."""

from datetime import date, datetime

import pytest

from core.washer import Scene, Washer
from watch.events import DOOR, RAN, SET, Event, of_run

DAY = date(2027, 1, 4)


def night(washer):
    """밤에 살살 탈수해 두고, 아침 7시에 마저 탈수한다."""
    washer.rinse(2)
    washer.spin(400, 5)
    washer.wait_until(7)
    washer.spin(1200, 8)
    washer.notify("끝")


def waits_for_door(washer):
    """탈수한 뒤 30분을 기다렸다가, 그사이 문을 열지 않았으면 통을 돌린다."""
    washer.spin(1200, 8)
    washer.wait_minutes(30)
    if not washer.door_opened():
        washer.tumble(3)


def ran(feature, *events, hand=None, hour=22, **more) -> list[Event]:
    return of_run(Washer(Scene(hour=hour, events=events), hand).run(feature), DAY, "night", 2, "밤 탈수", **more)


def kinds(events: list[Event]) -> list[str]:
    return [event.kind for event in events]


def test_run_with_nothing_else_is_one_line():
    (event,) = ran(night)
    assert (event.kind, event.when, event.feature, event.version, event.run) == (RAN, datetime(2027, 1, 4, 22), "night", 2, datetime(2027, 1, 4, 22))
    lived = {"start": {"hour": 22, "weekday": "수", "load_kg": 4, "events": []}, "hand": {}}  # 그 번의 형편. 고친 버전을 다시 돌려 볼 때 쓴다
    assert event.detail == {"course": "밤 탈수", "state": "END", "minutes": 548, "planned": 548, "work": 37, **lived}  # 기다림 511분을 빼면 37분


def test_door_opened_while_work_is_left_is_recorded_at_the_washer_clock():
    events = ran(night, (515, "door_open"), (517, "door_close"))
    assert kinds(events) == [RAN, DOOR]
    assert (events[1].when, events[1].run, events[1].detail) == (datetime(2027, 1, 5, 6, 35), datetime(2027, 1, 4, 22), {"locked": False, "minute": 515})


def test_door_left_open_stops_the_work_and_is_recorded():
    events = ran(night, (515, "door_open"))
    assert events[0].detail["state"] == "ERROR" and kinds(events) == [RAN, DOOR]  # 문이 열려 있어 마지막 탈수를 하지 못했다


def test_door_opened_after_everything_is_done_is_not_recorded():
    assert kinds(ran(night, (600, "door_open"))) == [RAN]


def test_door_opened_when_no_work_follows_is_not_recorded():
    assert kinds(ran(waits_for_door, (20, "door_open"), hour=14)) == [RAN]  # 문을 열면 더 돌리지 않는 기능이다. 꺼낸 것뿐이다


def test_locked_door_that_was_tried_is_recorded():
    events = ran(night, (5, "door_open"))  # 헹구는 중이라 열리지 않는다
    assert [(event.kind, event.detail.get("locked")) for event in events] == [(RAN, None), (DOOR, True)]
    events = ran(night, tried=(3, 546))  # 화면이 열어 주지 않아 세탁기까지 가지 않은 것
    assert [event.detail for event in events[1:]] == [{"locked": True, "minute": 3}, {"locked": True, "minute": 546}]


def test_value_set_on_the_body_is_recorded_with_what_the_feature_wanted():
    events = ran(night, hand={"spin": 800, "temp": 60})  # 이 기능은 세탁을 하지 않는다. 쓰이지 않은 값은 바꾼 것이 아니다
    assert kinds(events) == [RAN, SET] and events[1].detail == {"what": "spin", "to": 800, "was": [400, 1200]}


def test_value_set_to_what_the_feature_already_does_is_not_a_change():
    def plain(washer):
        washer.spin(800, 5)

    assert kinds(ran(plain, hand={"spin": 800})) == [RAN]


def test_unknown_kind_is_refused():
    with pytest.raises(ValueError, match="모르는 기록"):
        Event("삭제", datetime(2027, 1, 4))


def test_run_remembers_its_situation_so_a_fixed_version_can_be_run_again_in_it():
    """시작 시각, 요일, 무게, 문을 여닫은 것, 본체에서 맞춘 값. 멈춤 버튼은 다시 돌려 볼 일이 아니라 적지 않는다."""
    scene = Scene(hour=23, weekday="금", load_kg=5.5, events=((30, "stop_button"), (455, "door_open"), (457, "door_close")))
    (stopped, *_) = of_run(Washer(scene, {"spin": 800}).run(night), DAY, "night", 2, "밤 탈수", tried=(20,))
    assert stopped.detail["state"] == "PAUSE"
    assert stopped.detail["start"] == {"hour": 23, "weekday": "금", "load_kg": 5.5, "events": [[20, "door_open"], [21, "door_close"], [455, "door_open"], [457, "door_close"]]}
    assert stopped.detail["hand"] == {"spin": 800}
