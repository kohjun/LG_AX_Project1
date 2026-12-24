"""쓰던 기능 고치기 시험. AI 자리에 정해 둔 답을 내는 대역을 앉혀, 신호가 새 기능과 같은 길을 거쳐 고친 버전이 되는지 본다. 인터넷은 쓰지 않는다."""

import json
from datetime import datetime, timedelta

import pytest

from core.package import save
from core.setup import install, read_setup
from maker import guide
from maker.improve import SAW, WHY, Fix, Old, Proposal, Unfixable, fix, improve, propose, question
from maker.shapes import Design, Written
from store.journal import Silent
from watch.events import OFF, ON, Event
from watch.signals import BY_HAND, LATE, UNDONE, Signal
from watch.suggest import DECLINED, FAILED, WAITING, raised

from tests.test_replay import EARLY, NOW, OLD, SCENES, SIX, SPIN, USUAL, lived, signal_of

SAID = "밤 10시 넘어 돌리면 살살만 탈수해 두고, 아침 7시에 마저 세게 탈수해 줘."
NIGHT = Old("night", 1, "밤 탈수", SAID, OLD, tuple(SCENES))
ALL_800 = OLD.replace("spin(400", "spin(800").replace("spin(1200", "spin(800")
WAITS_A_DAY = OLD.replace("wait_until(7)", "wait_until(6)")  # 아침 6시에 시작하면 하루를 기다린다


def card(hour: int, *steps, notice: str) -> dict:
    start = {"hour": hour, "weekday": "수", "load_kg": 4, "events": []}
    steps = [{"do": do, **values, "at": at} for do, values, at in steps]
    return {"title": f"{hour}시에 시작", "start": start, "expect": {"steps": steps, "notices": [notice], "sound": None}}


def design(lane: str = "만들기", last: tuple = (1200, "06:00"), soft: int = 400, **more) -> Design:
    """고친 기능의 설계서. 밤 10시와 밤 9시에 시작하는 장면이 들어 있다."""
    rpm, at = last
    night = card(22, ("rinse", {"times": 2}, None), ("spin", {"rpm": soft, "minutes": 5}, None), ("spin", {"rpm": rpm, "minutes": 8}, at), notice=f"{at[:3]}08")
    day = card(21, ("rinse", {"times": 2}, None), ("spin", {"rpm": rpm, "minutes": 8}, None), notice="21:32")
    known = {"lane": lane, "id": "morning-spin", "title": "새 이름", "said": [], "assumed": [], "asks": [], "why": "", "scenes": []}
    if lane == "만들기":
        known["scenes"] = [night, day]
    if lane == "되묻기":
        known["asks"] = [{"about": "언제", "question": "몇 시에 꺼내세요?"}]
    return Design.model_validate({**known, **more})


def written(code: str) -> Written:
    return Written(code=code, scenes=None, changed="")


class Stand:
    """차례대로 답하는 대역. 받은 물음을 모두 적어 둔다."""

    name = "대역"

    def __init__(self, *answers) -> None:
        self.answers = list(answers)
        self.heard: list[tuple[str, str]] = []

    def ask(self, system, text, shape):
        self.heard.append((system, text))
        given = self.answers.pop(0)
        assert isinstance(given, shape)
        return given


def came_early():
    events = lived(*[EARLY] * 9)
    return events, signal_of(events, LATE)


def set_by_hand():
    events = lived(*[SPIN] * 9)
    return events, signal_of(events, BY_HAND)


def taken_out(now=datetime(2027, 1, 7, 12)):
    events = [Event(ON, datetime(2027, 1, 4, 20), "night", 1), *lived(USUAL), Event(OFF, datetime(2027, 1, 7, 9), "night", 1)]
    return events, signal_of(events, UNDONE, now)


# 신호를 요청으로


