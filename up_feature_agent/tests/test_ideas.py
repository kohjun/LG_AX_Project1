"""제안 화면 시험. 쓰는 모습을 보고 만들어 둔 고친 버전이 휴대폰에 뜨는지, 고객이 넣으라고 해야만 들어가는지 본다.

제안은 하루에 한 번 하는 일(maker.daily)이 장부에 적어 둔 것이다. 집(Home)은 그 장부를 읽어 보여 주고 답을 받는다. 인터넷도 데이터베이스도 쓰지 않는다.
"""

import shutil
from datetime import datetime, timedelta

import pytest

from core.setup import read_setup, rollback
from maker.model import Busy
from maker.recorded import Recorded
from screen.home import KEEP, PASS, Home
from store.usage import Unread
from watch.events import ON
from watch.signals import LATE, UNDONE, find
from watch.suggest import DECLINED, FAILED, TAKEN, WAITING, pick

from tests.test_daily import PROOF, WORDS, House
from tests.test_home import ASKED, PLAIN, card, last, offered
from tests.test_improve import SAID, WAITS_A_DAY, Stand, came_early, design, taken_out, written
from tests.test_replay import NOW, SIX, lived

QUIETER = "아침 탈수가 시끄러워요. 800으로 해 주세요."
QUIET_CODE = SIX.replace("spin(1200", "spin(800")
ASKS_WHY = "'밤 탈수' 기능을 넣고 이틀 만에 빼셨네요. 어떤 점이 불편하셨는지 알려 주시면 고쳐서 다시 만들어 볼게요."


def phone(home: Home) -> dict:
    return home.view()["phone"]


def state(house: House) -> str:
    return house.ledger.read()[-1].state


def version(house: House) -> int | None:
    found = read_setup(house.home).get("night")
    return found.version if found else None


@pytest.fixture
def house(tmp_path) -> House:
    """밤 탈수를 아홉 번 돌렸고, 그때마다 일찍 꺼내러 왔다. 고친 버전이 만들어져 답을 기다린다."""
    house = House(tmp_path, came_early()[0])
    house.look(design(), written(SIX))
    return house


@pytest.fixture
def home(house) -> Home:
    return Home(house.folder, Recorded(), journal=house.journal, usage=house.usage, ideas=house.ledger)


# 제안을 보여 주기


def test_suggestion_is_on_the_phone_with_the_dates_the_counts_and_what_changes(home):
    seen = phone(home)
    assert last(home)["text"] == f"{WORDS} {PROOF}"  # 언제부터 몇 번 가운데 몇 번이었는지, 고친 것으로 다시 돌려 보니 어땠는지
    shown = card(home)
    assert (shown["title"], shown["state"], shown["fix"], shown["compared"]) == ("밤 탈수", "승인 대기", True, True)
    assert shown["change"] == [["끝나는 시각", "아침 7시 8분", "아침 6시 30분까지"]]
    assert [scene["title"] for scene in shown["scenes"]] == ["22시에 시작", "21시에 시작"]
    assert ["06:00", "탈수 1200, 8분"] in shown["scenes"][0]["rows"] and shown["scenes"][0]["rows"][-1] == ["06:08", "끝"]
    assert (seen["status"], seen["chips"]) == ("승인 대기", []) and seen["offer"] is not None
    assert len(phone(home)["messages"]) == len(seen["messages"])  # 화면을 다시 그려도 같은 제안을 또 띄우지 않는다


def test_fixed_version_is_not_in_the_washer_until_the_customer_says_so(house, home):
    seen = phone(home)
    assert version(house) == 1 and state(house) == WAITING
    home.act("yes", seen["seen"])
    setup = read_setup(house.home)
    assert (version(house), setup.why, setup.before) == (2, "고침: 밤 탈수", 1)
    assert last(home)["text"].startswith("고친 기능으로 바꿨어요. 다음부터 '밤 탈수' 기능은 고친 대로 돌아요.")
    taken = house.ledger.read()[-1]
    assert (taken.state, taken.new) == (TAKEN, 2) and taken.closed is not None
    assert [(event.kind, event.feature, event.version) for event in house.usage.events[-1:]] == [(ON, "night", 2)]
    assert house.journal.of("mark")[-1][1:] == ("r1", "설치됨", {"feature": "night", "version": 2})
    again = phone(home)
    assert (card(home)["state"], again["can_undo"], again["offer"]) == ("설치됨", True, None)


