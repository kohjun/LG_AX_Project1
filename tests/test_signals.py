"""신호 찾기 시험. 쓰는 기록에서 버릇이 맞게 읽히는지, 며칠짜리 딴짓에 괜한 신호를 내지 않는지 본다.

지금 쓰는 규칙(RULE): 이레 넘게 이어졌고, 그동안 돌린 것의 3분의 2 넘게에서 그랬고, 마지막 세 번 가운데 두 번은 그랬다.
계획서의 처음 규칙(PLAN)은 '세 번 이어서'였다. 견줄 수 있게 남겨 두었고 여기서도 본다.
"""

import ast
from datetime import date, datetime, timedelta
from pathlib import Path

from core.washer import Scene, Washer
from watch.events import OFF, ON, Event, of_run
from watch.signals import BY_HAND, LATE, PLAN, RULE, UNDONE, Rule, find

DAY = date(2027, 1, 4)
NOW = datetime(2027, 3, 1)
EARLY = (((515, "door_open"),), {})  # 아침 6시 35분에 꺼냄. 마지막 탈수는 7시에 한다
USUAL = ((), {})  # 평소대로
SPIN = ((), {"spin": 800})  # 본체에서 탈수를 800으로 맞춤


def night(washer):
    washer.rinse(2)
    washer.spin(400, 5)
    washer.wait_until(7)
    washer.spin(1200, 8)


def days(*runs, feature="night", version=1, start=0, hour=22, every=1, code=night) -> list[Event]:
    """every일에 한 번씩 돌린 기록. runs는 돌린 번마다의 (문을 연 사건, 본체에서 맞춘 값)."""
    events = []
    for number, (doors, hand) in enumerate(runs):
        washer = Washer(Scene(hour=hour, events=doors), hand).run(code)
        events += of_run(washer, DAY + timedelta(days=start + number * every), feature, version, "밤 탈수")
    return events


def asks(events: list[Event], now: datetime = NOW, rule: Rule | None = None) -> list[tuple[str, dict]]:
    return [(signal.kind, signal.ask) for signal in find(events, now, rule)]


def found(events: list[Event], rule: Rule | None = None) -> list[str]:
    return [signal.kind for signal in find(events, NOW, rule)]


# 버릇으로 보는 조건


def test_habit_that_lasted_over_a_week_is_a_signal():
    (signal,) = find(days(*[EARLY] * 8), NOW)
    assert (signal.kind, signal.feature, signal.version) == (LATE, "night", 1)
    assert signal.ask == {"by": "06:30", "opened": ["06:35"] * 3, "ends": "07:08", "since": "2027-01-04", "times": 8, "of": 8}
    assert signal.seen == tuple(datetime(2027, 1, 5 + number, 6, 35) for number in range(8))  # 날짜와 횟수로 까닭을 말할 수 있다


def test_a_few_days_of_it_is_not_a_habit_yet():
    for count in (3, 5, 7):  # 이레째에는 첫날부터 엿새가 지났다
        assert found(days(*[USUAL] * 4, *[EARLY] * count)) == [], count
    assert found(days(*[USUAL] * 4, *[EARLY] * 8)) == [LATE]
    assert found(days(*[USUAL] * 4, *[EARLY] * 5, *[USUAL] * 6)) == []  # 닷새만 그러다 돌아온 사람. 지나고 나서도 신호가 아니다


def test_habit_does_not_have_to_show_every_single_time():
    mostly = [EARLY, EARLY, USUAL, EARLY, EARLY, EARLY, USUAL, EARLY, EARLY, EARLY]
    ((kind, ask),) = asks(days(*mostly))
    assert (kind, ask["since"], ask["times"], ask["of"]) == (LATE, "2027-01-04", 8, 10)
    seldom = [EARLY, USUAL, USUAL, EARLY, USUAL, EARLY, USUAL, USUAL, EARLY, EARLY]
    assert found(days(*seldom)) == []  # 열 번 가운데 다섯 번. 3분의 2에 못 미친다


