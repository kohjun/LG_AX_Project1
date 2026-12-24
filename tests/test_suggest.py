"""제안 고르기와 고객에게 하는 말 시험. 한 번에 하나만 꺼내는지, 거절한 것을 30일 동안 다시 꺼내지 않는지 본다."""

from datetime import datetime, timedelta

import pytest

from watch.signals import BY_HAND, LATE, UNDONE, Signal
from watch.suggest import BACK, DECLINED, FAILED, TAKEN, WAITING, Suggestion, change, pick, proof, raised, words

NOW = datetime(2027, 1, 20, 12)
SEEN = tuple(datetime(2027, 1, 5 + day, 6, 35) for day in range(9))
COUNT = {"since": "2027-01-04", "times": 8, "of": 9}
LATE_ONE = Signal(LATE, "night", 1, SEEN, {"by": "06:30", "opened": ["06:35", "06:35", "06:41"], "ends": "07:08", **COUNT})
HAND_ONE = Signal(BY_HAND, "night", 1, SEEN[:5], {"what": "spin", "to": 800, "set": [800] * 5, "was": [400, 1200], **COUNT})
GONE_ONE = Signal(UNDONE, "sound", 1, (datetime(2027, 1, 15, 20), datetime(2027, 1, 18, 9)), {"days": 3})


def closed(signal: Signal, state: str, days_ago: int) -> Suggestion:
    return raised(signal, NOW - timedelta(days=days_ago), state=state)


# 고객에게 하는 말


def test_words_say_what_was_seen_with_the_date_and_the_count_then_ask():
    assert words(LATE_ONE, "밤 탈수") == (
        "1월 4일부터 '밤 탈수' 기능을 9번 돌리셨는데, 그 가운데 8번은 빨래가 다 되기 전에 문을 여셨어요(최근에는 아침 6시 35분, 아침 6시 41분). "
        "지금은 아침 7시 8분에 끝나요. 아침 6시 30분까지 끝나게 고칠까요? 빨래하는 방법은 그대로예요."
    )
    assert words(HAND_ONE, "밤 탈수") == (
        "1월 4일부터 '밤 탈수' 기능을 9번 돌리셨는데, 그 가운데 8번은 본체에서 탈수 세기를 바꿔 맞추셨어요(가장 자주 맞춘 값 800). "
        "버튼을 누르지 않아도 처음부터 800으로 돌게 고칠까요?"
    )
    assert words(GONE_ONE, "평일엔 조용히") == "'평일엔 조용히' 기능을 넣고 사흘 만에 빼셨네요. 어떤 점이 불편하셨는지 알려 주시면 고쳐서 다시 만들어 볼게요."


def test_words_read_naturally_for_other_values_and_times():
    every = Signal(LATE, "evening", 2, SEEN, {**LATE_ONE.ask, "times": 9, "by": "17:00", "opened": ["17:05"] * 3, "ends": "18:08"})
    assert "9번 돌리셨는데, 9번 모두 빨래가" in words(every, "저녁")
    assert "(최근에는 오후 5시 5분). 지금은 저녁 6시 8분에 끝나요. 오후 5시까지 끝나게" in words(every, "저녁")
    night = Signal(LATE, "night", 1, SEEN, {**LATE_ONE.ask, "by": "22:37", "opened": ["00:10"] * 3, "ends": "23:59"})
    assert "(최근에는 밤 12시 10분). 지금은 밤 11시 59분에 끝나요. 밤 10시 37분까지" in words(night, "밤")
    for what, to, said in (("temp", 30, "세탁 물 온도를 바꿔 맞추셨어요(가장 자주 맞춘 값 30도). 버튼을 누르지 않아도 처음부터 30도로"),
                           ("rinse", 3, "헹굼 횟수를 바꿔 맞추셨어요(가장 자주 맞춘 값 3번). 버튼을 누르지 않아도 처음부터 3번으로"),
                           ("spin", 1200, "처음부터 1200으로"), ("spin", 1000.0, "처음부터 1000으로")):
        assert said in words(Signal(BY_HAND, "night", 1, SEEN, {**HAND_ONE.ask, "what": what, "to": to}), "밤"), what
    assert words(Signal(UNDONE, "sound", 1, (), {"days": 0}), "소리").startswith("'소리' 기능을 넣은 날 바로 빼셨네요.")
    with pytest.raises(ValueError):
        words(Signal("모르는 것", "night", 1, ()), "밤")