@pytest.mark.parametrize("word", ["바꿔 줘", "네, 고쳐 주세요", "그렇게 해 줘", "넣어 줘", "응"])
def test_yes_in_words_changes_to_the_fixed_version(house, home, word):
    phone(home)
    home.say(word)
    assert version(house) == 2 and state(house) == TAKEN


@pytest.mark.parametrize("word", ["괜찮아요", "그대로 둘래", "아니, 바꾸지 마", "지금 그대로 쓸게요", "넣지 마"])
def test_no_in_words_keeps_the_washer_as_it_is_and_is_remembered(house, home, word):
    phone(home)
    home.say(word)
    assert last(home)["text"] == KEEP and version(house) == 1 and state(house) == DECLINED
    assert card(home)["state"] == "넣지 않음" and phone(home)["offer"] is None
    assert house.journal.of("end") == [("end", "r1", "넣지 않음")]


def test_declining_with_the_button_does_the_same(house, home):
    home.act("no", phone(home)["seen"])
    assert last(home)["text"] == KEEP and version(house) == 1 and state(house) == DECLINED


@pytest.mark.parametrize("word", ["바꿀까 말까", "?", "음...", "네?", "탈수를 800으로 해서 다시 만들어 줘"])
def test_anything_else_neither_takes_nor_declines(house, home, word):
    phone(home)
    home.say(word)
    assert version(house) == 1 and state(house) == WAITING
    assert last(home)["text"] == "먼저 '밤 탈수' 기능을 고친 것으로 바꿀지 정해 주세요. '바꿔 줘'나 '그대로 둘래'라고 말하면 돼요."


def test_change_it_is_not_a_yes_to_a_feature_the_customer_asked_for(tmp_path):
    home = offered(Home(tmp_path, Recorded()), PLAIN)
    home.say("바꿔 줘")  # 다르게 만들어 달라는 말일 수 있다
    assert home.status == "승인 대기" and read_setup(home.machine.home).features == ()


def test_taken_fix_can_be_rolled_back(house, home):
    home.act("yes", phone(home)["seen"])
    home.act("undo", phone(home)["seen"])
    assert version(house) == 1 and card(home)["state"] == "되돌림"


# 넣은 뒤. 켠 뒤에 지켜보는 장치는 따로 두지 않는다. 신호를 찾는 같은 규칙이 고친 버전도 본다


def test_rolled_back_fix_is_not_offered_again_and_the_customer_is_asked_why(house, home):
    home.machine.clock = lambda: NOW
    home.act("yes", phone(home)["seen"])
    home.machine.clock = lambda: NOW + timedelta(days=2)
    home.act("undo", phone(home)["seen"])
    found = house.look(now=NOW + timedelta(days=3))  # 대역은 물으면 답할 것이 없어 틀린다. AI를 부르지 않았다
    assert (found.kind, found.version, found.new) == (UNDONE, 2, None)  # 같은 고침을 또 권하지 않고 까닭을 묻는다
    assert found.words.startswith("'밤 탈수' 기능을 넣고 이틀 만에 빼셨네요.")
    assert [one.state for one in house.ledger.read()] == [TAKEN, WAITING]