def test_habit_that_stopped_is_not_a_signal():
    assert found(days(*[EARLY] * 9, USUAL)) == [LATE]  # 하루 건너뛴 것은 그만둔 것이 아니다
    assert found(days(*[EARLY] * 9, USUAL, USUAL)) == []  # 마지막 세 번 가운데 한 번뿐이다


def test_time_counts_by_days_not_by_how_often_it_ran():
    assert found(days(EARLY, EARLY, EARLY, every=4)) == [LATE]  # 나흘에 한 번 돌리는 집. 세 번이지만 여드레에 걸쳐 있다
    assert found(days(EARLY, EARLY, EARLY, every=3)) == []  # 엿새
    assert found(days(EARLY, EARLY, every=8)) == []  # 두 번으로는 모자라다


def test_plan_rule_was_three_times_running():
    assert found(days(EARLY, EARLY, EARLY), PLAN) == [LATE] and found(days(EARLY, EARLY, EARLY)) == []
    assert found(days(EARLY, EARLY), PLAN) == []
    assert found(days(EARLY, USUAL, EARLY, EARLY), PLAN) == []
    assert found(days(EARLY, EARLY, EARLY, USUAL), PLAN) == []  # 마지막 세 번을 본다
    assert RULE == Rule(times=3, share=(2, 3), days=7, lately=2) and PLAN == Rule(times=3, share=(1, 1), days=0, lately=0)


# 시각이 어긋남


def test_door_opened_too_soon_to_have_finished_anyway_does_not_count():
    sock = (((30, "door_open"), (31, "door_close")), {})  # 살살 탈수한 뒤 기다리는 중에 빨랫감을 더 넣었다. 일만 해도 37분이 걸린다
    assert found(days(*[sock] * 10)) == []


def test_locked_door_that_was_tried_counts():
    tried = (((543, "door_open"),), {})  # 7시 3분, 마지막 탈수 중이라 열리지 않는다
    ((kind, ask),) = asks(days(*[tried] * 8))
    assert (kind, ask["by"], ask["opened"], ask["ends"]) == (LATE, "07:00", ["07:03"] * 3, "07:08")


def test_time_to_be_ready_follows_the_earliest_of_the_last_three_and_is_never_sooner_than_the_work_takes():
    later = (((525, "door_open"),), {})  # 6시 45분
    assert asks(days(*[EARLY] * 6, later, later, EARLY))[0][1] == {"by": "06:30", "opened": ["06:45", "06:45", "06:35"], "ends": "07:08", "since": "2027-01-04", "times": 9, "of": 9}
    assert asks(days(*[EARLY] * 6, later, later, later))[0][1]["by"] == "06:40"  # 요즘은 6시 45분에 온다
    soon = (((38, "door_open"),), {})  # 일을 마치는 데 37분이 걸린다. 22시 38분에 열었으면 22시 37분보다 당길 수 없다
    assert asks(days(*[soon] * 8))[0][1]["by"] == "22:37"


def test_runs_that_began_at_different_hours_are_compared_by_the_clock():
    events = days(*[(((455, "door_open"),), {})] * 2, hour=23) + days(*[EARLY] * 7, start=2)  # 23시에 돌린 날은 6시 35분이 455분 뒤다
    ((kind, ask),) = asks(events)
    assert (kind, ask["by"], ask["times"]) == (LATE, "06:30", 9)


# 손으로 바꿈


def test_value_changed_on_the_body_for_over_a_week_is_a_signal():
    (signal,) = find(days(*[SPIN] * 8), NOW)
    assert (signal.kind, signal.ask) == (BY_HAND, {"what": "spin", "to": 800, "set": [800] * 8, "was": [400, 1200], "since": "2027-01-04", "times": 8, "of": 8})
    assert signal.seen == tuple(datetime(2027, 1, 4 + number, 22) for number in range(8))