def test_proof_says_what_replaying_the_last_two_weeks_showed():
    assert proof(12, 9, 0) == "최근 14일에 돌린 12번을 고친 기능으로 다시 돌려 보니, 9번 있던 일이 없어져요."
    assert proof(12, 9, 1) == "최근 14일에 돌린 12번을 고친 기능으로 다시 돌려 보니, 9번 있던 일이 1번으로 줄어요."
    assert proof(0, 0, 0) == ""  # 견준 것이 없으면 말하지 않는다


def test_change_is_told_as_now_and_after():
    assert change(LATE, LATE_ONE.ask) == [["끝나는 시각", "아침 7시 8분", "아침 6시 30분까지"]]
    assert change(BY_HAND, HAND_ONE.ask) == [["탈수 세기", "400, 1200", "800"]]
    assert change(BY_HAND, {**HAND_ONE.ask, "what": "temp", "to": 30, "was": [40.0]}) == [["세탁 물 온도", "40도", "30도"]]
    assert change(UNDONE, GONE_ONE.ask) == []  # 무엇이 달라질지는 고객의 대답에 달려 있다


# 무엇을 꺼낼까


def test_one_at_a_time():
    waiting = raised(LATE_ONE, NOW - timedelta(days=3), "…")
    assert (waiting.state, waiting.closed, waiting.key) == (WAITING, None, LATE_ONE.key)
    assert pick([HAND_ONE, GONE_ONE], [waiting], NOW) is None  # 다른 기능의 것도 기다린다. 고객 앞에는 하나만 둔다
    assert pick([HAND_ONE], [], NOW) is HAND_ONE and pick([], [], NOW) is None


def test_declined_suggestion_stays_away_for_thirty_days():
    assert pick([LATE_ONE], [closed(LATE_ONE, DECLINED, 29)], NOW) is None
    assert pick([LATE_ONE], [closed(LATE_ONE, DECLINED, 30)], NOW) is LATE_ONE
    assert pick([LATE_ONE, HAND_ONE], [closed(LATE_ONE, DECLINED, 1)], NOW) is HAND_ONE  # 다른 일은 꺼낼 수 있다
    newer = Signal(LATE, "night", 2, SEEN, LATE_ONE.ask)
    assert pick([newer], [closed(LATE_ONE, DECLINED, 1)], NOW) is newer  # 버전이 달라지면 다른 일이다


def test_fixed_version_that_was_rolled_back_also_stays_away_for_thirty_days():
    assert pick([LATE_ONE], [closed(LATE_ONE, BACK, 29)], NOW) is None
    assert pick([LATE_ONE], [closed(LATE_ONE, BACK, 31)], NOW) is LATE_ONE


def test_signal_that_could_not_be_fixed_is_tried_again_after_a_week():
    failed = closed(LATE_ONE, FAILED, 6)
    assert (failed.state, failed.closed) == (FAILED, NOW - timedelta(days=6))  # 만들지 못한 것은 닫힌 채로 적힌다
    assert pick([LATE_ONE], [failed], NOW) is None  # 날마다 같은 일로 AI를 부르지 않는다
    assert pick([LATE_ONE], [closed(LATE_ONE, FAILED, 7)], NOW) is LATE_ONE


def test_accepted_suggestion_is_never_raised_again():
    assert pick([LATE_ONE], [closed(LATE_ONE, TAKEN, 400)], NOW) is None


def test_taken_out_feature_is_asked_about_first_then_the_one_seen_most():
    assert pick([HAND_ONE, LATE_ONE, GONE_ONE], [], NOW) is GONE_ONE  # 왜 뺐는지는 시간이 지나면 고객도 잊는다
    assert pick([HAND_ONE, LATE_ONE], [], NOW) is LATE_ONE  # 아홉 번 본 것이 다섯 번 본 것보다 먼저다
    assert pick([LATE_ONE, HAND_ONE], [], NOW) is LATE_ONE  # 준 순서와 상관없다


def test_unknown_state_is_refused():
    with pytest.raises(ValueError):
        Suggestion("k", LATE, "night", 1, NOW, state="보류")