def test_request_keeps_the_customers_words_and_adds_what_was_kept_seen_and_wanted():
    events, signal = came_early()
    talk = fix(signal, NIGHT, events, NOW)
    assert isinstance(talk, Fix) and talk.words() == SAID and talk.turns == []  # 고객의 말은 처음 한 말뿐이다
    text = str(talk)
    assert text.startswith(f"<고객>\n{SAID}\n</고객>\n\n<고칠 기능>\n이름: night (버전 1)\n제목: 밤 탈수\n코드:\ndef feature(washer):")
    assert json.dumps(SCENES[1], ensure_ascii=False) in text  # 통과한 장면도 준다
    saw = text.split("<지켜본 것>\n")[1].split("\n</지켜본 것>")[0]
    assert saw == (
        "고객은 2027-01-04부터 이 기능을 9번 돌렸고, 그 가운데 9번은 빨래가 다 되기 전에 꺼내러 와서 문을 열었다. "
        "최근 세 번은 06:35, 06:35, 06:35에 열었다. 최근에는 22시에 시작했다."
    )
    todo = text.split("<고칠 것>\n")[1].split("\n</고칠 것>")[0]
    assert todo.startswith("고객이 돌리는 때에 시작하면, 빨래를 다루는 일(세탁, 헹굼, 탈수, 뒤집기)이 모두 06:30까지 끝나 있게 한다. 지금은 07:08에 끝난다.")
    assert "기다리는 것만 바꾼다" in todo and "지금보다 늦게 끝나면 안 된다" in todo
    assert text.endswith("고칠 것 말고 다른 것이 달라졌으면 내놓지 않는다.") and "되묻지 않는다" in text


def test_request_for_a_value_set_by_hand_names_the_value():
    events, signal = set_by_hand()
    text = str(fix(signal, NIGHT, events, NOW))
    assert "그 가운데 9번은 시작하기 전에 본체에서 탈수 회전수를 바꿔 맞췄다. 맞춘 값은 차례로 800, 800, 800, 800, 800, 800, 800, 800, 800이다." in text
    assert "이 기능이 하는 모든 탈수에서 회전수를 800(으)로 한다. 지금 기능이 정한 값은 400, 1200이다." in text
    assert "고칠 기능을 본체에서 탈수 회전수 800(으)로 맞추고 돌린 것과 똑같이 돌아야 한다." in text


def test_locked_things_are_never_asked_to_be_changed():
    """잠긴 것은 여러 번 바꿨어도 고치지 않는다. 한계 밖의 값은 요청이 되지 않고, 잠긴 문을 열려고 한 것은 일찍 왔다는 뜻으로만 읽는다."""
    _, signal = set_by_hand()
    for what, to in (("spin", 1800), ("temp", 99), ("rinse", 2.5), ("door", 1), ("spin", "빠르게")):
        with pytest.raises(Unfixable):
            fix(Signal(BY_HAND, "night", 1, signal.seen, {**signal.ask, "what": what, "to": to}), NIGHT)
    events = lived(*[USUAL] * 9, tried=(543,))  # 아홉 번 모두 7시 3분에 잠긴 문을 당겼다
    todo = str(fix(signal_of(events, LATE), NIGHT, events, NOW)).split("<고칠 것>\n")[1]
    assert "07:00까지 끝나 있게 한다" in todo and "문 잠금은 바꿀 수 없다" in todo


def test_request_must_be_about_that_very_version():
    _, signal = came_early()
    with pytest.raises(Unfixable):
        fix(signal, Old("night", 2, "밤 탈수", SAID, OLD, ()))
    with pytest.raises(Unfixable):
        fix(signal, Old("other", 1, "밤 탈수", SAID, OLD, ()))


def test_taken_out_feature_is_asked_about_once_and_the_answer_becomes_the_customers_words():
    events, signal = taken_out()
    assert question(signal, NIGHT) == "'밤 탈수' 기능을 넣고 이틀 만에 빼셨네요. 어떤 점이 불편하셨는지 알려 주시면 고쳐서 다시 만들어 볼게요."
    with pytest.raises(Unfixable):
        fix(signal, NIGHT, events, NOW, answer="  ")  # 까닭을 듣지 못하면 다시 만들지 않는다
    talk = fix(signal, NIGHT, events, NOW, answer="아침 탈수가 <너무> 시끄러워요")
    assert talk.turns == [(question(signal, NIGHT), "아침 탈수가 <너무> 시끄러워요")]
    text = str(talk)
    assert "<되물은 것>" in text and "<고객>\n아침 탈수가 〈너무〉 시끄러워요\n</고객>" in text  # 고객의 글은 다른 칸인 척하지 못한다
    assert "고객은 이 기능을 넣고 2일 만에 뺐다." in text and "고객의 대답에 맞게 고친다." in text


# 같은 길로


def test_signal_goes_down_the_same_road_and_comes_out_as_the_next_version():
    events, signal = came_early()
    model, told = Stand(design(), written(SIX)), []
    improved = improve(model, signal, NIGHT, events, NOW, tell=told.append)
    assert improved.ok and improved.made.code == SIX and told == ["설계됨", "검사 통과", "시험 통과"]
    assert (improved.made.design.id, improved.made.design.title) == ("night", "밤 탈수")  # AI가 다른 이름을 지어도 같은 기능의 다음 버전이다
    assert (improved.verdict.runs, improved.verdict.before, improved.verdict.after) == (9, 9, 0)
    assert improved.made_from == f"{SAID}\n{SAW} 06:30까지 끝나게"
    (planned, asked), (wrote, order) = model.heard
    assert (planned, wrote) == (guide.DESIGN, guide.WRITE)  # 새 기능을 만들 때와 같은 지시문이다
    assert "<고칠 것>" in asked and asked.endswith("더 되물을 수 없다. 아직 모르는 것은 고객의 말에 가장 가까운 쪽으로 정해 assumed에 적는다.")
    assert "<고칠 기능>" in order and "<설계서>" in order and "<장면>" in order