def test_different_values_suggest_the_most_frequent_then_the_latest():
    def spins(*values):
        return days(*[((), {"spin": value}) for value in values])

    assert asks(spins(800, 1000, 800, 800, 1000, 800, 1000, 800))[0][1]["to"] == 800
    assert asks(spins(600, 800, 600, 800, 600, 800, 600, 800))[0][1]["to"] == 800  # 네 번씩이면 가장 최근 값


def test_changing_a_different_value_each_time_is_not_a_signal():
    assert found(days(*[SPIN, ((), {"rinse": 3})] * 5)) == []  # 탈수도 헹굼도 절반씩이다


def test_value_outside_the_limits_never_becomes_a_suggestion():
    plain = days(*[USUAL] * 8)
    over = [Event("값 바꿈", event.when, "night", 1, event.run, {"what": "spin", "to": 5000, "was": [400]}) for event in plain]
    assert found([event for pair in zip(plain, over) for event in pair]) == []  # 여러 번 바꿨다고 한계를 고치지는 않는다


# 되돌림


def test_feature_taken_out_within_a_week_is_a_signal():
    events = [Event(ON, datetime(2027, 1, 4, 20), "night", 1), *days(USUAL), Event(OFF, datetime(2027, 1, 8, 9), "night", 1)]
    (signal,) = find(events, datetime(2027, 1, 8, 10))
    assert (signal.kind, signal.ask, signal.seen) == (UNDONE, {"days": 3}, (datetime(2027, 1, 4, 20), datetime(2027, 1, 8, 9)))


def test_feature_taken_out_later_or_long_ago_or_put_back_is_not_a_signal():
    on = Event(ON, datetime(2027, 1, 4, 20), "night", 1)
    assert asks([on, Event(OFF, datetime(2027, 1, 12, 9), "night", 1)], datetime(2027, 1, 12, 10)) == []  # 8일 뒤
    soon = [on, Event(OFF, datetime(2027, 1, 6, 9), "night", 1)]
    assert asks(soon, datetime(2027, 1, 30)) == []  # 2주가 넘은 일은 다시 꺼내지 않는다
    assert asks([*soon, Event(ON, datetime(2027, 1, 7), "night", 1)], datetime(2027, 1, 8)) == []  # 다시 켰다


# 무엇을 보는가


def test_only_the_feature_that_is_on_is_looked_at():
    both = days(*[(EARLY[0], {"spin": 800})] * 8)
    assert found(both) == [BY_HAND, LATE]
    assert found([*both, Event(OFF, datetime(2027, 3, 1), "night", 1)]) == []  # 뺀 기능은 고치자고 하지 않는다
    assert found(days(*[EARLY] * 8, feature="")) == []  # 기본 코스


def test_versions_and_features_are_not_mixed():
    mixed = days(*[EARLY] * 5) + days(*[EARLY] * 5, version=2, start=5) + days(*[EARLY] * 5, feature="other", start=10)
    assert found(mixed) == []  # 어느 것도 이레를 채우지 못했다. 새 버전은 처음부터 다시 지켜본다
    assert found(days(*[EARLY] * 5) + days(*[EARLY] * 8, version=2, start=5)) == [LATE]


def test_runs_that_began_at_the_same_moment_are_kept_apart():
    same = days(EARLY) + days(USUAL) + days(EARLY) + days(EARLY)  # 네 번 모두 같은 날 22시에 시작했다고 적혔다
    assert found(same, PLAN) == []  # 두 번째에는 문을 열지 않았다. 뒤의 것과 섞이면 세 번으로 잘못 센다
    assert found(days(EARLY) * 3, PLAN) == [LATE]  # 같은 때에 시작했다고 적혀도 세 번은 세 번이다


def test_watching_knows_nothing_about_ai_customers_or_screens():
    """신호는 기록만 보고 찾는다. 가상 고객의 답(evals), AI(maker), 화면(screen)을 들여다보면 채점이 무의미해진다."""
    for path in (Path(__file__).parent.parent / "watch").glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names = [alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names]
        names += [node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
        assert not [name for name in names if name.split(".")[0] in {"evals", "maker", "screen", "store", "tests"}], path.name