def test_fix_that_did_not_help_is_caught_by_the_same_rule_on_the_new_version(house, home):
    home.machine.clock = lambda: NOW
    home.act("yes", phone(home)["seen"])
    still = (((460, "door_open"), (462, "door_close")), {})  # 고친 기능은 아침 6시 8분에 끝나는데 5시 40분에 꺼내러 온다
    house.usage.add(lived(*[still] * 5, code=SIX, start=10, version=2))
    soon = NOW + timedelta(days=6)
    assert pick(find(house.usage.read(), soon), house.ledger.read(), soon) is None  # 버릇이 이레를 넘겨야 신호다
    house.usage.add(lived(*[still] * 4, code=SIX, start=15, version=2))
    later = NOW + timedelta(days=10)
    again = pick(find(house.usage.read(), later), house.ledger.read(), later)
    assert (again.kind, again.version, again.ask["by"]) == (LATE, 2, "05:40")  # 고친 버전을 다시 고치자고 한다


# 보여 주지 않는 때


def test_suggestion_waits_while_the_customer_is_answering_something_else(tmp_path):
    house = House(tmp_path, came_early()[0])
    home = Home(house.folder, Recorded(), usage=house.usage, ideas=house.ledger)
    home.say(ASKED)  # 새 기능을 만들다가 되물었다
    house.look(design(), written(SIX))
    assert phone(home)["status"] == "되묻는 중" and "card" not in last(home)
    home.say("그만둘래요")
    assert phone(home)["status"] == "승인 대기" and card(home)["fix"]


def test_suggestion_about_a_feature_that_changed_since_is_closed_unseen(house, home):
    rollback(house.home, 1)  # 답하기 전에 그 기능을 뺐다
    seen = phone(home)
    assert seen["offer"] is None and all("card" not in message for message in seen["messages"])
    assert state(house) == FAILED


def test_suggestion_without_its_package_is_closed_unseen(house, home):
    shutil.rmtree(house.made / "night" / "v2")
    assert phone(home)["offer"] is None and state(house) == FAILED


def test_package_made_for_another_version_is_not_shown(house, home):
    waiting = house.ledger.read()[-1]
    house.ledger._all[-1] = type(waiting)(**{**waiting.__dict__, "version": 3})  # 장부와 꾸러미가 서로 다른 버전을 말한다
    assert phone(home)["offer"] is None


def test_unreadable_ledger_does_not_stop_the_screen(house):
    class Down:
        def read(self):
            raise Unread("꺼져 있음")

    home = Home(house.folder, Recorded(), ideas=Down())
    assert phone(home)["offer"] is None and len(home.messages) == 1


def test_fix_stays_in_the_washer_when_the_answer_cannot_be_written_down(house):
    class Stuck(type(house.ledger)):
        def close(self, *given):
            raise Unread("꺼져 있음")

    ledger = Stuck()
    ledger._all = house.ledger._all
    home = Home(house.folder, Recorded(), ideas=ledger)
    home.act("yes", phone(home)["seen"])
    assert version(house) == 2  # 장부에 적지 못해도 고객이 정한 대로 한다


# 기능을 뺀 까닭 묻기


@pytest.fixture
def gone(tmp_path) -> House:
    """밤 탈수를 넣고 사흘 만에 뺐다. 까닭을 묻는 제안이 답을 기다린다."""
    house = House(tmp_path, taken_out()[0])
    rollback(house.home, 1)
    house.look(now=datetime(2027, 1, 7, 12))
    return house


def asked(gone: House, *answers) -> Home:
    gone.model = Stand(*answers)
    return Home(gone.folder, gone.model, journal=gone.journal, usage=gone.usage, ideas=gone.ledger)


def test_customer_is_asked_why_the_feature_was_taken_out(gone):
    home = asked(gone)
    seen = phone(home)
    assert last(home) == {"id": 2, "who": "ai", "text": ASKS_WHY}
    assert seen["offer"] is not None and seen["chips"][0] == PASS  # 대답하지 않고 넘어가는 길이 맨 앞에 있다
    assert gone.model.heard == [] and gone.journal.calls == []  # 묻기만 했다


