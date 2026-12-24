"""하루에 한 번 하는 일 시험. 기록을 살펴 고친 버전을 만들어 두고 제안 하나를 장부에 적는지, 세탁기는 건드리지 않는지 본다.

AI 자리에는 정해 둔 답을 내는 대역을, 사용 기록과 장부와 요청 기록 자리에는 프로그램 안에만 두는 것을 앉힌다. 인터넷도 데이터베이스도 쓰지 않는다.
"""

import json
from datetime import datetime, timedelta

import pytest

from core.package import save
from core.setup import install, read_setup, rollback
from maker import daily
from maker.daily import build, kept, look
from maker.model import Busy
from store import journal
from store.suggestions import Kept
from watch.signals import BY_HAND, Signal
from watch.suggest import DECLINED, FAILED, WAITING, raised

from tests.test_improve import NIGHT, SAID, WAITS_A_DAY, Stand, came_early, design, set_by_hand, taken_out, written
from tests.test_journal import Noted
from tests.test_replay import NOW, OLD, SCENES, SIX, USUAL, lived

WORDS = (
    "1월 4일부터 '밤 탈수' 기능을 9번 돌리셨는데, 9번 모두 빨래가 다 되기 전에 문을 여셨어요(최근에는 아침 6시 35분). "
    "지금은 아침 7시 8분에 끝나요. 아침 6시 30분까지 끝나게 고칠까요? 빨래하는 방법은 그대로예요."
)
PROOF = "최근 14일에 돌린 9번을 고친 기능으로 다시 돌려 보니, 9번 있던 일이 없어져요."


class Used:
    """프로그램 안에만 두는 사용 기록."""

    def __init__(self, events=()) -> None:
        self.events = list(events)

    def read(self, since=None):
        return list(self.events)

    def add(self, events) -> bool:
        self.events += events
        return True


class Logged(Noted):
    """요청이 어디서 왔는지와 어느 버전을 고쳤는지도 적어 두는 기록."""

    def open(self, text, source=journal.SAID):
        self.calls.append(("open", text, source))
        return "r1"

    def pack(self, request, feature, version, title, code, scenes, improves=None):
        self.calls.append(("pack", request, feature, version, improves))


class House:
    """밤 탈수 첫 버전이 들어 있는 세탁기 한 대와 그 둘레의 기록들."""

    def __init__(self, folder, events=()) -> None:
        self.folder, self.home, self.made = folder, folder / "washer", folder / "made"
        install(self.home, save(self.made, "night", "밤 탈수", OLD, SCENES, SAID), 0)
        self.usage, self.ledger, self.journal = Used(events), Kept(), Logged()

    def look(self, *answers, now=NOW, model=None):
        self.model = model or Stand(*answers)
        return look(self.model, self.home, self.made, self.usage, self.ledger, self.journal, now=now)


@pytest.fixture
def house(tmp_path) -> House:
    return House(tmp_path, came_early()[0])


def test_fixed_version_is_made_ahead_and_one_suggestion_is_written_down(house):
    found = house.look(design(), written(SIX))
    assert (found.state, found.new, found.request, found.words) == (WAITING, 2, "r1", f"{WORDS} {PROOF}")
    assert house.ledger.read() == [found] and found.id == 1
    about = json.loads((house.made / "night" / "v2" / "feature.json").read_text(encoding="utf-8"))
    assert (about["improves"], about["title"], about["madeFrom"]) == (1, "밤 탈수", f"{SAID}\n[쓰는 모습을 보고 고침] 06:30까지 끝나게")
    assert (house.made / "night" / "v2" / "feature.py").read_text(encoding="utf-8") == SIX


def test_washer_is_not_touched(house):
    house.look(design(), written(SIX))
    setup = read_setup(house.home)
    assert (setup.number, setup.why, setup.features[0].version) == (1, "설치: 밤 탈수", 1)  # 넣을지는 고객이 정한다


def test_work_is_kept_as_a_request_that_came_from_usage(house):
    house.look(design(), written(SIX))
    assert daily.USED == journal.USED
    assert house.journal.of("open") == [("open", WORDS, "사용 기록")]
    assert house.journal.statuses() == ["설계됨", "검사 통과", "시험 통과", "승인 대기"]
    assert house.journal.of("mark")[-1][3] == {"title": "밤 탈수", "feature": "night", "version": 2}
    assert house.journal.of("pack") == [("pack", "r1", "night", 2, 1)]  # 2번 버전이 1번 버전을 고쳤다


