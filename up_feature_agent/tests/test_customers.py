"""가상 고객 시험. 고객의 버릇이 기록으로 맞게 나오는지, 그리고 에이전트가 고객의 답을 볼 길이 없는지 본다.

본 채점용 고객 파일은 사람 수와 지문만 본다. 내용을 찍거나 견주지 않는다.
"""

import ast
import hashlib
import json
from datetime import datetime
from pathlib import Path

import pytest

from core.checker import check
from core.limits import Blocked
from core.scenes import run_scenes
from core.washer import HAND, LIMITS
from evals.customers import CANDIDATES, EXAM, FEATURES, FIRST, HANDS, HOURS, LENGTH, OPENS, PRACTICE, SETS, WAITING, WORLDS, compare, day_of, features, fits, life, live, longer, looser, make, pool, read, tally, watch
from screen.machine import STEPS
from watch.events import DOOR, OFF, ON, RAN, SET
from watch.signals import BY_HAND, LATE, PLAN, RULE, UNDONE, find

ROOT = Path(__file__).parent.parent
KNOWN = features()


def customer(feature: str = "night-split-spin", **over) -> dict:
    """날마다 돌리고 딴짓을 하지 않는 고객. 시험마다 필요한 버릇만 얹는다."""
    plain = {"id": "T01", "seed": "test:T01", "feature": feature, "hour": HOURS[feature][0], "often": 1.0, "load": [3.0, 5.0], "slips": 0.0, "on": 0, "change": None, "spell": None}
    return {**plain, **over}


def kinds(events) -> list[str]:
    return [event.kind for event in events]