def test_answer_becomes_a_fixed_version_that_still_needs_a_yes(gone):
    home = asked(gone, design(last=(800, "06:00")), written(QUIET_CODE))
    phone(home)
    home.say(QUIETER)
    shown = card(home)
    assert last(home)["text"] == "말씀하신 대로 고쳐 봤어요. 세탁기에 넣기 전에 어떻게 도는지 봐 주세요."
    assert (shown["title"], shown["state"], shown["fix"], shown["compared"], shown["change"]) == ("밤 탈수", "승인 대기", True, False, [])
    assert version(gone) is None and state(gone) == WAITING  # 만들었다고 넣지는 않는다
    assert gone.journal.of("open") == [("open", f"{ASKS_WHY} {QUIETER}", "사용 기록")]
    assert "<고객>\n아침 탈수가 시끄러워요. 800으로 해 주세요.\n</고객>" in gone.model.heard[0][1]

    home.say("넣어 줘")
    taken = gone.ledger.read()[-1]
    assert (version(gone), taken.state, taken.new) == (2, TAKEN, 2)
    assert read_setup(gone.home).features[0].made_from == f"{SAID}\n[되돌린 까닭] {QUIETER}"


@pytest.mark.parametrize("word", [PASS, "아니요", "됐어요", "그만둘래요"])
def test_question_can_be_passed_over(gone, word):
    home = asked(gone)
    phone(home)
    home.say(word)
    assert last(home)["text"] == "알겠어요. 같은 것은 30일 동안 다시 여쭙지 않을게요."
    assert state(gone) == DECLINED and gone.model.heard == [] and phone(home)["offer"] is None


def test_short_command_is_not_taken_as_the_answer(gone):
    home = asked(gone)
    phone(home)
    home.say("시작해 줘")
    assert home.machine.run is not None and gone.model.heard == []
    assert state(gone) == WAITING and home.asking is not None  # 물음은 그대로 기다린다


def test_words_sent_before_the_question_showed_are_not_the_answer(gone):
    home = asked(gone, design("못 만듦", why="문 잠금은 풀 수 없어요."))
    phone(home)
    home.say("세탁 중에도 문을 열 수 있게 해 줘.", offer=None)  # 물음이 화면에 뜨기 전에 보낸 말. 새 부탁으로 듣는다
    assert last(home)["text"] == "문 잠금은 풀 수 없어요." and "<고칠 기능>" not in gone.model.heard[0][1]
    assert state(gone) == WAITING and home.asking is not None  # 물음은 그대로 기다린다


def test_question_is_not_asked_when_only_prepared_answers_are_there(gone):
    home = Home(gone.folder, Recorded(), ideas=gone.ledger)
    assert phone(home)["offer"] is None and len(home.messages) == 1  # 준비한 답으로는 고쳐 만들 수 없다
    assert state(gone) == WAITING  # AI가 연결된 때에 묻는다


def test_question_stays_open_when_the_ai_cannot_answer(gone):
    class Tired:
        name = "지친 AI"

        def ask(self, system, text, shape):
            raise Busy()

    home = Home(gone.folder, Tired(), journal=gone.journal, usage=gone.usage, ideas=gone.ledger)
    phone(home)
    home.say(QUIETER)
    assert last(home)["text"] == "AI에 요청이 너무 많이 몰렸어요. 잠시 뒤에 다시 말해 주세요."
    assert state(gone) == WAITING and home.asking is not None and phone(home)["status"] == ""


def test_fix_that_fails_its_tests_is_not_offered(gone):
    bad = WAITS_A_DAY.replace("washer.rinse(2)", "washer.rinse(9)")  # 헹굼은 다섯 번까지다. 검사기가 막는다
    home = asked(gone, design(last=(800, "06:00")), *[written(bad)] * 3)
    phone(home)
    home.say(QUIETER)
    assert last(home)["text"] == "말씀하신 대로 고쳐 봤지만 가상 세탁기 시험을 통과하지 못해서 넣지 않았어요. 세탁기는 그대로예요."
    assert state(gone) == FAILED and version(gone) is None and phone(home)["offer"] is None
