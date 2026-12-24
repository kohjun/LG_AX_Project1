"""사용 기록을 남기는 시험. 집에서 세탁기를 쓰면 무엇이 적히는지, 데이터베이스가 없을 때 어떻게 되는지 본다.

뒤쪽 시험(test_real_database_*)은 UP_TEST_DATABASE_URL을 준 때만 돈다. 시험마다 다른 가전 이름을 쓰고, 넣은 줄은 끝에 지운다.
"""

import os
import uuid
from datetime import datetime

import psycopg
import pytest

from maker.recorded import Recorded
from screen.home import Home
from store.journal import SCHEMA
from store.usage import Quiet, Unread, Usage, connected
from watch.events import DOOR, OFF, ON, RAN, SET, Event

PLAIN = "평일에는 소리를 끄고 주말에는 켜 줘. 그다음 헹굼 한 번, 800으로 6분 탈수하고 휴대폰으로 알려 줘."  # 바로 만든다
NOON = datetime(2027, 1, 4, 12)
real = pytest.mark.skipif(not os.environ.get("UP_TEST_DATABASE_URL"), reason="UP_TEST_DATABASE_URL을 준 때만 진짜 PostgreSQL로 본다")


class Kept:
    """적으라고 받은 것을 모아 두는 대역."""

    def __init__(self, works: bool = True) -> None:
        self.events: list[Event] = []
        self.works = works

    def add(self, events) -> bool:
        if self.works:
            self.events += list(events)
        return self.works


@pytest.fixture
def home(tmp_path) -> Home:
    home = Home(tmp_path, Recorded(), usage=Kept())
    home.machine.clock = lambda: NOON
    return home


def put(home: Home) -> Home:
    home.say(PLAIN)
    home.say("넣어 줘")
    assert home.status == "설치됨"
    home.press("updated")
    return home


def lines(home: Home) -> list[tuple]:
    return [(event.kind, event.feature, event.version, event.when) for event in home.usage.events]


def test_finished_built_in_course_is_one_line_and_is_written_once(home):
    home.press("power")
    home.press("start")
    assert home.usage.events == []  # 끝나기 전에는 적지 않는다
    home.press("done")
    home.press("done")
    (event,) = home.usage.events
    assert (event.kind, event.feature, event.when) == (RAN, "", datetime(2027, 1, 4, 22))
    assert {name: event.detail[name] for name in ("course", "state", "minutes", "planned", "work")} == {"course": "표준", "state": "END", "minutes": 92, "planned": 92, "work": 92}
    assert event.detail["start"]["hour"] == 22 and event.detail["hand"] == {}  # 그 번의 형편도 함께 적힌다


def test_turning_on_running_and_taking_out_my_feature_are_all_written(home):
    put(home).say("시작해 줘")
    home.press("done")
    home.say("되돌려 줘")
    name = home.usage.events[0].feature
    assert lines(home) == [
        (ON, name, 1, NOON),
        (RAN, name, 1, datetime(2027, 1, 4, 22)),
        (OFF, name, 1, datetime(2027, 1, 4, 22, 18)),  # 세탁기의 달력으로는 헹굼과 탈수 18분이 지난 뒤다
    ]


def test_each_run_begins_after_the_one_before_on_the_calendar_of_the_washer(home):
    home.machine.hour = 6
    home.press("power")
    for _ in range(3):
        home.press("start")
        home.press("done")
    assert [event.when for event in home.usage.events] == [datetime(2027, 1, 4, 6), datetime(2027, 1, 5, 6), datetime(2027, 1, 6, 6)]
    assert home.machine.now() == datetime(2027, 1, 6, 7, 32)


def test_value_set_on_the_body_and_door_tried_while_locked_are_written_with_the_run(home):
    put(home)
    home.press("spin")  # 400
    home.press("spin")  # 600
    home.press("start")
    home.press("door", 3)  # 헹구는 중이라 잠겨 있다
    home.press("done")
    kinds = [(event.kind, event.detail) for event in home.usage.events[1:]]
    assert kinds[1:] == [(SET, {"what": "spin", "to": 600, "was": [800]}), (DOOR, {"locked": True, "minute": 3})]
    assert {event.run for event in home.usage.events[1:]} == {datetime(2027, 1, 4, 22)}