def digest(customers: list[dict]) -> str:
    return hashlib.sha256(json.dumps(customers, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


# 고객이 쓰는 기능과 고객 파일


def test_features_the_customers_use_pass_the_check_and_their_own_scenes():
    listed = json.loads(FEATURES.read_text(encoding="utf-8"))
    assert [one["id"] for one in listed] == list(HOURS)
    for one in listed:
        assert check(one["code"]).ok, one["id"]
        assert all(result.ok for result in run_scenes(one["code"], one["scenes"])), one["id"]


def test_values_the_customers_set_are_ones_the_buttons_can_give():
    for feature, pairs in HANDS.items():
        for what, to in pairs:
            assert to in STEPS[what], (feature, what, to)
            try:
                LIMITS[HAND[what][0]][HAND[what][1]].check(to)
            except Blocked:
                pytest.fail(f"{feature}: {what} {to}은 한계 밖이다")
    assert set(OPENS) == set(WAITING) < set(HOURS)


def test_same_seed_makes_the_same_customers_and_the_files_are_what_the_seed_makes():
    assert make("s", 8, 4, "T") == make("s", 8, 4, "T") != make("other", 8, 4, "T")
    assert read(PRACTICE) == make(*SETS[PRACTICE])
    assert digest(read(EXAM)) == digest(make(*SETS[EXAM]))  # 달라도 지문만 보인다


@pytest.mark.parametrize("path, count, changing", [(PRACTICE, 12, 6), (EXAM, 20, 10)])
def test_customer_files_have_the_promised_numbers(path, count, changing):
    customers = read(path)
    assert len(customers) == len({one["id"] for one in customers}) == count
    assert sum(1 for one in customers if one["change"]) == changing
    assert not [one["id"] for one in customers if one["change"] and one["spell"]]
    for one in customers:  # 누구든 28일을 끝까지 살 수 있다
        assert len(list(life(one, KNOWN))) == LENGTH


def test_practice_and_exam_customers_do_not_share_a_seed():
    assert not {one["seed"] for one in read(PRACTICE)} & {one["seed"] for one in read(EXAM)}


# 고객의 하루


def test_same_customer_has_the_same_day_every_time():
    one = customer(slips=0.08, often=0.7)
    assert [day_of(one, d, KNOWN[one["feature"]]) for d in range(LENGTH)] == [day_of(one, d, KNOWN[one["feature"]]) for d in range(LENGTH)]
    assert len([d for d in range(LENGTH) if day_of(one, d, KNOWN[one["feature"]])]) < LENGTH  # 돌리지 않는 날도 있다


def test_customer_without_quirks_leaves_only_runs_and_no_signal():
    one = customer()
    events = live(one, KNOWN)
    assert kinds(events) == [ON] + [RAN] * LENGTH and events[0].when == datetime.combine(FIRST, datetime.min.time()).replace(hour=12)
    assert {event.detail["state"] for event in events[1:]} == {"END"} and watch(one, KNOWN) == []


def test_customer_who_starts_coming_early_opens_the_door_before_the_last_spin():
    one = customer(change={"day": 10, "keeps": 1.0, "does": "early", "open": "06:30", "jitter": 5})
    doors = [event for event in live(one, KNOWN) if event.kind == DOOR]
    assert len(doors) == LENGTH - 10 and min(door.run for door in doors).date() == datetime(2027, 1, 14).date()
    assert all(datetime(2027, 1, 1, 6, 25).time() <= door.when.time() <= datetime(2027, 1, 1, 6, 35).time() and not door.detail["locked"] for door in doors)
    ((day, signal),) = watch(one, KNOWN)
    assert (day, signal.kind, signal.ask["ends"], signal.ask["times"]) == (18, LATE, "07:08", 8) and fits(one, day, signal)  # 10일째부터 17일째까지 이레를 넘겼다. 18일째 정오에 안다
    assert watch(one, KNOWN, rule=PLAN)[0][0] == 13  # 계획서의 처음 규칙으로는 세 번 만에 알았다


def test_customer_who_starts_setting_a_value_by_hand_is_seen_after_a_week():
    one = customer("weight-rinse", change={"day": 8, "keeps": 1.0, "does": "hand", "what": "spin", "to": 800})
    sets = [event for event in live(one, KNOWN) if event.kind == SET]
    assert len(sets) == LENGTH - 8 and {(event.detail["what"], event.detail["to"], tuple(event.detail["was"])) for event in sets} == {("spin", 800, (1000,))}
    ((day, signal),) = watch(one, KNOWN)
    assert (day, signal.kind, signal.ask["to"], signal.ask["since"]) == (16, BY_HAND, 800, "2027-01-12") and fits(one, day, signal)


def test_customer_who_takes_the_feature_out_used_the_standard_course_before_and_after():
    one = customer("weekday-sound", on=9, change={"day": 12, "keeps": 1.0, "does": "undo"})
    events = live(one, KNOWN)
    assert [(event.kind, event.when) for event in events if event.kind in (ON, OFF)] == [(ON, datetime(2027, 1, 13, 12)), (OFF, datetime(2027, 1, 16, 12))]
    mine = [event.run.day for event in events if event.kind == RAN and event.feature]
    assert mine == [14, 15, 16]  # 아침 7시에 돌린다. 켠 날은 켜기 전에, 되돌린 날은 되돌리기 전에 돌렸다
    ((day, signal),) = watch(one, KNOWN)
    assert (day, signal.kind) == (13, UNDONE) and fits(one, day, signal)


def test_customer_who_takes_laundry_out_late_leaves_nothing_the_rules_can_see():
    one = customer(change={"day": 10, "keeps": 1.0, "does": "later"})
    assert kinds(live(one, KNOWN)) == [ON] + [RAN] * LENGTH and watch(one, KNOWN) == []


def test_forgotten_sock_is_recorded_but_is_not_a_signal():
    one = customer(spell={"from": 5, "days": 5, "does": "sock"})
    doors = [event for event in live(one, KNOWN) if event.kind == DOOR]
    assert len(doors) == 5 and all(door.detail["minute"] <= 15 for door in doors)
    assert watch(one, KNOWN) == []  # 시각을 당겨서 고칠 수 있는 일이 아니다


def test_spell_of_a_few_days_is_not_a_signal_now_but_was_under_the_plan_rule():
    one = customer(spell={"from": 5, "days": 5, "does": "early", "open": "06:30", "jitter": 3})
    assert watch(one, KNOWN) == []  # 닷새만 그러다 돌아온 사람이다
    ((day, signal),) = watch(one, KNOWN, rule=PLAN)
    assert (day, signal.kind) == (8, LATE) and not fits(one, day, signal)  # 세 번 이어지자마자 신호가 났다. 괜한 제안이 된다
    week = customer(spell={"from": 5, "days": 9, "does": "early", "open": "06:30", "jitter": 3})
    assert [signal.kind for _, signal in watch(week, KNOWN)] == [LATE]  # 이레를 넘기는 딴짓은 지금 규칙도 버릇으로 본다
    assert find(live(week, KNOWN), datetime(2027, 2, 1, 12)) == []  # 돌아오면 신호도 없어진다


def test_habit_shows_differently_on_a_feature_that_ends_sooner():
    """새 버전으로 바꾸면 같은 버릇이 그 기능에서 어떻게 보이는지 나와야 한다. 6시에 끝나는 기능에서는 6시 반에 꺼내도 기록이 없다."""
    one = customer(change={"day": 0, "keeps": 1.0, "does": "early", "open": "06:30", "jitter": 0})
    sooner = KNOWN["night-split-spin"].code.replace("wait_until(7)", "wait_until(6)")
    feature = type(KNOWN["night-split-spin"])("night-split-spin", "밤 탈수", sooner, 2)
    assert kinds(day_of(one, 3, KNOWN["night-split-spin"])) == [RAN, DOOR]
    (ran,) = day_of(one, 3, feature)
    assert (ran.version, ran.detail["state"], ran.detail["minutes"]) == (2, "END", 488)


def test_fits_needs_the_right_kind_after_the_change():
    one = customer("weight-rinse", change={"day": 8, "keeps": 1.0, "does": "hand", "what": "spin", "to": 800})
    ((day, signal),) = watch(one, KNOWN)
    assert not fits(one, 8, signal) and not fits(customer(), day, signal)
    assert not fits({**one, "change": {**one["change"], "to": 1200}}, day, signal)


# 규칙 견주기


def test_rule_in_use_gives_fewer_needless_signals_than_the_plan_rule_without_losing_right_ones():
    """규칙을 바꾼 까닭. 연습용 씨앗으로 만든 고객 60명에게서도 그대로 보여야 한다."""
    customers = pool(3)
    lives = [(one, list(life(one, KNOWN))) for one in customers]
    before, now = tally(PLAN, lives), tally(RULE, lives)
    assert (before["changing"], before["same"]) == (30, 30)
    assert now["needless"] < before["needless"] and now["right"] >= before["right"] - 1
    assert now["wait"] > before["wait"]  # 그 대신 알아채는 데 더 오래 걸린다


def test_pool_for_comparing_rules_is_practice_only_and_worlds_keep_the_same_people():
    customers = pool(2)
    assert len(customers) == len({one["id"] for one in customers}) == 40
    assert not {one["seed"] for one in customers} & {one["seed"] for one in make(*SETS[EXAM])}
    stretched, loose = longer(customers, 6, 10), looser(customers, (0.6,))
    assert [one["id"] for one in stretched] == [one["id"] for one in loose] == [one["id"] for one in customers]
    assert all(6 <= one["spell"]["days"] <= 10 and one["spell"]["from"] + one["spell"]["days"] <= LENGTH for one in stretched if one["spell"])
    assert {one["change"]["keeps"] for one in loose if one["change"]} == {0.6} and customers == pool(2)  # 원래 고객은 그대로다
    assert len(WORLDS) == 4 and RULE in CANDIDATES.values() and PLAN in CANDIDATES.values()


def test_comparison_names_every_rule_it_was_given():
    text = compare({"처음": PLAN, "지금": RULE}, pool(1))
    assert [line.split()[0] for line in text.splitlines()] == ["규칙", "처음", "지금"]


# 에이전트는 고객의 답을 볼 수 없다


def test_agent_code_never_reads_the_customers():
    """채점이 뜻이 있으려면 에이전트가 누가 바뀌는지 알 길이 없어야 한다. 에이전트의 코드는 evals를 들여오지도, 고객 파일의 이름을 알지도 못한다."""
    paths = [ROOT / "app.py", *(path for name in ("core", "watch", "maker", "screen", "store") for path in (ROOT / name).rglob("*.py"))]
    assert len(paths) > 20
    for path in paths:
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text)
        names = [alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names]
        names += [node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
        assert not [name for name in names if name.split(".")[0] in {"evals", "tests"}], path.name
        assert "customers" not in text and "customer_features" not in text, path.name
