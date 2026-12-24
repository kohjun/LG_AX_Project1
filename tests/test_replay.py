"""예전 것과 견주기 시험. 고친 버전을 옛 버전과 나란히 돌려, 고치려던 것만 고쳐졌을 때에만 권하는지 본다. AI는 쓰지 않는다."""

from datetime import date, datetime, timedelta

from core.checker import load
from core.washer import Scene, Washer
from watch.events import OFF, ON, RAN, Event, of_run
from watch.replay import MOST, Verdict, cases, judge
from watch.signals import BY_HAND, LATE, UNDONE, find

DAY = date(2027, 1, 4)
NOW = datetime(2027, 1, 13, 12)  # 아흐레를 돌리고 난 다음 날 낮
OLD = """def feature(washer):
    washer.rinse(2)
    hour = washer.hour()
    if hour >= 22 or hour < 7:
        washer.spin(400, 5)
        washer.wait_until(7)
    washer.spin(1200, 8)
    washer.notify('헹굼과 탈수가 끝났어요.')
"""
SIX = OLD.replace("        washer.wait_until(7)", "        if hour >= 22 or hour < 6:\n            washer.wait_until(6)")  # 아침 6시에 마저 한다
SCENES = [
    {"title": "밤 9시", "start": {"hour": 21}, "expect": {"steps": [{"do": "rinse", "times": 2}, {"do": "spin", "rpm": 1200, "minutes": 8}]}},
    {"title": "밤 10시", "start": {"hour": 22}, "expect": {"notices": ["07:08"]}},
    {"title": "아침 6시", "start": {"hour": 6}, "expect": {"notices": ["07:08"]}},
]
EARLY = (((515, "door_open"), (517, "door_close")), {})  # 아침 6시 35분에 꺼내고 문을 닫는다
USUAL = ((), {})
SPIN = ((), {"spin": 800})  # 본체에서 탈수를 800으로 맞춘다


def lived(*runs, code=OLD, start=0, hour=22, feature="night", version=1, tried=()) -> list[Event]:
    """하루에 한 번씩 돌린 기록. runs는 돌린 번마다의 (문을 여닫은 것, 본체에서 맞춘 값)."""
    events = []
    for number, (doors, hand) in enumerate(runs):
        washer = Washer(Scene(hour=hour, events=doors), hand).run(load(code))
        events += of_run(washer, DAY + timedelta(days=start + number), feature, version, "밤 탈수", tried)
    return events


def signal_of(events, kind, now=NOW):
    (signal,) = [signal for signal in find(events, now) if signal.kind == kind]
    return signal


def late(code: str, events=None, scenes=SCENES, now=NOW) -> Verdict:
    events = lived(*[EARLY] * 9) if events is None else events
    return judge(signal_of(events, LATE, now), OLD, code, scenes, events, now)


# 돌려 볼 형편


def test_cases_are_the_old_scenes_and_the_last_two_weeks_of_that_version():
    events = lived(*[EARLY] * 20) + lived(EARLY, feature="other", start=19) + lived(EARLY, version=2, start=19)
    events.append(Event(RAN, datetime(2027, 1, 23, 22), "night", 1, datetime(2027, 1, 23, 22), {"state": "END"}))  # 형편을 적지 않던 때의 기록
    found = cases(SCENES, events, "night", 1, datetime(2027, 1, 24, 12))
    assert [case.title for case in found[:3]] == ["옛 장면 '밤 9시'", "옛 장면 '밤 10시'", "옛 장면 '아침 6시'"]
    assert [case.lived for case in found] == [False] * 3 + [True] * 14  # 1월 10일 낮부터 돌린 것. 그 전의 여섯 번은 뺀다
    assert (found[3].title, found[-1].title) == ("1월 10일 22시에 돌린 빨래", "1월 23일 22시에 돌린 빨래")
    assert found[3].scene == Scene(hour=22, weekday="수", events=EARLY[0]) and found[3].hand == {}


def test_what_was_set_on_the_body_and_tries_at_a_locked_door_come_back_too():
    (one,) = cases([], lived(SPIN, tried=(543,)), "night", 1, NOW)
    assert one.hand == {"spin": 800}
    assert one.scene.events == ((543, "door_open"), (544, "door_close"))  # 잠겨서 못 열고 돌아선 것도 그때 왔다는 뜻이다


# 시각이 어긋남


def test_fix_that_only_moves_the_wait_is_good():
    verdict = late(SIX)
    assert verdict.ok and (verdict.runs, verdict.before, verdict.after) == (9, 9, 0)  # 아홉 번 모두 일찍 왔는데, 고친 것이면 한 번도 아니다


def test_leaving_it_as_it_was_is_not_a_fix():
    verdict = late(OLD)
    assert verdict.problems == (
        "1월 4일 22시에 돌린 빨래: 06:30까지 끝나야 하는데 07:08에 끝남",  # 지난 나날은 하나만 든다
        "최근에 돌린 9번 가운데 9번 보인 일이 고친 뒤에도 9번 보임",
    )
    assert not late(SIX.replace("wait_until(6)", "wait_until(6)\n            washer.wait_minutes(45)")).ok  # 6시 53분에 끝난다. 여전히 늦다


def test_ending_later_in_any_old_scene_is_worse():
    waits_a_day = OLD.replace("wait_until(7)", "wait_until(6)")  # 아침 6시에 시작하면 6시 29분에 '다음 6시'를 기다린다
    assert late(waits_a_day).problems == ("옛 장면 '아침 6시': 예전에는 07:08에 끝났는데 고친 것은 06:08 (하루 뒤)에 끝나 더 늦음",)