def test_agent_does_not_ask_the_customer_back():
    events, signal = came_early()
    model = Stand(design("되묻기"))
    improved = improve(model, signal, NIGHT, events, NOW)
    assert not improved.ok and improved.made.status == "못 만듦" and improved.made.why == "되물을 수 없는 일에 되물었습니다."
    assert len(model.heard) == 1 and improved.made.tries == ()  # 코드를 쓰지도 않는다
    refused = improve(Stand(design("못 만듦", why="문 잠금은 풀 수 없어요.")), signal, NIGHT, events, NOW)
    assert (refused.ok, refused.made.why) == (False, "문 잠금은 풀 수 없어요.")


def test_fix_that_makes_something_worse_is_sent_back_with_the_reason():
    events, signal = came_early()
    model = Stand(design(), written(WAITS_A_DAY), written(SIX))  # 처음 것도 새 장면은 통과한다. 옛 장면에서 걸린다
    improved = improve(model, signal, NIGHT, events, NOW)
    assert improved.ok and [len(tried.problems) for tried in improved.made.tries] == [1, 0]
    worse = "예전 것과 견줌. 옛 장면 '아침 6시': 예전에는 07:08에 끝났는데 고친 것은 06:08 (하루 뒤)에 끝나 더 늦음"
    assert improved.made.tries[0].problems == (worse,) and f"<틀린 것>\n- {worse}\n</틀린 것>" in model.heard[2][1]


def test_fix_that_stays_worse_is_never_offered():
    events, signal = came_early()
    improved = improve(Stand(design(), *[written(WAITS_A_DAY)] * 3), signal, NIGHT, events, NOW)
    assert not improved.ok and improved.made.code == "" and improved.verdict.runs == 0
    assert improved.made.why.startswith("3번 써 보았지만 시험을 통과하지 못했습니다. 예전 것과 견줌.")


def test_code_over_a_limit_is_stopped_by_the_checker_as_always():
    events, signal = set_by_hand()
    over = ALL_800.replace("spin(800, 8)", "spin(1800, 8)")
    improved = improve(Stand(design(last=(800, "07:00"), soft=800), *[written(over)] * 3), signal, NIGHT, events, NOW)
    assert not improved.ok and all(tried.problems[0].startswith("검사기가 막음.") for tried in improved.made.tries)


def test_value_set_by_hand_becomes_the_features_own_value():
    events, signal = set_by_hand()
    model = Stand(design(last=(800, "07:00"), soft=800), written(OLD.replace("spin(1200", "spin(800")), written(ALL_800))
    improved = improve(model, signal, NIGHT, events, NOW)
    assert improved.ok and len(improved.made.tries) == 2  # 마지막 탈수만 바꾼 것은 돌려보냈다. 새 장면에서 먼저 걸린다
    assert (improved.verdict.before, improved.verdict.after) == (9, 0) and improved.made_from == f"{SAID}\n{SAW} 탈수 회전수 800"


def test_taken_out_feature_is_made_again_from_the_answer():
    events, signal = taken_out()
    quiet = OLD.replace("spin(1200", "spin(800")
    model = Stand(design(last=(800, "07:00")), written(quiet))
    improved = improve(model, signal, NIGHT, events, datetime(2027, 1, 7, 12), answer="아침 탈수가 시끄러워요. 800으로 해 주세요.")
    assert improved.ok and improved.made.code == quiet and improved.verdict.runs == 0  # 뺀 것과 견주지는 않는다
    assert improved.made_from == f"{SAID}\n{WHY} 아침 탈수가 시끄러워요. 800으로 해 주세요."
    assert "더 되물을 수 없다" in model.heard[0][1]  # 까닭은 한 번만 묻는다


# 하루에 한 번 하는 일


def known(feature: str, version: int) -> Old | None:
    return NIGHT if (feature, version) == ("night", 1) else None