def test_nothing_is_done_without_a_signal_or_while_an_answer_is_awaited(tmp_path, house):
    assert House(tmp_path / "calm", lived(*[USUAL] * 9)).look() is None  # 대역은 물으면 답할 것이 없어 틀린다. AI를 부르지 않았다
    first = house.look(design(), written(SIX))
    assert house.look(now=NOW + timedelta(days=1)) is None and house.ledger.read() == [first]  # 한 번에 하나
    assert house.journal.of("open") == [("open", WORDS, "사용 기록")]


def test_declined_suggestion_is_not_made_again_for_thirty_days(house):
    first = house.look(design(), written(SIX))
    house.ledger.close(first.id, DECLINED, NOW)
    assert house.look(now=NOW + timedelta(days=13)) is None  # AI도 부르지 않는다
    assert not (house.made / "night" / "v3").exists()


def test_fix_that_cannot_be_made_is_written_down_closed(house):
    found = house.look(design(), *[written(WAITS_A_DAY)] * 3)
    assert (found.state, found.closed, found.new, found.words, found.request) == (FAILED, NOW, None, "", "r1")
    assert not (house.made / "night" / "v2").exists()
    assert house.journal.statuses()[-1] == "못 만듦" and house.journal.statuses().count("못 만듦") == 1
    assert house.journal.of("fill")[-1][2]["why"].startswith("3번 써 보았지만")
    assert house.look(now=NOW + timedelta(days=6)) is None  # 날마다 같은 일로 AI를 부르지 않는다
    assert house.look(design(), written(SIX), now=NOW + timedelta(days=7)).state == WAITING


def test_value_over_a_limit_never_reaches_the_ai_or_the_requests(house):
    _, signal = set_by_hand()
    over = Signal(BY_HAND, "night", 1, signal.seen, {**signal.ask, "to": 1800})
    built = build(Stand(), over, NIGHT, (), NOW, house.made, house.journal)
    assert built.folder is None and built.request is None and house.journal.calls == []
    assert built.suggestion(NOW).state == FAILED


def test_ai_trouble_leaves_no_suggestion_so_it_is_tried_again(house):
    class Tired:
        name = "지친 AI"

        def ask(self, system, text, shape):
            raise Busy(today=False)

    with pytest.raises(Busy):
        house.look(model=Tired())
    assert house.ledger.read() == [] and house.journal.of("end") == [("end", "r1", "AI가 답하지 못함")]
    assert house.look(design(), written(SIX)).state == WAITING


def test_signal_about_a_version_no_longer_in_the_washer_is_left_alone(house):
    install(house.home, save(house.made, "night", "밤 탈수", SIX, SCENES[:1], SAID), 1)  # 그사이 고객이 다른 버전으로 바꿨다
    assert house.look() is None and house.ledger.read() == []
    assert kept(house.home, "night", 1) is None and kept(house.home, "night", 2).code == SIX
    assert kept(house.home, "night", 1, past=True).code == OLD  # 넣었던 것은 남아 있다
    assert kept(house.home, "other", 1, past=True) is None


def test_taken_out_feature_gets_a_question_and_no_ai_call(tmp_path):
    events, signal = taken_out()
    house = House(tmp_path, events)
    rollback(house.home, 1)
    found = house.look(now=datetime(2027, 1, 7, 12))
    assert (found.state, found.new, found.request) == (WAITING, None, None)
    assert found.words == "'밤 탈수' 기능을 넣고 이틀 만에 빼셨네요. 어떤 점이 불편하셨는지 알려 주시면 고쳐서 다시 만들어 볼게요."
    assert house.journal.calls == []  # 대답을 듣기 전에는 요청이 아니다


def test_now_follows_the_washers_calendar_when_it_runs_ahead(house):
    found = house.look(design(), written(SIX), now=datetime(2026, 12, 24, 9))  # 벽시계는 아직 12월인데 세탁기의 달력은 1월이다
    assert found.state == WAITING and found.raised == max(event.when for event in house.usage.events)