def test_giving_up_by_power_is_written_as_given_up_at_that_minute(home):
    home.press("power")
    home.press("start")
    home.press("power", 30)
    (event,) = home.usage.events
    assert (event.detail["state"], event.detail["minutes"]) == ("그만둠", 30)
    assert home.machine.now() == datetime(2027, 1, 4, 22, 30)


def test_paused_run_is_not_written_until_it_ends(home):
    home.press("power")
    home.press("start")
    home.press("start", 30)  # 멈춤
    home.press("done")
    assert home.usage.events == []
    home.press("start")  # 이어서
    home.press("done")
    assert [event.detail["state"] for event in home.usage.events] == ["END"]


def test_washer_keeps_working_when_usage_cannot_be_written(tmp_path):
    home = Home(tmp_path, Recorded(), usage=Kept(works=False))
    put(home).say("시작해 줘")
    home.press("done")
    assert home.machine.run.washer.state == "END" and home.machine.happened == ()  # 적지 못한 것을 쌓아 두고 다시 보내지는 않는다


def test_usage_is_off_in_tests_and_without_a_database():
    assert isinstance(connected(os.getcwd()), Quiet)
    assert (Quiet().add([Event(RAN, NOON)]), Quiet().read()) == (False, [])


def test_unreachable_database_does_not_stop_writing_but_reading_says_so(capsys):
    ticks = iter([0, 1, 100, 101])
    usage = Usage("postgresql://up:x@127.0.0.1:1/up", clock=lambda: next(ticks))
    assert usage.add([Event(RAN, NOON)]) is False and usage.trouble
    assert "사용 기록을 남기지 못했습니다" in capsys.readouterr().err
    assert usage.add([Event(RAN, NOON)]) is False  # 쉬는 동안에는 이어 보지도 않는다
    with pytest.raises(Unread):  # 빈 기록으로 여기면 고칠 것이 없다고 잘못 말하게 된다
        usage.read()


# 진짜 PostgreSQL


@pytest.fixture
def database():
    url = os.environ["UP_TEST_DATABASE_URL"]
    names = [f"test-{uuid.uuid4().hex[:12]}", f"test-{uuid.uuid4().hex[:12]}"]
    with psycopg.connect(url, autocommit=True) as link:
        link.execute(SCHEMA.read_text(encoding="utf-8"))
    yield url, names
    with psycopg.connect(url, autocommit=True) as link:
        link.execute("DELETE FROM usage_events WHERE appliance = ANY(%s)", (names,))


@real
def test_real_database_keeps_what_was_written_in_order_and_apart_by_appliance(database):
    url, (mine, other) = database
    events = [
        Event(ON, NOON, "night", 2),
        Event(RAN, datetime(2027, 1, 4, 22), "night", 2, datetime(2027, 1, 4, 22), {"course": "밤 탈수", "state": "END", "minutes": 548, "planned": 548, "work": 37}),
        Event(SET, datetime(2027, 1, 4, 22), "night", 2, datetime(2027, 1, 4, 22), {"what": "spin", "to": 800, "was": [400, 1200]}),
        Event(DOOR, datetime(2027, 1, 5, 6, 35), "night", 2, datetime(2027, 1, 4, 22), {"locked": False, "minute": 515}),
        Event(OFF, datetime(2027, 1, 6), "night", 2),
    ]
    usage = Usage(url, mine)
    assert usage.add(events[:1]) and usage.add(events[1:]) and Usage(url, other).add(events[:1])
    assert Usage(url, mine).read() == events
    assert Usage(url, mine).read(datetime(2027, 1, 5)) == events[3:]
    assert Usage(url, other).read() == events[:1]
    usage.close()


@real
def test_real_database_writes_all_of_one_run_or_none_of_it(database):
    url, (mine, _) = database
    usage = Usage(url, mine)
    bad = Event(RAN, NOON)
    object.__setattr__(bad, "kind", "삭제")  # 표가 받지 않는 종류
    assert usage.add([Event(ON, NOON, "night", 1), bad]) is False
    usage._rest_until = 0
    assert usage.read() == []
    usage.close()