def test_changing_the_work_is_not_allowed_even_if_it_ends_in_time():
    no_soft_spin = SIX.replace("        washer.spin(400, 5)\n", "")
    (first, *_) = late(no_soft_spin).problems
    assert first == (
        "옛 장면 '밤 10시': 기다림 말고는 그대로여야 하는데 하는 일이 달라짐. "
        "예전: 22:00 헹굼 2번, 22:24 탈수 400 5분, 07:00 탈수 1200 8분, 07:08 끝 / 고친 것: 22:00 헹굼 2번, 06:00 탈수 1200 8분, 06:08 끝"
    )
    assert "하는 일이 달라짐" in late(SIX.replace("washer.notify('헹굼과 탈수가 끝났어요.')", "pass")).problems[0]  # 알림을 없앴다
    assert late(SIX.replace("끝났어요.", "다 됐어요!")).ok  # 알림의 글귀는 달라져도 된다


def test_code_that_runs_into_a_limit_is_worse():
    fast = SIX.replace("washer.spin(1200, 8)", "washer.spin(washer.load_kg() * 400, 8)")  # 4kg이면 1600. 한계는 1400이다
    assert late(fast).problems[0].startswith("옛 장면 '밤 9시': 예전에는 END로 끝났는데 고친 것은 ERROR로 끝남(회전수 1600")


def test_only_a_few_problems_are_told():
    assert len(late("def feature(washer):\n    washer.tumble(5)\n").problems) == MOST


def test_days_when_the_customer_came_even_earlier_still_count_but_do_not_block():
    sooner = (((485, "door_open"), (487, "door_close")), {})  # 6시 5분. 고친 것도 그때는 탈수 중이다
    events = lived(sooner, *[EARLY] * 8)
    verdict = late(SIX, events)
    assert verdict.ok and (verdict.before, verdict.after) == (9, 1)


def test_door_left_open_and_locked_door_are_seen_as_coming_early():
    left_open = (((515, "door_open"),), {})  # 꺼내고 문을 닫지 않았다. 옛 버전은 7시에 탈수하지 못하고 멈췄다
    events = lived(*[left_open] * 5) + lived(*[USUAL] * 4, start=5, tried=(543,))  # 7시 3분에 열려고 했는데 잠겨 있었다
    assert [event.detail["state"] for event in events if event.kind == RAN] == ["ERROR"] * 5 + ["END"] * 4
    verdict = late(SIX, events)
    assert verdict.ok and (verdict.before, verdict.after) == (9, 0)


def test_feature_not_run_lately_cannot_be_judged():
    events = lived(*[EARLY] * 9)
    signal = signal_of(events, LATE)
    assert judge(signal, OLD, SIX, SCENES, events, NOW + timedelta(days=30)).problems == ("최근 14일에 이 기능을 돌린 기록이 없어 견줄 수 없음",)


# 손으로 바꿈


def by_hand(code: str, events=None) -> Verdict:
    events = lived(*[SPIN] * 9) if events is None else events
    return judge(signal_of(events, BY_HAND), OLD, code, SCENES, events, NOW)


def test_fix_that_runs_like_the_old_one_set_by_hand_is_good():
    all_800 = OLD.replace("spin(400", "spin(800").replace("spin(1200", "spin(800")
    verdict = by_hand(all_800)
    assert verdict.ok and (verdict.runs, verdict.before, verdict.after) == (9, 9, 0)


def test_fix_that_changes_only_one_of_them_or_something_else_is_not():
    only_last = OLD.replace("spin(1200", "spin(800")  # 본체에서 맞춘 값은 살살 탈수에도 쓰였다
    assert by_hand(only_last).problems[0] == (
        "옛 장면 '밤 10시': 예전 것을 본체에서 탈수 회전수 800(으)로 맞추고 돌린 것과 같아야 하는데 다름. "
        "그렇게 돌린 것: 22:00 헹굼 2번, 22:24 탈수 800 5분, 07:00 탈수 800 8분, 07:08 끝 / 고친 것: 22:00 헹굼 2번, 22:24 탈수 400 5분, 07:00 탈수 800 8분, 07:08 끝"
    )
    moved_too = OLD.replace("spin(400", "spin(800").replace("spin(1200", "spin(800").replace("wait_until(7)", "wait_until(8)")
    assert not by_hand(moved_too).ok  # 값만 바꾸라고 했는데 시각도 옮겼다
    same = by_hand(OLD)
    assert not same.ok and (same.before, same.after) == (9, 9)  # 그대로 두면 고객은 계속 손으로 맞춘다


def test_day_with_another_value_stays_as_the_customer_set_it():
    events = lived(*[SPIN] * 4, ((), {"spin": 1000}), *[SPIN] * 4)
    all_800 = OLD.replace("spin(400", "spin(800").replace("spin(1200", "spin(800")
    verdict = by_hand(all_800, events)
    assert verdict.ok and (verdict.before, verdict.after) == (9, 1)  # 1000으로 맞춘 날은 고친 뒤에도 손으로 맞춰야 한다


# 되돌림


def test_feature_taken_out_has_nothing_to_be_compared_with():
    events = [Event(ON, datetime(2027, 1, 4, 20), "night", 1), *lived(USUAL), Event(OFF, datetime(2027, 1, 7, 9), "night", 1)]
    signal = signal_of(events, UNDONE, datetime(2027, 1, 7, 12))
    assert judge(signal, OLD, "def feature(washer):\n    washer.tumble(5)\n", SCENES, events, NOW) == Verdict()