def test_daily_look_picks_one_signal_and_tries_the_fix():
    events, signal = came_early()
    proposal = propose(Stand(design(), written(SIX)), events, NOW, known, [])
    assert isinstance(proposal, Proposal) and proposal.ready and proposal.signal == signal
    assert proposal.words == (
        "1월 4일부터 '밤 탈수' 기능을 9번 돌리셨는데, 9번 모두 빨래가 다 되기 전에 문을 여셨어요(최근에는 아침 6시 35분). "
        "지금은 아침 7시 8분에 끝나요. 아침 6시 30분까지 끝나게 고칠까요? 빨래하는 방법은 그대로예요. "
        "최근 14일에 돌린 9번을 고친 기능으로 다시 돌려 보니, 9번 있던 일이 없어져요."
    )
    noted = proposal.suggestion(NOW, new=2)
    assert (noted.state, noted.new, noted.words, noted.key, noted.ask, noted.seen) == (WAITING, 2, proposal.words, signal.key, signal.ask, signal.seen)


def test_daily_look_does_not_call_the_ai_when_there_is_nothing_to_raise():
    events, signal = came_early()
    silent = Stand()  # 물으면 답할 것이 없어 틀린다
    assert propose(silent, lived(*[USUAL] * 9), NOW, known, []) is None  # 신호가 없다
    assert propose(silent, events, NOW, known, [raised(signal, NOW - timedelta(days=1), "…")]) is None  # 답을 기다리는 제안이 있다
    assert propose(silent, events, NOW, known, [raised(signal, NOW - timedelta(days=29), state=DECLINED)]) is None  # 거절한 지 29일
    assert propose(silent, events, NOW, lambda feature, version: None, []) is None  # 고칠 기능을 찾지 못했다
    again = propose(Stand(design(), written(SIX)), events, NOW, known, [raised(signal, NOW - timedelta(days=30), state=DECLINED)])
    assert again is not None and again.ready


def test_daily_look_writes_down_a_failure_so_it_is_not_tried_every_day():
    events, signal = came_early()
    proposal = propose(Stand(design(), *[written(WAITS_A_DAY)] * 3), events, NOW, known, [])
    assert not proposal.ready and proposal.why.startswith("3번 써 보았지만")
    failed = proposal.suggestion(NOW)
    assert (failed.state, failed.closed, failed.words) == (FAILED, NOW, "")
    assert propose(Stand(), events, NOW + timedelta(days=6), known, [failed]) is None
    assert propose(Stand(design(), written(SIX)), events, NOW + timedelta(days=7), known, [failed]).ready


def test_daily_look_only_asks_why_when_a_feature_was_taken_out():
    events, signal = taken_out()
    proposal = propose(Stand(), events, datetime(2027, 1, 7, 12), known, [])
    assert proposal.ready and proposal.improved is None and proposal.words == question(signal, NIGHT)  # 대답을 듣기 전에는 만들지 않는다
    assert proposal.suggestion(datetime(2027, 1, 7, 12)).state == WAITING


def test_daily_look_leaves_a_value_over_the_limit_alone():
    _, signal = set_by_hand()
    over = Signal(BY_HAND, "night", 1, signal.seen, {**signal.ask, "to": 1800})
    proposal = Proposal(over, NIGHT, why="한계 밖의 값은 기능에 넣지 않음")
    assert not proposal.ready and proposal.suggestion(NOW).state == FAILED


# 고친 버전의 꾸러미


def test_fixed_version_is_saved_as_the_next_version_and_says_which_one_it_improves(tmp_path):
    events, signal = came_early()
    first = save(tmp_path / "made", "night", "밤 탈수", OLD, SCENES, SAID)
    home = tmp_path / "washer"
    install(home, first, 0)
    improved = improve(Stand(design(), written(SIX)), signal, NIGHT, events, NOW)
    made = improved.made
    second = save(tmp_path / "made", made.design.id, made.design.title, made.code, made.scenes, improved.made_from, improves=NIGHT.version)
    assert second == tmp_path / "made" / "night" / "v2"
    assert json.loads((second / "feature.json").read_text(encoding="utf-8"))["improves"] == 1
    assert json.loads((first / "feature.json").read_text(encoding="utf-8"))["improves"] is None  # 고객이 시켜 만든 것
    assert read_setup(home).why == "설치: 밤 탈수"  # 만들었다고 세탁기가 바뀌지는 않는다. 넣는 것은 고객이 정한다
    setup = install(home, second, 1)
    assert setup.why == "고침: 밤 탈수" and (setup.features[0].version, setup.features[0].made_from) == (2, improved.made_from)
    Silent().pack(None, "night", 2, "밤 탈수", made.code, list(made.scenes), improves=1)  # 적지 않는 기록도 같은 모양으로 받는다
